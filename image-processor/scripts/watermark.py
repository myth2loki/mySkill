#!/usr/bin/env python3
"""
watermark.py - 添加拍摄日期水印到图片右上角

用法:
    python3 watermark.py <input_image> [output_image] [--date YYYY-MM-DD]
    python3 watermark.py <input_dir> [output_dir] [--date YYYY-MM-DD]

说明:
    - 自动读取图片 EXIF 拍摄日期，格式化为「年-月-日」
    - 若无 EXIF 日期，则使用文件修改时间
    - 可用 --date 参数手动指定日期（优先级最高）
    - 水印位置：右上角，白色文字 + 投影阴影，无背景色
    - 若指定目录，批量处理目录下所有图片
    - 输出文件默认在原文件同目录，加后缀 _watermarked

依赖: pip install Pillow
"""

import sys
import os
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional

try:
    from PIL import Image, ImageDraw, ImageFont, ExifTags
except ImportError:
    print("❌ 缺少依赖，请先运行: pip install Pillow")
    sys.exit(1)


SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".bmp"}


def get_exif_date(img: Image.Image) -> Optional[str]:
    """从图片 EXIF 中读取拍摄日期，返回格式 'YYYY-MM-DD'"""
    try:
        exif_data = img._getexif()
        if not exif_data:
            return None
        # 找到 DateTimeOriginal 或 DateTime tag
        tag_map = {v: k for k, v in ExifTags.TAGS.items()}
        for tag_name in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
            tag_id = tag_map.get(tag_name)
            if tag_id and tag_id in exif_data:
                raw = exif_data[tag_id]  # 格式: "2024:07:15 14:23:01"
                dt = datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
                return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    return None


def get_filename_date(filepath: str) -> Optional[str]:
    """从文件名中解析日期，支持常见格式如 20240310, 2024-03-10, mmexport时间戳 等"""
    import re
    filename = Path(filepath).stem
    
    # 1. 匹配微信 mmexport 时间戳格式 (毫秒级 Unix 时间戳)
    # 例如: mmexport1773132288979 -> 2026-03-10
    mmexport_match = re.search(r'mmexport(\d{13})', filename)
    if mmexport_match:
        try:
            ms_timestamp = int(mmexport_match.group(1))
            seconds = ms_timestamp / 1000
            dt = datetime.fromtimestamp(seconds)
            if dt <= datetime.now():
                return dt.strftime('%Y-%m-%d')
        except (ValueError, OSError):
            pass
    
    # 2. 匹配 YYYYMMDD 格式 (8位数字)
    patterns = [
        (r'(\d{4})(\d{2})(\d{2})', '%Y-%m-%d'),  # 20240310
        (r'(\d{4})[-_](\d{2})[-_](\d{2})', '%Y-%m-%d'),  # 2024-03-10 或 2024_03_10
        (r'(\d{2})(\d{2})(\d{2})', '%y-%m-%d'),  # 240310 (年月日)
    ]
    
    for pattern, fmt in patterns:
        match = re.search(pattern, filename)
        if match:
            try:
                year, month, day = match.groups()
                # 验证日期有效性
                if fmt == '%y-%m-%d':
                    # 对于2位年份，假设是 2000-2099
                    year_int = int(year)
                    if year_int < 50:  # 00-49 认为是 2000-2049
                        year = '20' + year
                    else:
                        year = '19' + year
                dt = datetime(int(year), int(month), int(day))
                # 检查日期是否合理（不能是未来日期）
                if dt <= datetime.now():
                    return dt.strftime('%Y-%m-%d')
            except ValueError:
                continue
    return None


def get_datetime_from_source(filepath: str, img: Optional[Image.Image] = None) -> Optional[datetime]:
    """获取图片的日期时间，返回 datetime 对象（用于生成文件名）"""
    import re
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


def get_file_date(filepath: str) -> str:
    """最后回退方案：读取文件修改时间"""
    mtime = os.path.getmtime(filepath)
    return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d")


def add_watermark(input_path: str, output_path: str, custom_date: Optional[str] = None) -> bool:
    """为单张图片添加日期水印，返回是否成功"""
    try:
        img = Image.open(input_path).convert("RGBA")
        width, height = img.size

        # 获取日期文字（优先级：自定义日期 > EXIF > 文件名 > 文件时间）
        if custom_date:
            date_str = custom_date
            source = "手动指定"
        else:
            date_str = get_exif_date(img)
            if date_str:
                source = "EXIF"
            else:
                # 尝试从文件名解析日期
                date_str = get_filename_date(input_path)
                if date_str:
                    source = "文件名"
                else:
                    date_str = get_file_date(input_path)
                    source = "文件时间"

        # 根据图片尺寸动态计算字体大小（约为图片短边的 7.5%，1.5倍）
        font_size = max(42, int(min(width, height) * 0.075))
        font = None
        # 尝试加载系统字体（优先使用粗体）
        font_candidates = [
            "/System/Library/Fonts/PingFang.ttc",           # macOS 中文
            "/System/Library/Fonts/Helvetica.ttc",           # macOS 英文
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Linux
            "C:/Windows/Fonts/arialbd.ttf",                  # Windows 粗体
            "C:/Windows/Fonts/arial.ttf",                    # Windows
        ]
        for fp in font_candidates:
            if os.path.exists(fp):
                try:
                    from PIL import ImageFont
                    font = ImageFont.truetype(fp, font_size)
                    break
                except Exception:
                    continue
        if font is None:
            font = ImageFont.load_default()

        # 测量文字尺寸
        draw_tmp = ImageDraw.Draw(img)
        bbox = draw_tmp.textbbox((0, 0), date_str, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        # 计算右上角位置（增加边距）
        margin = max(15, int(min(width, height) * 0.022))
        x = width - text_w - margin
        y = margin

        # 创建水印图层（透明背景）
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # 绘制单层浅灰色阴影（向右下偏移，缩小一半）
        shadow_offset = max(1, int(font_size * 0.04))
        shadow_color = (180, 180, 180, 80)
        draw.text((x + shadow_offset, y + shadow_offset), date_str, font=font, fill=shadow_color)

        # 绘制白色文字
        draw.text((x, y), date_str, font=font, fill=(255, 255, 255, 245))

        # 合并图层
        watermarked = Image.alpha_composite(img, overlay)

        # 保存（PNG 保持透明度，其余转回 RGB）
        ext = Path(output_path).suffix.lower()
        if ext in (".jpg", ".jpeg", ".webp", ".bmp"):
            watermarked = watermarked.convert("RGB")
        watermarked.save(output_path, quality=95)

        print(f"✅ {Path(input_path).name} → {Path(output_path).name}  [{date_str}，来源: {source}]")
        return True

    except Exception as e:
        print(f"❌ 处理 {input_path} 失败: {e}")
        return False


def process_path(input_path: str, output_path: Optional[str] = None, custom_date: Optional[str] = None):
    """处理单张图片或整个目录"""
    inp = Path(input_path)

    if inp.is_dir():
        # 批量处理目录
        out_dir = Path(output_path) if output_path else inp
        out_dir.mkdir(parents=True, exist_ok=True)
        images = [f for f in inp.iterdir() if f.suffix.lower() in SUPPORTED_EXTS]
        if not images:
            print(f"⚠️  目录 {inp} 中未找到支持的图片文件")
            return
        print(f"🖼️  共找到 {len(images)} 张图片，开始处理...\n")
        ok = 0
        for img_path in sorted(images):
            # 生成 IMG_YYYYMMDD_HHMMSS 格式的输出文件名
            img = Image.open(img_path)
            out_filename = generate_output_filename(str(img_path), img, suffix="watermarked")
            out_file = out_dir / out_filename
            if add_watermark(str(img_path), str(out_file), custom_date):
                ok += 1
        print(f"\n✨ 完成！成功 {ok}/{len(images)} 张，输出目录: {out_dir}")

    elif inp.is_file():
        # 单张图片
        if inp.suffix.lower() not in SUPPORTED_EXTS:
            print(f"❌ 不支持的文件格式: {inp.suffix}")
            sys.exit(1)
        if output_path:
            out = Path(output_path)
        else:
            # 生成 IMG_YYYYMMDD_HHMMSS 格式的输出文件名
            img = Image.open(inp)
            out_filename = generate_output_filename(str(inp), img, suffix="watermarked")
            out = inp.parent / out_filename
        add_watermark(str(inp), str(out), custom_date)

    else:
        print(f"❌ 路径不存在: {input_path}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="添加拍摄日期水印到图片右上角",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python3 watermark.py photo.jpg
  python3 watermark.py photo.jpg output.jpg --date 2024-03-10
  python3 watermark.py ./photos/ ./output/ --date 2024-03-10
        """
    )
    parser.add_argument("input", help="输入图片路径或目录")
    parser.add_argument("output", nargs="?", help="输出图片路径或目录（可选）")
    parser.add_argument("--date", dest="custom_date", help="手动指定日期 (YYYY-MM-DD)")
    
    args = parser.parse_args()
    process_path(args.input, args.output, args.custom_date)


if __name__ == "__main__":
    main()
