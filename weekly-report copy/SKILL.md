---
name: weekly-report
description: |
  用于自动生成工作周报的skill。通过整合git提交记录、工作截图OCR、
  需求文档/会议纪要提取、以及用户文本输入，自动生成结构化的周报草稿，
  用户修改确认后输出为docx格式（与模板一致的4列表格结构）。
  触发词：写周报、生成周报、weekly report、本周总结、工作周报、
  整理周报、出周报、周报生成、写本周总结、生成工作周报
---

# Weekly Report 周报生成

## Overview

整合多源工作素材，自动生成周报。支持：
- **Git提交采集**：拉取指定项目、分支、时间范围的commit记录
- **照片OCR识别**：工作截图等图片的文字提取
- **文档内容提取**：docx/txt/pdf等文档的文本提取
- **文本输入补充**：用户直接输入额外工作内容、问题思考、下周计划
- **周期自动计算**：输入日期自动算出本周一至周日的周期范围
- **草稿生成**：AI根据素材和模板生成markdown草稿，用户修改后输出docx
- **docx生成**：generate.py将确认的markdown草稿转换为与模板完全一致的4列表格docx

## When to Use

当用户需要：
- 写本周工作周报
- 整理一周工作内容
- 生成工作周报文档
- 汇总git提交和项目进度

触发短语示例：
- "帮我写周报"
- "生成周报"
- "weekly report"
- "本周总结"
- "工作周报"
- "整理周报"
- "出周报"
- "周报生成"
- "写本周总结"
- "生成工作周报"

## How to Use

### 前置依赖

```bash
# 安装Python依赖
pip install -r ~/.workbuddy/skills/weekly-report/scripts/requirements.txt

# macOS安装OCR引擎（必需）
brew install tesseract
```

### 使用流程

#### 1. 收集素材

运行 `collect.py` 收集所有素材，**当提供 `--repo` 时，会自动扫描项目目录中的 .md/.docx/.txt 文档**并提取关键信息（项目名称、任务编号、背景/目的等）：

```bash
python3 ~/.workbuddy/skills/weekly-report/scripts/collect.py \
  --name "王乾宇" \
  --date "2026-04-15" \
  --repo "/path/to/project" \
  --branch "main" \
  --since "2026-04-09" \
  --images "/path/to/screenshot1.png,/path/to/screenshot2.jpg" \
  --docs "/path/to/doc1.docx,/path/to/doc2.txt" \
  --notes "额外的文字备注" \
  --output "/tmp/weekly_materials.md"
```

#### 2. 生成周报草稿

将收集到的素材摘要交给AI，AI根据参考模板生成结构化的周报markdown草稿。

草稿格式示例（**Markdown表格格式**，与最终docx模板一致）：
```markdown
2026.4.15

| 姓名 | 王乾宇 | 周期 | 2026.4.9-2026.4.15 |
| --- | --- | --- | --- |
| 本周工作 | **业务需求：**<br>**【FD-400784】项目名称**<br>  - 背景：...<br>  - 进度：...<br><br>**技术需求：**<br>**【FD-404449】项目名称**<br>  - 背景：...<br>  - 进度：... |  |  |
| 问题与思考 | 1. ...<br>2. ... |  |  |
| 下周计划 | 1. ...<br>2. ... |  |  |
```

#### 3. 用户修改草稿

用户查看并修改markdown草稿内容，保存为文件（如 `/tmp/weekly_draft.md`）。

#### 4. 输出docx

确认草稿后，运行 `generate.py` 生成与模板格式完全一致的docx文件：

```bash
python3 ~/.workbuddy/skills/weekly-report/scripts/generate.py \
  --input "/tmp/weekly_draft.md" \
  --output "/tmp/周报.docx"
```

生成结果：
- 4列表格结构（与模板完全一致）
- 第1行：姓名 | 值 | 周期 | 值
- 第2行：本周工作 | 业务需求+技术需求内容（**注意**： `**` 标记在 docx 中会直接去除，不会加粗） | 空 | 空
- 第3行：问题与思考 | 思考内容 | 空 | 空
- 第4行：下周计划 | 计划内容 | 空 | 空

### 参数说明

| 参数 | 必需 | 说明 |
|------|------|------|
| `--name, -n` | ✅ | 姓名 |
| `--date, -d` | ❌ | 周报日期（默认当天），自动计算本周周期 |
| `--repo, -r` | ❌ | Git仓库路径（不提供则跳过git采集） |
| `--branch, -b` | ❌ | Git分支名（默认main） |
| `--since` | ❌ | git log起始日期（默认本周一） |
| `--images` | ❌ | 图片路径，逗号分隔 |
| `--docs` | ❌ | 文档路径，逗号分隔 |
| `--notes` | ❌ | 额外文本备注 |
| `--output, -o` | ❌ | 输出文件路径（默认stdout） |

#### generate.py 参数

| 参数 | 必需 | 说明 |
|------|------|------|
| `--input, -i` | ✅ | 输入的markdown草稿文件路径 |
| `--output, -o` | ✅ | 输出的docx文件路径 |

### 模板结构

**Markdown表格格式（与docx 4列表格一致）：**
```markdown
2026.4.15

| 姓名 | 王乾宇 | 周期 | 2026.4.9-2026.4.15 |
| --- | --- | --- | --- |
| 本周工作 | **业务需求：**<br>**【FD-xxx】项目名称**<br>  - 背景：...<br>  - 进度：...<br><br>**技术需求：**<br>**【FD-xxx】项目名称**<br>  - 背景：...<br>  - 进度：... |  |  |
| 问题与思考 | ... |  |  |
| 下周计划 | ... |  |  |
```

**对应生成的docx结构：**
- 第1行：姓名 | 值 | 周期 | 值
- 第2行：本周工作 | 业务需求+技术需求内容 | 空 | 空
- 第3行：问题与思考 | 思考内容 | 空 | 空
- 第4行：下周计划 | 计划内容 | 空 | 空

## Workflow

执行周报生成的完整流程：

1. **确认参数**
   - 姓名（必需）
   - 周报日期（默认当天，自动计算本周一至周日周期）
   - git项目路径、分支名、起始日期（可选）
   - 照片路径（可选）
   - 文档路径（可选）
   - 额外文本备注（可选）

2. **运行 collect.py 收集素材**
   ```bash
   python3 ~/.workbuddy/skills/weekly-report/scripts/collect.py [参数]
   ```

3. **生成周报草稿**
   - 将collect.py输出的素材摘要交给AI
   - AI根据模板结构生成markdown格式的周报草稿
   - 包含：业务需求、技术需求、问题与思考、下周计划
   - **每条项目信息必须包含目的（目的）**，说明该需求的背景或目标
   - **不要列提交次数**，不要写"共 X 次提交"、"自 X 以来"等提交统计信息
   - **项目标题用 `**` 包裹**（如 `**【FD-xxx】项目名称**`），docx 会渲染为粗体
   - 分类标题（`**业务需求：**`、`**技术需求：**`、`**Bug修复：**`）也用 `**` 包裹
   - **将工作中的难点总结到"问题与思考"中**：根据提交日志中的 fix/refactor 类提交，提炼出有技术难度或排查过程复杂的问题
   - **下级内容必须缩进**：项目背景、进度等下级内容使用 `  - `（两个空格+短横线）缩进

4. **用户修改确认**
   - 用户查看markdown草稿
   - 修改、补充、调整内容
   - 确认无误后进入下一步

5. **运行 generate.py 输出docx**
   ```bash
   python3 ~/.workbuddy/skills/weekly-report/scripts/generate.py \
     --input "/tmp/weekly_draft.md" \
     --output "/tmp/周报.docx"
   ```
   - 生成与参考模板完全一致的4列表格结构docx

### 命令模板提示

当用户询问如何输入命令时，提供以下模板：

**Step 1 - 收集素材：**
```
生成周报
姓名：王乾宇
日期：2026-04-15
项目：/path/to/project
分支：main
图片：/path/to/img1.png,/path/to/img2.png
文档：/path/to/doc.docx
备注：额外的工作内容
```

**对应命令：**
```bash
python3 ~/.workbuddy/skills/weekly-report/scripts/collect.py \
  --name "王乾宇" \
  --date "2026-04-15" \
  --repo "/path/to/project" \
  --branch "main" \
  --images "/path/to/img1.png,/path/to/img2.png" \
  --docs "/path/to/doc.docx" \
  --notes "额外的工作内容" \
  --output "/tmp/weekly_materials.md"
```

**Step 2 - 生成docx（草稿确认后）：**
```bash
python3 ~/.workbuddy/skills/weekly-report/scripts/generate.py \
  --input "/tmp/weekly_draft.md" \
  --output "/tmp/周报.docx"
```

## Notes

- 脚本需要在Git仓库中运行才能采集git提交记录
- OCR识别准确率取决于图片质量，建议提供清晰的工作截图
- 日期默认使用当天，自动计算本周一和周日作为周期范围
- **自动扫描项目文档**：提供 `--repo` 时会自动扫描项目中的 .md/.docx/.txt 文档（README、需求文档、技术设计文档等），提取项目名称、任务编号、背景目的等关键信息作为周报素材
- 最终docx输出由generate.py处理，保持与模板完全一致的4列表格结构
- 先生成markdown草稿供用户修改，确认后再输出docx
- 分类标题和项目名称使用 `**` 包裹（如 `**业务需求：**`、`**【FD-xxx】项目名称**`），docx 输出时 `**` 包裹的内容会渲染为粗体，其余内容保持正常
- 每条项目信息需包含 **目的（目的）**，不列提交次数
- **下级内容必须缩进**：项目背景、进度等下级明细使用 `  - `（两个空格+短横线）缩进，保持层级清晰
- **将难点总结到问题与思考**：根据 commit 中的 fix/refactor 提交，提炼出有排查难度的技术问题写入"问题与思考"单元格
