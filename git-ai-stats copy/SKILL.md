---
name: git-ai-stats
description: This skill should be used when the user wants to analyze Git commit history and calculate the percentage of AI-assisted code changes. It identifies commits with AI-related keywords in commit messages and provides detailed statistics on code lines (insertions/deletions/net changes). Use when the user asks questions like "统计AI辅助编写的代码比例", "分析commit中的AI代码", "git AI statistics", "代码AI贡献度", or similar requests about measuring AI involvement in codebase development.
---

# Git AI Statistics

## Overview

统计 Git 仓库中 AI 辅助代码的比例。通过分析 commit 消息中的 AI 相关关键词，计算 AI 辅助编写的代码行数占总代码行数的百分比。

## When to Use

当用户需要：
- 统计项目中 AI 辅助编写的代码比例
- 分析特定时间段、特定作者的 AI 代码贡献
- 了解 AI 工具在项目中的使用情况
- 评估 AI 辅助开发的效果

触发短语示例：
- "统计AI辅助编写的代码比例"
- "分析commit中的AI代码"
- "git AI statistics"
- "代码AI贡献度统计"

## How to Use

### 基本用法

使用 `scripts/git_ai_stats.py` 脚本进行分析：

```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo /path/to/repo \
  --branch main \
  --author "用户名" \
  --since "2024-01-01" \
  --until "2024-12-31"
```

### 参数说明

| 参数 | 必需 | 说明 |
|------|------|------|
| `--repo, -r` | ✅ | Git 仓库路径 |
| `--branch, -b` | ❌ | 分支名（默认: main） |
| `--author, -a` | ❌ | 提交作者（支持部分匹配） |
| `--since` | ❌ | 起始时间（格式: YYYY-MM-DD） |
| `--until` | ❌ | 结束时间（格式: YYYY-MM-DD） |
| `--keywords, -k` | ❌ | 自定义 AI 关键词（逗号分隔） |
| `--verbose, -v` | ❌ | 显示详细信息 |

### 示例场景

#### 1. 统计整个项目所有时间的 AI 代码比例
```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo /path/to/project
```

#### 2. 统计特定作者在特定时间段的 AI 代码
```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo /path/to/project \
  --author "张三" \
  --since "2024-01-01" \
  --until "2024-12-31"
```

#### 3. 使用自定义关键词
```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo /path/to/project \
  --keywords "AI,Copilot,Claude,GPT,ChatGPT"
```

#### 4. 显示详细信息（包括每个 AI commit 的详情）
```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo /path/to/project \
  --verbose
```

## AI 关键词识别

### 默认关键词列表

脚本会自动识别以下关键词（不区分大小写）：
- AI / ai
- Copilot / copilot
- ChatGPT / chatgpt
- GPT
- Claude / claude
- Cursor / cursor
- assistant
- AI-assisted
- AI generated
- auto-generated
- AI辅助

### 匹配规则

- 使用单词边界匹配，避免误匹配（如 "gain" 不会匹配 "ai"）
- 不区分大小写
- 支持中英文关键词

## 输出报告说明

报告包含以下统计信息：

1. **总体统计**
   - 总 commit 数
   - 总新增行数
   - 总删除行数
   - 净增行数

2. **AI 相关统计**
   - AI 相关 commit 数（及百分比）
   - AI 相关新增行数（及百分比）
   - AI 相关删除行数（及百分比）
   - AI 相关净增行数（及百分比）

3. **关键词匹配统计**
   - 各关键词匹配次数

4. **详细 Commit 信息**（`--verbose` 模式）
   - Commit hash、日期、作者
   - Commit 消息
   - 匹配的关键词
   - 行数变更详情

## Workflow

执行统计任务的流程：

1. **确认参数**
   - 仓库路径（必需）
   - 分支、作者、时间范围（可选）
   - 是否需要自定义关键词

2. **执行脚本**
   ```bash
   python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py [参数]
   ```

3. **解读结果**
   - 向用户解释百分比含义
   - 高亮关键发现（如 AI 代码占比、主要使用的 AI 工具等）

4. **提供建议**（可选）
   - 如果 AI 占比很高，可以讨论 AI 工具的效果
   - 如果占比很低，可以分析原因（关键词识别不全、团队习惯等）

### 命令模板提示

当用户询问如何输入命令时，提供以下模板：

```
统计AI代码行数占比
目录：[仓库路径]
分支：[分支名]
时间：[起始时间]
用户：[作者名]
```

**示例：**
```
统计AI代码行数占比
目录：/Volumes/extended/developer/rnProjects/gonglue/gl_home_rn/
分支：FD-400784_5.1
时间：2026/3/25 at 14:39
用户：qianyu.wang
```

**对应命令：**
```bash
python3 ~/.workbuddy/skills/git-ai-stats/scripts/git_ai_stats.py \
  --repo "/Volumes/extended/developer/rnProjects/gonglue/gl_home_rn/" \
  --branch "FD-400784_5.1" \
  --author "qianyu.wang" \
  --since "2026-03-25 14:39" \
  --verbose
```

## Notes

- 脚本需要在 Git 仓库中运行
- 对于大型仓库，分析可能需要一些时间
- 统计基于 commit 消息中的关键词，如果开发者没有在 commit 消息中标注 AI 使用，则不会被统计
- 可以通过 `--keywords` 参数添加项目特定的 AI 标记
