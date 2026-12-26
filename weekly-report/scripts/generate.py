#!/usr/bin/env python3
"""
Weekly Report DOCX Generator
根据markdown格式的周报内容生成与模板一致的docx文件（4列表格结构）

Usage:
    python3 generate.py --input /path/to/draft.md --output /path/to/周报.docx
"""

import argparse
import re
import sys
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成周报docx文件")
    parser.add_argument("--input", "-i", required=True, help="输入的markdown文件路径")
    parser.add_argument("--output", "-o", required=True, help="输出的docx文件路径")
    return parser.parse_args()


def parse_markdown(content: str) -> dict:
    """
    解析markdown格式的周报内容

    支持多种输入格式：
    1. Markdown ## 标题格式（原有）
    2. **字段**: 值 格式（原有）
    3. Markdown表格格式 | 列1 | 列2 | 列3 | 列4 |（新增）
    4. 模板格式的文本行（原有）

    表格格式示例：
        | 姓名 | 王乾宇 | 周期 | 2026.4.9-2026.4.15 |
        | 本周工作 | 业务需求：... | | |
        | 问题与思考 | ... | | |
        | 下周计划 | ... | | |

    Returns:
        dict: 包含 date, name, period, work, thoughts, plans
    """
    result = {
        "date": "",
        "name": "",
        "period": "",
        "work": "",
        "thoughts": "",
        "plans": ""
    }

    # ========== 方法1: Markdown表格格式（新增，优先级最高）==========
    table_rows = re.findall(r'^\|(.+)\|$', content, re.MULTILINE)
    if table_rows and len(table_rows) >= 3:
        # 过滤掉分隔行（如 |---|---|---|---|）
        data_rows = []
        for row in table_rows:
            cells = [c.strip() for c in row.split('|')]
            if any(c.replace('-', '').strip() for c in cells):  # 不是纯分隔符行
                data_rows.append(cells)

        for cells in data_rows:
            # 需要至少2列
            if len(cells) >= 2:
                first_cell = cells[0].strip()
                second_cell = cells[1].strip() if len(cells) > 1 else ""

                if first_cell == "姓名":
                    result["name"] = second_cell
                    # 第4列是周期值，只保留最后的日期
                    if len(cells) >= 4:
                        period_raw = cells[3].strip()
                        # 提取 "2026.4.20-2026.4.26" 中的最后日期
                        if '-' in period_raw:
                            result["period"] = period_raw.split('-')[-1].strip()
                        else:
                            result["period"] = period_raw
                elif first_cell in ("本周工作", "工作内容", "工作"):
                    result["work"] = second_cell
                elif first_cell in ("问题与思考", "思考", "问题"):
                    result["thoughts"] = second_cell
                elif first_cell in ("下周计划", "计划", "下周"):
                    result["plans"] = second_cell

        # 如果通过表格提取到了姓名或工作内容，说明表格格式有效，直接返回
        if result["name"] or result["work"]:
            # 尝试从文件开头提取日期
            date_match = re.search(r'^(\d{4}\.\d{1,2}\.\d{1,2})', content, re.MULTILINE)
            if date_match:
                result["date"] = date_match.group(1)
            return result

    # ========== 方法2: 匹配 ## 标题格式（原有）==========
    pattern = r'^##\s*(.+?)\s*\n(.*?)(?=\n##\s|\Z)'
    matches = re.findall(pattern, content, re.MULTILINE | re.DOTALL)

    for title, text in matches:
        text = text.strip()
        if not text:
            continue
        if "日期" in title or "date" in title.lower():
            result["date"] = text
        elif "姓名" in title or "name" in title.lower():
            result["name"] = text
        elif "周期" in title or "period" in title.lower():
            result["period"] = text
        elif "工作" in title or "work" in title.lower():
            result["work"] = text
        elif "思考" in title or "thoughts" in title.lower() or "问题" in title:
            result["thoughts"] = text
        elif "计划" in title or "plans" in title.lower() or "下周" in title:
            result["plans"] = text

    # ========== 方法3: 匹配 **字段**: 值 格式（原有）==========
    if not result["date"]:
        m = re.search(r'\*\*日期\*\*[:\s]+(\S+)', content)
        if m:
            result["date"] = m.group(1)

    if not result["name"]:
        m = re.search(r'\*\*姓名\*\*[:\s]+(\S+)', content)
        if m:
            result["name"] = m.group(1)

    if not result["period"]:
        m = re.search(r'\*\*周期\*\*[:\s]+(\S+)', content)
        if m:
            result["period"] = m.group(1)

    # ========== 方法4: 模板格式的行（原有）==========
    if not result["date"]:
        m = re.search(r'^(\d{4}\.\d{1,2}\.\d{1,2})\s*$', content, re.MULTILINE)
        if m:
            result["date"] = m.group(1)

    if not result["name"]:
        m = re.search(r'姓名\s*\|\s*([^|]+)\s*\|\s*周期', content)
        if m:
            result["name"] = m.group(1).strip()

    if not result["period"]:
        m = re.search(r'周期\s*\|\s*([^|\n]+)', content)
        if m:
            result["period"] = m.group(1).strip()

    return result


def set_cell_rich_text(cell, text: str):
    """
    设置单元格富文本，支持 **标记** 渲染为粗体，保留换行（将<br>转换为多个段落）

    用法：
        set_cell_rich_text(cell, "**项目名称**\\n  - 背景：...")
    """
    # 统一换行符：将 <br> / <br/> / <br /> 替换为 \n
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)

    # 清除单元格现有内容
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.text = ""

    lines = text.split('\n')
    for i, line in enumerate(lines):
        # 获取该行的段落对象
        if i == 0:
            if cell.paragraphs:
                para = cell.paragraphs[0]
            else:
                para = cell.add_paragraph()
        else:
            para = cell.add_paragraph()

        # 解析 **xxx** 标记
        parts = re.split(r'(\*\*.*?\*\*)', line)
        for part in parts:
            if part.startswith('**') and part.endswith('**'):
                # 粗体内容：去掉 ** 后设置为粗体
                bold_text = part[2:-2]
                run = para.add_run(bold_text)
                run.bold = True
            elif part:
                run = para.add_run(part)


def generate_docx(data: dict, output_path: str):
    """
    生成与参考模板一致的4列表格docx文件

    表格结构：
    - 4行 x 4列
    - Row 1: 姓名 | 值 | 周期 | 值
    - Row 2: 本周工作 | 业务需求+技术需求内容 | (空) | (空)
    - Row 3: 问题与思考 | 思考内容 | (空) | (空)
    - Row 4: 下周计划 | 计划内容 | (空) | (空)
    """
    doc = Document()

    # 设置默认样式
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Arial'
    font.size = Pt(12)

    # 添加日期标题（在表格上方）
    if data.get("date"):
        date_para = doc.add_paragraph()
        date_run = date_para.add_run(data["date"])
        date_run.font.size = Pt(14)
        date_run.bold = True
        date_run.font.name = 'Arial'

    # 创建4列表格（4行4列）
    table = doc.add_table(rows=4, cols=4)
    table.style = 'Table Grid'

    # 设置表格列宽
    # 参考模板比例：标签列较窄，内容列较宽
    widths = [Cm(2.5), Cm(6), Cm(2), Cm(3)]
    for row in table.rows:
        for idx, width in enumerate(widths):
            row.cells[idx].width = width

    # Row 1: 姓名 | 值 | 周期 | 值
    row1 = table.rows[0]
    set_cell_rich_text(row1.cells[0], "姓名")
    set_cell_rich_text(row1.cells[1], data.get("name", ""))
    set_cell_rich_text(row1.cells[2], "周期")
    set_cell_rich_text(row1.cells[3], data.get("period", ""))

    # Row 2: 本周工作 | 内容(合并后3列) |
    row2 = table.rows[1]
    set_cell_rich_text(row2.cells[0], "本周工作")
    set_cell_rich_text(row2.cells[1], data.get("work", ""))
    row2.cells[1].merge(row2.cells[2])
    row2.cells[1].merge(row2.cells[3])

    # Row 3: 问题与思考 | 内容(合并后3列) |
    row3 = table.rows[2]
    set_cell_rich_text(row3.cells[0], "问题与思考")
    set_cell_rich_text(row3.cells[1], data.get("thoughts", ""))
    row3.cells[1].merge(row3.cells[2])
    row3.cells[1].merge(row3.cells[3])

    # Row 4: 下周计划 | 内容(合并后3列) |
    row4 = table.rows[3]
    set_cell_rich_text(row4.cells[0], "下周计划")
    set_cell_rich_text(row4.cells[1], data.get("plans", ""))
    row4.cells[1].merge(row4.cells[2])
    row4.cells[1].merge(row4.cells[3])

    # 保存文件
    doc.save(output_path)
    print(f"周报已生成: {output_path}")


def main():
    args = parse_args()

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"[错误] 无法读取输入文件: {e}", file=sys.stderr)
        sys.exit(1)

    data = parse_markdown(content)

    # 验证必要字段
    missing = []
    if not data["name"]:
        missing.append("姓名")
    if not data["period"]:
        missing.append("周期")

    if missing:
        print(f"[错误] 缺少必要字段: {', '.join(missing)}", file=sys.stderr)
        print("请确保markdown中包含 '## 姓名' 和 '## 周期' 部分", file=sys.stderr)
        sys.exit(1)

    generate_docx(data, args.output)


if __name__ == "__main__":
    main()
