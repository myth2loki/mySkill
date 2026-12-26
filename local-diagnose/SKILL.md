---
name: local-diagnose
description: >-
  本地出码率排查:根据 git 仓库 r-tag 区间 diff,查询本机 Claude/Codex session,
  定位改动文件的来源 session,诊断是否会被 qunar-dev-center 上报。Use when:
  (1) 用户给 r-tag/rTag 排查出码率、问"这个 tag 的代码是哪个 session 写的";
  (2) 问"为什么服务端没有这个 session 数据""session 没上报""出码率数据不准";
  (3) 要查本机 Claude/Codex 改了哪些文件、交叉验证 AI 改动;
  (4) 问 qunar-dev-center 上报规则、漏报、.qunar-workspace 工作空间;
  (5) 跨仓库 session 排查、commit 作者与 session 不一致。
---

# Local Diagnose

本地出码率排查工具。给定一个 git 仓库 + r-tag,自动找上一个 r-tag、算两 tag 间 diff、扫本机 Claude/Codex session,找出改了这些文件的 session,并诊断是否会被 qunar-dev-center 上报。

## 排查 SOP

用户提供 r-tag(或只给仓库路径)后,按以下步骤:

**关键原则:工具输出的报告就是给用户看的产物。每一步跑完命令后,必须把 Bash 工具返回的【报告原文】原样复制呈现给用户(用代码块包裹),再附一段简要结论。**

**严禁以下行为(会导致信息丢失):**
- ❌ 只保留 session 标题行,丢掉 `│ 时间/改动/目录/未上报原因` 等字段行
- ❌ 截短文件路径(如只留 `Foo.java`,丢掉 `src/main/...` 前缀)
- ❌ 把多行卡片内容合并、改写到一行
- ❌ 因「多个文件 session 相同」就省略重复 session 的字段
- ❌ 自己重新排版成表格

**正确做法**:把 Bash 输出里从 `═══` 标题到报告结束的每一行,完整、逐行复制到代码块里(包括 `┌ │ └` 边框和所有字段)。可在代码块后附 ≤5 行的简要结论。

### Step 1:默认排查(定位来源 session)

**确定仓库路径(`<repo>`)**:优先用用户当前工作目录,省去手动传路径:
1. 先跑 `git rev-parse --show-toplevel` 看当前是否在 git 仓库内
2. **在仓库内** → 直接用该路径作为 `<repo>`,无需问用户
3. **不在仓库内** → 问用户:「请提供要排查的仓库路径,或 cd 到对应项目目录后再排查」

**校验 tag 属于该仓库**(跑排查前必须确认,否则白跑):
```bash
git -C <repo> rev-parse --verify <r-tag> && echo "tag 存在" || echo "tag 不存在"
```
- **tag 存在** → 继续 Step 1 排查
- **tag 不存在** → 停下,告诉用户:「r-tag `<r-tag>` 不在仓库 `<repo>` 里,请确认 tag 或仓库路径是否正确」,不要继续跑排查

```bash
python <skill_dir>/scripts/local_diagnose.py <repo> --tag <r-tag>
```

**时间窗口**:`[区间最早 commit - 7天, 区间最晚 commit]`。上界是 commit 时间(代码合并完成),不扫 commit 之后的 session —— 因为产出这次 tag 代码的 session 必然在 commit 之前或当时。

跑完后:
1. **把工具输出的【本地出码率排查报告】原文呈现给用户**(从 `═══` 标题到汇总结束,用代码块包裹)
2. 附一段简要结论:来源 session 是哪个、命中几个文件、是否有漏报

报告里需向用户解释的标记:
- **`[✓来源]`**:session 时间 ≤ 区间最晚 commit,是这次提交的来源
- **`⚠漏报`**:被 qunar 过滤不上报,但实际改了 qunar 仓库文件 → 服务端漏了这部分贡献
- **操作目录 (cwd)**:session 在哪个目录工作;`(跨仓库操作)` 标注不同仓库 basename

### Step 2:深入上报诊断(有漏报或用户问上报问题时)

```bash
python <skill_dir>/scripts/local_diagnose.py <repo> --tag <r-tag> --check-upload
```

跑完后同样**把【上报诊断报告】原文呈现给用户**,再附结论:哪些 session 不上报、原因、修复建议。
报告含每个 session 的三关判定(目录归属/上下文解析/白名单)+ 修复建议。
规则细节见 [references/qunar-upload-rules.md](references/qunar-upload-rules.md)。

### Step 3:交叉验证(确认来源 session 的具体改动)

```bash
python <skill_dir>/scripts/local_diagnose.py --detail <session_id> -o detail.md
```

导出该 session 的完整改动明细(Edit 的 old/new、Write 的 content、patch 的 unified_diff)。
**若用了 `-o` 导出文件,告诉用户文件路径;若输出到终端,把明细原文呈现给用户**。
再与 `git diff <prev_tag>..<current_tag>` 逐行比对,验证 AI 改动是否覆盖全部提交内容。

## 命令选择决策树

| 场景 | 命令 |
|------|------|
| 默认排查(近7天窗口) | `local_diagnose.py <repo> --tag <tag>` |
| 有文件未命中 / 要全量扫描 | 加 `--all` |
| 看上报判定 + 修复建议 | 加 `--check-upload` |
| 看某个 session 改了啥 | `--detail <session_id> -o report.md` |
| 不指定 tag | 默认取最新 r-tag |
| 自定义回溯天数 | `--recent-days 14` |

## 调用约定

- **脚本路径(`<skill_dir>`)**:指本 skill 的安装目录,跨平台不同,不要写死具体用户名路径:
  - Unix/macOS:`~/.claude/skills/local-diagnose`(shell 会自动展开 `~`)
  - Windows:`%USERPROFILE%\.claude\skills\local-diagnose`(或用 `~` 让 Python 的 `os.path.expanduser` 展开)
  - **示例**:`python ~/.claude/skills/local-diagnose/scripts/local_diagnose.py <repo> --tag <tag>`
  - 跑命令前若不确定路径,先 `ls ~/.claude/skills/local-diagnose/scripts/` 确认存在
- **排查仓库路径(`<repo>`)**:用户要排查的目标 git 仓库,**每次不同**。优先用当前工作目录(用户通常在项目空间里排查):先 `git rev-parse --show-toplevel` 判断是否在仓库内,在则直接用,不在则问用户要路径。不要假定固定路径。
- **依赖**:仅 Python 3.10+ 标准库,无需 pip 安装。
- **本机 session 来源**:自动扫 `~/.claude/projects/**/*.jsonl` 和 `~/.codex/sessions/**/*.jsonl`(配置在 `config.json`,可改)。
- **配置**:`config.json` 含 timezone(默认 Asia/Shanghai)、recent_days(默认 7)、session glob 路径。

## 报告标记速查

| 标记 | 含义 |
|------|------|
| `[✓来源]` | session 时间 ≤ 区间最晚 commit,本次提交来源 |
| `⚠漏报` | 被 qunar 过滤但改了 qunar 仓库文件,服务端漏统计 |
| `(跨仓库操作)` | session cwd 的仓库 basename 与排查仓库不同 |
| `patch_apply_end×N` | Codex 应用 patch 的次数 |
| `Edit×N` / `Write×N` | Claude 编辑/写入的次数 |

## 常见排查场景

- **「出码率偏低」**:先跑 Step 1,看是否有 `⚠漏报`(服务端漏了 session)或文件未命中(`--all` 重试)。
- **「这个 tag 是谁写的」**:Step 1 找 `[✓来源]` session,Step 3 导出明细交叉验证。
- **「session 为什么没上报」**:Step 2 看三关判定哪关失败,按修复建议处理。
- **「跨仓库改了文件」**:看操作目录分布区,`(跨仓库操作)` 标注的 session 是跨仓库,如实呈现不预判。

## 注意事项

- **commit 作者 ≠ r-tag 用户**:按 commit 作者搜 session,搜不到再切 r-tag 用户。本工具按时间窗口扫全部本机 session,不依赖用户名。
- **git 优先于 workspace**:目录既是 git 仓库又有 `.qunar-workspace` 时,qunar 按 git 上下文处理,workspace 旁路不生效。详见 references。
- **不修改任何数据**:本工具只读分析,不改动 session 文件、git 配置或仓库内容。
