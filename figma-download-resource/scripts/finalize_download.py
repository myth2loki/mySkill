#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import struct
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse


def fail(message: str) -> None:
    print(f"Figma download finalization failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def png_info(data: bytes):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        fail("downloaded file is not a valid PNG")
    return struct.unpack(">II", data[16:24])


def extract_single_png(zip_path: Path) -> bytes:
    if not zip_path.exists():
        fail(f"downloaded resource is missing: {zip_path}")
    data = zip_path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    with zipfile.ZipFile(zip_path) as archive:
        files = [
            item
            for item in archive.infolist()
            if not item.is_dir() and item.filename.lower().endswith(".png")
        ]
        if len(files) != 1:
            fail(f"expected one PNG in {zip_path}, found {len(files)}")
        return archive.read(files[0])


def find_scene_node(scene, node_id):
    normalized = node_id.replace(":", "-").lower()
    matches = []
    for node in scene:
        guid = node.get("guid", {})
        current = f"{guid.get('sessionID')}-{guid.get('localID')}".lower()
        if current == normalized:
            matches.append(node)
    if len(matches) != 1:
        fail(f"expected one scene node {node_id}, found {len(matches)}")
    return matches[0]


def file_key_from_url(url):
    parts = [part for part in urlparse(url).path.split("/") if part]
    if "design" in parts:
        index = parts.index("design")
        if index + 1 < len(parts):
            return parts[index + 1]
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--node", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out)
    png_dir = out_dir / "png"
    if out_dir.exists() and not out_dir.is_dir():
        fail(f"output path is not a directory: {out_dir}")
    if out_dir.exists() and any(out_dir.iterdir()) and not args.force:
        fail(f"output directory is not empty: {out_dir}")

    scene = json.loads(Path(args.scene).read_text(encoding="utf-8"))
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    node = find_scene_node(scene, args.node)
    downloads = result.get("downloads", [])
    if not downloads:
        fail("download result contains no assets")

    if args.force and png_dir.exists():
        shutil.rmtree(png_dir)
    png_dir.mkdir(parents=True, exist_ok=True)

    assets = []
    for item in sorted(downloads, key=lambda value: value["scale"]):
        scale = int(item["scale"])
        data = extract_single_png(Path(item["zip"]))
        width, height = png_info(data)
        filename = f"{args.name}@{scale}x.png"
        output_path = png_dir / filename
        output_path.write_bytes(data)
        assets.append(
            {
                "scale": scale,
                "path": f"png/{filename}",
                "width": width,
                "height": height,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

    fill_paints = node.get("fillPaints") or []
    color = None
    if fill_paints and fill_paints[0].get("type") == "SOLID":
        rgba = fill_paints[0].get("color", {})
        channels = [round(rgba.get(key, 0) * 255) for key in ("r", "g", "b")]
        color = "#" + "".join(f"{channel:02X}" for channel in channels)

    size = node.get("size", {})
    manifest = {
        "fileKey": file_key_from_url(args.url),
        "sourceNode": args.node.replace("-", ":", 1),
        "sourceNodeName": node.get("name"),
        "sourceNodeType": node.get("type"),
        "format": "PNG",
        "color": color,
        "sourceSize": {
            "width": size.get("x"),
            "height": size.get("y"),
        },
        "exportedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "assets": assets,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    for asset in assets:
        print(
            f"{asset['path']}: {asset['width']}x{asset['height']}, "
            f"{asset['bytes']} bytes, sha256={asset['sha256']}"
        )


if __name__ == "__main__":
    main()
