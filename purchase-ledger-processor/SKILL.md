---
name: "purchase-ledger-processor"
description: "This skill should be used when the user wants to summarize purchase ledger data from Excel files, filter by date range, consolidate data from multiple sheets, and generate a formatted Excel output with purchaser information. Triggers: 采购台账, 采购明细汇总, 生成采购合同台账, 从Excel提取采购数据, 采购数据整理."
agent_created: true
---

# Purchase Ledger Processor

This skill processes purchase ledger Excel files from multiple suppliers, consolidates data with a purchaser information column, and generates formatted output.

## Purpose

- Read purchase ledger Excel files with multiple sheets (one per supplier)
- Filter records by date range
- Add a "采购方" (Purchaser) column based on sheet name
- Use **per-sheet precise column mapping** instead of generic column guessing
- Skip auxiliary sheets (透视图, Sheet1, **发货单**, 付款申请等)
- Generate a clean, formatted Excel output

## Data Sources & Precise Column Mapping

Each sheet has its own exact column mapping. The script (`scripts/process_purchase_ledger.py`) uses these configurations:

### 美康线上订单 (采购方: 美康)
| 标准字段 | 源字段 |
|---------|--------|
| 交货日期 | 交货日期 |
| 订单编号 | 订单编号 |
| 物料编号 | 物料编号 |
| 品名 | 品名 |
| 规格 | 规格 |
| 订单数量 | 订单数量 |
| 发货数量 | 发货数量 |
| 单价 | 单价 |
| 备注 | 备注 |

### 利德曼线上订单 (采购方: 利德曼)
| 标准字段 | 源字段 |
|---------|--------|
| 交货日期 | 创建时间 |
| 订单编号 | 订单编号 |
| 物料编号 | 物料编号 |
| 品名 | 物料名称 |
| 规格 | 规格 |
| 订单数量 | 数量 |
| 单价 | 合约单价 |
| 备注 | 明细备注 |

### 上药线上订单 (采购方: 上药)
| 标准字段 | 源字段 |
|---------|--------|
| 交货日期 | 交货单创建日期 |
| 订单编号 | 参考凭证 |
| 物料编号 | 物料 |
| 品名 | 中文物料描述 |
| 规格 | 规格/型号 |
| 订单数量 | 交货数量 |
| 单价 | 含税单价 |
| 备注 | 订单备注 |

### 元和丰线下订单 (采购方: 元和丰)
| 标准字段 | 源字段 |
|---------|--------|
| 交货日期 | 开票日期 |
| 订单编号 | 订单编号 |
| 物料编号 | 货号 |
| 品名 | 注册证名称/客户对账项目名称 |
| 规格 | 规格 |
| 订单数量 | 数量 |
| 单价 | 单价 |

### 4月采购流程跟踪表 (采购方: 内部采购)
| 标准字段 | 源字段 |
|---------|--------|
| 交货日期 | 申请日期 |
| 订单编号 | 采购单号 |
| 品名 | 试剂名称 |
| 规格 | 规格型号 |
| 订单数量 | 采购数量 |
| 单价 | 采购单价 |
| 备注 | 备注 |

## Processing Steps

1. **Read all sheets** from the input Excel file
2. **Match sheet name** to predefined config (美康/利德曼/上药/元和丰/采购流程)
3. **Skip auxiliary sheets** (透视图, Sheet1, 发货单, 付款申请)
4. **Filter by date range** using the configured date column
5. **Map columns** using the per-sheet precise mapping
6. **Add 采购方 column** with the supplier name
7. **Deduplicate** (excluding 备注 column to keep context)
8. **Sort by 交货日期**
9. **Save + format** (blue header, borders, auto-width, frozen first row)

## Script Usage

```bash
python scripts/process_purchase_ledger.py <输入文件> [开始日期] [结束日期] [输出文件名]
```

Defaults:
- 开始日期: 2026-01-01
- 结束日期: 2026-04-30
- 输出文件名: 采购合同台账.xlsx
