#!/usr/bin/env python3
"""供给侧内容验收：字段覆盖三态统计。

零依赖（仅标准库）。把"已完成"的声明变成可核对的三态数字：
  可用 / 有值但不可用 / 空

关键设计：三态必须分开统计。合并成"可用率"一个数字会失去说服力——
对方会质疑"我明明做了"，而无法指出"做了但没生效"的部分。

用法:
  python3 verify_supply.py --p-list produce.csv --scope scope.csv
  python3 verify_supply.py --p-list produce.csv --scope scope.csv --out report.csv

输入格式（CSV，首行表头）:
  produce.csv  生产清单，必需列 poi_id，其余为字段状态列
  scope.csv    服务名单，必需列 poi_id

字段状态列的取值约定（大小写不敏感）:
  空 / 空串 / 仅空格 / null / [] / 未审核 / 已过期 / 已下线  → 判"空"或"有值但不可用"
  其他任意非空值                                              → 判"可用"

也可用 --field 限定只核某几个字段。
"""

import argparse
import csv
import os
import sys

# 视为"内容不存在"的取值（PRD 通用规则 2：null/空串/仅空格/空数组都算空）
EMPTY_TOKENS = {"", "null", "none", "na", "n/a", "[]", "{}"}

# 视为"有值但不可用"的取值（PRD：未审核、已过期、已下线都算空）
UNAVAILABLE_TOKENS = {
    "未审核", "待审核", "待审", "审核中", "草稿",
    "已过期", "过期", "expired",
    "已下线", "下线", "offline", "下架",
    "未发布", "待发布", "unpublished",
}

STATE_OK = "可用"
STATE_UNAVAIL = "有值但不可用"
STATE_EMPTY = "空"


def classify(value):
    """把单个字段值归入三态之一。"""
    if value is None:
        return STATE_EMPTY
    v = str(value).strip()
    if v.lower() in EMPTY_TOKENS:
        return STATE_EMPTY
    if v in UNAVAILABLE_TOKENS or v.lower() in UNAVAILABLE_TOKENS:
        return STATE_UNAVAIL
    return STATE_OK


def read_csv(path):
    if not os.path.isfile(path):
        raise SystemExit(f"错误: 文件不存在 {path}")
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"错误: {path} 无数据行")
    if "poi_id" not in rows[0]:
        raise SystemExit(f"错误: {path} 缺少必需列 poi_id，实际列: {list(rows[0].keys())}")
    return rows


def main():
    p = argparse.ArgumentParser(description="供给侧内容验收：三态统计")
    p.add_argument("--p-list", required=True, help="生产清单 CSV（含 poi_id 与字段列）")
    p.add_argument("--scope", required=True, help="服务名单 CSV（含 poi_id）")
    p.add_argument("--field", nargs="+", help="只核这些字段（默认核除 poi_id 外全部）")
    p.add_argument("--out", help="输出逐 POI 缺口明细 CSV")
    p.add_argument("--min-rate", type=float, default=0.90,
                   help="可用率合格线，默认 0.90")
    args = p.parse_args()

    produce = read_csv(args.p_list)
    scope = read_csv(args.scope)

    scope_ids = [r["poi_id"].strip() for r in scope if r.get("poi_id", "").strip()]
    produce_map = {r["poi_id"].strip(): r for r in produce if r.get("poi_id", "").strip()}

    scope_set = set(scope_ids)
    produce_set = set(produce_map)

    print("=" * 62)
    print("关卡 1：名单对齐")
    print("=" * 62)
    missing = scope_set - produce_set          # 名单内但未生产 → 缺口
    extra = produce_set - scope_set            # 生产了但不在名单 → 浪费
    print(f"服务名单 POI 数: {len(scope_set)}")
    print(f"生产清单 POI 数: {len(produce_set)}")
    print(f"名单内未生产:   {len(missing)}" + ("  ← 缺口，必须补" if missing else "  ✓"))
    print(f"生产但不在名单: {len(extra)}" + ("  ← 口径未对齐" if extra else "  ✓"))
    if missing and len(missing) <= 20:
        print(f"  缺口 ID: {sorted(missing)}")
    elif missing:
        print(f"  缺口 ID（前 20）: {sorted(missing)[:20]} ...")

    # 待核字段
    sample = next(iter(produce_map.values()))
    all_cols = [c for c in sample.keys() if c != "poi_id"]
    fields = args.field if args.field else all_cols
    unknown = [f for f in fields if f not in all_cols]
    if unknown:
        raise SystemExit(f"错误: 以下字段不在生产清单中: {unknown}\n可用字段: {all_cols}")

    print("")
    print("=" * 62)
    print("关卡 3：字段级三态覆盖")
    print("=" * 62)
    print(f"分母统一为服务名单 POI 数 = {len(scope_set)}")
    print("")

    print(f"{'字段':<14}{'可用':>6}{'可用率':>8}{'有值不可用':>10}{'空':>6}")
    print("-" * 46)

    field_stats = {}
    gap_rows = []
    total_ok = total_unavail = total_empty = 0

    for f in fields:
        ok = unavail = empty = 0
        for pid in scope_ids:
            row = produce_map.get(pid)
            if row is None:
                empty += 1          # 未生产 → 记为空
                continue
            st = classify(row.get(f))
            if st == STATE_OK:
                ok += 1
            elif st == STATE_UNAVAIL:
                unavail += 1
            else:
                empty += 1
        n = len(scope_ids) or 1
        rate = ok / n
        field_stats[f] = (ok, unavail, empty, rate)
        total_ok += ok
        total_unavail += unavail
        total_empty += empty
        flag = "  ← 低于合格线" if rate < args.min_rate else ""
        print(f"{f:<14}{ok:>6}{rate:>7.1%}{unavail:>10}{empty:>6}{flag}")

    print("")
    print("=" * 62)
    print("三态汇总（所有被核字段合计）")
    print("=" * 62)
    grand = total_ok + total_unavail + total_empty
    if grand:
        print(f"可用:         {total_ok:>7}  {total_ok / grand:>7.1%}")
        print(f"有值但不可用: {total_unavail:>7}  {total_unavail / grand:>7.1%}  ← 做了但线上不显示")
        print(f"空:           {total_empty:>7}  {total_empty / grand:>7.1%}")
    print("")
    print("说明: '有值但不可用'占比越高，说明流程问题越大（通常是漏了人工复核")
    print("      或未做有效期管理）。这一项单独列出，才能向生产方说明问题在哪。")

    # 逐 POI 缺口明细
    if args.out:
        for pid in scope_ids:
            row = produce_map.get(pid)
            gaps = []
            if row is None:
                gaps = [f"{f}:未生产" for f in fields]
            else:
                for f in fields:
                    st = classify(row.get(f))
                    if st != STATE_OK:
                        gaps.append(f"{f}:{st}")
            if gaps:
                gap_rows.append({"poi_id": pid, "缺口": "; ".join(gaps)})
        with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["poi_id", "缺口"])
            w.writeheader()
            w.writerows(gap_rows)
        print("")
        print(f"缺口明细已写出: {args.out}（{len(gap_rows)} 个 POI 存在缺口）")

    # 启动判据
    print("")
    print("=" * 62)
    print("实验启动判据")
    print("=" * 62)
    if field_stats:
        avg = sum(s[3] for s in field_stats.values()) / len(field_stats)
        print(f"被核字段平均可用率: {avg:.1%}")
        if avg >= 0.90:
            print("→ 达到 90% 门槛，可启动留存实验，结论可归因。")
        elif avg >= 0.70:
            print("→ 未达 90%。建议先补到 90% 再启动实验，否则结论会被内容缺陷干扰。")
        else:
            print("→ 低于 70%。不建议启动实验，资源应优先投向内容补齐。")


if __name__ == "__main__":
    main()
