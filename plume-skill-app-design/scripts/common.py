# -*- coding: utf-8 -*-
"""Shared helpers for PSD slicing scripts."""

from __future__ import print_function

import json
import re
import sys
from pathlib import Path

DEFAULT_TARGET_W = 1024
DEFAULT_TARGET_H = 600
DEFAULT_DPI = 160
BASELINE_DPI = 160
SIZE_RE = re.compile(r"^(\d+)[xX](\d+)$")
OVERLAY_RGBA = (0, 0, 0, 0x66)
BUTTON_NAME_RE = re.compile(r"btn|button|press|click|点击|按钮", re.IGNORECASE)
STATE_NORMAL_RE = re.compile(r"默认|未选中|常态|normal|default", re.IGNORECASE)
STATE_PRESSED_RE = re.compile(r"按压|按下|pressed|press", re.IGNORECASE)
STATE_SELECTED_RE = re.compile(r"选中|高亮|selected|active", re.IGNORECASE)
STATE_FOCUS_RE = re.compile(r"聚焦|焦点|focus|focused", re.IGNORECASE)
STATE_LIKE_RE = re.compile(
    r"聚焦|焦点|focus|hover|悬停|禁用|disabled|上线|离线|在线|online|offline", re.IGNORECASE
)
REFERENCE_NAME_RE = re.compile(r"参考|标注|reference|\bref\b", re.IGNORECASE)
RESOURCE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def die(message, code=1):
    """Print an error to stderr and exit with a non-zero code."""
    print("ERROR: " + message, file=sys.stderr)
    sys.exit(code)


def require_deps(need_psd_tools=True, need_pillow=True):
    """Fail fast with install hint when required packages are missing."""
    missing = []
    if need_psd_tools:
        try:
            import psd_tools  # noqa: F401
        except ImportError:
            missing.append("psd-tools")
    if need_pillow:
        try:
            import PIL  # noqa: F401
        except ImportError:
            missing.append("Pillow")
    if missing:
        req = Path(__file__).resolve().with_name("requirements.txt")
        die(
            "Missing packages: {0}. Install with: pip install -r {1}".format(
                ", ".join(missing), req
            )
        )


def default_workdir(psd_path):
    """Return <psd_stem>_app_design next to the PSD file."""
    psd = Path(psd_path).resolve()
    return psd.parent / (psd.stem + "_app_design")


def ensure_dir(path):
    """Create a directory (and parents) if it does not exist."""
    Path(path).mkdir(parents=True, exist_ok=True)
    return Path(path)


def read_json(path):
    """Read a UTF-8 JSON file."""
    target = Path(path)
    if not target.is_file():
        die("JSON not found: {0}".format(target))
    try:
        with target.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        die("Failed to read JSON {0}: {1}".format(target, exc))


def write_json(path, data):
    """Write a UTF-8 JSON file with a trailing newline."""
    target = Path(path)
    ensure_dir(target.parent)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def load_psd(psd_path):
    """Open a PSD file or exit with a clear error."""
    target = Path(psd_path)
    if not target.is_file():
        die("PSD not found: {0}".format(target))
    if target.suffix.lower() != ".psd":
        die("Not a .psd file: {0}".format(target))
    require_deps()
    from psd_tools import PSDImage

    try:
        return PSDImage.open(str(target))
    except Exception as exc:
        die("Failed to open PSD {0}: {1}".format(target, exc))


def layer_bbox_dict(bbox):
    """Convert a (left, top, right, bottom) tuple into a dict."""
    left, top, right, bottom = bbox
    return {
        "left": int(left),
        "top": int(top),
        "right": int(right),
        "bottom": int(bottom),
    }


def parse_target_size(size_text, default_w=DEFAULT_TARGET_W, default_h=DEFAULT_TARGET_H):
    """Parse WxH into positive pixel width and height. Empty uses the default."""
    if size_text is None or str(size_text).strip() == "":
        return int(default_w), int(default_h)
    match = SIZE_RE.match(str(size_text).strip())
    if not match:
        die("Invalid size, expected WxH such as 1024x600: {0}".format(size_text))
    width = int(match.group(1))
    height = int(match.group(2))
    if width <= 0 or height <= 0:
        die("Size must be positive: {0}".format(size_text))
    return width, height


def parse_dpi(dpi_value, default=DEFAULT_DPI):
    """Parse a positive integer dpi. Empty uses the default."""
    if dpi_value is None or str(dpi_value).strip() == "":
        return int(default)
    try:
        dpi = int(dpi_value)
    except (TypeError, ValueError):
        die("Invalid dpi, expected a positive integer: {0}".format(dpi_value))
    if dpi <= 0:
        die("dpi must be a positive integer: {0}".format(dpi))
    return dpi


def meta_dpi(meta):
    """Read dpi from meta.json. Missing values stay at 160."""
    if not meta or meta.get("dpi") is None:
        return DEFAULT_DPI
    return parse_dpi(meta.get("dpi"))


def px_to_dp(px, dpi):
    """Convert a target-canvas pixel to dp/sp at the given dpi. Baseline is 160."""
    if px is None:
        return None
    dpi_value = parse_dpi(dpi)
    return int(round(float(px) * float(BASELINE_DPI) / float(dpi_value)))


def bbox_to_dp(box, dpi):
    """Convert a left/top/width/height pixel box into dp."""
    return {
        "left": px_to_dp(box.get("left", 0), dpi),
        "top": px_to_dp(box.get("top", 0), dpi),
        "width": px_to_dp(box.get("width", 0), dpi),
        "height": px_to_dp(box.get("height", 0), dpi),
    }


def font_size_sp(font_px, dpi, minimum=10):
    """Convert a target-canvas font px to sp, keeping the 10sp floor."""
    if font_px is None:
        return None
    return max(int(minimum), px_to_dp(font_px, dpi))


def save_png(image, path, dpi):
    """Save a PNG and record dpi. Pixel size is unchanged."""
    dpi_value = parse_dpi(dpi)
    image.save(str(path), "PNG", dpi=(dpi_value, dpi_value))


def _longest_true_span(flags):
    """Return the longest contiguous True span as inclusive (start, end)."""
    best = None
    start = None
    for index, flag in enumerate(flags):
        if flag:
            if start is None:
                start = index
            continue
        if start is not None:
            span = (start, index - 1)
            if best is None or span[1] - span[0] > best[1] - best[0]:
                best = span
            start = None
    if start is not None:
        span = (start, len(flags) - 1)
        if best is None or span[1] - span[0] > best[1] - best[0]:
            best = span
    return best


def _straight_flags(bounds, full_start, full_end):
    """True where a scanline reaches both extremes of its own shape."""
    return [
        item is not None and item[0] == full_start and item[1] == full_end
        for item in bounds
    ]


def _bounds_along(length, contains):
    """Inclusive (start, end) of pixels that pass contains(index), or None."""
    found = [index for index in range(length) if contains(index)]
    if not found:
        return None
    return (found[0], found[-1])


def nine_patch_spans(image, alpha_min=1):
    """Stretch spans that stop where the rounded corner begins.

    The outer silhouette (alpha >= 1) drops the shadow's own corner. The
    button body (80% of the center alpha) then clips the span again, so a
    shadow that stays full-width through the visible corner cannot pull the
    stretch into that arc.
    """
    im = image.convert("RGBA")
    width, height = im.size
    pixels = im.load()

    def scan(min_alpha):
        rows = [
            _bounds_along(width, lambda x, y=y: pixels[x, y][3] >= min_alpha)
            for y in range(height)
        ]
        cols = [
            _bounds_along(height, lambda y, x=x: pixels[x, y][3] >= min_alpha)
            for x in range(width)
        ]
        visible_rows = [bounds for bounds in rows if bounds]
        visible_cols = [bounds for bounds in cols if bounds]
        if not visible_rows or not visible_cols:
            return None
        min_left = min(bounds[0] for bounds in visible_rows)
        max_right = max(bounds[1] for bounds in visible_rows)
        min_top = min(bounds[0] for bounds in visible_cols)
        max_bot = max(bounds[1] for bounds in visible_cols)
        row_straight = _straight_flags(rows, min_left, max_right)
        col_straight = _straight_flags(cols, min_top, max_bot)
        return rows, cols, row_straight, col_straight

    outer = scan(alpha_min)
    if outer is None:
        die("Nine-patch source is fully transparent")
    rows, cols, row_straight, col_straight = outer
    stretch_y = _longest_true_span(row_straight)
    stretch_x = _longest_true_span(col_straight)
    if stretch_y is None or stretch_x is None:
        die("Nine-patch has no straight segment; refusing to stretch the corner")
    sx0, sx1 = stretch_x
    sy0, sy1 = stretch_y
    center_alpha = pixels[width // 2, height // 2][3]
    if center_alpha > 0:
        body = scan(center_alpha * 0.8)
        if body is not None:
            body_y = _longest_true_span(body[2])
            body_x = _longest_true_span(body[3])
            if body_y is None or body_x is None:
                die("Nine-patch button body has no straight segment")
            sy0 = max(sy0, body_y[0])
            sy1 = min(sy1, body_y[1])
            sx0 = max(sx0, body_x[0])
            sx1 = min(sx1, body_x[1])
            if sy0 > sy1 or sx0 > sx1:
                die("Nine-patch stretch disappeared after removing the corner")
            row_straight = [outer_flag and body_flag for outer_flag, body_flag in zip(row_straight, body[2])]
            col_straight = [outer_flag and body_flag for outer_flag, body_flag in zip(col_straight, body[3])]
    has_horizontal_corner = any(
        cols[x] is not None and not col_straight[x] for x in range(width)
    )
    has_vertical_corner = any(
        rows[y] is not None and not row_straight[y] for y in range(height)
    )
    if has_horizontal_corner and (sx0 <= 0 or sx1 >= width - 1):
        die("Nine-patch stretch would include the horizontal corner")
    if has_vertical_corner and (sy0 <= 0 or sy1 >= height - 1):
        die("Nine-patch stretch would include the vertical corner")
    for x in range(sx0, sx1 + 1):
        if not col_straight[x]:
            die("Nine-patch horizontal stretch entered the corner at x={0}".format(x))
    for y in range(sy0, sy1 + 1):
        if not row_straight[y]:
            die("Nine-patch vertical stretch entered the corner at y={0}".format(y))
    return (sx0, sx1), (sy0, sy1)


def nine_patch_content_box(image):
    """Content box is the button body. The outer shadow stays outside.

    Threshold is 80% of the center fill alpha. A shadow-free image keeps
    the full canvas. Returns inclusive (left, top, right, bottom).
    """
    im = image.convert("RGBA")
    width, height = im.size
    pixels = im.load()
    center_alpha = pixels[width // 2, height // 2][3]
    if center_alpha <= 0:
        return (0, 0, width - 1, height - 1)
    threshold = center_alpha * 0.8
    xs = []
    ys = []
    for y in range(height):
        for x in range(width):
            if pixels[x, y][3] >= threshold:
                xs.append(x)
                ys.append(y)
    if not xs:
        return (0, 0, width - 1, height - 1)
    return (min(xs), min(ys), max(xs), max(ys))


def apply_nine_patch(image):
    """Build a .9 image: stretch the straight body, content box stops at the body edge.

    Returns (nine_image, info). Marker pixels are #FF000000. Border corners stay transparent.
    """
    from PIL import Image

    im = image.convert("RGBA")
    width, height = im.size
    (sx0, sx1), (sy0, sy1) = nine_patch_spans(im)
    cx0, cy0, cx1, cy1 = nine_patch_content_box(im)
    out = Image.new("RGBA", (width + 2, height + 2), (0, 0, 0, 0))
    out.paste(im, (1, 1))
    black = (0, 0, 0, 255)
    for x in range(sx0, sx1 + 1):
        out.putpixel((x + 1, 0), black)
    for y in range(sy0, sy1 + 1):
        out.putpixel((0, y + 1), black)
    for x in range(cx0, cx1 + 1):
        out.putpixel((x + 1, height + 1), black)
    for y in range(cy0, cy1 + 1):
        out.putpixel((width + 1, y + 1), black)
    if out.getpixel((0, 0))[3] or out.getpixel((width + 1, 0))[3]:
        die("Nine-patch top corners must stay transparent")
    if out.getpixel((0, height + 1))[3] or out.getpixel((width + 1, height + 1))[3]:
        die("Nine-patch bottom corners must stay transparent")
    info = {
        "stretch_x": [sx0, sx1],
        "stretch_y": [sy0, sy1],
        "content": [cx0, cy0, cx1, cy1],
    }
    return out, info


def scale_box(left, top, right, bottom, scale_x, scale_y):
    """Scale an original-pixel box into target-canvas coordinates."""
    return {
        "left": int(round(left * scale_x)),
        "top": int(round(top * scale_y)),
        "right": int(round(right * scale_x)),
        "bottom": int(round(bottom * scale_y)),
    }


def box_to_ltwh(box):
    """Convert left/top/right/bottom to left/top/width/height."""
    width = max(0, int(box["right"]) - int(box["left"]))
    height = max(0, int(box["bottom"]) - int(box["top"]))
    return {
        "left": int(box["left"]),
        "top": int(box["top"]),
        "width": width,
        "height": height,
    }


def find_layer_by_id(container, target_id, prefix=""):
    """Find a psd-tools layer by inspect_psd tree-path id."""
    for index, layer in enumerate(container):
        layer_id = "{0}/{1}".format(prefix, index) if prefix else str(index)
        if layer_id == target_id:
            return layer
        if layer.is_group():
            found = find_layer_by_id(layer, target_id, layer_id)
            if found is not None:
                return found
    return None


def flatten_layers(nodes, out=None):
    """Flatten a layer tree into a list without children."""
    if out is None:
        out = []
    for node in nodes:
        item = dict(node)
        children = item.pop("children", [])
        out.append(item)
        flatten_layers(children or [], out)
    return out


def find_flat_layer(flat, layer_id):
    """Return a flat layer dict by id, or None."""
    for item in flat:
        if item.get("id") == layer_id:
            return item
    return None


def parent_id(layer_id):
    """Return the tree-path id of the parent group, or None for top level."""
    if "/" not in layer_id:
        return None
    return layer_id.rsplit("/", 1)[0]


def ancestor_ids(layer_id):
    """Return ancestor ids from the top level down, excluding the layer itself."""
    parts = layer_id.split("/")
    return ["/".join(parts[:index]) for index in range(1, len(parts))]


def is_visible_chain(flat_index, layer_id):
    """True when the layer and every ancestor group are visible."""
    for item_id in ancestor_ids(layer_id) + [layer_id]:
        item = flat_index.get(item_id)
        if item is None or not item.get("visible", True):
            return False
    return True


def classify_state(name):
    """Map a layer name to normal / pressed / selected, or None.

    Normal is checked first so that "未选中" is not taken for "选中".
    """
    text = name or ""
    if STATE_NORMAL_RE.search(text):
        return "normal"
    if STATE_PRESSED_RE.search(text):
        return "pressed"
    if STATE_SELECTED_RE.search(text):
        return "selected"
    return None


def render_layers(psd, layer_ids):
    """Composite layers onto a full original-size canvas.

    Each listed layer is drawn even when it or an ancestor is hidden.
    Its descendants still follow their own visibility flag.
    """
    from PIL import Image

    viewport = (0, 0, int(psd.width), int(psd.height))
    canvas = Image.new("RGBA", (viewport[2], viewport[3]), (0, 0, 0, 0))
    for layer_id in layer_ids:
        layer = find_layer_by_id(psd, layer_id)
        if layer is None:
            die("Layer id not found in PSD: {0}".format(layer_id))
        try:
            piece = layer.composite(
                viewport=viewport,
                layer_filter=lambda item, root=layer: item is root or item.visible,
            )
        except Exception as exc:
            die("Failed to composite layer {0}: {1}".format(layer_id, exc))
        if piece is None:
            continue
        if piece.mode != "RGBA":
            piece = piece.convert("RGBA")
        canvas = Image.alpha_composite(canvas, piece)
    return canvas


def layer_id_map(container, prefix="", out=None):
    """Map id(psd-tools layer) to its inspect_psd tree-path id."""
    if out is None:
        out = {}
    for index, layer in enumerate(container):
        layer_id = "{0}/{1}".format(prefix, index) if prefix else str(index)
        out[id(layer)] = layer_id
        if layer.is_group():
            layer_id_map(layer, layer_id, out)
    return out


def render_page(psd, visibility):
    """Composite the whole PSD with per-layer visibility overrides.

    visibility maps tree-path id to True/False; unlisted layers keep their own flag.
    """
    from PIL import Image

    ids = layer_id_map(psd)
    viewport = (0, 0, int(psd.width), int(psd.height))

    def keep(layer):
        layer_id = ids.get(id(layer))
        if layer_id in visibility:
            return visibility[layer_id]
        return layer.visible

    try:
        image = psd.composite(viewport=viewport, layer_filter=keep)
    except Exception as exc:
        die("Failed to composite page: {0}".format(exc))
    if image is None:
        return Image.new("RGBA", (viewport[2], viewport[3]), (0, 0, 0, 0))
    return image.convert("RGBA")


def alpha_bbox(image):
    """Return the left/top/right/bottom box of non-transparent pixels, or None."""
    box = image.split()[3].getbbox()
    if box is None:
        return None
    return {"left": box[0], "top": box[1], "right": box[2], "bottom": box[3]}


def sanitize_resource_name(name):
    """Normalize a slice name into an Android-safe resource name."""
    text = (name or "").strip().lower()
    text = re.sub(r"[^a-z0-9_]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    if text and text[0].isdigit():
        text = "img_" + text
    if not text:
        die("Slice name is empty after sanitize: {0}".format(name))
    if not RESOURCE_NAME_RE.match(text):
        die("Invalid resource name: {0}".format(text))
    return text


FONT_WEIGHT_BOLD_RE = re.compile(
    r"semibold|demibold|extrabold|bold|heavy|black|w[6-9]", re.IGNORECASE
)
FONT_WEIGHT_MEDIUM_RE = re.compile(r"medium|w5", re.IGNORECASE)


def font_weight_class(font_names):
    """Classify PingFang/OTF style names: bold / medium / regular.

    FauxBold is ignored: many PSDs tick it on Light/Thin layers as well.
    """
    if isinstance(font_names, str):
        names = [font_names]
    else:
        names = list(font_names or [])
    joined = " ".join(str(name) for name in names)
    if not joined:
        return "regular"
    if FONT_WEIGHT_BOLD_RE.search(joined):
        return "bold"
    if FONT_WEIGHT_MEDIUM_RE.search(joined):
        return "medium"
    return "regular"


def extract_type_style(layer):
    """Best-effort visual size, color, bold flag, font name, and weight class.

    Photoshop FontSize is the untransformed panel size. Designers often keep
    the same FontSize and scale the type layer; visual size is FontSize * |yy|.
    Bold is Semibold/Bold/Heavy from layer.font_names, not StyleSheet FauxBold.
    Medium is not bold here; slice_psd may promote Medium on large CTAs.
    """
    font_size = None
    color = None
    is_bold = False
    font_name = None
    font_weight = "regular"
    names = getattr(layer, "font_names", None) or []
    if names:
        font_name = str(names[0])
        font_weight = font_weight_class(names)
        is_bold = font_weight == "bold"
    engine = getattr(layer, "engine_dict", None)
    if not engine:
        return font_size, color, is_bold, font_name, font_weight
    try:
        style = engine.get("StyleRun", {}).get("RunArray", [])
        if style:
            sheet = style[0].get("StyleSheet", {}).get("StyleSheetData", {})
            raw_size = sheet.get("FontSize")
            if raw_size is not None:
                font_size = float(raw_size)
                transform = getattr(layer, "transform", None)
                if transform is not None and len(transform) > 3:
                    font_size = font_size * abs(float(transform[3]))
            fill = sheet.get("FillColor", {}).get("Values")
            if fill and len(fill) >= 4:
                # Values are typically [A, R, G, B] in 0..1
                red = int(round(float(fill[1]) * 255))
                green = int(round(float(fill[2]) * 255))
                blue = int(round(float(fill[3]) * 255))
                color = "#{0:02X}{1:02X}{2:02X}".format(red, green, blue)
    except Exception:
        return font_size, color, is_bold, font_name, font_weight
    return font_size, color, is_bold, font_name, font_weight


def safe_alpha_composite(canvas, piece, dest):
    """Paste piece onto canvas, clipping if it extends past the canvas."""
    x, y = dest
    if piece is None or piece.width <= 0 or piece.height <= 0:
        return
    if piece.mode != "RGBA":
        piece = piece.convert("RGBA")
    if x >= canvas.width or y >= canvas.height:
        return
    crop_left = 0
    crop_top = 0
    if x < 0:
        crop_left = -x
        x = 0
    if y < 0:
        crop_top = -y
        y = 0
    crop_right = min(piece.width, crop_left + (canvas.width - x))
    crop_bottom = min(piece.height, crop_top + (canvas.height - y))
    if crop_right <= crop_left or crop_bottom <= crop_top:
        return
    if (
        crop_left != 0
        or crop_top != 0
        or crop_right != piece.width
        or crop_bottom != piece.height
    ):
        piece = piece.crop((crop_left, crop_top, crop_right, crop_bottom))
    canvas.alpha_composite(piece, (x, y))


def shaped_overlay(mask):
    """Build a black overlay whose alpha follows the mask's visible pixels."""
    from PIL import Image

    if mask.mode != "RGBA":
        mask = mask.convert("RGBA")
    src_alpha = mask.split()[3]
    overlay_a = src_alpha.point(
        lambda alpha: int(round(OVERLAY_RGBA[3] * alpha / 255.0))
    )
    overlay = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    overlay.putalpha(overlay_a)
    return overlay


def apply_pressed_overlay(image):
    """Darken only opaque pixels so circles/pills keep their outline."""
    from PIL import Image

    if image.mode != "RGBA":
        image = image.convert("RGBA")
    return Image.alpha_composite(image, shaped_overlay(image))


def paste_overlay_box(image, box):
    """Draw a rectangular pressed overlay (fallback when no slice mask exists)."""
    from PIL import Image

    if image.mode != "RGBA":
        image = image.convert("RGBA")
    left = max(0, int(box["left"]))
    top = max(0, int(box["top"]))
    right = min(image.width, int(box["right"]))
    bottom = min(image.height, int(box["bottom"]))
    width = right - left
    height = bottom - top
    if width <= 0 or height <= 0:
        return image
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    patch = Image.new("RGBA", (width, height), OVERLAY_RGBA)
    overlay.paste(patch, (left, top))
    return Image.alpha_composite(image, overlay)


def recolor_from_working(image, box, working_path):
    """Keep slice alpha, take RGB from working.png so adjustment colors match."""
    from PIL import Image

    if image.mode != "RGBA":
        image = image.convert("RGBA")
    working = Image.open(str(working_path)).convert("RGBA")
    left = int(box["left"])
    top = int(box["top"])
    crop = working.crop((left, top, left + image.width, top + image.height))
    if crop.size != image.size:
        crop = crop.resize(image.size, Image.Resampling.LANCZOS)
    red, green, blue, _working_alpha = crop.split()
    _sr, _sg, _sb, src_alpha = image.split()
    return Image.merge("RGBA", (red, green, blue, src_alpha))


def paste_overlay_mask(image, box, mask):
    """Stamp a shape-following overlay at the bbox top-left."""
    from PIL import Image

    if image.mode != "RGBA":
        image = image.convert("RGBA")
    left = int(box["left"])
    top = int(box["top"])
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    safe_alpha_composite(overlay, shaped_overlay(mask), (left, top))
    return Image.alpha_composite(image, overlay)
