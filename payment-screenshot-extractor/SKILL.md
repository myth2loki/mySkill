---
name: payment-screenshot-extractor
description: This skill should be used when the user wants to extract transaction/payment information from images (screenshots of WeChat payments, Alipay transfers, bank payment records, etc.) and generate an Excel spreadsheet. It handles Chinese payment screenshots containing fields like sequence number (序号), payment time (付款时间), payee (收款单位), payer (付款单位), amount (金额), and remarks (备注). Triggered by requests like "extract payment info from images", "generate Excel from payment screenshots", "从付款截图提取信息", "扫描图片生成付款记录表".
---

# Payment Screenshot Extractor

## Overview

This skill extracts structured transaction information from payment screenshot images (WeChat, Alipay, bank transfers, etc.) using OCR and NLP parsing, outputting results to a formatted Excel spreadsheet.

## When to Use This Skill

- User provides a directory containing payment screenshot images
- User wants to extract: 序号, 付款时间, 收款单位, 付款单位, 金额, 备注
- User wants to generate an Excel table from the extracted data
- Requests involving "付款截图", "微信付款", "支付宝转账", "交易记录提取"

## Workflow

### Step 1: Verify Environment

Ensure the following dependencies are available:
- `tesseract` (OCR engine) - Install via: `brew install tesseract` (macOS)
- `pytesseract` and `Pillow` (Python OCR bindings) - `pip install pytesseract Pillow`
- `openpyxl` (Excel generation) - `pip install openpyxl`

### Step 2: Locate Images

Identify the directory containing payment screenshots. Supported formats: `.png`, `.jpg`, `.jpeg`, `.gif`, `.bmp`, `.webp`.

### Step 3: Run Extraction Script

Execute the bundled extraction script:

```bash
python3 ~/.workbuddy/skills/payment-screenshot-extractor/scripts/extract_payments.py <image_directory> [output_excel_path]
```

Example:
```bash
python3 ~/.workbuddy/skills/payment-screenshot-extractor/scripts/extract_payments.py "/Volumes/extended/download/三月付款截图" "三月付款记录.xlsx"
```

### Step 4: Review and Validate

The script will:
1. OCR each image using Tesseract (with Chinese + English language support)
2. Parse extracted text to identify transaction fields
3. Generate an Excel file with columns: 序号, 付款时间, 收款单位, 付款单位, 金额, 备注, 来源文件

### Step 5: Manual Correction

OCR accuracy is typically 85-95% depending on image quality. Review the output Excel and correct any misread fields manually if needed.

## Extraction Script Details

**Script location**: `~/.workbuddy/skills/payment-screenshot-extractor/scripts/extract_payments.py`

### Key Functions

- `extract_text_from_image(image_path)` - Runs Tesseract OCR on a single image
- `parse_wechat_payment(text, filename)` - Parses OCR text into structured fields using regex patterns
- `process_images_in_directory(image_dir)` - Batch processes all images in a directory
- `generate_excel(data, output_path)` - Creates formatted Excel output with styled headers and auto-adjusted columns

### Parsing Patterns

The script recognizes common patterns in Chinese payment screenshots:

| Field | Recognition Method |
|-------|-------------------|
| 金额 | Regex for ¥/元 currency patterns, e.g., `¥1,234.56` or `金额：1234.56` |
| 付款时间 | Date/time regex: `YYYY-MM-DD HH:MM:SS` or `YYYY/MM/DD HH:MM` |
| 收款单位 | Keywords: 收款方, 收款单位, 收款人, 对方; or "向XXX付款" pattern |
| 付款单位 | Keywords: 付款方, 付款单位, 付款人; or transaction ID extraction |
| 备注 | Transaction ID/order number patterns |

## Output Format

Excel file with:
- Sheet name: "付款记录"
- Styled header row (blue background, white bold text)
- Bordered cells with vertical alignment
- Auto-fitted column widths (max 30 characters)
- Sorted by source filename

## Tips for Best Results

1. **Image quality**: Use clear, well-lit screenshots with minimal blur
2. **Language**: Ensure tesseract has Chinese language data (`tesseract --list-langs` shows `chi_sim`)
3. **Mixed formats**: For non-WeChat payments (Alipay, bank), the regex patterns may need adjustment based on actual screenshot layout
4. **Low accuracy**: If OCR quality is poor, try pre-processing images (contrast enhancement, deskewing) before extraction