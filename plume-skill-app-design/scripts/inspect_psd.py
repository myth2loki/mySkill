# -*- coding: utf-8 -*-
"""Dump PSD layer tree and canvas size into layers.json."""

from __future__ import print_function

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common


def layer_to_dict(layer, layer_id):
    """Convert one psd-tools layer (and children) into a JSON-safe dict."""
    bbox = layer.bbox or (0, 0, 0, 0)
    is_text = getattr(layer, "kind", "") == "type"
    text = None
    font_size = None
    color = None
    is_bold = None
    font_name = None
    font_weight = None
    if is_text:
        try:
            text = layer.text
        except Exception:
            text = None
        font_size, color, is_bold, font_name, font_weight = common.extract_type_style(layer)

    children = []
    if layer.is_group():
        for index, child in enumerate(layer):
            child_id = "{0}/{1}".format(layer_id, index)
            children.append(layer_to_dict(child, child_id))

    return {
        "id": layer_id,
        "name": layer.name,
        "kind": str(getattr(layer, "kind", "")),
        "visible": bool(layer.visible),
        "bbox": common.layer_bbox_dict(bbox),
        "is_group": bool(layer.is_group()),
        "is_text": bool(is_text),
        "text": text,
        "font_size": font_size,
        "color": color,
        "is_bold": is_bold,
        "font_name": font_name,
        "font_weight": font_weight,
        "children": children,
    }


def build_tree(psd):
    """Walk top-level PSD layers and return a tree list."""
    layers = []
    for index, layer in enumerate(psd):
        layers.append(layer_to_dict(layer, str(index)))
    return layers


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Inspect a PSD and write layers.json (canvas size + layer tree)."
    )
    parser.add_argument("psd", help="Path to the .psd file")
    parser.add_argument(
        "--out",
        dest="outdir",
        default=None,
        help="Work directory (default: <psd_stem>_app_design next to the PSD)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    """Entry point."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    psd_path = Path(args.psd).resolve()
    outdir = Path(args.outdir).resolve() if args.outdir else common.default_workdir(psd_path)
    common.ensure_dir(outdir)

    psd = common.load_psd(psd_path)
    tree = build_tree(psd)
    payload = {
        "psd": str(psd_path),
        "width": int(psd.width),
        "height": int(psd.height),
        "layers": tree,
        "flat": common.flatten_layers(tree),
    }
    out_file = outdir / "layers.json"
    common.write_json(out_file, payload)
    print("canvas={0}x{1}".format(psd.width, psd.height))
    print("layers={0}".format(len(payload["flat"])))
    print("wrote={0}".format(out_file))
    return 0


if __name__ == "__main__":
    sys.exit(main())
