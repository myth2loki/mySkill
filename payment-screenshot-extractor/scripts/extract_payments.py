#!/usr/bin/env python3
"""
Extract transaction information from payment screenshots (WeChat/Alipay/etc.)
OCR + NLP parsing to extract: sequence number, payment time, payee, payer, amount, remarks
"""

import os
import sys
import json
import re
from pathlib import Path
from datetime import datetime

# Try to import required libraries
try:
    from PIL import Image
    import pytesseract
except ImportError as e:
    print(json.dumps({"error": f"Missing dependency: {e}"}))
    sys.exit(1)


def extract_text_from_image(image_path: str) -> str:
    """Extract text from a single image using Tesseract OCR."""
    try:
        img = Image.open(image_path)
        text = pytesseract.image_to_string(img, lang='chi_sim+eng')
        return text
    except Exception as e:
        return f"[OCR Error: {e}]"


def parse_wechat_payment(text: str, filename: str = "") -> dict:
    """
    Parse WeChat payment screenshot text to extract transaction fields.
    Expected fields: 序号, 付款时间, 收款单位, 付款单位, 金额, 备注
    """
    result = {
        "序号": "",
        "付款时间": "",
        "收款单位": "",
        "付款单位": "",
        "金额": "",
        "备注": "",
        "原始文本": text[:500],  # Keep first 500 chars for debugging
        "来源文件": filename
    }

    lines = text.split('\n')
    lines = [l.strip() for l in lines if l.strip()]

    # Try to extract amount - look for ¥ or 元 patterns
    amount_patterns = [
        r'[¥￥]?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)\s*元?',
        r'金额[：:]\s*[¥￥]?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)',
        r'付款[：:]\s*[¥￥]?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)',
    ]
    for pattern in amount_patterns:
        match = re.search(pattern, text)
        if match:
            result["金额"] = match.group(1)
            break

    # Try to extract time - common patterns in WeChat payments
    time_patterns = [
        r'(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日]?\s+\d{1,2}[时:]\d{1,2}[分]?(?:\d{1,2}[秒]?)?)',
        r'(\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2})',
        r'(\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2})',
        r'(\d{2}[-/]\d{2}\s+\d{2}:\d{2})',
    ]
    for pattern in time_patterns:
        match = re.search(pattern, text)
        if match:
            result["付款时间"] = match.group(1)
            break

    # Extract payee (收款方/收款单位) - look for keywords and nearby text
    payee_keywords = ['收款方', '收款单位', '收款人', '对方', '收款账户', '户名']
    for keyword in payee_keywords:
        idx = text.find(keyword)
        if idx != -1:
            # Get text after keyword
            segment = text[idx:idx+100]
            # Try to extract name/account
            name_match = re.search(r'[:：]\s*([^\s]{2,20})', segment)
            if name_match:
                result["收款单位"] = name_match.group(1).strip()
                break
            # Fallback: get next few characters
            next_chars = re.findall(r'[\u4e00-\u9fa5a-zA-Z0-9]{2,20}', segment[5:30])
            if next_chars:
                result["收款单位"] = next_chars[0]
                break

    # Extract payer (付款方) - similar approach
    payer_keywords = ['付款方', '付款单位', '付款人', '本人', '付款账户', '转账方']
    for keyword in payer_keywords:
        idx = text.find(keyword)
        if idx != -1:
            segment = text[idx:idx+100]
            name_match = re.search(r'[:：]\s*([^\s]{2,20})', segment)
            if name_match:
                result["付款单位"] = name_match.group(1).strip()
                break

    # Try to find WeChat ID or transaction ID as remarks
    trans_id_match = re.search(r'(?:交易号|订单号|单号)[：:\s]*([A-Z0-9]{8,32})', text)
    if trans_id_match:
        result["备注"] = f"交易号:{trans_id_match.group(1)}"

    # If payee still empty, try to find Chinese names in common positions
    if not result["收款单位"]:
        # Look for common payee patterns like "向XXX付款"
        transfer_match = re.search(r'向\s*([^\s]{2,15})\s*付', text)
        if transfer_match:
            result["收款单位"] = transfer_match.group(1)

    return result


def process_images_in_directory(image_dir: str) -> list:
    """Process all images in a directory and return extracted data."""
    supported_formats = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'}
    image_files = []

    for f in os.listdir(image_dir):
        ext = os.path.splitext(f.lower())[1]
        if ext in supported_formats:
            image_files.append(os.path.join(image_dir, f))

    image_files.sort()
    results = []

    for idx, img_path in enumerate(image_files, 1):
        filename = os.path.basename(img_path)
        print(f"Processing [{idx}/{len(image_files)}]: {filename}", file=sys.stderr)

        text = extract_text_from_image(img_path)
        parsed = parse_wechat_payment(text, filename)
        parsed["序号"] = str(idx)
        results.append(parsed)

    return results


def generate_excel(data: list, output_path: str):
    """Generate Excel file from extracted data."""
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    except ImportError:
        print(json.dumps({"error": "openpyxl not installed. Install with: pip install openpyxl"}))
        sys.exit(1)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "付款记录"

    # Headers
    headers = ["序号", "付款时间", "收款单位", "付款单位", "金额", "备注", "来源文件"]
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin_border

    # Data rows
    for row_idx, record in enumerate(data, 2):
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=record.get(header, ""))
            cell.border = thin_border
            cell.alignment = Alignment(vertical='center')

    # Auto-adjust column widths
    for col in ws.columns:
        max_length = 0
        col_letter = col[0].column_letter
        for cell in col:
            if cell.value:
                max_length = max(max_length, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = min(max_length + 2, 30)

    wb.save(output_path)
    return output_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python extract_payments.py <image_directory> [output_excel_path]")
        sys.exit(1)

    image_dir = sys.argv[1]
    output_excel = sys.argv[2] if len(sys.argv) > 2 else "payment_records.xlsx"

    if not os.path.isdir(image_dir):
        print(json.dumps({"error": f"Directory not found: {image_dir}"}))
        sys.exit(1)

    results = process_images_in_directory(image_dir)
    generate_excel(results, output_excel)

    # Output JSON summary
    print(json.dumps({
        "success": True,
        "total_records": len(results),
        "output_file": output_excel,
        "records": results
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()