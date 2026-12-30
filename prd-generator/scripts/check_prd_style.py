#!/usr/bin/env python3
"""检查生成的 PRD 是否符合《新博主系统PRD》的版式规范。

用法:
    python3 check_prd_style.py <prd.md>

退出码: 0 = 全部通过(可能有警告), 1 = 有硬性不合规项。
规范来源: references/style-spec.md
"""

import argparse
import re
import sys
from pathlib import Path

# ---- 硬约束 ----------------------------------------------------------------

REQUIRED_H1 = [
    "## 1. 需求背景",
    "## 2. 目标及评估",
    "## 3. 工时评估",
    "## 4. 需求详情",
    "## 5. 交互设计",
    "## 6. 运营规划",
    "## 7. 埋点/监控（可选）",
    "## 8. 非功能性（可选）",
    "## 9 沟通记录",
]

# 二级标题: ### 4.1 功能概述  (数字.数字 后跟空格, 不带第二个点)
H2_RE = re.compile(r"^### (\d+)\.(\d+)(\.?) (.*)$")

# 签名表头: 每一组单元格必须出现在同一行表格里
SIGNATURE_HEADERS = [
    ("1 需求背景", ["现状/问题", "需求机会", "本系统响应"]),
    ("2 目标及评估", ["目标层级/指标", "基线", "目标", "测算与边界"]),
    ("4.1 功能概述", ["对象/概念", "定义与产品边界"]),
    ("4.2 角色与权限", ["能力", "PR", "组长"]),
    ("4.2 页面规则", ["页面规则", "说明"]),
    ("4.2 字段口径", ["信息组", "展示/来源/更新要求"]),
    ("4.2 认领", ["动作", "业务规则/数据变化"]),
    ("4.2 录入导入刷新", ["通道", "流程与要求"]),
    ("4.2 状态与批量", ["规则", "产品要求"]),
    ("4.2 黑名单与名单", ["功能", "要求"]),
    ("4.2 组长管理区", ["模块", "展示与动作"]),
    ("5.2 交互规则", ["场景", "入口/条件", "交互与结果", "异常/禁止"]),
    ("8 非功能性", ["要求", "验收原则"]),
    ("8 验收场景", ["编号", "场景与预期"]),
]

FORBIDDEN_CHARS = ["★", "⚠", "✅", "❌", "🚫", "➜", "【", "】", "「", "」", "⇒"]

FIGURE_RE = re.compile(r"^图([A-Za-z0-9]+)")


def check_required_h1(lines):
    issues = []
    pos = 0
    for want in REQUIRED_H1:
        found = None
        for i in range(pos, len(lines)):
            if lines[i].strip() == want:
                found = i
                break
        if found is None:
            issues.append(f"缺少或写错一级章节: {want}")
        else:
            pos = found + 1
    return issues


def check_h2_numbering(lines):
    issues = []
    for i, line in enumerate(lines, 1):
        m = H2_RE.match(line)
        if m and m.group(3) == ".":
            issues.append(
                f"第 {i} 行二级标题多了尾点: {line.strip()!r} (应为 '{m.group(1)}.{m.group(2)} {m.group(4)}')"
            )
        if line.startswith("#### ") and re.match(r"^#### \d", line):
            issues.append(f"第 {i} 行三级标题不应带编号: {line.strip()!r}")
    return issues


def check_signature_headers(lines):
    issues = []
    rows = []
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            rows.append((i, cells))
    for name, want in SIGNATURE_HEADERS:
        hit = any(all(w in cells for w in want) for _, cells in rows)
        if not hit:
            issues.append(f"缺少签名表头 [{name}]: {' | '.join(want)}")
    return issues


def check_forbidden_chars(lines):
    issues = []
    for i, line in enumerate(lines, 1):
        for ch in FORBIDDEN_CHARS:
            if ch in line:
                issues.append(f"第 {i} 行出现禁用符号 {ch!r}: {line.strip()[:60]}")
    return issues


def mask_comments(lines):
    """把 HTML 注释内容替换成空格, 保持行号不变。注释是写作提示, 不属于输出。"""
    masked = []
    in_comment = False
    for line in lines:
        out = []
        i = 0
        while i < len(line):
            if in_comment:
                end = line.find("-->", i)
                if end == -1:
                    out.append(" " * (len(line) - i))
                    i = len(line)
                else:
                    out.append(" " * (end + 3 - i))
                    i = end + 3
                    in_comment = False
            else:
                start = line.find("<!--", i)
                if start == -1:
                    out.append(line[i:])
                    i = len(line)
                else:
                    out.append(line[i:start])
                    i = start
                    in_comment = True
        masked.append("".join(out))
    return masked


def check_figures(lines):
    issues = []
    for i, line in enumerate(lines, 1):
        stripped = line.strip().lstrip("#").strip()
        if FIGURE_RE.match(stripped) and "｜" not in stripped:
            issues.append(f"第 {i} 行图注未使用全角竖线 ｜: {stripped[:60]}")
    return issues


def check_at_sequence(text):
    issues = []
    nums = []
    for m in re.finditer(r"AT(\d+)", text):
        n = int(m.group(1))
        if not nums or nums[-1] != n:
            nums.append(n)
    if not nums:
        return ["未找到任何 AT 编号的验收场景"]
    if nums[0] != 1:
        issues.append(f"验收场景编号未从 AT01 开始: 首个为 AT{nums[0]:02d}")
    for prev, cur in zip(nums, nums[1:]):
        if cur != prev + 1:
            issues.append(f"AT 编号不连续: AT{prev:02d} 之后是 AT{cur:02d}")
    return issues


def check_tail_sections(lines):
    issues = []
    heads = [l.strip() for l in lines if l.startswith("#")]
    if not any("待确认" in h for h in heads):
        issues.append("文末缺少「待确认清单」章节")
    if not any(("变更" in h and "清单" in h) for h in heads):
        issues.append("文末缺少「相对现状的变更/失效清单」章节")
    return issues


def check_warnings(lines):
    warns = []
    for i, line in enumerate(lines, 1):
        if '"' in line and not line.strip().startswith("|"):
            warns.append(f"第 {i} 行使用了半角双引号，中文引用应使用 “”: {line.strip()[:60]}")
    return warns


def main():
    ap = argparse.ArgumentParser(description="检查 PRD 是否符合版式规范")
    ap.add_argument("path", help="待检查的 PRD Markdown 文件")
    args = ap.parse_args()

    p = Path(args.path)
    if not p.is_file():
        print(f"[ERROR] 文件不存在: {p}")
        return 1

    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    visible = mask_comments(lines)

    groups = [
        ("章节标题", check_required_h1(lines)),
        ("标题编号", check_h2_numbering(lines)),
        ("签名表头", check_signature_headers(lines)),
        ("禁用符号", check_forbidden_chars(visible)),
        ("图注格式", check_figures(lines)),
        ("验收编号", check_at_sequence(text)),
        ("文末清单", check_tail_sections(lines)),
    ]
    warns = check_warnings(visible)

    total = 0
    print(f"检查文件: {p}")
    print("=" * 60)
    for name, issues in groups:
        if issues:
            total += len(issues)
            print(f"[FAIL] {name}")
            for it in issues:
                print(f"       - {it}")
        else:
            print(f"[PASS] {name}")
    if warns:
        print("[WARN] 引号风格")
        for w in warns:
            print(f"       - {w}")
    print("=" * 60)

    if total:
        print(f"结果: 不通过, 共 {total} 处硬性不合规")
        return 1
    print(f"结果: 通过{' (含 %d 条警告)' % len(warns) if warns else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
