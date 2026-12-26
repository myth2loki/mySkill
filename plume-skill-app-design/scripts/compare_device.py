# -*- coding: utf-8 -*-
"""Put the design image, the device screenshot and their diff side by side."""

from __future__ import print_function

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common

LABEL_H = 32
GAP = 16
DIFF_THRESHOLD = 24


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Write one image: design | device | diff, and print the diff ratio."
    )
    parser.add_argument("--design", required=True, help="Design PNG (mockups/...)")
    parser.add_argument("--device", required=True, help="Device screenshot PNG")
    parser.add_argument("--out", required=True, help="Output comparison PNG")
    return parser.parse_args(argv)


def build_diff(design, device):
    """Per-pixel max channel difference. Brighter means more different."""
    from PIL import ImageChops

    diff = ImageChops.difference(design, device).convert("RGB")
    red, green, blue = diff.split()
    gray = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    histogram = gray.histogram()
    total = design.width * design.height
    changed = sum(histogram[DIFF_THRESHOLD:])
    boosted = gray.point(lambda value: min(255, value * 4))
    return boosted.convert("RGB"), changed / float(total)


def main(argv=None):
    """Build the comparison image."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    common.require_deps(need_psd_tools=False, need_pillow=True)
    from PIL import Image, ImageDraw

    design_path = Path(args.design)
    device_path = Path(args.device)
    if not design_path.is_file():
        common.die("Design image not found: {0}".format(design_path))
    if not device_path.is_file():
        common.die("Device screenshot not found: {0}".format(device_path))

    design = Image.open(str(design_path)).convert("RGB")
    device = Image.open(str(device_path)).convert("RGB")
    if design.size != device.size:
        common.die(
            "Size mismatch: design {0}x{1}, device {2}x{3}. Check the screenshot.".format(
                design.width, design.height, device.width, device.height
            )
        )

    diff, ratio = build_diff(design, device)
    width, height = design.size
    canvas = Image.new("RGB", (width * 3 + GAP * 2, height + LABEL_H), (32, 32, 32))
    draw = ImageDraw.Draw(canvas)
    for index, (label, image) in enumerate((("Design", design), ("Device", device), ("Diff", diff))):
        left = index * (width + GAP)
        draw.text((left + 8, 8), label, fill=(255, 255, 255))
        canvas.paste(image, (left, LABEL_H))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out_path))
    print("diff_ratio={0:.4f} (pixels differing by >= {1})".format(ratio, DIFF_THRESHOLD))
    print("wrote={0}".format(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
