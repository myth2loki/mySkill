---
name: fabric-upgrade
description: 把单个 QRN/React Native 项目从 Paper 升级到 Fabric：以 qrn fabric-doctor 的机器判据为准绳，循环执行到接入完成度 L3。跨项目进度汇总与渲染回归排查走 fabric skill。
license: MIT
compatibility: 需要 qrn-cli（qrn 命令，含 fabric-doctor）、Node.js 18+、目标项目为 QRN/RN 工程
metadata:
  author: jace
  version: "3.1"
  stack: react-native
---

# Fabric 接入向导（单项目）

把**一个**项目接入 Fabric，做到可以进自测回归的质量。

**你不需要自己判断"接入算不算完成"** —— `qrn fabric-doctor` 会给出答案。
你的工作只有一个循环：跑体检 → 做它说的"下一步" → 再跑体检，直到 L3。

## 开工前

```bash
git checkout -b fabric/upgrade
qrn fabric-doctor --cwd <项目路径>
```

## 主循环

1. 跑 `qrn fabric-doctor --cwd <项目路径>`
2. 看输出末尾的 **`下一步 [FDxxx]`**，**照抄它给的命令**执行（命令里已经带好项目路径，不要自己改写成别的形式）
3. 回到第 1 步。输出 `结果：L3` 时进入「交付」

**命令执行失败时也回到第 1 步**，让 doctor 或失败提示给出下一条命令，不要自己给命令拼参数（比如给 `qrn install` 加 `--cwd` —— 它不支持，会直接报错）。

不要自己规划步骤顺序，不要凭记忆判断"这个项目应该有 X 问题"。
下一步看不懂时，查下面「常见 FDxxx」和 [doctor-reference.md](references/doctor-reference.md)。

| 完成度 | 含义 |
|--------|------|
| L0 | 前提不满足（版本 / 配置没到位） |
| L1 | 配置就绪 |
| L2 | 工具判据全过 |
| **L3** | 扫描命中已逐条裁决、编译预检已跑 —— 可以进自测回归 |

**L3 不等于可以发版。** 输出里的 `unverifiable` 列表是必须人工双端看的清单。

## 铁律

1. **Paper 向后兼容是 P0**：任何手改都要保证 Paper 下行为等价，禁止裸 `if (isFabric)` 分支。
   手改前过 [constraints.md](references/constraints.md) 的「Paper 兼容 4 问」，不过关就停下报告。
2. **扫描命中要读代码再裁决，结论写进裁决表**（见下）。扫描器按字符串匹配，一定有误报。
3. **能用工具就不手改**：框架版本能托底 > codemod 能改 > 手改。
4. **每到一个新 level 就 commit 一次。** 升级改动没提交时，`git checkout -- package.json`
   会把版本和 `newArchEnabled` 一起抹掉、从 L3 掉回 L0。要撤销某一处，看 `git diff` 手工改回。
5. **lock 文件只能由 `qrn install` 生成**，禁止直接编辑 `qrn*.lock`。
6. **同一处修复连续失败两次就停下**，写清楚现象报告给用户，不要继续叠补丁。
7. **不要 `git push`**，除非用户明确要求。

## 常见 FDxxx

| 检查项 | 动作 |
|--------|------|
| FD002 RN 0.77 前提 | 先跑 `qrn upgrade-to-rn77` |
| FD003 / FD006 / FD007 / FD008 | 通常一条 `qrn upgrade-to-fabric` 全部解决（doctor 会合并提示）。项目版本**高于**基线时 FD003 本来就是 pass，不要往回降 |
| FD005 lock 不一致 | 照抄 doctor 给的 `(cd 项目 && qrn install)`。它要访问内网 gitlab，**在沙箱里会失败，要到沙箱外执行** |
| FD011 codemod 残留 | doctor 会先给 `--dry-run` 命令、再给落盘命令，按顺序照抄 |
| FD012 扫描报告 | `qrn upgrade-to-fabric --scan-only`。改过源码后报告会过期，必须重扫 |
| FD018 codemod 引入的依赖 | codemod 落盘时已自动声明，接着 `qrn install` 即可。仍报时照提示补声明再 `qrn install` |
| FD013 / FD014 裁决 | 见「裁决流程」 |
| FD015 native 交接 | `qrn fabric-doctor --emit-handoff`，补齐每项「需 native 确认什么」 |
| FD017 关注清单 | `qrn fabric-doctor --emit-focus`（不是门禁，生成即可，不要逐条处理） |
| FD019 编译预检 | `qrn fabric-doctor --precheck`，会自己清理副作用。**如果你运行在沙箱里，这条命令要在沙箱外执行** —— 沙箱会限制文件监听，打包报 `EMFILE` 这类环境错误，那不是项目问题。详见 [precheck.md](references/precheck.md) |

## 裁决流程（FD013 / FD014）

每条扫描命中都要有一个带证据的结论。这是接入质量能传到自测回归的关键。

```bash
qrn fabric-doctor --init-verdicts --cwd <项目路径>   # 生成 .fabric/verdicts.json
qrn fabric-doctor --pending --cwd <项目路径>         # 列出待裁决项
```

逐条**打开文件读那一行附近的代码**，把 `verdict` 从 `todo` 改成：

| verdict | 何时用 | 必填 |
|---------|--------|------|
| `false-positive` | 匹配到注释、同名方法重写等无关上下文 | `reason` + `evidence`（写出看到的代码为什么不是问题） |
| `fixed` | 真问题，已修 | `reason`（怎么修的） |
| `needs-native` | JS 侧修不了 | `reason`（需要 native 确认什么） |
| `accepted-risk` | 真问题，本轮不改 | `reason` + `approvedBy`（谁批准的，不能填你自己） |

`--pending` 只列**必裁**项。`verdicts.json` 里 `tier: advisory` 的条目（PanResponder、useNativeDriver 等）不卡门禁，
拿不准就留 `todo`，不要为了填满而硬下结论。

`id` 由工具生成，不要自己改。**不要为了让体检变绿把真问题标成误报** —— evidence 会被人抽查。

## 交付

```bash
qrn fabric-doctor --report --cwd <项目路径>      # .fabric/delivery-report.md
qrn fabric-doctor --emit-focus --cwd <项目路径>  # .fabric/hazard-focus.md（给 QA）
```

最后回复用户时，以 `delivery-report.md` 为准，说明：完成度、你手改了哪些文件及原因、
native 交接项、需要人工双端看的页面、FD019 预检结果。**不要自己另写一份"我觉得完成了"。**

过程产物（`.fabric-migration-report.json` 等）不要提交。

## 参考

| 需要什么 | 去哪 |
|---------|------|
| 全部检查项、JSON 输出、基线豁免、排障 | [doctor-reference.md](references/doctor-reference.md) |
| 编译预检原理、手工跑 `qrn-bundle` 的兜底命令 | [precheck.md](references/precheck.md) |
| Paper 兼容 4 问 / T1-T3 分级 | [constraints.md](references/constraints.md) |
| qrn 命令参数 | [qrn-cli-commands.md](references/qrn-cli-commands.md) |
| 历史踩坑与框架已托底的问题 | [known-issues.md](references/known-issues.md) |
| Fabric bug 怎么定位与修 | [methodology.md](references/methodology.md) |
| 改动归因 | [provenance.md](references/provenance.md) |

只做**单个项目**的接入。跨项目进度汇总、切 Fabric 后反复白屏 / 闪烁 / 掉帧的根因排查（回归调试）不在本 skill 范围；排查时可参考 [known-issues.md](references/known-issues.md) 与 [methodology.md](references/methodology.md)。
