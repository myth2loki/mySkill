---
name: receipt-renamer
description: This skill should be used when the user wants to rename receipt, payment, or order screenshots based on the order date and consumption amount extracted via OCR. It reads images (WeChat mini-program orders, payment screenshots, food delivery receipts, etc.), extracts the order date and amount, and renames the file to YYYY-MM-DD-amount.ext format. Triggered by requests like "rename receipt images", "按日期金额重命名截图", "订单截图改名", "把付款截图按金额改名", "rename payment screenshots by date".
---

# Receipt Renamer

Rename receipt, order, and payment screenshots to `YYYY-MM-DD-amount.ext` using OCR extraction.

## Overview

This skill extracts structured information from Chinese receipt/payment screenshots:
- **Order date** (from fields like 下单时间, 订单时间)
- **Consumption amount** (calculated as: actual payment + stored-value card amount)

Then renames the image file accordingly.

## When to Use This Skill

- User provides receipt/order/payment screenshots that need renaming
- User wants to organize images by date and amount
- Requests involving "重命名收据", "订单截图改名", "按金额改名", "按日期整理截图"

## Dependencies

Ensure the following are installed:
- `tesseract` (OCR engine) - `brew install tesseract` (macOS)
- `pytesseract` and `Pillow` - `pip install pytesseract Pillow`

Verify Chinese language support:
```bash
tesseract --list-langs | grep chi_sim
```

## Usage

### Single Image

```bash
python3 ~/.workbuddy/skills/receipt-renamer/scripts/rename_receipt.py <image_path>
```

Example:
```bash
python3 ~/.workbuddy/skills/receipt-renamer/scripts/rename_receipt.py ~/Downloads/order_screenshot.jpg
# Output: 2026-03-09-48.jpg
```

### Batch Directory

```bash
python3 ~/.workbuddy/skills/receipt-renamer/scripts/rename_receipt.py <directory_path>
```

Example:
```bash
python3 ~/.workbuddy/skills/receipt-renamer/scripts/rename_receipt.py ~/Downloads/receipts/
# Renames all supported images in the folder
```

### Dry Run (Preview Only)

To see what would be renamed without actually doing it:

```bash
python3 ~/.workbuddy/skills/receipt-renamer/scripts/rename_receipt.py ~/Downloads/receipts/ --dry-run
```

## How Amount Calculation Works

Consumption amount is calculated as:
```
消费金额 = 实际金额 + 储值卡金额
```

- **Actual amount** (实际金额 / 实付金额 / 支付金额): The final cash/online payment shown on the receipt
- **Stored-value amount** (储值卡 / 余额支付 / 会员卡): Amount paid via prepaid card or membership balance

If neither field is detected, the skill falls back to the **largest amount** found in the image.

## Supported Image Formats

`.png`, `.jpg`, `.jpeg`, `.gif`, `.bmp`, `.webp`

## Output Format

- Filename: `YYYY-MM-DD-amount.ext`
- Examples:
  - `2026-03-09-48.jpg` (order from 2026-03-09, amount ¥48)
  - `2026-03-09-125.50.jpg` (order from 2026-03-09, amount ¥125.50)

## Conflict Handling

If the target filename already exists in the same directory, a numeric suffix is appended:
- `2026-03-09-48.jpg`
- `2026-03-09-48_1.jpg`
- `2026-03-09-48_2.jpg`

## Tips for Best Results

1. **Image quality**: Clear, well-lit screenshots improve OCR accuracy
2. **Chinese language**: Ensure `chi_sim` Tesseract language pack is installed
3. **Low accuracy**: If OCR fails, try cropping to the area containing 下单时间 and 金额
4. **Complex receipts**: For receipts with unusual layouts, amounts may need manual verification
