#!/usr/bin/env python3
"""零依赖统计工具：AB 组间比较、相关性、指标贡献度分解。

仅用标准库，无需 pandas/scipy。用于分析流程中的确定性计算，
避免每次手算或凭肉眼判断显著性。

用法:
  python3 stats.py ab    --a 0.6103 0.6131 ... --b 0.6037 0.6124 ...
  python3 stats.py corr  --x 1 2 3 4 --y 2 4 5 9
  python3 stats.py contrib --base 100 200 --curr 110 210

ab      Welch t 检验（不假设等方差），输出两组均值、差值、t 值、双尾 p、显著性判断
corr    皮尔森相关系数，附强弱分档
contrib 加法结构下各分项对总变化的贡献度（占比）与拉动百分点
"""

import argparse
import math
import sys


def _betacf(a, b, x, max_iter=200, eps=3e-16):
    """不完全 Beta 函数的连分式展开（Lentz 算法）。"""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betai(a, b, x):
    """正则化不完全 Beta 函数 I_x(a, b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    """双尾 p 值：P(|T| > |t|)，T ~ t(df)。"""
    if df <= 0:
        return float("nan")
    x = df / (df + t * t)
    return _betai(df / 2.0, 0.5, x)


def welch_ttest(a, b):
    """Welch 不等方差 t 检验。返回 (t, df, p)。"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        raise ValueError("每组至少需要 2 个观测值")
    ma = sum(a) / na
    mb = sum(b) / nb
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se2 = va / na + vb / nb
    if se2 <= 0:
        return float("nan"), float("nan"), float("nan")
    t = (ma - mb) / math.sqrt(se2)
    df = se2 ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    return t, df, t_two_sided_p(t, df)


def pearson(x, y):
    n = len(x)
    if n != len(y) or n < 3:
        raise ValueError("两组数据长度需一致且 n >= 3")
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return float("nan")
    return sxy / math.sqrt(sxx * syy)


def corr_strength(r):
    ar = abs(r)
    if ar > 0.8:
        return "高度相关"
    if ar > 0.3:
        return "中度相关"
    return "相关性极弱（基本可视为无关）"


def fmt_pct(v):
    return f"{v * 100:.4f}%"


def cmd_ab(args):
    a, b = args.a, args.b
    if len(a) < 2 or len(b) < 2:
        raise SystemExit(f"错误: 每组至少需要 2 个观测值（当前 A={len(a)}, B={len(b)}）。样本不足无法做显著性检验。")
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    t, df, p = welch_ttest(a, b)
    diff = ma - mb
    print("=== AB 组间比较（Welch t 检验）===")
    print(f"组 A: n={len(a)}, 均值={ma:.6f}")
    print(f"组 B: n={len(b)}, 均值={mb:.6f}")
    is_rate = max(abs(ma), abs(mb)) <= 1.0
    if is_rate:
        print(f"差值 (A-B): {diff:+.6f}  ({diff * 100:+.4f} 个百分点)")
    else:
        print(f"差值 (A-B): {diff:+.6f}")
    print(f"相对变化 (A vs B): {(diff / mb * 100):+.4f}%" if mb else "相对变化: 无法计算（B 均值为 0）")

    if math.isnan(t):
        print("t 值/自由度/p 值: 无法计算")
        print("")
        print("原因: 两组数据均无变异（方差为 0），或差值极小导致标准误为 0。")
        print("结论: 该数据不具备检验条件，不能得出'显著/不显著'的结论。")
        print("      若两组数值完全相同，说明实验未产生可观测差异；")
        print("      若为常数指标，请改用业务阈值判断而非统计检验。")
        return

    print(f"t 值: {t:.4f}, 自由度: {df:.2f}, 双尾 p: {p:.6f}")
    alpha = args.alpha
    verdict = "差异显著" if p < alpha else "差异不显著"
    print(f"结论 (alpha={alpha}): {verdict}")
    if p >= alpha:
        print("提示: 不显著不等于无差异，可能是样本量不足。请报告置信区间或延长观测。")
    if abs(diff) > 0 and p < alpha:
        print("提示: 显著不等于重要。请结合实际量级判断业务影响。")


def cmd_corr(args):
    if len(args.x) != len(args.y):
        raise SystemExit(f"错误: 两组数据长度不一致（x={len(args.x)}, y={len(args.y)}）。请检查是否漏项。")
    if len(args.x) < 3:
        raise SystemExit(f"错误: 至少需要 3 组观测值（当前 {len(args.x)}）。样本过少时相关系数极不稳定，不宜下结论。")
    r = pearson(args.x, args.y)
    n = len(args.x)
    if math.isnan(r):
        print("=== 皮尔森相关系数 ===")
        print(f"n={n}，无法计算：至少一组数据无变异（方差为 0）。")
        print("提示: 常数序列与其他变量的相关性无定义，请检查数据是否取错。")
        return
    print("=== 皮尔森相关系数 ===")
    print(f"n={n}, r={r:.4f}, r^2={r * r:.4f}")
    print(f"强度判读: {corr_strength(r)}")
    if abs(r) > 0.3:
        t = r * math.sqrt((n - 2) / max(1e-12, 1 - r * r))
        p = t_two_sided_p(t, n - 2)
        print(f"显著性: t={t:.4f}, df={n-2}, 双尾 p={p:.6f} -> {'显著' if p < 0.05 else '不显著'}")
    print("注意: r 仅衡量线性关系，且不代表因果。")


def cmd_contrib(args):
    base, curr = args.base, args.curr
    if len(base) != len(curr):
        raise SystemExit("base 与 curr 长度必须一致")
    tb, tc = sum(base), sum(curr)
    total_delta = tc - tb
    print("=== 分项贡献度分解（加法结构）===")
    print(f"基期合计: {tb:.4f}   当期合计: {tc:.4f}   总变化: {total_delta:+.4f}")
    if tb:
        print(f"整体变化率: {total_delta / tb * 100:+.4f}%")
    print("")
    print(f"{'分项':<6}{'基期':>12}{'当期':>12}{'变化':>12}{'拉动(pp)':>12}{'贡献占比':>12}")
    for i, (b, c) in enumerate(zip(base, curr), start=1):
        d = c - b
        pull = (d / tb * 100) if tb else float("nan")
        share = (d / total_delta * 100) if total_delta else float("nan")
        print(f"{i:<6}{b:>12.4f}{c:>12.4f}{d:>+12.4f}{pull:>+12.4f}{share:>11.2f}%")
    print("")
    print("说明: 拉动 = 分项变化 / 基期合计；贡献占比 = 分项变化 / 总变化。")
    print("      正负相抵时贡献占比会失去解释力，此时以拉动百分点为准。")


def cmd_mult(args):
    """乘法结构的两因子分解：Y = A * B。

    ΔY = (A1-A0)*B0        量因子效应
       + A0*(B1-B0)        率因子效应
       + (A1-A0)*(B1-B0)   交叉（交互）项
    交叉项按均分或全部归给某一方，两种口径都输出，避免口径争议。
    """
    a0, b0 = args.a0, args.b0
    a1, b1 = args.a1, args.b1
    y0, y1 = a0 * b0, a1 * b1
    dy = y1 - y0
    da, db = a1 - a0, b1 - b0
    eff_a = da * b0
    eff_b = a0 * db
    cross = da * db

    print("=== 乘法结构因子分解（Y = A × B）===")
    print(f"基期: A0={a0:.6g}  B0={b0:.6g}  Y0={y0:.6g}")
    print(f"当期: A1={a1:.6g}  B1={b1:.6g}  Y1={y1:.6g}")
    print(f"总变化 ΔY: {dy:+.6g}", end="")
    if y0:
        print(f"  ({(dy / y0 * 100):+.4f}%)")
    else:
        print("")
    print("")
    print(f"A 因子效应 (ΔA×B0):     {eff_a:+.6g}")
    print(f"B 因子效应 (A0×ΔB):     {eff_b:+.6g}")
    print(f"交叉项 (ΔA×ΔB):         {cross:+.6g}")
    print("")

    opposed = (eff_a > 0) != (eff_b > 0) and eff_a != 0 and eff_b != 0
    if opposed:
        print("--- 占比说明 ---")
        print("两因子方向相反（一升一降），'占总变化比例'会失去解释力（分母是净差额，")
        print("可能出现 ±400% 这类数值）。此时请用效应绝对值比较大小，并明确说明净效果。")
        bigger = "A（量因子）" if abs(eff_a) > abs(eff_b) else "B（率因子）"
        print(f"按绝对值，主因是 {bigger}：|A|={abs(eff_a):.6g}, |B|={abs(eff_b):.6g}")
        net = "正" if dy > 0 else ("负" if dy < 0 else "零")
        print(f"净效果为{net}（ΔY={dy:+.6g}），两个因子的作用已互相抵消一部分。")
    else:
        if dy:
            label = "降幅" if dy < 0 else "增幅"
            print(f"--- 占比（说明：正值＝与总变化{label}同向，负值＝反向对冲）---")
            print(f"A 占{label}: {eff_a / dy * 100:+.2f}%")
            print(f"B 占{label}: {eff_b / dy * 100:+.2f}%")
            print(f"交叉占{label}: {cross / dy * 100:+.2f}%")

    print("")
    print("--- 两种归集口径（交叉项归属不同，结论可能不同，需说明用哪种）---")
    print(f"口径1 交叉全归 A:  A={eff_a + cross:+.6g}  B={eff_b:+.6g}")
    print(f"口径2 交叉均分  :  A={eff_a + cross / 2:+.6g}  B={eff_b + cross / 2:+.6g}")
    if dy and abs(cross / dy) > 0.2:
        print("")
        print(f"提示: 交叉项占 ΔY 达 {cross / dy * 100:+.1f}%（超过 20%），两因子同向共振，")
        print("      单纯归因于单一因子会明显失真。")


def _norm_ppf(p):
    """标准正态分位数（Acklam 有理逼近，精度 ~1e-9）。"""
    if p <= 0 or p >= 1:
        raise ValueError("p 必须在 (0,1) 内")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def cmd_sample(args):
    """两比例检验的每组样本量。

    n = (z_{1-α/2} + z_{1-β})^2 * [p1(1-p1) + p2(1-p2)] / (p1-p2)^2
    """
    p1 = args.base
    mde = args.mde
    p2 = p1 + mde
    if not (0 < p1 < 1) or not (0 < p2 < 1):
        raise SystemExit(f"错误: 比例必须在 (0,1) 内。base={p1}, 加上 mde 后={p2}")
    if mde == 0:
        raise SystemExit("错误: mde 不能为 0")
    alpha, power = args.alpha, args.power
    z_a = _norm_ppf(1 - alpha / 2)
    z_b = _norm_ppf(power)
    pbar = (p1 + p2) / 2
    n_simple = (z_a + z_b) ** 2 * (p1 * (1 - p1) + p2 * (1 - p2)) / (mde ** 2)
    n_pooled = (z_a * math.sqrt(2 * pbar * (1 - pbar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (mde ** 2)
    n = math.ceil(max(n_simple, n_pooled))

    rel = mde / p1 * 100
    print("=== 两比例检验样本量测算 ===")
    print(f"基线比例 p1={p1:.4f}，目标提升 mde={mde:+.4f}（相对 {rel:+.2f}%），p2={p2:.4f}")
    print(f"alpha={alpha}（双尾），power={power}")
    print(f"z_(1-alpha/2)={z_a:.4f}, z_power={z_b:.4f}")
    print("")
    print(f"每组所需样本量: {n:,}")
    print(f"两组合计      : {n * 2:,}")
    print("")
    if args.daily:
        days = math.ceil(n / args.daily)
        print(f"按每日每组 {args.daily:,} 样本计，需连续跑 {days} 天（{days / 7:.1f} 周）")
        if days < 14:
            print("提醒: 不足 2 周，需确认已覆盖完整星期周期（工作日与周末通常差异显著）。")
        if days > 60:
            print("警告: 超过 60 天。长周期实验会受季节、版本迭代、竞对动作干扰，")
            print("      建议提高 mde 预期、改为分层抽样、或用更敏感的主指标替代。")
    print("")
    print("注意事项:")
    print("  1. mde 应为业务上'值得在意'的最小差异，不是'希望看到'的差异。")
    print("  2. 以上为每组样本量，若分流比例非 1:1，需按比例放大。")
    print("  3. 多指标同时检验需做多重比较校正，否则假阳性率上升。")
    print("  4. 留存类指标存在'成熟期'：需等 D+7 数据完整才能评估，实验总时长 = 样本达标时间 + 7 天。")


def cmd_mde(args):
    """反查：给定每组样本量，能检测出的最小差异（MDE）。

    双向回答同一个问题——sample 问"要多少样本才能测出 N 个点"，
    mde 问"我只有这么多样本，能测出几个点"。
    """
    p1 = args.base
    if not (0 < p1 < 1):
        raise SystemExit(f"错误: 基线比例必须在 (0,1) 内，当前 {p1}")
    n = args.n
    alpha, power = args.alpha, args.power
    z_a = _norm_ppf(1 - alpha / 2)
    z_b = _norm_ppf(power)

    print("=== 反查 MDE（给定样本量能测出多大差异）===")
    print(f"基线比例 p1={p1:.4f}，每组样本量 n={n:,}")
    print(f"alpha={alpha}（双尾），power={power}")
    print("")
    if n < 100:
        print("警告: 每组不足 100，估计极不稳定，仅作参考。")
        print("")

    print("改进方向 | 可检测的绝对差异 | 等价相对提升")
    print("-" * 52)
    for delta in (0.005, 0.01, 0.02, 0.03, 0.05, 0.10):
        p2 = p1 + delta
        if not (0 < p2 < 1):
            continue
        need = max(
            (z_a + z_b) ** 2 * (p1 * (1 - p1) + p2 * (1 - p2)) / (delta ** 2),
            (z_a * math.sqrt(2 * ((p1 + p2) / 2) * (1 - (p1 + p2) / 2))
             + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (delta ** 2),
        )
        need = math.ceil(need)
        mark = "可测" if need <= n else "不可测"
        print(f"{delta*100:+.1f}pp{'':<6} | {delta:+.4f}  {mark:<6} | {delta/p1*100:+.1f}%  (需 {need:,} 每组)")

    print("")
    target = args.mde
    if target:
        p2 = p1 + target
        if 0 < p2 < 1:
            need = max(
                (z_a + z_b) ** 2 * (p1 * (1 - p1) + p2 * (1 - p2)) / (target ** 2),
                (z_a * math.sqrt(2 * ((p1 + p2) / 2) * (1 - (p1 + p2) / 2))
                 + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (target ** 2),
            )
            need = math.ceil(need)
            print(f"目标 +{target*100:.1f}pp 需要每组 {need:,} 样本，", end="")
            if need <= n:
                print(f"现有 {n:,} 足够（超出 {(n/need-1)*100:+.1f}%）。")
            else:
                print(f"现有 {n:,} 不足，缺 {need - n:,}（需再增 {(need/n-1)*100:+.1f}%）。")
                print(f"      若样本无法增加，请下调目标或延长实验期。")

    print("")
    print("注意: 这是统计上的最小可检测差异，不代表业务上值得在意的差异。")
    print("      实际落地还需考虑季节性、版本迭代、竞对动作带来的噪声。")


def cmd_chain(args):
    """乘法链分解（望远镜乘积）+ 环节敏感性分析。

    用于"结果指标由多个环节连乘得到"的场景，如：
      留存 = 有效访问率 × 详情到达率 × 决策率 × 回访率

    这类结构用分类清单拆不了（分类只回答"有哪些指标"），必须用连乘，
    才能回答"哪一环在拖后腿、改哪一环最划算"。

    恒等校验：各环节相乘必须精确等于整体值，否则说明环节定义有重叠或缺口。
    """
    r = args.rates
    n = len(r)
    if n < 2:
        raise SystemExit("错误: 至少需要 2 个环节")
    for i, v in enumerate(r, 1):
        if not (0 < v <= 1):
            raise SystemExit(f"错误: 第 {i} 个环节值 {v} 不在 (0,1] 内。请传比率而非百分比（如 0.92 而非 92）")

    prod = 1.0
    for v in r:
        prod *= v

    names = args.names if args.names else [f"环节{i}" for i in range(1, n + 1)]
    if len(names) != n:
        raise SystemExit(f"错误: --names 给了 {len(names)} 个，但 --rates 有 {n} 个")

    print("=== 乘法链分解（望远镜乘积）===")
    print(f"环节数: {n}")
    print("")
    for name, v in zip(names, r):
        print(f"  {name:<10} {v:>8.4%}")
    print("")
    print(f"连乘结果 = {prod:.6%}")

    if args.total is not None:
        diff = prod - args.total
        print(f"目标整体值 = {args.total:.6%}")
        print(f"差异       = {diff:+.2e}")
        if abs(diff) < 1e-9:
            print("→ 恒等成立，环节定义完整且不重叠。")
        else:
            print("→ 不恒等。环节定义有重叠或缺口，请检查是否漏了环节或多算了。")
            print("   （这是拆解正确性的唯一硬校验，务必查清再往下用）")
    print("")

    print("=== 环节敏感性：该环节 +1pp，对整体的拉动 ===")
    print("环节            当前值      提升后     整体变化")
    print("-" * 48)
    base = prod
    effs = []
    for i, (name, v) in enumerate(zip(names, r)):
        if v >= 1.0:
            print(f"{name:<14}{v:>8.2%}{'—':>10}{'已满':>12}")
            continue
        rs = list(r)
        rs[i] = v + 0.01
        new = 1.0
        for x in rs:
            new *= x
        delta = new - base
        effs.append((name, delta, v))
        pad = 14 - sum(2 if ord(c) > 127 else 1 for c in name)
        print(f"{name}{' ' * max(1, pad)}{v:>8.2%}{v + 0.01:>10.2%}{delta * 100:>+11.4f}pp")

    if effs:
        best = max(effs, key=lambda t: t[1])
        worst = min(effs, key=lambda t: t[1])
        print("")
        print(f"最高效环节: {best[0]}（+1pp 带来整体 +{best[1] * 100:.4f}pp）")
        print(f"最低效环节: {worst[0]}（+1pp 带来整体 +{worst[1] * 100:.4f}pp）")
        if worst[1] > 0 and best[1] / worst[1] > 1.5:
            print(f"→ 两者差 {best[1] / worst[1]:.1f} 倍。同样投入 1pp，放对位置收益差这么多，")
            print("  所以必须按链条拆，不能按模块分类拆——分类看不出这个差异。")

    print("")
    print("=== 环节短板诊断（当前值越低，理论提升空间越大）===")
    ordered = sorted(zip(names, r), key=lambda t: t[1])
    for name, v in ordered:
        gap = 1 - v
        pad = 14 - sum(2 if ord(c) > 127 else 1 for c in name)
        print(f"  {name}{' ' * max(1, pad)}当前 {v:>7.2%}，距 100% 还有 {gap:>6.2%} 空间")
    print("")
    print("注意: 短板不等于优先改。需结合改动成本与可控性——")
    print("      留存回访率往往最难改（受用户出行频次约束），")
    print("      而详情到达率通常最容易改（页面性能、信息完整度）。")


def main():
    p = argparse.ArgumentParser(description="零依赖统计工具")
    sub = p.add_subparsers(dest="cmd", required=True)

    pa = sub.add_parser("ab", help="Welch t 检验")
    pa.add_argument("--a", nargs="+", type=float, required=True, help="A 组观测值")
    pa.add_argument("--b", nargs="+", type=float, required=True, help="B 组观测值")
    pa.add_argument("--alpha", type=float, default=0.05, help="显著性水平，默认 0.05")
    pa.set_defaults(func=cmd_ab)

    pc = sub.add_parser("corr", help="皮尔森相关")
    pc.add_argument("--x", nargs="+", type=float, required=True)
    pc.add_argument("--y", nargs="+", type=float, required=True)
    pc.set_defaults(func=cmd_corr)

    pd_ = sub.add_parser("contrib", help="贡献度分解（加法结构）")
    pd_.add_argument("--base", nargs="+", type=float, required=True, help="各分项基期值")
    pd_.add_argument("--curr", nargs="+", type=float, required=True, help="各分项当期值")
    pd_.set_defaults(func=cmd_contrib)

    pm = sub.add_parser("mult", help="因子分解（乘法结构 Y=A×B）")
    pm.add_argument("--a0", type=float, required=True, help="A 因子基期值")
    pm.add_argument("--b0", type=float, required=True, help="B 因子基期值")
    pm.add_argument("--a1", type=float, required=True, help="A 因子当期值")
    pm.add_argument("--b1", type=float, required=True, help="B 因子当期值")
    pm.set_defaults(func=cmd_mult)

    ps = sub.add_parser("sample", help="两比例检验样本量测算")
    ps.add_argument("--base", type=float, required=True, help="基线比例，如 0.20")
    ps.add_argument("--mde", type=float, required=True, help="最小可检测提升（绝对百分点的小数），如 0.03 表示 +3pp")
    ps.add_argument("--alpha", type=float, default=0.05, help="显著性水平，默认 0.05")
    ps.add_argument("--power", type=float, default=0.8, help="检验功效，默认 0.8")
    ps.add_argument("--daily", type=int, default=0, help="每日每组新增样本量，用于估算天数")
    ps.set_defaults(func=cmd_sample)

    pmd = sub.add_parser("mde", help="反查：给定样本量能测出多大差异")
    pmd.add_argument("--base", type=float, required=True, help="基线比例，如 0.15")
    pmd.add_argument("--n", type=int, required=True, help="每组可用样本量")
    pmd.add_argument("--mde", type=float, default=0, help="可选：指定想验证的目标提升，如 0.03")
    pmd.add_argument("--alpha", type=float, default=0.05, help="显著性水平，默认 0.05")
    pmd.add_argument("--power", type=float, default=0.8, help="检验功效，默认 0.8")
    pmd.set_defaults(func=cmd_mde)

    pch = sub.add_parser("chain", help="乘法链分解 + 环节敏感性（望远镜乘积）")
    pch.add_argument("--rates", nargs="+", type=float, required=True,
                     help="各环节比率，按顺序（如 0.92 0.587 0.389 0.424）")
    pch.add_argument("--names", nargs="+", help="各环节名称，与 --rates 一一对应")
    pch.add_argument("--total", type=float, help="可选：整体目标值，用于恒等校验")
    pch.set_defaults(func=cmd_chain)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
