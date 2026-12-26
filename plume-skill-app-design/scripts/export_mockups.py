# -*- coding: utf-8 -*-
"""Export default/pressed/selected mockups and the button candidate list."""

from __future__ import print_function

import argparse
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import common

STATE_KEYS = ("normal", "pressed", "selected")


def parse_args(argv):
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Export mockups/default.png plus pressed/selected mockups."
    )
    parser.add_argument(
        "--workdir",
        required=True,
        help="Work directory that already contains working.png and layers.json",
    )
    parser.add_argument(
        "--psd",
        default=None,
        help="Original .psd; required when any button has PSD state layers",
    )
    parser.add_argument(
        "--buttons",
        default=None,
        help="Optional button_candidates.json; skip auto-detect when provided",
    )
    parser.add_argument(
        "--pages",
        default=None,
        help="Optional pages.json; only export mockups/pages/<name>.png, then exit",
    )
    return parser.parse_args(argv)


def select_visibility(group_id, children_map, visibility):
    """Switch a state group to selected and its sibling state groups to normal."""
    parent = common.parent_id(group_id)
    for sibling in children_map.get(parent, []):
        children = children_map.get(sibling["id"], [])
        if detect_state_group(sibling, children) is None:
            continue
        is_target = sibling["id"] == group_id
        for child in children:
            state = common.classify_state(child.get("name"))
            if state == "normal":
                visibility[child["id"]] = not is_target
            elif state in ("pressed", "selected"):
                visibility[child["id"]] = is_target and state == "selected"
    target_children = children_map.get(group_id, [])
    if not any(common.classify_state(c.get("name")) == "selected" for c in target_children):
        for child in target_children:
            if common.classify_state(child.get("name")) == "pressed":
                visibility[child["id"]] = True


def export_pages(args, workdir, meta, layers):
    """Render each pages.json entry with its show/hide/select overrides."""
    from PIL import Image

    if not args.psd:
        common.die("--pages needs --psd <original.psd>")
    payload = common.read_json(args.pages)
    pages = payload.get("pages")
    if not isinstance(pages, list) or not pages:
        common.die("pages.json must contain a non-empty pages array")
    flat = flat_layers(layers)
    index = {item["id"]: item for item in flat}
    children_map = {}
    for item in flat:
        children_map.setdefault(common.parent_id(item["id"]), []).append(item)

    psd = common.load_psd(args.psd)
    dpi = common.meta_dpi(meta)
    target_size = (
        int(meta.get("target_w") or common.DEFAULT_TARGET_W),
        int(meta.get("target_h") or common.DEFAULT_TARGET_H),
    )
    page_dir = common.ensure_dir(workdir / "mockups" / "pages")
    for page in pages:
        name = common.sanitize_resource_name(page.get("name"))
        visibility = {}
        for key, value in (("show", True), ("hide", False)):
            for layer_id in page.get(key) or []:
                if layer_id not in index:
                    common.die("Page {0}: layer id not found: {1}".format(name, layer_id))
                visibility[layer_id] = value
        select = page.get("select") or []
        if isinstance(select, str):
            select = [select]
        for group_id in select:
            if group_id not in index:
                common.die("Page {0}: select id not found: {1}".format(name, group_id))
            select_visibility(group_id, children_map, visibility)
        image = common.render_page(psd, visibility)
        if image.size != target_size:
            image = image.resize(target_size, Image.Resampling.LANCZOS)
        out_path = page_dir / (name + ".png")
        common.save_png(image, out_path, dpi)
        print("wrote={0}".format(out_path))
    print("pages={0}".format(len(pages)))
    return 0


def load_workdir(workdir):
    """Load required workdir files or exit."""
    workdir = Path(workdir).resolve()
    working = workdir / "working.png"
    if not working.is_file():
        common.die("working.png not found. Run check_resize.py first: {0}".format(working))
    meta = common.read_json(workdir / "meta.json")
    layers = common.read_json(workdir / "layers.json")
    return workdir, working, meta, layers


def flat_layers(layers):
    """Return the flat layer list from layers.json."""
    return layers.get("flat") or common.flatten_layers(layers.get("layers") or [])


def scaled_bbox(item, meta):
    """Scale a layers.json bbox into target-canvas pixels, or None when empty."""
    bbox = item.get("bbox") or {}
    scaled = common.scale_box(
        bbox.get("left", 0),
        bbox.get("top", 0),
        bbox.get("right", 0),
        bbox.get("bottom", 0),
        float(meta["scale_x"]),
        float(meta["scale_y"]),
    )
    if scaled["right"] <= scaled["left"] or scaled["bottom"] <= scaled["top"]:
        return None
    return scaled


def detect_state_group(group, children):
    """Return states for a group whose children are named by state, else None."""
    buckets = {"normal": [], "pressed": [], "selected": []}
    shared = []
    for child in children:
        state = common.classify_state(child.get("name"))
        if state:
            buckets[state].append(child["id"])
        elif child.get("visible", True):
            shared.append(child["id"])
    if not buckets["normal"]:
        return None
    if not buckets["pressed"] and not buckets["selected"]:
        return None
    pressed = buckets["pressed"] or buckets["selected"]
    selected = buckets["selected"] or None
    return {
        "normal": buckets["normal"] + shared,
        "pressed": pressed + shared,
        "selected": (selected + shared) if selected else None,
    }


def auto_detect_buttons(layers, meta):
    """Collect visible button candidates: PSD state groups first, then names."""
    flat = flat_layers(layers)
    index = {item["id"]: item for item in flat}
    children_map = {}
    for item in flat:
        parent = common.parent_id(item["id"])
        if parent is not None:
            children_map.setdefault(parent, []).append(item)

    buttons = []
    taken = set()

    def under_taken(layer_id):
        return any(ancestor in taken for ancestor in common.ancestor_ids(layer_id))

    for item in flat:
        layer_id = item["id"]
        if not item.get("is_group") or under_taken(layer_id):
            continue
        if not common.is_visible_chain(index, layer_id):
            continue
        states = detect_state_group(item, children_map.get(layer_id, []))
        if not states:
            continue
        bbox = scaled_bbox(item, meta)
        if bbox is None:
            continue
        buttons.append(
            {
                "id": layer_id,
                "name": item.get("name") or "button",
                "bbox": bbox,
                "states": states,
                "source": "auto",
            }
        )
        taken.add(layer_id)

    for item in flat:
        layer_id = item["id"]
        if layer_id in taken or under_taken(layer_id):
            continue
        if item.get("is_text") or not common.BUTTON_NAME_RE.search(item.get("name") or ""):
            continue
        if not common.is_visible_chain(index, layer_id):
            continue
        bbox = scaled_bbox(item, meta)
        if bbox is None:
            continue
        buttons.append(
            {
                "id": layer_id,
                "name": item.get("name") or "button",
                "bbox": bbox,
                "states": None,
                "source": "auto",
            }
        )
        taken.add(layer_id)
    return buttons


def normalize_states(raw_states, index):
    """Validate a states object; unknown layer ids fail."""
    if not raw_states:
        return None
    states = {}
    for key in STATE_KEYS:
        ids = raw_states.get(key)
        if ids is None:
            states[key] = None
            continue
        if not isinstance(ids, list):
            common.die("states.{0} must be a list of layer ids or null".format(key))
        for layer_id in ids:
            if index is not None and layer_id not in index:
                common.die("states.{0} layer id not found: {1}".format(key, layer_id))
        states[key] = list(ids)
    return states


def normalize_buttons(raw_buttons, index=None):
    """Validate a user-supplied or auto-detected button list."""
    buttons = []
    for item in raw_buttons or []:
        bbox = item.get("bbox") or {}
        required = ("left", "top", "right", "bottom")
        if any(key not in bbox for key in required):
            common.die("Button bbox must include left/top/right/bottom: {0}".format(item))
        buttons.append(
            {
                "id": item.get("id"),
                "name": item.get("name") or "button",
                "bbox": {
                    "left": int(bbox["left"]),
                    "top": int(bbox["top"]),
                    "right": int(bbox["right"]),
                    "bottom": int(bbox["bottom"]),
                },
                "states": normalize_states(item.get("states"), index),
                "source": item.get("source") or "manual",
                "reuse_of": item.get("reuse_of") or None,
            }
        )
    return buttons


def load_slice_index(workdir):
    """Read reuse_of and dest bbox from slice_manifest.json when present."""
    manifest_path = Path(workdir) / "slice_manifest.json"
    if not manifest_path.is_file():
        return {}, {}
    manifest = common.read_json(manifest_path)
    reuse_map = {}
    dest_map = {}
    for item in manifest.get("slices") or []:
        name = item.get("name")
        if not name:
            continue
        reuse_of = item.get("reuse_of")
        if reuse_of:
            reuse_map[name] = reuse_of
        bbox = item.get("bbox") or {}
        if "left" in bbox and "top" in bbox:
            dest_map[name] = {
                "left": int(bbox["left"]),
                "top": int(bbox["top"]),
            }
    return reuse_map, dest_map


def overlay_dest(button, dest_map):
    """Prefer the slice's real left/top so the mask lines up with the icon."""
    name = button.get("name") or ""
    dest = dest_map.get(name)
    if dest:
        return dest
    return button["bbox"]


def find_button_mask(workdir, button, reuse_map):
    """Return the normal slice image used as the press-overlay shape, or None."""
    from PIL import Image

    name = button.get("name") or ""
    example = button.get("reuse_of") or reuse_map.get(name) or name
    slice_dir = Path(workdir) / "slices"
    for stem in (example, name):
        if not stem:
            continue
        path = slice_dir / (stem + "_normal.png")
        if path.is_file():
            return Image.open(str(path)).convert("RGBA")
    return None


def render_state_overlay(psd, layer_ids, target_size):
    """Composite PSD state layers at full canvas and stretch to the target size."""
    from PIL import Image

    image = common.render_layers(psd, layer_ids)
    if image.size != target_size:
        image = image.resize(target_size, Image.Resampling.LANCZOS)
    return image


def main(argv=None):
    """Entry point."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    common.require_deps(need_psd_tools=False, need_pillow=True)
    from PIL import Image

    workdir, working_path, meta, layers = load_workdir(args.workdir)
    if args.pages:
        return export_pages(args, workdir, meta, layers)
    mockup_dir = common.ensure_dir(workdir / "mockups")
    index = {item["id"]: item for item in flat_layers(layers)}

    if args.buttons:
        payload = common.read_json(args.buttons)
        buttons = normalize_buttons(payload.get("buttons"), index)
    else:
        buttons = auto_detect_buttons(layers, meta)

    candidates_path = workdir / "button_candidates.json"
    common.write_json(candidates_path, {"buttons": buttons})

    default_png = mockup_dir / "default.png"
    shutil.copyfile(str(working_path), str(default_png))
    print("buttons={0}".format(len(buttons)))
    print("wrote={0}".format(default_png))
    print("wrote={0}".format(candidates_path))

    has_states = any(button.get("states") for button in buttons)
    psd = None
    if has_states:
        if not args.psd:
            common.die("Buttons have PSD state layers; pass --psd <original.psd>")
        psd = common.load_psd(args.psd)
    dpi = common.meta_dpi(meta)
    working = Image.open(str(working_path)).convert("RGBA")
    target_size = working.size

    pressed_png = mockup_dir / "pressed.png"
    if buttons:
        reuse_map, dest_map = load_slice_index(workdir)
        image = working.copy()
        used_states = 0
        used_mask = 0
        for button in buttons:
            states = button.get("states") or {}
            if states.get("pressed"):
                overlay = render_state_overlay(psd, states["pressed"], target_size)
                image = Image.alpha_composite(image, overlay)
                used_states += 1
                continue
            mask = find_button_mask(workdir, button, reuse_map)
            if mask is not None:
                image = common.paste_overlay_mask(image, overlay_dest(button, dest_map), mask)
                used_mask += 1
            else:
                image = common.paste_overlay_box(image, button["bbox"])
        common.save_png(image, pressed_png, dpi)
        print("wrote={0}".format(pressed_png))
        print("pressed_states={0}/{1}".format(used_states, len(buttons)))
        print("overlay_masks={0}/{1}".format(used_mask, len(buttons)))
    elif pressed_png.exists():
        pressed_png.unlink()
        print("removed={0}".format(pressed_png))

    selected_png = mockup_dir / "selected.png"
    selected_buttons = [b for b in buttons if (b.get("states") or {}).get("selected")]
    if selected_buttons:
        image = working.copy()
        for button in selected_buttons:
            overlay = render_state_overlay(psd, button["states"]["selected"], target_size)
            image = Image.alpha_composite(image, overlay)
        common.save_png(image, selected_png, dpi)
        print("wrote={0}".format(selected_png))
        print("selected_states={0}".format(len(selected_buttons)))
    elif selected_png.exists():
        selected_png.unlink()
        print("removed={0}".format(selected_png))
    return 0


if __name__ == "__main__":
    sys.exit(main())
