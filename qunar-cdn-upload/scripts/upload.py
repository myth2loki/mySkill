#!/usr/bin/env python3
"""Upload local images to the Qunar internal CDN.

The upload page at flightfe.corp.qunar.com/imgupload/upload?id=110 is a plain
HTML form. This script submits the same multipart request the page makes after
"确认上传", so no browser automation is needed.

The doUpload endpoint does not require QSSO in practice (verified 2026-11-12),
so no cookie is sent by default. If the endpoint starts requiring auth, pass a
Cookie header copied from a logged-in browser via --cookie or --cookie-file.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

UPLOAD_PAGE = "https://flightfe.corp.qunar.com/imgupload/upload?id=110"
UPLOAD_API = (
    "https://flightfe.corp.qunar.com/imgupload/doUpload"
    "?cb=http://flightfe.corp.qunar.com/imgupload/cb"
)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
)
MAX_BYTES = 2048 * 1024
ALLOWED_SUFFIXES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}


class UploadError(RuntimeError):
    pass


def _validate_image(path: Path) -> str:
    if not path.is_file():
        raise UploadError(f"文件不存在: {path}")
    suffix = path.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        allowed = ",".join(sorted(ALLOWED_SUFFIXES))
        raise UploadError(f"不支持的格式 {suffix or '(无扩展名)'}，仅支持 {allowed}")
    size = path.stat().st_size
    if size == 0:
        raise UploadError("文件为空")
    if size > MAX_BYTES:
        raise UploadError(
            f"文件 {size / 1024:.0f}KB 超过 CDN 上限 2048KB，请压缩后再上传"
        )
    return ALLOWED_SUFFIXES[suffix]


def _multipart_body(path: Path, content_type: str) -> tuple[bytes, str]:
    boundary = "----qunar-cdn-upload-" + uuid.uuid4().hex
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", path.name) or "image"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return head + path.read_bytes() + tail, boundary


def _parse_response(html: str) -> str:
    if "请先登录" in html or "qsso-login" in html or "/imgupload/qsso" in html:
        raise UploadError(
            "上传接口要求登录态；请在浏览器完成 QSSO 登录后，"
            "用 --cookie / --cookie-file 传入登录态重试"
        )
    error = re.search(r"errMsg\s*:\s*'([^']*)'", html) or re.search(
        r'errMsg\s*:\s*"([^"]*)"', html
    )
    url = re.search(r"url\s*:\s*'([^']+)'", html) or re.search(
        r'url\s*:\s*"([^"]+)"', html
    )
    message = error.group(1).strip() if error else ""
    if message:
        raise UploadError(message)
    if not url:
        raise UploadError(f"上传响应中没有图片地址: {html.strip()[:300]}")
    return url.group(1).strip()


def upload_one(path: Path, cookie: str, timeout: float) -> str:
    content_type = _validate_image(path)
    body, boundary = _multipart_body(path, content_type)
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Referer": UPLOAD_PAGE,
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(UPLOAD_API, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            html = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 401, 403):
            raise UploadError(
                "上传接口要求登录态；请用 --cookie / --cookie-file 传入登录态重试"
            ) from exc
        raise UploadError(f"上传接口返回 HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise UploadError(f"无法访问 CDN 接口: {exc.reason}") from exc
    return _parse_response(html)


def _read_cookie(args: argparse.Namespace) -> str:
    if args.cookie:
        return args.cookie.strip()
    if args.cookie_file:
        path = Path(args.cookie_file).expanduser()
        if not path.is_file():
            raise UploadError(f"cookie 文件不存在: {path}")
        return path.read_text(encoding="utf-8").strip()
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Upload images to the Qunar internal CDN and print HTTPS URLs."
    )
    parser.add_argument("images", nargs="+", help="local image paths")
    parser.add_argument("--cookie", help="optional Cookie header")
    parser.add_argument("--cookie-file", help="optional file containing a Cookie header")
    parser.add_argument(
        "--timeout", type=float, default=60, help="HTTP timeout seconds"
    )
    parser.add_argument(
        "--urls", action="store_true", help="print bare URLs only, one per line"
    )
    parser.add_argument("--json", action="store_true", help="print JSON instead of URLs")
    args = parser.parse_args(argv)

    try:
        cookie = _read_cookie(args)
    except UploadError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    results: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    for raw_path in args.images:
        path = Path(raw_path).expanduser()
        try:
            url = upload_one(path, cookie, args.timeout)
        except UploadError as exc:
            errors.append({"file": str(path), "error": str(exc)})
            continue
        results.append({"file": str(path), "url": url})

    if args.json:
        print(
            json.dumps(
                {"results": results, "errors": errors},
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.urls:
        for item in results:
            print(item["url"])
        for item in errors:
            print(f"{item['file']}: {item['error']}", file=sys.stderr)
    else:
        for index, item in enumerate(results, 1):
            print(f"{index}. {Path(item['file']).name}")
            print(f"   {item['url']}")
        for item in errors:
            print(f"{item['file']}: {item['error']}", file=sys.stderr)

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
