#!/usr/bin/env python3
"""
银行汇款信息提取脚本 v2
从PDF扫描件中提取汇款信息并生成Excel表格
优化中文OCR识别
"""

import os
import re
import json
import warnings
warnings.filterwarnings('ignore')

from pdf2image import convert_from_path
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter


def preprocess_for_ocr(img, dpi=300):
    """
    图像预处理，提高OCR识别率
    使用更高DPI和图像增强
    """
    # 调整图像大小 (DPI缩放)
    if dpi != 72:
        scale = dpi / 72
        new_size = (int(img.width * scale), int(img.height * scale))
        img = img.resize(new_size, Image.LANCZOS)

    # 转为灰度图
    gray = img.convert('L')

    # 去噪
    denoised = gray.filter(ImageFilter.MedianFilter(size=3))

    # 增强对比度
    enhancer = ImageEnhance.Contrast(denoised)
    enhanced = enhancer.enhance(1.8)

    # 锐化
    sharpness = ImageEnhance.Sharpness(enhanced)
    sharpened = sharpness.enhance(2.0)

    # 二值化处理 (自适应)
    binary = sharpened.point(lambda x: 0 if x < 128 else 255, 'L')

    return binary


def ocr_page(img, dpi=300, lang='chi_sim+eng'):
    """
    对单个图像进行OCR识别
    使用高DPI和多种配置取最优结果
    """
    # 预处理图像
    processed = preprocess_for_ocr(img, dpi=dpi)

    # 尝试多种PSM配置
    configs = [
        '--psm 6 --oem 3',    # 假设统一文本块
        '--psm 4 --oem 3',    # 假设单列文本
        '--psm 11 --oem 3',   # 稀疏文本
        '--psm 3 --oem 3',    # 自动分页
    ]

    best_text = ''
    best_lines = 0

    for config in configs:
        try:
            text = pytesseract.image_to_string(processed, lang=lang, config=config)
            # 统计有效行数
            lines = [l for l in text.split('\n') if len(l.strip()) > 3]
            if len(lines) > best_lines:
                best_lines = len(lines)
                best_text = text
        except Exception as e:
            continue

    return best_text if best_text else pytesseract.image_to_string(processed, lang=lang)


def parse_remittance_text(text, page_num):
    """
    解析OCR文本，提取汇款信息
    返回格式: {序号, 付款时间, 收款单位, 付款单位, 金额, 备注}
    """
    result = {
        '序号': page_num,
        '付款时间': '',
        '收款单位': '',
        '付款单位': '',
        '金额': '',
        '备注': ''
    }

    lines = text.split('\n')
    lines = [l.strip() for l in lines if l.strip()]

    # 提取付款时间 (格式: YYYY-MM-DD HH:MM:SS)
    time_pattern = r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})'
    for line in lines:
        match = re.search(time_pattern, line)
        if match:
            result['付款时间'] = match.group(1)
            break

    if not result['付款时间']:
        for line in lines:
            if '2026-' in line or '2025-' in line:
                date_match = re.search(r'(20\d{2}-\d{2}-\d{2}[^\d]*\d{2}:\d{2}:\d{2})', line)
                if date_match:
                    result['付款时间'] = date_match.group(1)[:19]
                    break

    # 提取金额 - 优先查找 NS/RY 格式
    amount_found = False
    for line in lines:
        # NS 或 RY 后面跟金额
        match = re.search(r'[NR]S\s*([\d,]+\.?\d*)', line, re.IGNORECASE)
        if match:
            amount = match.group(1).replace(',', '')
            try:
                val = float(amount)
                if val > 0:
                    result['金额'] = amount
                    amount_found = True
                    break
            except:
                pass

    # 如果没找到，尝试其他金额格式
    if not amount_found:
        amount_patterns = [
            r'[¥$]\s*([\d,]+\.?\d*)',
            r'([\d,]+\.\d{2})',
        ]
        for line in lines:
            for pattern in amount_patterns:
                match = re.search(pattern, line)
                if match:
                    amount = match.group(1).replace(',', '')
                    try:
                        val = float(amount)
                        if val > 100:  # 有效金额阈值
                            result['金额'] = amount
                            amount_found = True
                            break
                    except:
                        pass
            if amount_found:
                break

    # 提取AGS号
    ags_match = re.search(r'AGS[:\s]*(\d+)', text, re.IGNORECASE)
    if ags_match:
        result['备注'] = f"AGS:{ags_match.group(1)}"

    # 提取账号 (可能是收款单位信息)
    account_match = re.search(r'(\d{16,19})', text)
    if account_match:
        if result['备注']:
            result['备注'] += f", 账号:{account_match.group(1)}"
        else:
            result['备注'] = f"账号:{account_match.group(1)}"

    # 尝试提取银行名称作为付款单位
    for line in lines[:5]:
        upper = line.upper()
        if 'AGRICULTURAL' in upper and 'BANK' in upper:
            result['付款单位'] = '中国农业银行'
            break
        elif 'MINSHENG' in upper:
            result['付款单位'] = '中国民生银行'
            break
        elif 'POSTAL' in upper or '邮政' in line:
            result['付款单位'] = '中国邮政储蓄银行'
            break

    return result


def extract_from_pdf(pdf_path, dpi=300):
    """从PDF提取所有汇款信息"""
    print(f"正在处理: {pdf_path}")
    print(f"使用DPI: {dpi}")

    images = convert_from_path(pdf_path, dpi=dpi)
    print(f"共 {len(images)} 页")

    all_records = []
    for i, img in enumerate(images):
        print(f"正在 OCR 第 {i+1} 页...")
        text = ocr_page(img, dpi=dpi)
        record = parse_remittance_text(text, i + 1)
        all_records.append(record)
        print(f"  -> 金额: {record['金额']}, 时间: {record['付款时间']}")

    return all_records


def create_excel(records, output_path):
    """创建Excel文件"""
    wb = Workbook()
    ws = wb.active
    ws.title = "汇款信息"

    headers = ['序号', '付款时间', '收款单位', '付款单位', '金额', '备注']
    header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_alignment = Alignment(horizontal='center', vertical='center')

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
        cell.alignment = header_alignment
        cell.border = thin_border

    data_alignment = Alignment(horizontal='left', vertical='center')
    for row_idx, record in enumerate(records, 2):
        for col_idx, header in enumerate(headers, 1):
            value = record.get(header, '')
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.alignment = data_alignment
            cell.border = thin_border

    column_widths = [8, 22, 35, 35, 15, 30]
    for i, width in enumerate(column_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.row_dimensions[1].height = 25
    for row in range(2, len(records) + 2):
        ws.row_dimensions[row].height = 20

    wb.save(output_path)
    print(f"Excel文件已保存: {output_path}")


def main(pdf_path, output_excel_path=None):
    """主函数"""
    if not os.path.exists(pdf_path):
        print(f"错误: 文件不存在 {pdf_path}")
        return

    if output_excel_path is None:
        output_excel_path = pdf_path.replace('.pdf', '_汇款信息.xlsx')

    records = extract_from_pdf(pdf_path)
    create_excel(records, output_excel_path)

    json_path = output_excel_path.replace('.xlsx', '.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(f"JSON备份已保存: {json_path}")

    return records


if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print("用法: python extract_remittance.py <pdf文件路径> [输出Excel路径]")
        sys.exit(1)

    pdf_file = sys.argv[1]
    excel_file = sys.argv[2] if len(sys.argv) > 2 else None
    main(pdf_file, excel_file)