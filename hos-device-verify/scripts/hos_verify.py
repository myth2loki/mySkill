#!/usr/bin/env python3
"""鸿蒙真机验证加速器（hos-device-verify skill 配套）。

断言主通道：
  1. 常驻 hilog 流：`log start` 一次，之后 `log mark` / `log wait` 只在 host 侧
     tail 日志文件，命中最快几十毫秒，不再每步 `hdc shell hilog`。
  2. 布局树断言：`wait-text` 第一阶段轮询 `uitest dumpLayout`，读节点
     text/description/accessibilityId。
兜底通道：
  3. 截图 + OCR：`wait-text` 布局阶段超时后自动切到截图 + tesseract OCR
     （全局串行锁），与旧流程等价。

所有设备读写都经 `hdc -t <serial>`；不启动任何 server，不改设备配置。
"""

import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEV_ECO_HDC = (
    "/Applications/DevEco-Studio.app/Contents/sdk/default/"
    "openharmony/toolchains/hdc"
)
DEV_TMP = "/data/local/tmp"
LAYOUT_DEV = f"{DEV_TMP}/hos_verify_layout.json"
SHOT_DEV = f"{DEV_TMP}/hos_verify_shot.png"
DEFAULT_BUNDLE = "com.qunar.hos"
BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


class VerifyError(RuntimeError):
    pass


def normalize(s):
    return re.sub(r"\s+", "", s or "").lower()


def _pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class Ctx:
    def __init__(self, args):
        self.hdc = (
            args.hdc
            or os.environ.get("HDC_BIN")
            or shutil.which("hdc")
            or DEV_ECO_HDC
        )
        if not Path(self.hdc).exists():
            raise VerifyError(f"hdc not found: {self.hdc}")
        ev = (
            args.evidence
            or os.environ.get("HOS_EVIDENCE")
            or "hos-verify"
        )
        self.evidence = Path(ev).expanduser().resolve()
        for sub in ("layouts", "screenshots", "ocr"):
            (self.evidence / sub).mkdir(parents=True, exist_ok=True)
        self.stream = self.evidence / "hilog.stream"
        self.state_path = self.evidence / ".state.json"
        self.commands_log = self.evidence / "commands.log"
        self.serial = args.serial or os.environ.get("HOS_SERIAL")
        if not self.serial:
            self.serial = self.load_state().get("serial")
        if not self.serial:
            self.serial = self._detect_serial()

    def _detect_serial(self):
        cp = subprocess.run(
            [self.hdc, "list", "targets"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        targets = [
            ln.split()[0]
            for ln in cp.stdout.splitlines()
            if ln.strip() and not ln.startswith("[Empty]")
        ]
        if len(targets) != 1:
            raise VerifyError(
                "need -s/--serial: "
                f"{len(targets)} targets detected ({', '.join(targets) or 'none'})"
            )
        return targets[0]

    def load_state(self):
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {}

    def save_state(self, state):
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2))

    def _record(self, argv, rc, dur_ms, output):
        first = ""
        for ln in (output or "").splitlines():
            if ln.strip():
                first = ln.strip()[:160]
                break
        line = (
            f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t"
            f"{shlex.join(argv)}\texit={rc}\tdur={dur_ms:.0f}ms\t{first}\n"
        )
        with self.commands_log.open("a") as f:
            f.write(line)

    def run(self, args, timeout=30):
        argv = [self.hdc, "-t", self.serial] + args
        t0 = time.monotonic()
        try:
            cp = subprocess.run(
                argv, capture_output=True, text=True, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            self._record(argv, 124, (time.monotonic() - t0) * 1000, "timeout")
            raise VerifyError(f"hdc timeout after {timeout}s: {shlex.join(args)}")
        self._record(
            argv,
            cp.returncode,
            (time.monotonic() - t0) * 1000,
            (cp.stdout or "") + (cp.stderr or ""),
        )
        return cp


# ---------------------------------------------------------------- hilog stream

def cmd_log(ctx, a):
    state = ctx.load_state()
    state.setdefault("marks", {})
    state["serial"] = ctx.serial

    if a.action == "start":
        pid = state.get("log_pid")
        if pid and _pid_alive(pid):
            print(f"[log] already streaming pid={pid} file={ctx.stream}")
            return 0
        ctx.stream.touch(exist_ok=True)
        argv = [ctx.hdc, "-t", ctx.serial, "shell", "hilog"]
        with ctx.stream.open("ab", buffering=0) as out:
            p = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        time.sleep(0.3)
        if p.poll() is not None:
            raise VerifyError(f"hilog stream exited rc={p.returncode}")
        state["log_pid"] = p.pid
        state["log_since"] = ctx.stream.stat().st_size
        ctx.save_state(state)
        print(f"[log] streaming pid={p.pid} file={ctx.stream}")
        return 0

    if a.action == "stop":
        pid = state.get("log_pid")
        if pid and _pid_alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
            for _ in range(20):
                if not _pid_alive(pid):
                    break
                time.sleep(0.1)
            if _pid_alive(pid):
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
        state["log_pid"] = None
        ctx.save_state(state)
        print("[log] stopped")
        return 0

    if a.action == "status":
        pid = state.get("log_pid")
        size = ctx.stream.stat().st_size if ctx.stream.exists() else 0
        alive = _pid_alive(pid)
        print(f"[log] alive={alive} pid={pid} size={size} file={ctx.stream}")
        return 0 if alive else 1

    if a.action == "mark":
        if not a.pattern:
            raise VerifyError("log mark needs a NAME")
        name = a.pattern
        size = ctx.stream.stat().st_size if ctx.stream.exists() else 0
        state["marks"][name] = size
        ctx.save_state(state)
        print(f"[log] mark {name}={size}")
        return 0

    if a.action in ("wait", "grep"):
        if not a.pattern:
            raise VerifyError(f"log {a.action} needs a PATTERN")
        if a.from_start:
            offset = 0
        elif a.mark:
            if a.mark not in state["marks"]:
                raise VerifyError(f"unknown mark: {a.mark}")
            offset = state["marks"][a.mark]
        else:
            offset = ctx.stream.stat().st_size if ctx.stream.exists() else 0
            if a.action == "wait":
                print(
                    "[log] no --mark given: waiting on new lines from now",
                    file=sys.stderr,
                )
        rx = re.compile(a.pattern)
        timeout = 0 if a.action == "grep" else a.timeout
        t0 = time.monotonic()
        deadline = t0 + timeout
        while True:
            hits = []
            if ctx.stream.exists():
                with ctx.stream.open("rb") as f:
                    f.seek(offset)
                    chunk = f.read().decode("utf-8", "replace")
                hits = [ln for ln in chunk.splitlines() if rx.search(ln)]
            if hits:
                for ln in hits[:20]:
                    print(ln)
                if len(hits) > 20:
                    print(f"... {len(hits) - 20} more lines")
                print(
                    f"[log] HIT pattern={a.pattern!r} "
                    f"elapsed={time.monotonic() - t0:.2f}s hits={len(hits)}"
                )
                return 0
            if time.monotonic() >= deadline:
                print(
                    f"[log] MISS pattern={a.pattern!r} "
                    f"elapsed={time.monotonic() - t0:.2f}s",
                    file=sys.stderr,
                )
                return 1
            time.sleep(0.1)

    raise VerifyError(f"unknown log action: {a.action}")


# ---------------------------------------------------------------------- layout

def iter_nodes(node):
    if not isinstance(node, dict):
        return
    yield node
    for child in node.get("children") or []:
        yield from iter_nodes(child)


def node_labels(attrs):
    return [
        attrs.get(k)
        for k in ("text", "description", "accessibilityId")
        if attrs.get(k)
    ]


def parse_bounds(attrs):
    m = BOUNDS_RE.match(attrs.get("bounds") or "")
    if not m:
        return None
    x1, y1, x2, y2 = (int(v) for v in m.groups())
    return x1, y1, x2, y2


def dump_layout(ctx, name, filtered=False, bundle=DEFAULT_BUNDLE):
    """dumpLayout 一次往返到 evidence/layouts/<name>.json；失败返回 None。"""
    args = ["shell", "uitest", "dumpLayout", "-p", LAYOUT_DEV]
    if filtered:
        args += ["-b", bundle]
    cp = ctx.run(args, timeout=30)
    if cp.returncode != 0:
        return None
    local = ctx.evidence / "layouts" / f"{name}.json"
    cp = ctx.run(["file", "recv", LAYOUT_DEV, str(local)], timeout=30)
    if cp.returncode != 0 or not local.exists() or local.stat().st_size == 0:
        return None
    try:
        return json.loads(local.read_text())
    except ValueError:
        return None


def layout_find(layout, needle):
    target = normalize(needle)
    for node in iter_nodes(layout):
        attrs = node.get("attributes") or {}
        for value in node_labels(attrs):
            if target in normalize(value):
                return node, value
    return None


def layout_find_with_ancestors(layout, needle):
    target = normalize(needle)
    stack = [(layout, [])]
    while stack:
        node, ancestors = stack.pop(0)
        attrs = node.get("attributes") or {}
        for value in node_labels(attrs):
            if target in normalize(value):
                return node, value, ancestors
        for child in node.get("children") or []:
            stack.append((child, ancestors + [node]))
    return None


def screenshot(ctx, local):
    cp = ctx.run(["shell", "uitest", "screenCap", "-p", SHOT_DEV], timeout=30)
    if cp.returncode != 0:
        raise VerifyError("uitest screenCap failed")
    cp = ctx.run(["file", "recv", SHOT_DEV, str(local)], timeout=30)
    if cp.returncode != 0 or not local.exists() or local.stat().st_size == 0:
        raise VerifyError("screenCap recv failed")


def ocr_image(png, max_width=1100):
    tesseract = shutil.which("tesseract")
    if not tesseract:
        raise VerifyError("tesseract not found in PATH")
    lock_path = Path(tempfile.gettempdir()) / "hos_verify_ocr.lock"
    with lock_path.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        src = png
        tmpdir = None
        if shutil.which("sips"):
            tmpdir = tempfile.mkdtemp(prefix="hos_ocr_")
            small = Path(tmpdir) / "small.png"
            cp = subprocess.run(
                ["sips", "--resampleWidth", str(max_width), str(png), "--out", str(small)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if cp.returncode == 0 and small.exists():
                src = small
        try:
            cp = subprocess.run(
                [tesseract, str(src), "stdout", "-l", "chi_sim+eng", "--psm", "3"],
                capture_output=True,
                text=True,
                timeout=120,
            )
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
    if cp.returncode != 0:
        raise VerifyError(f"tesseract failed: {cp.stderr.strip()[:200]}")
    return cp.stdout


def cmd_shot(ctx, a):
    local = ctx.evidence / "screenshots" / f"{a.name}.png"
    screenshot(ctx, local)
    print(str(local))
    return 0


def cmd_ocr(ctx, a):
    png = Path(a.png)
    if not png.exists():
        raise VerifyError(f"no such image: {png}")
    text = ocr_image(png)
    out = ctx.evidence / "ocr" / f"{png.stem}.txt"
    out.write_text(text)
    print(f"[ocr] {out}")
    return 0


def cmd_layout(ctx, a):
    if a.action == "dump":
        name = a.name or time.strftime("layout-%H%M%S")
        layout = dump_layout(
            ctx, name, filtered=a.filtered, bundle=a.bundle
        )
        if layout is None:
            print("[layout] dump failed", file=sys.stderr)
            return 1
        local = ctx.evidence / "layouts" / f"{name}.json"
        print(str(local))
        return 0
    raise VerifyError(f"unknown layout action: {a.action}")


def cmd_tap(ctx, a):
    layout = dump_layout(
        ctx, "tap-latest", filtered=a.filtered, bundle=a.bundle
    )
    if layout is None:
        print("[tap] layout dump failed", file=sys.stderr)
        return 1
    found = layout_find_with_ancestors(layout, a.text)
    if not found:
        print(f"[tap] text not found: {a.text!r}", file=sys.stderr)
        return 1
    node, value, ancestors = found
    target = node
    attrs = target.get("attributes") or {}
    if attrs.get("clickable") != "true":
        for anc in reversed(ancestors):
            anc_attrs = anc.get("attributes") or {}
            if anc_attrs.get("clickable") == "true":
                target = anc
                attrs = anc_attrs
                break
    bounds = parse_bounds(attrs)
    if not bounds:
        print(f"[tap] no bounds for {value!r}", file=sys.stderr)
        return 1
    x1, y1, x2, y2 = bounds
    x, y = (x1 + x2) // 2, (y1 + y2) // 2
    cp = ctx.run(["shell", "uitest", "uiInput", "click", str(x), str(y)])
    if cp.returncode != 0:
        print("[tap] uitest click failed", file=sys.stderr)
        return 1
    print(
        f"[tap] {value!r} clickable={attrs.get('clickable')} "
        f"bounds={attrs.get('bounds')} at ({x},{y})"
    )
    return 0


def cmd_wait(ctx, a):
    t0 = time.monotonic()
    deadline = t0 + a.timeout
    layout_until = t0 if a.ocr_only else min(deadline, t0 + a.layout_budget)
    ts = time.strftime("%H%M%S")
    last_ocr = None

    if not a.ocr_only:
        while time.monotonic() < layout_until:
            layout = dump_layout(ctx, "wait-latest", filtered=a.filtered)
            if layout is not None:
                found = layout_find(layout, a.text)
                if found:
                    _, value = found
                    hit = ctx.evidence / "layouts" / f"wait-hit-{ts}.json"
                    hit.write_bytes((ctx.evidence / "layouts" / "wait-latest.json").read_bytes())
                    print(
                        f"[wait] HIT channel=layout elapsed={time.monotonic() - t0:.2f}s "
                        f"text={value!r} layout={hit}"
                    )
                    return 0
            time.sleep(a.interval)

    if not a.no_ocr:
        target = normalize(a.text)
        while time.monotonic() < deadline:
            png = ctx.evidence / "screenshots" / "wait-latest.png"
            try:
                screenshot(ctx, png)
                text = ocr_image(png, max_width=a.ocr_width)
            except VerifyError as e:
                print(f"[wait] ocr channel error: {e}", file=sys.stderr)
                time.sleep(a.interval)
                continue
            last_ocr = text
            (ctx.evidence / "ocr" / "wait-latest.txt").write_text(text)
            if target in normalize(text):
                hit_png = ctx.evidence / "screenshots" / f"wait-hit-{ts}.png"
                hit_txt = ctx.evidence / "ocr" / f"wait-hit-{ts}.txt"
                shutil.copyfile(png, hit_png)
                hit_txt.write_text(text)
                print(
                    f"[wait] HIT channel=ocr elapsed={time.monotonic() - t0:.2f}s "
                    f"text={a.text!r} screenshot={hit_png} ocr={hit_txt}"
                )
                return 0
            time.sleep(a.interval)
        print(
            f"[wait] MISS text={a.text!r} elapsed={time.monotonic() - t0:.2f}s "
            f"last_ocr={ctx.evidence / 'ocr' / 'wait-latest.txt'}",
            file=sys.stderr,
        )
        return 2

    print(
        f"[wait] MISS text={a.text!r} elapsed={time.monotonic() - t0:.2f}s "
        f"channels=layout(no-ocr)",
        file=sys.stderr,
    )
    return 2


def cmd_clean(ctx, a):
    ctx.run(["shell", "rm", "-f", LAYOUT_DEV, SHOT_DEV], timeout=15)
    print("[clean] device temp files removed")
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="hos_verify.py",
        description="Harmony real-device verify accelerator: hilog stream + layout asserts, OCR fallback",
    )
    p.add_argument("-s", "--serial", help="device serial (default: single target / HOS_SERIAL)")
    p.add_argument("-e", "--evidence", help="evidence dir (default: ./hos-verify or HOS_EVIDENCE)")
    p.add_argument("--hdc", help="hdc binary path (default: PATH or DevEco Studio)")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("log", help="persistent hilog stream: start|stop|status|mark|wait|grep")
    pl.add_argument("action", choices=["start", "stop", "status", "mark", "wait", "grep"])
    pl.add_argument("pattern", nargs="?", help="regex for wait/grep")
    pl.add_argument("--mark", help="only read lines after this mark")
    pl.add_argument("--from-start", action="store_true", help="read whole stream file")
    pl.add_argument("--timeout", type=float, default=15.0)
    pl.set_defaults(func=cmd_log)

    plo = sub.add_parser("layout", help="uitest dumpLayout wrapper")
    plo.add_argument("action", choices=["dump"])
    plo.add_argument("name", nargs="?")
    plo.add_argument("--filtered", action="store_true", help="only current bundle window (-b)")
    plo.add_argument("--bundle", default=DEFAULT_BUNDLE)
    plo.set_defaults(func=cmd_layout)

    pw = sub.add_parser("wait", help="wait for visible text: layout first, screenshot+OCR fallback")
    pw.add_argument("text")
    pw.add_argument("--timeout", type=float, default=20.0)
    pw.add_argument("--layout-budget", type=float, default=5.0, help="seconds before OCR fallback")
    pw.add_argument("--interval", type=float, default=0.4)
    pw.add_argument("--ocr-only", action="store_true", help="skip layout phase (pure legacy path)")
    pw.add_argument("--no-ocr", action="store_true", help="layout channel only")
    pw.add_argument("--ocr-width", type=int, default=1100)
    pw.add_argument("--filtered", action="store_true")
    pw.set_defaults(func=cmd_wait)

    pt = sub.add_parser("tap", help="find text node in layout and uitest click its center")
    pt.add_argument("text")
    pt.add_argument("--filtered", action="store_true")
    pt.add_argument("--bundle", default=DEFAULT_BUNDLE)
    pt.set_defaults(func=cmd_tap)

    ps = sub.add_parser("shot", help="screenCap to evidence/screenshots/<name>.png")
    ps.add_argument("name")
    ps.set_defaults(func=cmd_shot)

    po = sub.add_parser("ocr", help="OCR an image (serialized tesseract)")
    po.add_argument("png")
    po.set_defaults(func=cmd_ocr)

    pc = sub.add_parser("clean", help="remove device temp files")
    pc.set_defaults(func=cmd_clean)
    return p


def main():
    args = build_parser().parse_args()
    try:
        ctx = Ctx(args)
        return args.func(ctx, args)
    except VerifyError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
