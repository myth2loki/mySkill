#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复盘画布出图 / 出表格。

输入一份 content.json，输出：
  1. 1920x1080（可 2x）复盘画布 PNG
  2. 可粘贴进飞书文档的表格 HTML
  3. 纯文本 Markdown 表格

用法:
  python3 render.py content.json -o ./out
  python3 render.py content.json -o ./out --scale 2 --width 1920
  python3 render.py content.json -o ./out --no-png          # 只要表格
  python3 render.py content.json --check                    # 只做校验，不出图
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
TEMPLATE = os.path.join(SKILL_DIR, "assets", "canvas.template.html")

CELLS = ["1.1", "1.2", "1.3", "1.4", "1.5", "2.1", "2.2", "3.1", "3.2", "4.1", "4.2", "5.1", "5.2"]
STEP_CELLS = [
    ("① 回顾项目", ["1.1", "1.2", "1.3", "1.4", "1.5"]),
    ("② 评估结果", ["2.1", "2.2"]),
    ("③ 探索原因", ["3.1", "3.2"]),
    ("④ 总结学习", ["4.1", "4.2"]),
    ("⑤ 后续行动", ["5.1", "5.2"]),
]
CELL_TITLES = {
    "1.1": "目的回顾", "1.2": "目标回顾", "1.3": "优势分析", "1.4": "阻碍分析", "1.5": "策略回顾",
    "2.1": "达成", "2.2": "未达成",
    "3.1": "挖掘成功关键要素", "3.2": "分析失败原因",
    "4.1": "提取经验", "4.2": "总结教训",
    "5.1": "成功经验转化", "5.2": "失败经验转化",
}
# 每格建议条数上限（超过就提示，不阻止）
MAX_BULLETS = {"1.1": 2, "1.2": 4, "1.3": 4, "1.4": 3, "1.5": 3,
               "2.1": 3, "2.2": 3, "3.1": 3, "3.2": 4, "4.1": 2, "4.2": 2, "5.1": 3, "5.2": 3}


# ---------------- 文本处理 ----------------

def rich(text: str) -> str:
    """转义 + 行内标记：**粗体**、【待填】高亮、〔标签〕小标签。"""
    s = html.escape(str(text), quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = s.replace("【待填】", '<span class="todo">【待填】</span>')
    s = re.sub(r"〔(.+?)〕", r'<span class="tag">\1</span>', s)
    return s


def plain(text: str) -> str:
    return str(text).replace("**", "").strip()


def cell_html(text: str) -> str:
    """表格单元格：转义 + 保留 **粗体**，不打【待填】高亮。"""
    s = html.escape(str(text).strip(), quote=False)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)


def cell_items(data, c):
    """单元格内容：优先 content.json 里的 c11 / c12 短键，也兼容 "1.1" 长键。"""
    if c in data:
        return cell_items(data, c)
    return as_list(data.get("c" + c.replace(".", "")))


def as_list(v):
    if v is None:
        return []
    if isinstance(v, str):
        return [x for x in re.split(r"\n+", v) if x.strip()]
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return [str(v)]


# ---------------- 内容校验 ----------------

def load_content(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("content.json 顶层必须是对象")
    return data


def validate(data):
    warn, miss = [], []
    if not data.get("project"):
        miss.append("project（项目名）")
    if not data.get("subtitle"):
        warn.append("subtitle（副标题）为空 → 图头会只有项目名")
    for c in CELLS:
        items = cell_items(data, c)
        if not items:
            miss.append(f"{c} {CELL_TITLES[c]}")
            continue
        cap = MAX_BULLETS[c]
        if len(items) > cap:
            warn.append(f"{c} {CELL_TITLES[c]}：{len(items)} 条，建议 ≤{cap} 条（默认字号可能压到 16px 以下）")
        for it in items:
            if len(it) > 46:
                warn.append(f"{c} 有一条 {len(it)} 字，偏长（建议 ≤40 字，否则单行折成 3 行）")
    todo = [c for c in CELLS if any("【待填】" in str(x) for x in cell_items(data, c))]
    return miss, warn, todo


# ---------------- 选浏览器 ----------------

CHROME_CANDIDATES = [
    os.environ.get("CHROME_BIN", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
]


def find_chrome():
    for p in CHROME_CANDIDATES:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    for name in ("google-chrome", "chrome", "chromium", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def run_chrome(chrome, url, extra, timeout=90):
    base = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
            "--window-size=1920,1080", "--virtual-time-budget=2000",
            "--user-data-dir=" + tempfile.mkdtemp(prefix="retrochrome-")]
    return subprocess.run(base + extra + [url], capture_output=True, text=True, timeout=timeout)


def check_fit(chrome, url):
    """读 <html data-fit / data-fs / data-ov>，判断排版是否溢出。"""
    try:
        r = run_chrome(chrome, url, ["--dump-dom"])
    except Exception as e:  # noqa: BLE001
        return {"fit": "unknown", "fs": "?", "ov": "", "err": str(e)}
    m = re.search(r"<html[^>]*>", r.stdout or "")
    tag = m.group(0) if m else ""
    def attr(k):
        mm = re.search(k + r'="([^"]*)"', tag)
        return mm.group(1) if mm else ""
    fit = attr("data-fit") or "unknown"
    return {"fit": fit, "fs": attr("data-fs") or "?", "ov": attr("data-ov"), "err": ""}


# ---------------- 生成 HTML ----------------

def build_html(data):
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()

    meta_bits = []
    if data.get("owner"):
        meta_bits.append(f"复盘人 {data['owner']}")
    if data.get("date"):
        meta_bits.append(str(data["date"]))
    if data.get("type"):
        meta_bits.append(str(data["type"]))
    meta = "<br>".join(html.escape(x) for x in meta_bits)

    footer = data.get("footer") or "基于事实 · 向内归因 · 转化为机制"

    for c in CELLS:
        items = cell_items(data, c)
        body = "\n".join(f"<li>{rich(i)}</li>" for i in items) if items else ""
        tpl = tpl.replace("%%" + "C" + c.replace(".", "") + "%%", body)

    tpl = tpl.replace("%%PROJECT%%", html.escape(str(data.get("project", ""))))
    tpl = tpl.replace("%%SUBTITLE%%", html.escape(str(data.get("subtitle", ""))))
    tpl = tpl.replace("%%META%%", meta)
    tpl = tpl.replace("%%FOOTER%%", html.escape(str(footer)))
    return tpl


def build_table_html(data):
    rows = []
    for step, cells in STEP_CELLS:
        rows.append(f'<tr><td rowspan="{len(cells)}" class="step">{html.escape(step)}</td>'
                    f'<td class="num">{cells[0]}</td>'
                    f'<td class="ttl">{html.escape(CELL_TITLES[cells[0]])}</td>'
                    f'<td class="txt">{"<br>".join(cell_html(x) for x in cell_items(data, cells[0])) or "—"}</td></tr>')
        for c in cells[1:]:
            txt = "<br>".join(cell_html(x) for x in cell_items(data, c)) or "—"
            rows.append(f'<tr><td class="num">{c}</td><td class="ttl">{html.escape(CELL_TITLES[c])}</td>'
                        f'<td class="txt">{txt}</td></tr>')

    title = html.escape(str(data.get("project", "")))
    sub = html.escape(str(data.get("subtitle", "")))
    head_extra = f"<div style=\"font-size:12px;color:#888;font-weight:400;margin-top:4px\">{sub}</div>" if sub else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{title} · 项目复盘</title>
<style>
  body{{font-family:"PingFang SC","Microsoft YaHei",sans-serif;color:#1c2733;padding:24px;background:#fff;}}
  table{{border-collapse:collapse;width:100%;font-size:14px;line-height:1.65;}}
  th,td{{border:1px solid #ccd6e0;padding:9px 12px;vertical-align:top;text-align:left;}}
  thead th{{background:#eef2f7;font-weight:700;}}
  td.step{{background:#f7f9fb;font-weight:700;white-space:nowrap;width:110px;}}
  td.num{{width:46px;color:#5b6b7c;font-weight:700;}}
  td.ttl{{width:150px;font-weight:600;}}
  tfoot td{{border:0;color:#8b97a4;font-size:12px;padding-top:10px;}}
</style></head><body>
<table>
  <thead>
    <tr><th colspan="4" style="font-size:16px">{title} · 项目复盘{head_extra}</th></tr>
    <tr><th>阶段</th><th>编号</th><th>单元格</th><th>内容</th></tr>
  </thead>
  <tbody>
    {chr(10).join(rows)}
  </tbody>
  <tfoot><tr><td colspan="4">生成：retro-canvas · 使用方法口径见 references/fill-guide.md</td></tr></tfoot>
</table>
</body></html>
"""


def build_markdown(data):
    out = [f"# {plain(data.get('project',''))} · 项目复盘画布", ""]
    if data.get("subtitle"):
        out += [f"> {plain(data['subtitle'])}", ""]
    out += ["| 阶段 | 编号 | 单元格 | 内容 |", "| --- | --- | --- | --- |"]
    for step, cells in STEP_CELLS:
        for i, c in enumerate(cells):
            txt = "；".join(plain(x).replace("|", "\\|") for x in cell_items(data, c)) or "—"
            out.append(f"| {step if i == 0 else ''} | {c} | {CELL_TITLES[c]} | {txt} |")
    return "\n".join(out) + "\n"


# ---------------- main ----------------

def safe_name(s):
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(s)).strip("_")
    return s or "复盘"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("content")
    ap.add_argument("-o", "--out", default="./out")
    ap.add_argument("--scale", type=int, default=2, help="截图像素倍率，默认 2（3840x2160）")
    ap.add_argument("--width", type=int, default=0, help="额外输出指定宽度的投屏版，如 1920")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--check", action="store_true", help="只校验内容，不出图")
    ap.add_argument("--keep-html", action="store_true")
    args = ap.parse_args()

    data = load_content(args.content)
    miss, warn, todo = validate(data)

    print("== 内容校验 ==")
    if miss:
        print("缺失（画布会留空）: " + "、".join(miss))
    if warn:
        for w in warn:
            print("提示: " + w)
    if todo:
        print("待填数字的格: " + "、".join(todo))
    if not miss and not warn:
        print("OK")
    if args.check:
        return 0 if not miss else 2

    os.makedirs(args.out, exist_ok=True)
    base = safe_name(data.get("project", "复盘"))
    date = str(data.get("date", "")).replace("-", "") or ""

    # 表格产物
    html_path = os.path.join(args.out, f"{base}_复盘表格.html")
    md_path = os.path.join(args.out, f"{base}_复盘表格.md")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_table_html(data))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(build_markdown(data))
    print(f"\n== 表格 ==\n{html_path}（浏览器打开全选复制，直接粘进飞书文档）\n{md_path}")

    if args.no_png:
        return 0 if not miss else 2

    chrome = find_chrome()
    if not chrome:
        print("\n[跳过出图] 没找到 Chrome/Edge/Chromium，可用 CHROME_BIN 指定路径")
        return 1

    page = build_html(data)
    tmpdir = tempfile.mkdtemp(prefix="retrocanvas-")
    tmp_html = os.path.join(tmpdir, "canvas.html")
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(page)
    url = "file://" + tmp_html

    fit = check_fit(chrome, url)
    png = os.path.join(args.out, f"{base}_复盘画布{('_' + date) if date else ''}.png")
    try:
        run_chrome(chrome, url, ["--force-device-scale-factor=" + str(args.scale),
                                 "--screenshot=" + png])
    except Exception as e:  # noqa: BLE001
        print(f"[出图失败] {e}")
        return 1

    if not os.path.exists(png):
        print("[出图失败] 浏览器没有写出文件")
        return 1

    print(f"\n== 出图 ==\n{png}")
    print(f"排版: {fit['fit']}  正文字号: {fit['fs']}px" +
          (f"  溢出格: {fit['ov']}" if fit["ov"] else ""))
    if fit["fit"] == "overflow":
        print("!! 缩到最小字号仍有格溢出，回去删掉该格最长的 1 条，再跑一次")
    elif fit["fit"] == "tight":
        print("  字号已压到 16px 以下，投屏会偏小，建议每格减 1 条")

    if args.width:
        if shutil.which("sips"):
            small = png.replace(".png", f"_{args.width}.png")
            subprocess.run(["sips", "-Z", str(args.width), png, "--out", small],
                           capture_output=True)
            if os.path.exists(small):
                print(f"投屏版: {small}")
            else:
                print("  缩小失败（sips），主图仍可用")
        else:
            print("  没有 sips，跳过 --width 缩放")

    if args.keep_html:
        kept = os.path.join(args.out, f"{base}_画布.html")
        shutil.copy(tmp_html, kept)
        print(f"源 HTML: {kept}")

    return 0 if not miss else 2


if __name__ == "__main__":
    sys.exit(main())
