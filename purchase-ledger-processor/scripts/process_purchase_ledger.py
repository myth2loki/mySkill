#!/usr/bin/env python3
"""
采购台账处理器 v2 - 基于每个Sheet精确列映射，增加采购方列
"""
import pandas as pd
from datetime import datetime
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import sys

# ============================================================
# Sheet 配置：每个 sheet 的列映射 + 采购方
# 每个 src_col 是该 sheet 中的实际列名
# ============================================================
SHEET_CONFIG = [
    {
        'name_match': '美康线上订单',
        'supplier': '美康',
        'date_col': '交货日期',
        'mapping': {
            '交货日期': '交货日期', '订单编号': '订单编号', '物料编号': '物料编号',
            '品名': '品名', '规格': '规格',
            '订单数量': '订单数量', '发货数量': '发货数量', '单价': '单价', '备注': '备注',
        },
    },
    {
        'name_match': '利德曼',
        'supplier': '利德曼',
        'date_col': '创建时间',
        'mapping': {
            '交货日期': '创建时间', '订单编号': '订单编号', '物料编号': '物料编号',
            '品名': '物料名称', '规格': '规格',
            '订单数量': '数量', '单价': '合约单价', '备注': '明细备注',
        },
    },
    {
        'name_match': '上药',
        'supplier': '上药',
        'date_col': '交货单创建日期',
        'mapping': {
            '交货日期': '交货单创建日期', '订单编号': '参考凭证', '物料编号': '物料',
            '品名': '中文物料描述', '规格': '规格/型号',
            '订单数量': '交货数量', '单价': '含税单价', '备注': '订单备注',
        },
    },
    {
        'name_match': '元和丰',
        'supplier': '元和丰',
        'date_col': '开票日期',
        'mapping': {
            '交货日期': '开票日期', '订单编号': '订单编号', '物料编号': '货号',
            '品名': '注册证名称/客户对账项目名称', '规格': '规格',
            '订单数量': '数量', '单价': '单价', '备注': '',
        },
    },
]

# 要跳过的辅助Sheet（透视表等）
SKIP_SHEETS = ['透视图', 'Sheet1', '发货单', '采购流程']

STANDARD_COLS = ['交货日期', '订单编号', '物料编号', '品名', '规格',
                 '订单数量', '发货数量', '单价', '备注', '采购方']


TEXT_FORMAT_COLS = ['订单编号', '物料编号']


def find_config(sheet_name: str):
    """按sheet名称查找配置"""
    for skip in SKIP_SHEETS:
        if skip in sheet_name:
            return None
    for cfg in SHEET_CONFIG:
        if cfg['name_match'] in sheet_name:
            return cfg
    return None


def safe_val(row, col):
    """安全获取单元格值"""
    if not col or col not in row.index:
        return ''
    v = row[col]
    return '' if pd.isna(v) else v


def format_excel(fp):
    wb = load_workbook(fp)
    ws = wb.active
    hf = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    hf2 = Font(bold=True, color="FFFFFF", name="Arial", size=11)
    ha = Alignment(horizontal="center", vertical="center", wrap_text=True)
    tb = Border(left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin'))
    
    # 找到需要文本格式的列
    headers = {ws.cell(row=1, column=c).value: c for c in range(1, ws.max_column + 1)}
    text_cols = [headers.get(h, 0) for h in TEXT_FORMAT_COLS if h in headers]
    
    for c in ws[1]:
        c.fill, c.font, c.alignment, c.border = hf, hf2, ha, tb
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for c in row:
            c.border, c.alignment = tb, ha
            if c.column in text_cols:
                c.number_format = '@'
                if isinstance(c.value, (int, float)):
                    c.value = str(int(c.value))
    for ci in range(1, ws.max_column + 1):
        cl = get_column_letter(ci)
        ml = max((len(str(c.value or '')) for c in ws[cl]), default=0)
        ws.column_dimensions[cl].width = min(ml + 4, 50)
    ws.freeze_panes = 'A2'
    wb.save(fp)


def process_ledger(input_file, start_date, end_date, output_file):
    all_sheets = pd.read_excel(input_file, sheet_name=None)
    result_data = []

    for sheet_name, df in all_sheets.items():
        cfg = find_config(sheet_name)
        if not cfg:
            continue
        supplier, date_col, mapping = cfg['supplier'], cfg['date_col'], cfg['mapping']
        if date_col not in df.columns:
            continue

        for _, row in df.iterrows():
            try:
                dv = pd.to_datetime(safe_val(row, date_col))
                if pd.isna(dv) or not (start_date <= dv <= end_date):
                    continue
            except:
                continue

            r = {}
            for std, src in mapping.items():
                r[std] = safe_val(row, src)
            r['采购方'] = supplier
            # 补缺字段
            for col in ['发货数量', '物料编号']:
                if col not in r:
                    r[col] = ''
            result_data.append(r)

    df = pd.DataFrame(result_data)
    # 补齐列
    for col in STANDARD_COLS:
        if col not in df.columns:
            df[col] = ''

    orig = len(df)
    dedup_cols = [c for c in STANDARD_COLS if c != '备注']
    df = df.drop_duplicates(subset=dedup_cols)

    # 日期排序
    df['__date__'] = pd.to_datetime(df['交货日期'], errors='coerce')
    df = df.sort_values('__date__').drop(columns=['__date__'])
    df['交货日期'] = pd.to_datetime(df['交货日期'], errors='coerce').dt.strftime('%Y-%m-%d')

    df = df[STANDARD_COLS]
    
    # ★ 关键修复：将编号列强制转为字符串，防止pandas写入Excel时存为数字
    # 如果不转，Excel会自动将长数字显示为科学计数法（如 1.00E+09）
    for col in ['订单编号', '物料编号']:
        if col in df.columns:
            df[col] = df[col].apply(
                lambda x: str(int(x)) if isinstance(x, (int, float)) and not pd.isna(x)
                          else str(x) if pd.notna(x)
                          else ''
            )

    df.to_excel(output_file, index=False)
    format_excel(output_file)

    stats = {
        'file': output_file,
        'total': len(df),
        'dedup_removed': orig - len(df),
        'suppliers': df['采购方'].value_counts().to_dict(),
    }
    if '交货日期' in df.columns:
        valid = df['交货日期'].dropna()
        if len(valid) > 0:
            stats['date_range'] = f"{valid.iloc[0]} 至 {valid.iloc[-1]}"
    return stats


if __name__ == '__main__':
    if len(sys.argv) >= 2:
        fp = sys.argv[1]
        sd = datetime.strptime(sys.argv[2], '%Y-%m-%d') if len(sys.argv) > 2 else datetime(2026, 1, 1)
        ed = datetime.strptime(sys.argv[3], '%Y-%m-%d') if len(sys.argv) > 3 else datetime(2026, 4, 30)
        out = sys.argv[4] if len(sys.argv) > 4 else '采购合同台账.xlsx'
        r = process_ledger(fp, sd, ed, out)
        print(f"完成! 记录: {r['total']}, 去重: {r['dedup_removed']}, 日期: {r.get('date_range','N/A')}")
        print(f"采购方分布: {r['suppliers']}")
