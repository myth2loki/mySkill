---
name: image-processor
description: "This skill should be used when the user wants to process images, including: (1) adding a shooting date watermark read from EXIF data in the top-right corner, (2) applying a fresh or bright filter enhancement with increased brightness and a cool color tint. Trigger phrases: 添加水印, 加水印, 拍摄日期水印, 图片增强, 清新滤镜, 提亮图片, add watermark to photo, enhance image, fresh filter, brighten photo."
---

# Image Processor Skill

Process photos with two core capabilities: **date watermark** and **fresh filter enhancement**.

## Dependencies

To install required Python libraries (Pillow), first enable proxy, then install, and finally disable proxy:

```bash
source ~/.zshrc && proxyon && pip3 install Pillow && proxyoff
```

**Important:** Always run `source ~/.zshrc && proxyon` before `pip3 install` to ensure network connectivity, and always run `proxyoff` after installation to restore normal network settings.

## Feature 1: Date Watermark

Read EXIF shooting date and overlay it as a watermark in the **top-right corner**.

**Script:** `scripts/watermark.py`

### Usage

```bash
# Single image
python3 scripts/watermark.py INPUT_IMAGE [OUTPUT_IMAGE]

# Batch (directory)
python3 scripts/watermark.py INPUT_DIR [OUTPUT_DIR]
```

### Behavior

- Date source priority: **EXIF DateTimeOriginal** → EXIF DateTimeDigitized → EXIF DateTime → file modification time
- Output date format: `YYYY-MM-DD` (e.g., `2024-07-15`)
- Watermark position: **top-right corner** with configurable margin
- Style: white text with drop shadow for readability (no background box)
- Font size: auto-scaled to ~3.5% of the shorter image dimension
- Output filename: `[original]_watermarked.[ext]` (unless output path specified)
- Supported formats: JPG, JPEG, PNG, TIFF, WEBP, BMP

### Example interaction

> "给这张照片加上拍摄日期水印" / "Add shooting date watermark to this photo"

Run:
```bash
python3 scripts/watermark.py photo.jpg
# Output: photo_watermarked.jpg with date in top-right corner
```

---

## Feature 2: Fresh Filter Enhancement

Apply a fresh, bright filter to photos to create a clean, airy look.

**Script:** `scripts/enhance.py`

### Usage

```bash
# Single image with default fresh preset
python3 scripts/enhance.py INPUT_IMAGE [OUTPUT_IMAGE]

# Batch processing
python3 scripts/enhance.py INPUT_DIR [OUTPUT_DIR]

# Custom parameters
python3 scripts/enhance.py photo.jpg --brightness 1.3 --saturation 1.2

# Use specific preset
python3 scripts/enhance.py photo.jpg --preset vivid
```

### Presets

| Preset | Brightness | Saturation | Contrast | Fresh Tint | Description |
|--------|-----------|------------|----------|------------|-------------|
| `fresh` (default) | 1.25 | 1.15 | 1.05 | 0.12 | 清新 - 提亮，微饱和，蓝绿偏色 |
| `fresh_blue` | 1.20 | 1.10 | 1.00 | 0.18 | 清新蓝 - 提亮，蓝色偏向，清爽通透 |
| `vivid` | 1.15 | 1.40 | 1.15 | 0.05 | 鲜艳 - 高饱和，高对比 |
| `soft` | 1.20 | 0.90 | 0.95 | 0.08 | 柔和 - 提亮，低饱和，雾化感 |

### Custom Parameters

| Parameter | Range | Default | Description |
|-----------|-------|---------|-------------|
| `--brightness` | 0.5–2.0 | 1.25 | 亮度倍率（大于1提亮） |
| `--saturation` | 0.5–2.0 | 1.15 | 饱和度倍率 |
| `--contrast` | 0.5–2.0 | 1.05 | 对比度倍率 |
| `--fresh-strength` | 0.0–1.0 | 0.12 | 清新偏色强度 |
| `--tint-type` | fresh / blue | fresh | 色调类型：fresh=蓝绿，blue=蓝色 |
| `--sharpness` | 0.5–2.0 | 1.10 | 锐化倍率 |

### Processing Pipeline

To apply the fresh filter, the script runs these steps in order:
1. Brightness adjustment
2. Saturation adjustment
3. Contrast adjustment
4. Fresh tint (blue-green or blue shift on highlights only)
5. Sharpness enhancement

### Example interactions

> "帮这张照片加清新滤镜" / "Make this photo look fresh and bright"

Run:
```bash
python3 scripts/enhance.py photo.jpg
# Output: photo_enhanced.jpg with fresh filter applied
```

> "给照片加清新蓝滤镜" / "Apply fresh blue filter"

Run:
```bash
python3 scripts/enhance.py photo.jpg --preset fresh_blue
```

> "批量处理这个文件夹里的照片，加清新滤镜"

Run:
```bash
python3 scripts/enhance.py ./photos/ ./enhanced/
```

---

## Combining Both Features

To add a date watermark AND apply the fresh filter, run both scripts in sequence:

```bash
# Step 1: Enhance first
python3 scripts/enhance.py photo.jpg photo_enhanced.jpg

# Step 2: Then add watermark
python3 scripts/watermark.py photo_enhanced.jpg photo_final.jpg
```

Or for batch processing:
```bash
python3 scripts/enhance.py ./photos/ ./enhanced/
python3 scripts/watermark.py ./enhanced/ ./final/
```

### Output Directory Rules

- **Specify output directory:** Both scripts support an optional output directory parameter
- **Auto-create:** If the output directory doesn't exist, it will be automatically created (including parent directories)
- **Subdirectory support:** You can specify a subdirectory like `./final` or `./output/enhanced`
- **Filename format:** Output files use `IMG_YYYYMMDD_HHMMSS.jpg` format based on photo timestamp

### Example: Save to Subdirectory

To process photos and save results to a `final` subdirectory:

```bash
# Create final/ subdir and process
python3 scripts/enhance.py ./photos/ ./photos/final/
python3 scripts/watermark.py ./photos/final/ ./photos/final/
```

Or in one line:
```bash
mkdir -p ./photos/final && python3 scripts/enhance.py ./photos/ ./photos/final/ && python3 scripts/watermark.py ./photos/final/ ./photos/final/
```

---

## Error Handling

- If EXIF data is missing, watermark falls back to file modification date (and reports the source)
- If system fonts are unavailable, a default built-in font is used
- Unsupported file formats are skipped with a warning
- All operations preserve original files; outputs use `_watermarked` / `_enhanced` suffix by default
