#!/usr/bin/env python3
"""
Extract order date and consumption amount from receipt/payment screenshots,
then rename images to YYYY-MM-DD-amount.ext format.

Consumption amount = actual payment amount + stored-value card amount.
"""

import os
import sys
import re
import json
import shutil
from pathlib import Path
from typing import Optional

# Try to import required libraries
try:
    from PIL import Image
    import pytesseract
except ImportError as e:
    print(json.dumps({"error": f"Missing dependency: {e}. Install with: pip install pytesseract Pillow"}))
    sys.exit(1)


def extract_text_from_image(image_path: str) -> str:
    """Extract text from a single image using Tesseract OCR."""
    try:
        img = Image.open(image_path)
        # Use Chinese + English language support
        text = pytesseract.image_to_string(img, lang='chi_sim+eng')
        return text
    except Exception as e:
        return f"[OCR Error: {e}]"


def parse_date(text: str) -> Optional[str]:
    """
    Extract order date from OCR text.
    Supports both order screenshots (下单时间) and WeChat payment bills (支付时间).
    Priority: keywords -> fallback to global search.
    Returns YYYY-MM-DD string or None.
    """
    lines = text.split('\n')
    lines = [l.strip() for l in lines if l.strip()]

    # Priority 1: Look near date-related keywords
    date_keywords = ['下单时间', '订单时间', '创建时间', '支付时间', '时间', '日期', '订单日期']
    date_pattern = r'(\d{4})[\-/年](\d{1,2})[\-/月](\d{1,2})[日]?'

    for i, line in enumerate(lines):
        for kw in date_keywords:
            if kw in line:
                # Search current line and next 4 lines
                for j in range(i, min(i + 5, len(lines))):
                    match = re.search(date_pattern, lines[j])
                    if match:
                        year, month, day = match.groups()
                        return f"{year}-{int(month):02d}-{int(day):02d}"

    # Priority 2: Global search for any date pattern
    match = re.search(date_pattern, text)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"

    # Priority 3: OCR corruption fallback — extract YYYY?M?D from digit sequences
    # e.g. "202647498" -> "2026" + "4" + "9" ("8" is likely noise from "日")
    # Pattern: 2026 followed by 1-2 digits for month, then 1-2 digits for day
    corrupt_pattern = r'(202[5-9])(\d{1,2})(\d{1,2})'
    for m in re.finditer(corrupt_pattern, text):
        year, month, day = m.groups()
        month_int = int(month)
        day_int = int(day)
        if 1 <= month_int <= 12 and 1 <= day_int <= 31:
            return f"{year}-{month_int:02d}-{day_int:02d}"

    return None


def parse_amount(text: str) -> Optional[float]:
    """
    Extract consumption amount from OCR text.
    Formula: consumption = actual_amount + stored_value_amount
    Fallback: if total is 0, scan more keywords; if amount > 50, cap at 50.
    """
    lines = text.split('\n')
    lines = [l.strip() for l in lines if l.strip()]

    amount_pattern = r'[¥￥]\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)'
    # Fallback pattern: amounts without ¥ symbol but with decimal (looks like money)
    fallback_pattern = r'\b(\d{1,3}(?:,\d{3})*\.\d{2})\b|\b(\d+\.\d{2})\b'

    def find_amount_near_keywords(keywords, search_lines, start_idx):
        """Find amount near keywords. Try ¥ pattern first, then fallback to decimal-only."""
        for j in range(start_idx, min(start_idx + 4, len(search_lines))):
            # Priority 1: match with ¥ symbol
            match = re.search(amount_pattern, search_lines[j])
            if match:
                return float(match.group(1).replace(',', ''))
            # Priority 2: match decimal numbers (e.g. 50.00) near keywords
            match = re.search(fallback_pattern, search_lines[j])
            if match:
                val = match.group(1) or match.group(2)
                return float(val.replace(',', ''))
        return None

    actual_amount = 0.0
    stored_value = 0.0

    # --- Extract actual payment amount ---
    actual_keywords = ['实际金额', '实付金额', '支付金额', '应付金额', '实付', '合计']
    for i, line in enumerate(lines):
        if any(kw in line for kw in actual_keywords):
            found = find_amount_near_keywords(actual_keywords, lines, i)
            if found is not None:
                actual_amount = found
            break

    # --- Extract stored-value card amount ---
    stored_keywords = ['储值卡', '余额支付', '会员卡', '卡支付']
    for i, line in enumerate(lines):
        if any(kw in line for kw in stored_keywords):
            found = find_amount_near_keywords(stored_keywords, lines, i)
            if found is not None:
                stored_value = found
            break

    total = actual_amount + stored_value

    # --- Fallback 1: if total is 0, scan broader consumption keywords ---
    if total == 0:
        broad_keywords = ['消费金额', '消费', '金额', '共', '总计', '小计', '原价', '现价']
        for i, line in enumerate(lines):
            if any(kw in line for kw in broad_keywords):
                found = find_amount_near_keywords(broad_keywords, lines, i)
                if found is not None:
                    total = found
                    break

    # --- Fallback 2: WeChat payment bill: large negative amount like -47.60 ---
    if total == 0:
        # Match negative amounts (e.g. -47.60) — take absolute value
        negative_pattern = r'-\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?)'
        neg_matches = re.findall(negative_pattern, text)
        if neg_matches:
            total = abs(float(neg_matches[0].replace(',', '')))

    # --- Fallback 3: if still 0, use the largest amount in the image ---
    if total == 0:
        all_amounts = re.findall(amount_pattern, text)
        if all_amounts:
            total = max(float(a.replace(',', '')) for a in all_amounts)
        else:
            # Try fallback pattern (decimal-only amounts)
            fallback_amounts = re.findall(fallback_pattern, text)
            if fallback_amounts:
                # re.findall returns tuples for groups; extract non-None value
                fb_vals = []
                for fa in fallback_amounts:
                    val = fa[0] if fa[0] else fa[1]
                    fb_vals.append(float(val.replace(',', '')))
                if fb_vals:
                    total = max(fb_vals)
            if total == 0:
                return None

    # --- Cap: if amount > 50, use 50 ---
    if total > 50:
        total = 50

    # Return as integer if no decimal, otherwise 2 decimals
    if total == int(total):
        return int(total)
    return round(total, 2)


def generate_new_filename(date_str: str, amount, original_ext: str) -> str:
    """Generate new filename in format: YYYY-MM-DD-amount.ext"""
    return f"{date_str}-{amount}{original_ext.lower()}"


def get_unique_path(directory: str, filename: str) -> str:
    """If filename already exists, append _1, _2, etc."""
    base_path = os.path.join(directory, filename)
    if not os.path.exists(base_path):
        return base_path

    name, ext = os.path.splitext(filename)
    counter = 1
    while True:
        new_path = os.path.join(directory, f"{name}_{counter}{ext}")
        if not os.path.exists(new_path):
            return new_path
        counter += 1


def process_image(image_path: str, dry_run: bool = False) -> dict:
    """Process a single image: OCR, parse, and optionally rename."""
    result = {
        "source": image_path,
        "success": False,
        "new_name": None,
        "date": None,
        "amount": None,
        "error": None
    }

    # OCR
    text = extract_text_from_image(image_path)
    if text.startswith("[OCR Error"):
        result["error"] = text
        return result

    # Parse date
    date_str = parse_date(text)
    if not date_str:
        result["error"] = "Could not extract date from image"
        return result

    # Parse amount
    amount = parse_amount(text)
    if amount is None:
        result["error"] = "Could not extract amount from image"
        return result

    # Generate new filename
    original_ext = os.path.splitext(image_path)[1]
    new_filename = generate_new_filename(date_str, amount, original_ext)
    directory = os.path.dirname(os.path.abspath(image_path))
    new_path = get_unique_path(directory, new_filename)

    result["date"] = date_str
    result["amount"] = amount
    result["new_name"] = new_filename
    result["success"] = True

    if not dry_run:
        try:
            shutil.move(image_path, new_path)
            result["new_path"] = new_path
        except Exception as e:
            result["success"] = False
            result["error"] = f"Rename failed: {e}"

    return result


def process_directory(directory: str, dry_run: bool = False) -> list:
    """Process all images in a directory."""
    supported_formats = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'}
    image_files = []

    for f in os.listdir(directory):
        ext = os.path.splitext(f.lower())[1]
        if ext in supported_formats:
            image_files.append(os.path.join(directory, f))

    image_files.sort()
    results = []

    for idx, img_path in enumerate(image_files, 1):
        filename = os.path.basename(img_path)
        print(f"[{idx}/{len(image_files)}] Processing: {filename}", file=sys.stderr)
        result = process_image(img_path, dry_run=dry_run)
        results.append(result)

        if result["success"]:
            action = "Would rename" if dry_run else "Renamed"
            print(f"  {action}: {filename} -> {result['new_name']}", file=sys.stderr)
        else:
            print(f"  Failed: {result['error']}", file=sys.stderr)

    return results


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Rename receipt/payment screenshots to YYYY-MM-DD-amount.ext"
    )
    parser.add_argument("input_path", help="Path to image file or directory")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be renamed without actually doing it")
    args = parser.parse_args()

    input_path = os.path.abspath(args.input_path)

    if os.path.isfile(input_path):
        result = process_image(input_path, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif os.path.isdir(input_path):
        results = process_directory(input_path, dry_run=args.dry_run)
        # Summary
        success_count = sum(1 for r in results if r["success"])
        print(json.dumps({
            "success": True,
            "total": len(results),
            "renamed": success_count,
            "failed": len(results) - success_count,
            "details": results
        }, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"error": f"Path not found: {input_path}"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
