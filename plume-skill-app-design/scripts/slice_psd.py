# -*- coding: utf-8 -*-
"""Execute slice_plan.json and write slices plus slice_manifest.json."""

from __future__ import print_function

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common

LARGE_BUTTON_MIN_H = 50
DISPLAY_FONT_MIN = 80


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Slice a PSD using slice_plan.json. Does not guess grouping."
    )
    parser.add_argument("--psd", required=True, help="Path to the original .psd file")
    parser.add_argument("--workdir", required=True, help="Work directory with meta.json and layers.json")
    parser.add_argument("--plan", required=True, help="Path to slice_plan.json")
    return parser.parse_args(argv)


def union_bbox(items):
    """Return union bbox dict from layer dicts that have bbox."""
    lefts = []
    tops = []
    rights = []
    bottoms = []
    for item in items:
        bbox = item.get("bbox") or {}
        if bbox.get("right", 0) <= bbox.get("left", 0):
            continue
        if bbox.get("bottom", 0) <= bbox.get("top", 0):
            continue
        lefts.append(bbox["left"])
        tops.append(bbox["top"])
        rights.append(bbox["right"])
        bottoms.append(bbox["bottom"])
    if not lefts:
        common.die("Cannot compute bbox: all listed layers are empty")
    return {
        "left": min(lefts),
        "top": min(tops),
        "right": max(rights),
        "bottom": max(bottoms),
    }


def boxes_overlap(box_a, box_b):
    """Return True if two left/top/width/height boxes overlap."""
    return not (
        box_a["left"] + box_a["width"] <= box_b["left"]
        or box_b["left"] + box_b["width"] <= box_a["left"]
        or box_a["top"] + box_a["height"] <= box_b["top"]
        or box_b["top"] + box_b["height"] <= box_a["top"]
    )


def resolve_text_bold(text, layer, target_box, raw_font, large_buttons):
    """Semibold+ is bold. Medium is bold only on large CTAs or hero numbers."""
    if text.get("is_bold") is not None:
        return bool(text.get("is_bold"))
    weight = layer.get("font_weight") or "regular"
    if weight == "bold":
        return True
    if weight != "medium":
        return False
    if raw_font is not None and float(raw_font) >= DISPLAY_FONT_MIN:
        return True
    for button_box in large_buttons:
        if boxes_overlap(target_box, button_box):
            return True
    return False


def export_states(psd, state_layer_ids, scale_x, scale_y):
    """Composite each state's layers, crop all to their union box, then stretch.

    States share one canvas so normal/pressed/selected stay the same size and
    line up even when the state layers have different bounds.
    """
    from PIL import Image

    full_images = [common.render_layers(psd, layer_ids) for layer_ids in state_layer_ids]
    boxes = [common.alpha_bbox(image) for image in full_images]
    union = union_bbox([{"bbox": box} for box in boxes if box])
    width = max(1, union["right"] - union["left"])
    height = max(1, union["bottom"] - union["top"])
    target_w = max(1, int(round(width * scale_x)))
    target_h = max(1, int(round(height * scale_y)))
    crop_box = (union["left"], union["top"], union["right"], union["bottom"])
    images = [
        image.crop(crop_box).resize((target_w, target_h), Image.Resampling.LANCZOS)
        for image in full_images
    ]
    target_box = common.scale_box(
        union["left"],
        union["top"],
        union["right"],
        union["bottom"],
        scale_x,
        scale_y,
    )
    return images, common.box_to_ltwh(target_box)


def resolve_state_ids(item, name, slice_type):
    """Read pressed_layer_ids / selected_layer_ids from a plan entry."""
    pressed_ids = item.get("pressed_layer_ids") or None
    selected = item.get("selected_layer_ids") or None
    if slice_type != "button" and (pressed_ids or selected):
        common.die("Slice {0}: state layers are only allowed on type=button".format(name))
    if pressed_ids is not None and not isinstance(pressed_ids, list):
        common.die("Slice {0}: pressed_layer_ids must be a list".format(name))
    if selected is not None and selected != "pressed" and not isinstance(selected, list):
        common.die('Slice {0}: selected_layer_ids must be a list or "pressed"'.format(name))
    return pressed_ids, selected


def state_layer_lists(layer_ids, pressed_ids, selected):
    """Return the layer-id lists to render, normal first."""
    lists = [layer_ids]
    if pressed_ids:
        lists.append(pressed_ids)
    if isinstance(selected, list):
        lists.append(selected)
    return lists


def pad_size_groups(size_groups, dpi):
    """Pad each size_group onto one canvas. Do not scale the artwork.

    Smaller images are centered. A 1px remainder goes to the right and bottom.
    """
    from PIL import Image

    for group, paths in size_groups.items():
        opened = []
        for path in paths:
            with Image.open(str(path)) as source:
                opened.append((path, source.convert("RGBA")))
        width = max(image.size[0] for _, image in opened)
        height = max(image.size[1] for _, image in opened)
        if len(opened) < 2:
            print("size_group {0} has only 1 file".format(group))
        for path, image in opened:
            if image.size == (width, height):
                continue
            canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            left = (width - image.size[0]) // 2
            top = (height - image.size[1]) // 2
            canvas.paste(image, (left, top))
            common.save_png(canvas, path, dpi)
            print(
                "pad {0} {1} {2}x{3} -> {4}x{5} at {6},{7}".format(
                    group,
                    path.name,
                    image.size[0],
                    image.size[1],
                    width,
                    height,
                    left,
                    top,
                )
            )


def resolve_layer_dicts(flat, layer_ids):
    """Map plan layer ids to inspect_psd flat records."""
    found = []
    for layer_id in layer_ids:
        item = common.find_flat_layer(flat, layer_id)
        if item is None:
            common.die("Layer id not found in layers.json: {0}".format(layer_id))
        found.append(item)
    return found


def main(argv=None):
    """Entry point."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    common.require_deps()

    workdir = Path(args.workdir).resolve()
    plan_path = Path(args.plan).resolve()
    meta = common.read_json(workdir / "meta.json")
    layers = common.read_json(workdir / "layers.json")
    plan = common.read_json(plan_path)
    flat = layers.get("flat") or common.flatten_layers(layers.get("layers") or [])
    scale_x = float(meta["scale_x"])
    scale_y = float(meta["scale_y"])
    target_w = int(meta.get("target_w") or common.DEFAULT_TARGET_W)
    target_h = int(meta.get("target_h") or common.DEFAULT_TARGET_H)
    dpi = common.meta_dpi(meta)

    slices = plan.get("slices")
    if not isinstance(slices, list) or not slices:
        common.die("slice_plan.json must contain a non-empty slices array")

    example_files = {}
    manifest_slices = []
    size_groups = {}
    slice_dir = common.ensure_dir(workdir / "slices")
    psd = common.load_psd(args.psd)

    for item in slices:
        raw_name = item.get("name")
        name = common.sanitize_resource_name(raw_name)
        slice_type = item.get("type")
        if slice_type not in ("image", "button"):
            common.die("Slice {0}: type must be image or button".format(name))
        layer_ids = item.get("layer_ids") or []
        if not layer_ids:
            common.die("Slice {0}: layer_ids is required".format(name))
        reuse_of = item.get("reuse_of") or None
        if reuse_of:
            reuse_of = common.sanitize_resource_name(reuse_of)
        size_group = item.get("size_group") or None
        if size_group and item.get("nine_patch"):
            common.die("Slice {0}: size_group cannot be combined with nine_patch".format(name))
        if size_group and reuse_of:
            common.die("Slice {0}: size_group belongs on the example, not a reuse slice".format(name))
        pressed_ids, selected = resolve_state_ids(item, name, slice_type)
        for ids in state_layer_lists(layer_ids, pressed_ids, selected):
            resolve_layer_dicts(flat, ids)

        images, exported_box = export_states(
            psd, state_layer_lists(layer_ids, pressed_ids, selected), scale_x, scale_y
        )

        if reuse_of:
            if reuse_of not in example_files:
                common.die("reuse_of points to unknown example: {0}".format(reuse_of))
            files = example_files[reuse_of]
            manifest_slices.append(
                {
                    "name": name,
                    "type": slice_type,
                    "file": files["file"],
                    "pressed_file": files.get("pressed_file"),
                    "selected_file": files.get("selected_file"),
                    "bbox": exported_box,
                    "bbox_dp": common.bbox_to_dp(exported_box, dpi),
                    "reuse_of": reuse_of,
                }
            )
            continue

        image = images[0]
        if item.get("color_from") == "working":
            image = common.recolor_from_working(
                image, exported_box, workdir / "working.png"
            )
        nine_patch = bool(item.get("nine_patch"))

        def store_slice(source, file_name):
            """Save a slice, turning nine_patch entries into .9.png."""
            plain_name = file_name
            if nine_patch:
                source, info = common.apply_nine_patch(source)
                if file_name.endswith(".png"):
                    file_name = file_name[:-4] + ".9.png"
                plain_path = slice_dir / plain_name
                if plain_path.exists():
                    plain_path.unlink()
                print(
                    "nine {0} stretch_x={1}-{2} stretch_y={3}-{4} content={5}-{6},{7}-{8}".format(
                        file_name,
                        info["stretch_x"][0],
                        info["stretch_x"][1],
                        info["stretch_y"][0],
                        info["stretch_y"][1],
                        info["content"][0],
                        info["content"][2],
                        info["content"][1],
                        info["content"][3],
                    )
                )
            common.save_png(source, slice_dir / file_name, dpi)
            return file_name

        if slice_type == "button":
            normal_name = store_slice(image, name + "_normal.png")
            if pressed_ids:
                pressed_image = images[1]
            else:
                pressed_image = common.apply_pressed_overlay(image)
            pressed_name = store_slice(pressed_image, name + "_pressed.png")
            selected_name = None
            if selected == "pressed":
                selected_name = pressed_name
            elif isinstance(selected, list):
                selected_name = store_slice(images[-1], name + "_selected.png")
            files = {
                "file": normal_name,
                "pressed_file": pressed_name,
                "selected_file": selected_name,
            }
        else:
            file_name = store_slice(image, name + ".png")
            files = {"file": file_name, "pressed_file": None, "selected_file": None}

        example_files[name] = files
        if size_group:
            grouped = size_groups.setdefault(size_group, [])
            for key in ("file", "pressed_file", "selected_file"):
                file_name = files.get(key)
                if not file_name:
                    continue
                path = slice_dir / file_name
                if path not in grouped:
                    grouped.append(path)
        manifest_slices.append(
            {
                "name": name,
                "type": slice_type,
                "file": files["file"],
                "pressed_file": files["pressed_file"],
                "selected_file": files["selected_file"],
                "bbox": exported_box,
                "bbox_dp": common.bbox_to_dp(exported_box, dpi),
                "reuse_of": None,
            }
        )

    pad_size_groups(size_groups, dpi)

    large_buttons = [
        item["bbox"]
        for item in manifest_slices
        if item.get("type") == "button"
        and (item.get("bbox") or {}).get("height", 0) >= LARGE_BUTTON_MIN_H
    ]
    manifest_texts = []
    for text in plan.get("texts") or []:
        layer_id = text.get("layer_id")
        if not layer_id:
            common.die("texts[] item missing layer_id")
        layer = common.find_flat_layer(flat, layer_id)
        if layer is None:
            common.die("Text layer id not found: {0}".format(layer_id))
        bbox = layer.get("bbox") or {}
        target_box = common.box_to_ltwh(
            common.scale_box(
                bbox.get("left", 0),
                bbox.get("top", 0),
                bbox.get("right", 0),
                bbox.get("bottom", 0),
                scale_x,
                scale_y,
            )
        )
        name = text.get("name") or ("tv_" + (layer.get("name") or "text"))
        string_key = text.get("string_key") or common.sanitize_resource_name(name)
        # layers.json font_size is visual px on the original canvas (FontSize*|yy|).
        raw_font = text.get("font_size")
        if raw_font is None:
            raw_font = layer.get("font_size")
        target_font = None
        if raw_font is not None:
            target_font = float(raw_font) * scale_y
        is_bold = resolve_text_bold(text, layer, target_box, raw_font, large_buttons)
        manifest_texts.append(
            {
                "name": name,
                "layer_id": layer_id,
                "text": text.get("text") if text.get("text") is not None else layer.get("text"),
                "string_key": string_key,
                "bbox": target_box,
                "bbox_dp": common.bbox_to_dp(target_box, dpi),
                "font_size": target_font,
                "font_size_sp": common.font_size_sp(target_font, dpi),
                "color": text.get("color") if text.get("color") is not None else layer.get("color"),
                "is_bold": bool(is_bold),
                "font_name": layer.get("font_name"),
                "font_weight": layer.get("font_weight"),
            }
        )

    manifest = {
        "target": {
            "width": target_w,
            "height": target_h,
            "dpi": dpi,
            "width_dp": common.px_to_dp(target_w, dpi),
            "height_dp": common.px_to_dp(target_h, dpi),
        },
        "slices": manifest_slices,
        "texts": manifest_texts,
    }
    manifest_path = workdir / "slice_manifest.json"
    common.write_json(manifest_path, manifest)
    print("slices={0}".format(len(manifest_slices)))
    print("texts={0}".format(len(manifest_texts)))
    print("wrote={0}".format(slice_dir))
    print("wrote={0}".format(manifest_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
