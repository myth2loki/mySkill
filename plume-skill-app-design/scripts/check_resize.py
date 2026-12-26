# -*- coding: utf-8 -*-
"""Composite a PSD and stretch it to the target pixel size as working.png."""

from __future__ import print_function

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Composite a PSD and write working.png + meta.json at the target size."
    )
    parser.add_argument("psd", help="Path to the .psd file")
    parser.add_argument(
        "--out",
        dest="outdir",
        default=None,
        help="Work directory (default: <psd_stem>_app_design next to the PSD)",
    )
    parser.add_argument(
        "--size",
        default=None,
        help="Target pixels WxH (default 1024x600)",
    )
    parser.add_argument(
        "--dpi",
        default=None,
        help="Target dpi written into meta and PNG (default 160)",
    )
    return parser.parse_args(argv)


def composite_image(psd):
    """Composite the visible PSD into an RGBA PIL image."""
    try:
        image = psd.composite(force=True)
    except TypeError:
        image = psd.composite()
    except Exception as exc:
        common.die("Failed to composite PSD: {0}".format(exc))
    if image is None:
        common.die("PSD composite returned empty image")
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    return image


def main(argv=None):
    """Entry point."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    psd_path = Path(args.psd).resolve()
    outdir = Path(args.outdir).resolve() if args.outdir else common.default_workdir(psd_path)
    common.ensure_dir(outdir)

    psd = common.load_psd(psd_path)
    orig_w = int(psd.width)
    orig_h = int(psd.height)
    if orig_w <= 0 or orig_h <= 0:
        common.die("Invalid PSD canvas size: {0}x{1}".format(orig_w, orig_h))

    target_w, target_h = common.parse_target_size(args.size)
    dpi = common.parse_dpi(args.dpi)
    image = composite_image(psd)
    stretched = orig_w != target_w or orig_h != target_h
    if stretched:
        from PIL import Image

        image = image.resize(
            (target_w, target_h),
            Image.Resampling.LANCZOS,
        )

    working_png = outdir / "working.png"
    common.save_png(image, working_png, dpi)

    meta = {
        "psd": str(psd_path),
        "orig_w": orig_w,
        "orig_h": orig_h,
        "target_w": target_w,
        "target_h": target_h,
        "dpi": dpi,
        "scale_x": float(target_w) / float(orig_w),
        "scale_y": float(target_h) / float(orig_h),
        "stretched": stretched,
        "working_png": "working.png",
    }
    meta_file = outdir / "meta.json"
    common.write_json(meta_file, meta)

    print("orig={0}x{1}".format(orig_w, orig_h))
    print("target={0}x{1}".format(target_w, target_h))
    print("dpi={0}".format(dpi))
    print("stretched={0}".format(str(stretched).lower()))
    print("wrote={0}".format(working_png))
    print("wrote={0}".format(meta_file))
    return 0


if __name__ == "__main__":
    sys.exit(main())
