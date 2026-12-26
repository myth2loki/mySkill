# -*- coding: utf-8 -*-
"""List hidden layers whose ancestors are visible, and write hidden_candidates.json.

Categories:
  state       sibling of a PSD button state group (handled by state layers)
  state_like  looks like a control state but is not in a state group (focus, online...)
  page        any other hidden group or layer: alternative page, layout, reference
"""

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
    parser = argparse.ArgumentParser(description="List hidden layers worth asking about.")
    parser.add_argument("--workdir", required=True, help="Work directory with meta.json and layers.json")
    parser.add_argument("--psd", required=True, help="Original .psd, used to measure hidden layers")
    return parser.parse_args(argv)


def is_state_group(children):
    """True when siblings contain a normal state plus a pressed or selected state."""
    states = set(common.classify_state(child.get("name")) for child in children)
    return "normal" in states and ("pressed" in states or "selected" in states)


def classify_hidden(item, siblings):
    """Return state / state_like / page for one hidden layer."""
    name = item.get("name") or ""
    if common.classify_state(name) and is_state_group(siblings):
        return "state"
    if common.STATE_LIKE_RE.search(name) or common.classify_state(name):
        return "state_like"
    return "page"


def main(argv=None):
    """Entry point."""
    args = parse_args(argv if argv is not None else sys.argv[1:])
    common.require_deps()

    workdir = Path(args.workdir).resolve()
    meta = common.read_json(workdir / "meta.json")
    layers = common.read_json(workdir / "layers.json")
    flat = layers.get("flat") or common.flatten_layers(layers.get("layers") or [])
    index = {item["id"]: item for item in flat}
    children_map = {}
    for item in flat:
        parent = common.parent_id(item["id"])
        children_map.setdefault(parent, []).append(item)

    psd = common.load_psd(args.psd)
    scale_x = float(meta["scale_x"])
    scale_y = float(meta["scale_y"])

    hidden = []
    for item in flat:
        layer_id = item["id"]
        if item.get("visible", True):
            continue
        if not all(index[a].get("visible", True) for a in common.ancestor_ids(layer_id)):
            continue
        box = common.alpha_bbox(common.render_layers(psd, [layer_id]))
        if box is None:
            continue
        siblings = children_map.get(common.parent_id(layer_id), [])
        category = classify_hidden(item, siblings)
        hidden.append(
            {
                "id": layer_id,
                "name": item.get("name"),
                "is_group": bool(item.get("is_group")),
                "category": category,
                "reference": category == "page"
                and bool(common.REFERENCE_NAME_RE.search(item.get("name") or "")),
                "bbox": common.scale_box(
                    box["left"], box["top"], box["right"], box["bottom"], scale_x, scale_y
                ),
            }
        )

    out_path = workdir / "hidden_candidates.json"
    common.write_json(out_path, {"hidden": hidden})
    for entry in hidden:
        box = entry["bbox"]
        print(
            "{0}\t{1}\t{2}{3}\t{4},{5},{6},{7}".format(
                entry["category"],
                entry["id"],
                entry["name"],
                " [reference]" if entry["reference"] else "",
                box["left"],
                box["top"],
                box["right"],
                box["bottom"],
            )
        )
    counts = {}
    for entry in hidden:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    print("hidden={0} state={1} state_like={2} page={3}".format(
        len(hidden), counts.get("state", 0), counts.get("state_like", 0), counts.get("page", 0)
    ))
    print("wrote={0}".format(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
