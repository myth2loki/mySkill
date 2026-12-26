#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复盘画布·逐问引导器（grill-me 式）。

一次只问一格；问之前先摆出一个"可能的样子"，让用户确认或改，而不是对着空白发愁。
答得太虚就追问同一格，不跳题；答得离谱就拦住不让写。

四条分支（13 问，按依赖顺序走）：
  1 定盘  1.1 目的 → 1.2 目标
  2 结果  2.1 达成 → 2.2 未达成
  3 原因  1.3 优势 → 1.4 阻碍 → 1.5 策略 → 3.1 成功要素 → 3.2 失败原因
  4 沉淀  4.1 经验 → 4.2 教训 → 5.1 成功转化 → 5.2 失败转化

命令:
  init  <项目名>                  新建草稿
  ask   [--json]                  打印下一问（一次只一格）
  set   <格号> "内容" ["内容"...]   写入；太虚自动追问，不合格直接拦
  status                         进度 + 空格 + 待补
  render                        出图 + 表格

格号 1.1~5.2 或 c11~c52 都认。
"""

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import render as R  # noqa: E402

META_KEYS = ("project", "subtitle", "type", "owner", "date", "footer")

BRANCHES = [
    ("1 定盘", "先把目的和目标钉死，后面所有格子都依赖它", ["1.1", "1.2"]),
    ("2 结果", "对着目标报数字，达成/未达成各说清楚", ["2.1", "2.2"]),
    ("3 原因", "成功挖到可复制，失败挖到向内归因", ["1.3", "1.4", "1.5", "3.1", "3.2"]),
    ("4 沉淀", "变成模板、清单、指标，别停在「下次注意」", ["4.1", "4.2", "5.1", "5.2"]),
]
ORDER = [c for _, _, cs in BRANCHES for c in cs]

# ask=问句 · hint=怎么答 · example=一个可能的样子 · options=答题类型 · probe=太虚时追什么
Q = {
    "1.1": dict(
        ask="立项时这个项目想解决什么？一句话讲清价值和意义。",
        hint="不带数字、不写功能名。写不出就承认当初没定目的，这本身是一个发现。",
        example="把 AI 合拍做成用户愿意主动分享的社交货币",
        options=["对用户的价值：让谁发生了什么变化",
                 "对业务的价值：解决了哪个增长/效率问题",
                 "对团队的价值：补上了哪块能力"],
        probe="再具体一点：这个项目上线后，谁的生活或工作发生了什么变化？",
    ),
    "1.2": dict(
        ask="当初定了什么可衡量的目标？",
        hint="不用全想起来，先给最在意的那个，必须带数字和时间。",
        example="活动期 UV ≥ 800 万；生成合拍图 ≥ 120 万；分享转化 ≥ 18%",
        options=["流量类：多少人来了（UV / 参与人数）",
                 "转化类：多少人做了关键动作（生成 / 分享 / 下单）",
                 "体验类：多快多稳（首屏 X 秒、崩溃率 X%）"],
        probe="先只给一个最在意的数字：几万人、几万次、还是百分之几？一个就够。",
    ),
    "2.1": dict(
        ask="实际结果里，哪些目标达成了？",
        hint="标准 + 结果成对说。也可以补一条目标之外的意外收获。",
        example="活动页按期上线；UV 达目标 106%；未新增组件，复用率 100%",
        options=["指标达标：哪个数字达标了",
                 "里程碑达成：按期上线 / 通过验收",
                 "目标外的亮点：顺手解决了什么"],
        probe="给可验证的事实：数字、上线时间、覆盖率，哪个能拿出来？",
    ),
    "2.2": dict(
        ask="哪些没达成？差多少？",
        hint="写现状不写评价。全部达成的话，讲一个过程中真实存在的坑。",
        example="分享转化 14.2%，目标 18%，差 3.8 个点，断在鸿蒙端保存失败",
        options=["指标差多少：差几个点 / 多少人",
                 "哪个环节断了：哪一步流失",
                 "范围或时间缩水：砍了什么、晚了多久"],
        probe="差多少？给一个数：几个点、多少人、几天。没有数就写【待填】，但口径要写清。",
    ),
    "1.3": dict(
        ask="当初有哪些优势？每条后面加一句它帮了什么忙。",
        hint="内部能力记 S，外部机会记 O。不管后来有没有用上，都要写。",
        example="S 已有活动页组件可复用 → 省 6 人日，视觉一次到位",
        options=["内部能力 S：有什么现成的、比别人强的",
                 "外部机会 O：有什么势能、新能力可以借"],
        probe="这个优势帮了什么忙？补一句影响：省了几人日、少踩了哪个坑。",
    ),
    "1.4": dict(
        ask="当初有哪些阻碍或短板？同样每条带影响。",
        hint="具体到能指认：哪个能力缺、哪个环节会卡。内部是 W，外部是 T。",
        example="鸿蒙分享能力与 Android 不同 → 三端行为不一致，得逐端降级",
        options=["内部短板 W：缺什么经验、技术、流程",
                 "外部风险 T：依赖方、系统版本、流量峰值"],
        probe="指认一下：是缺某个能力，还是缺某个环节？各举一个具体例子。",
    ),
    "1.5": dict(
        ask="当初打算靠什么方向赢？给 2–3 条。",
        hint="写方向不写待办。读起来像「要做 A、B、C」就是行动清单，得往上抽一层。",
        example="组件复用优先：不新起页面，继承已有骨架换一致性",
        options=["复用 / 借力：不重造，拿现成的",
                 "缩短链路：砍中间态，少一步",
                 "降级兜底：能力缺失也不阻断主流程"],
        probe="这是方向还是待办？往上抽一层：靠什么思路解决它，一句话。",
    ),
    "3.1": dict(
        ask="达成的那部分，靠的是哪几个具体做法？写成「做法｜影响：xxx」。",
        hint="要具体到别人能照着做。答不上来就问自己：这个做法当时为什么是关键？",
        example="先拆 Figma 多态再动工｜影响：返工少，还原一次到位",
        options=["决策类：先做什么、怎么定方案",
                 "协作类：怎么对齐、怎么开会、怎么反馈",
                 "技术类：用什么结构、什么招"],
        probe="别人能照着做吗？把「怎么做的」拆成步骤或判断依据。",
    ),
    "3.2": dict(
        ask="未达成的那部分，原因是什么？先说表面，再往下问一层。",
        hint="本质必须落到制度、流程、机制或人的认知。停在「时间紧、人力不足」就是没挖到底。",
        example="表面：鸿蒙端保存失败；本质：排期没做三端能力矩阵（流程缺失）",
        options=["行动层：为什么发生（哪个环节出错）",
                 "管理层：为什么没被发现（谁该看没看）",
                 "制度层：为什么没提前预防（缺什么规定）"],
        probe="再往下问一层：为什么会这样？是没人要求（制度）、没这个环节（流程），还是判断错了（认知）？",
    ),
    "4.1": dict(
        ask="这个项目里有哪些做法，下次可以照搬？",
        hint="给行为经验（具体做法）+ 策略经验（做法背后的原则）各一条。",
        example="行为经验：先出「状态机 + 组件清单」一页纸再编码",
        options=["行为经验：一个能照做的动作",
                 "策略经验：动作背后的那条原则"],
        probe="换个说法：下次同类项目，你会提前做哪一件事？",
    ),
    "4.2": dict(
        ask="补一句认知变化：原来以为 X，现在看来 Y。",
        hint="说的是判断变了，不是事情变了。写不出说明上一格挖得还不够深。",
        example="原来以为能生成能发出去就算做完；现在看来瓶颈在失败态",
        options=["对价值的判断变了",
                 "对成功条件的判断变了"],
        probe="原来你以为是 X，现在发现其实是 Y —— 把这两个词填进去。",
    ),
    "5.1": dict(
        ask="成功经验怎么固化下来？给「开始做 / 持续做」各一条 + 一个指标。",
        hint="落到模板、清单、规范、脚本上，并配一个能验证的数字。",
        example="开始做：立项必填目的/目标/健康指标，缺一不排期；指标：齐全率 100%",
        options=["变成模板 / 清单",
                 "变成流程卡点（不做完不放行）",
                 "变成指标 / 看板"],
        probe="落到东西上：模板、清单、规范、脚本，哪个？再加一个能验证的数字。",
    ),
    "5.2": dict(
        ask="失败经验怎么不再犯？给「停止做 / 开始做」各一条 + 一个指标。",
        hint="必须有动作、有指标，最好带上责任人。",
        example="停止做：上线后才补埋点；开始做：动工前出三端能力矩阵；指标：覆盖率 100%",
        options=["停止做一件正在做的事",
                 "开始做一件没做过的事",
                 "加一道检查（评审 / 清单 / 脚本）"],
        probe="给一个「停止做」和一个「开始做」，各配一个指标。",
    ),
}

EXTERNAL = ["时间紧", "时间太紧", "人力不足", "人不够", "排期紧", "需求变更", "别人不配合",
            "配合不及时", "资源不足", "领导", "对方", "临时插入", "高优插入"]
EMPTY = ["加强沟通", "提高意识", "高度重视", "继续保持", "更加仔细", "团队给力", "配合得好",
         "比较顺利", "还不错", "积累经验", "努力"]
VAGUE = ["有提升", "有效果", "比较好", "差不多", "还可以", "挺顺利"]


# ---------------- 小工具 ----------------

def norm_key(k):
    k = str(k).strip()
    if k in META_KEYS:
        return k
    m = re.match(r"^c?(\d)\.?(\d)$", k, re.I)
    if m:
        return "c" + m.group(1) + m.group(2)
    raise SystemExit(f"不认识的格号: {k}（用 1.1~5.2 或 c11~c52）")


def key_to_cell(k):
    return f"{k[1]}.{k[2]}" if (k.startswith("c") and len(k) == 3) else k


def load(path):
    if not os.path.exists(path):
        raise SystemExit(f"草稿不存在: {path}（先跑 init）")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def filled(data):
    return [c for c in ORDER if R.cell_items(data, c)]


def next_cell(data):
    for c in (data.get("_weak") or []):
        if R.cell_items(data, c):
            return c
    for c in ORDER:
        if not R.cell_items(data, c):
            return c
    return None


def branch_of(cell):
    for name, _, cs in BRANCHES:
        if cell in cs:
            return name
    return ""


def bar(n, total):
    k = int(round(n / total * 12))
    return "▓" * k + "░" * (12 - k)


def judge(cell, items):
    """(verdict, msgs)：reject=不写；weak=写了但追问；strong=过。"""
    err, probe, warn = [], [], []
    cap = R.MAX_BULLETS.get(cell, 3)
    joined = " ".join(items)

    if len(items) > cap:
        warn.append(f"{len(items)} 条超过建议上限 {cap} 条，投屏会压字号")
    for it in items:
        if len(it) > 46:
            warn.append(f"有一条 {len(it)} 字，图上会折 3 行（建议 ≤40）")

    if cell == "1.1" and re.search(r"\d", joined):
        err.append("1.1 目的里出现了数字 → 那是目标，挪去 1.2")
    if cell == "1.2" and not re.search(r"\d", joined):
        err.append("1.2 目标没有一个数字 → 补量化指标")
    if cell == "3.2":
        hit = [w for w in EXTERNAL if w in joined]
        if hit and not any(k in joined for k in ("本质", "流程", "机制", "制度", "认知")):
            err.append(f"外归因词（{'、'.join(hit[:3])}）→ 再往下问一层，或补「本质：__（流程/机制/制度）」")

    if cell in ("5.1", "5.2"):
        hit = [w for w in EMPTY if w in joined]
        if hit and not re.search(r"\d|%|清单|模板|规范|指标|脚本|卡点", joined):
            err.append(f"「{'、'.join(hit[:2])}」是空话，会上会被打回 → 换成一个具体动作 + 指标")

    vague = [w for w in EMPTY + VAGUE if w in joined]
    if vague and not re.search(r"\d|%|清单|模板|规范|指标|步骤", joined):
        probe.append(f"「{'、'.join(vague[:2])}」太笼统")
    if cell in ("5.1", "5.2") and not re.search(r"\d|%", joined):
        probe.append("缺一个能验证的数字")
    if cell == "4.1" and all(len(i) < 10 for i in items):
        probe.append("太短，别人照着做不了")
    if len(joined) < 8:
        probe.append("说得太短")

    if err:
        return "reject", err
    if probe:
        return "weak", probe[:2]
    return "strong", warn


# ---------------- 命令 ----------------

def cmd_init(args):
    if os.path.exists(args.draft) and not args.force:
        raise SystemExit(f"{args.draft} 已存在，加 --force 覆盖")
    data = {"project": args.name, "subtitle": "", "type": "", "owner": "", "date": "",
            "footer": "基于事实 · 向内归因 · 转化为机制", "_weak": []}
    for c in ORDER:
        data["c" + c.replace(".", "")] = []
    save(args.draft, data)
    print(f"已建草稿: {args.draft}\n项目: {args.name}\n\n下一步: ask")
    return 0


def cmd_ask(args):
    data = load(args.draft)
    cell = next_cell(data)
    done = len(filled(data))

    if not cell:
        msg = "13 格都齐了，可以直接 render"
        print(json.dumps({"done": True, "progress": f"{done}/{len(ORDER)}", "message": msg},
                         ensure_ascii=False, indent=1) if args.json
              else f"{msg}（{done}/{len(ORDER)}）")
        return 0

    q = Q[cell]
    idx = ORDER.index(cell) + 1
    payload = {
        "cell": cell, "title": R.CELL_TITLES[cell], "branch": branch_of(cell),
        "index": f"{idx}/{len(ORDER)}", "progress": f"{done}/{len(ORDER)}",
        "ask": q["ask"], "hint": q["hint"], "example": q["example"],
        "options": q["options"], "probe": q["probe"],
        "is_followup": cell in (data.get("_weak") or []),
        "write_cmd": f'set {cell} "第一条" "第二条"',
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return 0

    print(f"{bar(done, len(ORDER))}  {done}/{len(ORDER)}   ·   第 {idx} 问 · {payload['branch']}")
    print()
    print(f"[{'追问' if payload['is_followup'] else '新问题'}] {cell} {payload['title']}")
    print(f"问：{q['ask']}")
    print()
    print("一个可能的样子：")
    print(f"  {q['example']}")
    print()
    print("先这么答（确认，或改成你们的实际情况）：")
    for i, o in enumerate(q["options"]):
        print(f"  {'abc'[i]}) {o}")
    print()
    print(f"写：{payload['write_cmd']}      跳过：set {cell} \"【待填】\"")
    return 0


def cmd_set(args):
    data = load(args.draft)
    key = norm_key(args.key)

    if key in META_KEYS:
        data[key] = " ".join(args.items).strip()
        save(args.draft, data)
        print(f"{key} = {data[key]}")
        return 0

    cell = key_to_cell(key)
    items = [x.strip() for x in args.items if x.strip()]
    if not items:
        raise SystemExit("没给内容")

    verdict, msgs = judge(cell, items)
    if verdict == "reject" and not args.force:
        print(f"✗ {cell} {R.CELL_TITLES[cell]} 没写进去：")
        for m in msgs:
            print("  · " + m)
        print(f"\n追问一句：{Q[cell]['probe']}")
        return 3

    data[key] = items
    weak = set(data.get("_weak") or [])
    if verdict == "weak":
        weak.add(cell)
    else:
        weak.discard(cell)
    data["_weak"] = sorted(weak)
    save(args.draft, data)

    done = len(filled(data))
    print(f"✓ {cell} {R.CELL_TITLES[cell]}：{len(items)} 条 · 进度 {done}/{len(ORDER)}")
    if verdict == "weak":
        for m in msgs:
            print("  ~ " + m)
        print(f"  再追一句：{Q[cell]['probe']}")
        print(f"  补一句就 set {cell} \"...\" 覆盖；不想补说「跳过」，按现在这版出图")
    else:
        nxt = next_cell(data)
        print(f"  下一问：{nxt} {R.CELL_TITLES.get(nxt, '')}" if nxt else "  13 格齐了，可以 render")
    return 0


def cmd_status(args):
    data = load(args.draft)
    done = len(filled(data))
    print(f"项目: {data.get('project') or '（未命名）'}  ·  {done}/{len(ORDER)}")
    print()
    for name, _, cells in BRANCHES:
        marks = []
        for c in cells:
            items = R.cell_items(data, c)
            mark = "□" if not items else ("◪" if any("【待填】" in x for x in items) else "■")
            marks.append(mark + c)
        ok = sum(1 for c in cells if R.cell_items(data, c))
        print(f"  {name}  {' '.join(marks)}   {ok}/{len(cells)}")
    print("\n■ 已填   ◪ 含待填   □ 空")
    empty = [c for c in ORDER if not R.cell_items(data, c)]
    if empty:
        print("空格: " + "、".join(empty))
    todo = [c for c in ORDER if any("【待填】" in x for x in R.cell_items(data, c))]
    if todo:
        print("待补数字: " + "、".join(todo))
    if data.get("_weak"):
        print("偏虚、建议再追一句: " + "、".join(data["_weak"]))
    if done == len(ORDER):
        print("\n可以出图了: render")
    return 0


def cmd_render(args):
    load(args.draft)
    cmd = [sys.executable, os.path.join(HERE, "render.py"), args.draft,
           "-o", args.out, "--scale", str(args.scale)]
    if args.width:
        cmd += ["--width", str(args.width)]
    if args.no_png:
        cmd.append("--no-png")
    print("跑: render.py " + " ".join(cmd[1:]), flush=True)
    return subprocess.call(cmd)


def build_parser():
    ap = argparse.ArgumentParser(description="复盘画布逐问引导器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("name")
    p.add_argument("--draft", default="draft.json")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("ask")
    p.add_argument("--draft", default="draft.json")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("set")
    p.add_argument("key")
    p.add_argument("items", nargs="*")
    p.add_argument("--draft", default="draft.json")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_set)

    p = sub.add_parser("status")
    p.add_argument("--draft", default="draft.json")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("render")
    p.add_argument("--draft", default="draft.json")
    p.add_argument("-o", "--out", default="./out")
    p.add_argument("--scale", type=int, default=2)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--no-png", action="store_true")
    p.set_defaults(func=cmd_render)
    return ap


def main():
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
