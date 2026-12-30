#!/usr/bin/env python3
"""
enhance.py - 图片清新滤镜增强

用法:
    python3 enhance.py <input_image> [output_image] [选项]
    python3 enhance.py <input_dir> [output_dir] [选项]

选项:
    --brightness <0.5-2.0>   亮度倍率，默认 1.25（提亮25%）
    --saturation <0.5-2.0>   饱和度倍率，默认 1.15（微增饱和）
    --contrast <0.5-2.0>     对比度倍率，默认 1.05（轻微提升）
    --fresh-strength <0-1.0> 清新色调强度，默认 0.12（轻微蓝绿偏色）
    --preset fresh           使用清新预设（默认）
    --preset fresh_blue      使用清新蓝预设（蓝色偏向）
    --preset vivid           使用鲜艳预设
    --preset soft            使用柔和预设

示例:
    python3 enhance.py photo.jpg                        # 默认清新滤镜
    python3 enhance.py photo.jpg out.jpg --brightness 1.3
    python3 enhance.py ./photos/ ./enhanced/ --preset vivid

依赖: pip install Pillow
"""

import sys
import os
import argparse
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

try:
    from PIL import Image, ImageEnhance, ImageFilter, ExifTags
    import PIL.Image
except ImportError:
    print("❌ 缺少依赖，请先运行: pip install Pillow")
    sys.exit(1)


SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".bmp"}


def get_datetime_from_source(filepath: str, img: Optional[Image.Image] = None) -> Optional[datetime]:
    """获取图片的日期时间，返回 datetime 对象（用于生成文件名）"""
    filename = Path(filepath).stem
    
    # 1. 尝试从 EXIF 获取完整日期时间
    if img:
        try:
            exif_data = img._getexif()
            if exif_data:
                tag_map = {v: k for k, v in ExifTags.TAGS.items()}
                for tag_name in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
                    tag_id = tag_map.get(tag_name)
                    if tag_id and tag_id in exif_data:
                        raw = exif_data[tag_id]  # 格式: "2024:07:15 14:23:01"
                        return datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
    
    # 2. 匹配微信 mmexport 时间戳格式 (毫秒级 Unix 时间戳)
    mmexport_match = re.search(r'mmexport(\d{13})', filename)
    if mmexport_match:
        try:
            ms_timestamp = int(mmexport_match.group(1))
            seconds = ms_timestamp / 1000
            dt = datetime.fromtimestamp(seconds)
            if dt <= datetime.now():
                return dt
        except (ValueError, OSError):
            pass
    
    # 3. 匹配文件名中的日期时间格式
    # IMG_20250105_105139 格式
    img_match = re.search(r'IMG_(\d{8})_(\d{6})', filename)
    if img_match:
        try:
            date_str = img_match.group(1) + img_match.group(2)  # 20250105105139
            return datetime.strptime(date_str, "%Y%m%d%H%M%S")
        except ValueError:
            pass
    
    # 4. 匹配 YYYYMMDD 格式 (只有日期，时间用文件时间)
    patterns = [
        r'(\d{4})(\d{2})(\d{2})',  # 20240310
        r'(\d{4})[-_](\d{2})[-_](\d{2})',  # 2024-03-10
    ]
    for pattern in patterns:
        match = re.search(pattern, filename)
        if match:
            try:
                year, month, day = match.groups()
                dt = datetime(int(year), int(month), int(day))
                if dt <= datetime.now():
                    # 获取文件修改时间的小时分钟秒
                    mtime = os.path.getmtime(filepath)
                    file_dt = datetime.fromtimestamp(mtime)
                    return dt.replace(hour=file_dt.hour, minute=file_dt.minute, second=file_dt.second)
            except ValueError:
                continue
    
    # 5. 最后使用文件修改时间
    try:
        mtime = os.path.getmtime(filepath)
        return datetime.fromtimestamp(mtime)
    except Exception:
        return None


def generate_output_filename(input_path: str, img: Optional[Image.Image] = None, suffix: str = "") -> str:
    """生成 IMG_YYYYMMDD_HHMMSS 格式的输出文件名"""
    dt = get_datetime_from_source(input_path, img)
    if dt:
        filename = f"IMG_{dt.strftime('%Y%m%d_%H%M%S')}"
    else:
        # 无法获取时间，使用原文件名
        filename = Path(input_path).stem
    
    # suffix 参数保留但不再添加到文件名
    # if suffix:
    #     filename += f"_{suffix}"
    
    ext = Path(input_path).suffix
    return filename + ext

# 预设参数
PRESETS = {
    "fresh": {
        "brightness": 1.15,
        "saturation": 0.75,
        "contrast": 0.85,
        "fresh_strength": 0.25,
        "sharpness": 1.05,
        "tint_type": "warm_blue",
        "description": "清新 - 提亮，降低饱和，降低对比，暖蓝混合色调"
    },
    "fresh_blue": {
        "brightness": 1.2,
        "saturation": 1.1,
        "contrast": 1.0,
        "fresh_strength": 0.18,
        "sharpness": 1.05,
        "tint_type": "blue",
        "description": "清新蓝 - 提亮，微蓝偏色，清爽通透感"
    },
    "vivid": {
        "brightness": 1.15,
        "saturation": 1.4,
        "contrast": 1.15,
        "fresh_strength": 0.05,
        "sharpness": 1.2,
        "tint_type": "fresh",
        "description": "鲜艳 - 高饱和，高对比，色彩浓郁"
    },
    "soft": {
        "brightness": 1.2,
        "saturation": 0.9,
        "contrast": 0.95,
        "fresh_strength": 0.08,
        "sharpness": 0.9,
        "tint_type": "fresh",
        "description": "柔和 - 提亮，低饱和，雾化感"
    },
}


def apply_fresh_blue_tint(img: Image.Image, strength: float = 0.18) -> Image.Image:
    """
    清新蓝色调：对高光区域偏向蓝色（模拟蓝天/晴朗空气感）
    strength: 0.0 = 无效果, 1.0 = 强效果
    """
    if strength <= 0:
        return img

    img_rgba = img.convert("RGBA")
    r, g, b, a = img_rgba.split()

    def make_blue_lut(r_delta, g_delta, b_delta):
        """生成蓝色偏向 LUT，对中高亮度区域加权"""
        lut = []
        for i in range(256):
            # 在高光区（120-255）增强蓝色偏向
            factor = max(0.0, (i - 100) / 155.0) * strength
            lut.append(min(255, max(0, int(i + i * factor * r_delta))))
        return lut

    # 清新蓝：降红、降绿、大幅提蓝 → 纯净蓝天感
    r_lut = make_blue_lut(-0.08, 0, 0)
    g_lut = make_blue_lut(0, -0.03, 0)
    b_lut = make_blue_lut(0, 0, 0.10)

    r = r.point(r_lut)
    g = g.point(g_lut)
    b = b.point(b_lut)

    return Image.merge("RGBA", (r, g, b, a))


def apply_warm_tint(img: Image.Image, strength: float = 0.1) -> Image.Image:
    """
    暖色/红润色调：对高光区域偏向红黄色，增加红润感
    strength: 0.0 = 无效果, 1.0 = 强效果
    """
    if strength <= 0:
        return img

    img_rgba = img.convert("RGBA")
    r, g, b, a = img_rgba.split()

    def make_warm_lut(r_delta, g_delta, b_delta):
        """生成暖色偏向 LUT，对中高亮度区域加权"""
        lut = []
        for i in range(256):
            factor = max(0.0, (i - 80) / 175.0) * strength
            lut.append(min(255, max(0, int(i + i * factor * r_delta))))
        return lut

    # 暖色调：提红、微提绿、降蓝 → 红润温暖感
    r_lut = make_warm_lut(0.06, 0, 0)
    g_lut = make_warm_lut(0, 0.02, 0)
    b_lut = make_warm_lut(0, 0, -0.06)

    r = r.point(r_lut)
    g = g.point(g_lut)
    b = b.point(b_lut)

    return Image.merge("RGBA", (r, g, b, a))


def apply_warm_blue_tint(img: Image.Image, strength: float = 0.12) -> Image.Image:
    """
    暖蓝混合色调：高光偏蓝，暗部带暖 → 日系清新感
    strength: 0.0 = 无效果, 1.0 = 强效果
    """
    if strength <= 0:
        return img

    img_rgba = img.convert("RGBA")
    r, g, b, a = img_rgba.split()

    def make_warm_blue_lut(r_delta, g_delta, b_delta, for_shadows=False):
        """生成暖蓝混合 LUT"""
        lut = []
        for i in range(256):
            # 暗部加暖，高光加蓝
            if for_shadows:
                factor = max(0.0, (140 - i) / 140.0) * strength  # 暗部加权，扩大范围
            else:
                factor = max(0.0, (i - 80) / 175.0) * strength  # 高光加权
            lut.append(min(255, max(0, int(i + i * factor * r_delta))))
        return lut

    # 暗部微暖：提红、降蓝（加强暖调）
    r_shadow_lut = make_warm_blue_lut(0.08, 0, 0, for_shadows=True)
    g_shadow_lut = make_warm_blue_lut(0, 0.04, 0, for_shadows=True)
    b_shadow_lut = make_warm_blue_lut(0, 0, -0.05, for_shadows=True)

    # 高光偏蓝：降红、提蓝
    r_highlight_lut = make_warm_blue_lut(-0.02, 0, 0, for_shadows=False)
    g_highlight_lut = make_warm_blue_lut(0, 0.01, 0, for_shadows=False)
    b_highlight_lut = make_warm_blue_lut(0, 0, 0.06, for_shadows=False)

    # 合并暗部和高光调整
    r_lut = []
    g_lut = []
    b_lut = []
    for i in range(256):
        r_lut.append(min(255, max(0, r_shadow_lut[i] + r_highlight_lut[i] - i)))
        g_lut.append(min(255, max(0, g_shadow_lut[i] + g_highlight_lut[i] - i)))
        b_lut.append(min(255, max(0, b_shadow_lut[i] + b_highlight_lut[i] - i)))

    r = r.point(r_lut)
    g = g.point(g_lut)
    b = b.point(b_lut)

    return Image.merge("RGBA", (r, g, b, a))


def apply_fresh_tint(img: Image.Image, strength: float = 0.12, tint_type: str = "fresh") -> Image.Image:
    """
    色调调整：根据 tint_type 对高光区域施加偏色
    tint_type: "fresh" = 蓝绿偏色, "blue" = 蓝色偏向, "warm" = 暖色/红润偏向, "warm_blue" = 暖蓝混合
    strength: 0.0 = 无效果, 1.0 = 强效果
    """
    if strength <= 0:
        return img

    if tint_type == "blue":
        return apply_fresh_blue_tint(img, strength)

    if tint_type == "warm":
        return apply_warm_tint(img, strength)

    if tint_type == "warm_blue":
        return apply_warm_blue_tint(img, strength)

    # 默认：蓝绿偏色（青蓝感）
    img_rgba = img.convert("RGBA")
    r, g, b, a = img_rgba.split()

    def make_lut(r_delta, g_delta, b_delta):
        """生成颜色查找表，对中高亮度区域加权偏色"""
        lut = []
        for i in range(256):
            factor = max(0.0, (i - 80) / 175.0) * strength
            lut.append(min(255, max(0, int(i + i * factor * r_delta))))
        return lut

    # 清新色调：轻微降红、提绿、提蓝 → 偏青蓝
    r_lut = make_lut(-0.05, 0, 0)
    g_lut = make_lut(0, 0.03, 0)
    b_lut = make_lut(0, 0, 0.06)

    r = r.point(r_lut)
    g = g.point(g_lut)
    b = b.point(b_lut)

    return Image.merge("RGBA", (r, g, b, a))


def enhance_image(
    input_path: str,
    output_path: str,
    brightness: float = 1.25,
    saturation: float = 1.15,
    contrast: float = 1.05,
    fresh_strength: float = 0.12,
    sharpness: float = 1.1,
    tint_type: str = "fresh",
) -> bool:
    """对单张图片应用清新滤镜增强"""
    try:
        img = Image.open(input_path)

        # 保留 EXIF
        try:
            exif = img.info.get("exif", None)
        except Exception:
            exif = None

        img = img.convert("RGBA")

        # 1. 亮度
        if brightness != 1.0:
            enhancer = ImageEnhance.Brightness(img.convert("RGB"))
            img = enhancer.enhance(brightness).convert("RGBA")

        # 2. 饱和度
        if saturation != 1.0:
            enhancer = ImageEnhance.Color(img.convert("RGB"))
            img = enhancer.enhance(saturation).convert("RGBA")

        # 3. 对比度
        if contrast != 1.0:
            enhancer = ImageEnhance.Contrast(img.convert("RGB"))
            img = enhancer.enhance(contrast).convert("RGBA")

        # 4. 清新色调
        if fresh_strength > 0:
            img = apply_fresh_tint(img, fresh_strength, tint_type=tint_type)

        # 5. 轻微锐化
        if sharpness != 1.0:
            enhancer = ImageEnhance.Sharpness(img.convert("RGB"))
            img = enhancer.enhance(sharpness).convert("RGBA")

        # 保存
        ext = Path(output_path).suffix.lower()
        if ext in (".jpg", ".jpeg", ".webp", ".bmp"):
            out_img = img.convert("RGB")
        else:
            out_img = img

        save_kwargs = {"quality": 95}
        if exif and ext in (".jpg", ".jpeg"):
            save_kwargs["exif"] = exif

        out_img.save(output_path, **save_kwargs)
        print(f"✅ {Path(input_path).name} → {Path(output_path).name}")
        return True

    except Exception as e:
        print(f"❌ 处理 {input_path} 失败: {e}")
        return False


def process_path(input_path: str, output_path: Optional[str], params: dict):
    """处理单张图片或整个目录"""
    inp = Path(input_path)

    if inp.is_dir():
        out_dir = Path(output_path) if output_path else inp
        out_dir.mkdir(parents=True, exist_ok=True)
        images = [f for f in inp.iterdir() if f.suffix.lower() in SUPPORTED_EXTS]
        if not images:
            print(f"⚠️  目录 {inp} 中未找到支持的图片文件")
            return
        print(f"🖼️  共找到 {len(images)} 张图片，应用清新滤镜中...\n")
        ok = 0
        for img_path in sorted(images):
            # 生成 IMG_YYYYMMDD_HHMMSS 格式的输出文件名
            img = Image.open(img_path)
            out_filename = generate_output_filename(str(img_path), img, suffix="enhanced")
            out_file = out_dir / out_filename
            if enhance_image(str(img_path), str(out_file), **params):
                ok += 1
        print(f"\n✨ 完成！成功 {ok}/{len(images)} 张，输出目录: {out_dir}")

    elif inp.is_file():
        if inp.suffix.lower() not in SUPPORTED_EXTS:
            print(f"❌ 不支持的文件格式: {inp.suffix}")
            sys.exit(1)
        if output_path:
            out = Path(output_path)
        else:
            # 生成 IMG_YYYYMMDD_HHMMSS 格式的输出文件名
            img = Image.open(inp)
            out_filename = generate_output_filename(str(inp), img, suffix="enhanced")
            out = inp.parent / out_filename
        enhance_image(str(inp), str(out), **params)
    else:
        print(f"❌ 路径不存在: {input_path}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="图片清新滤镜增强", add_help=True)
    parser.add_argument("input", help="输入图片或目录路径")
    parser.add_argument("output", nargs="?", default=None, help="输出路径（可选）")
    parser.add_argument("--brightness", type=float, default=None)
    parser.add_argument("--saturation", type=float, default=None)
    parser.add_argument("--contrast", type=float, default=None)
    parser.add_argument("--fresh-strength", type=float, default=None, dest="fresh_strength")
    parser.add_argument("--sharpness", type=float, default=None)
    parser.add_argument(
        "--preset",
        choices=list(PRESETS.keys()),
        default="fresh",
        help="使用预设参数（默认: fresh）"
    )
    parser.add_argument(
        "--tint-type",
        dest="tint_type",
        choices=["fresh", "blue", "warm", "warm_blue"],
        default=None,
        help="色调类型：fresh=蓝绿清新，blue=蓝色清新，warm=暖色红润，warm_blue=暖蓝混合"
    )

    args = parser.parse_args()

    # 从预设中获取基础参数
    preset = PRESETS[args.preset]
    print(f"🎨 使用预设: {args.preset} — {preset['description']}")

    params = {
        "brightness": args.brightness if args.brightness is not None else preset["brightness"],
        "saturation": args.saturation if args.saturation is not None else preset["saturation"],
        "contrast": args.contrast if args.contrast is not None else preset["contrast"],
        "fresh_strength": args.fresh_strength if args.fresh_strength is not None else preset["fresh_strength"],
        "sharpness": args.sharpness if args.sharpness is not None else preset["sharpness"],
        "tint_type": args.tint_type if args.tint_type is not None else preset["tint_type"],
    }

    tint_label = {"fresh": "蓝绿", "blue": "蓝", "warm": "暖色红润", "warm_blue": "暖蓝混合"}.get(params["tint_type"], params["tint_type"])
    print(f"   亮度×{params['brightness']}  饱和度×{params['saturation']}  "
          f"对比度×{params['contrast']}  清新强度{params['fresh_strength']}  色调:{tint_label}  锐化×{params['sharpness']}\n")

    process_path(args.input, args.output, params)


if __name__ == "__main__":
    main()
