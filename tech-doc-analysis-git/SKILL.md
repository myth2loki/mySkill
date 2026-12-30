---
name: tech-doc-analysis-git
description: 根据 PRD、接口文档、测试用例、图片等输入自动生成前端项目技术设计文档，支持 H5 活动页、React Native、微信小程序、鸿蒙 ArkTS、Node BFF 等项目类型。同时支持基于 Git 提交历史自动校准技术文档与代码实际状态的一致性，消除文档与实现之间的差异。当用户请求编写技术文档、设计文档，或执行校准命令时触发此 skill。
---

# tech-doc-analysis-git(技术文档生成)

根据对话、PRD 文档、接口文档、测试用例、图片等输入，自动生成前端项目技术设计文档。输出格式参考 `assets/design-template.md`，支持按项目类型动态筛选章节。同时支持通过 Git 提交历史自动检测并校准文档与代码之间的版本漂移。

适用项目类型：H5 活动页、React Native、微信小程序、鸿蒙 ArkTS、Node BFF 等。

## 触发条件

### 文档生成模式

检测到以下任一信号时触发：

- 用户输入包含"写技术文档"、"写设计文档"、"根据 PRD 生成文档"等意图
- 工作目录存在 `prd.md`、`design-doc.md`、`api-doc.md`、`*spec.js`、`*test.js`、切图目录等

### 文档校准模式（Git 漂移检测）

以下命令直接触发校准模式，不重新生成文档，仅基于现有文档检测与代码的漂移：

- "校准技术文档"
- "根据 git 更新设计文档"
- "同步文档与代码"
- "diff 一下文档和代码"

可选参数（可在同一句中提供）：
- 时间范围："从昨天以来"、"最近一周"、"从 2024-01-01 以来"
- Commit 区间："从 a1b2c3d 到 HEAD"、"对比 main 和 feature-x"

## Bundled Resources

### References

- `references/template-structure.md` — 定义技术设计文档的标准章节清单，以及各项目类型的动态筛选矩阵（H5 / RN / 小程序 / 鸿蒙 / BFF）。执行"步骤 3：确定章节清单"时加载。
- `references/information-extraction.md` — 定义从 PRD、接口文档、代码、图片中结构化提取信息的详细规则。执行"步骤 2：信息扫描"时加载。
- `references/project-patterns.md` — 汇总各技术栈（H5、RN、小程序、鸿蒙、BFF）的常见目录结构、状态管理方案、接口调用模式等，用于缺失信息推断。执行步骤 2、4 时按需加载。
- `references/git-diff-analysis.md` — 定义从 Git diff 中结构化提取代码事实的方法，用于校准模式。执行"步骤 6"时加载。

### Assets

- `assets/design-template.md` — 技术设计文档的标准 Markdown 模板。执行"步骤 5：整合与输出"时作为格式基准。
- `assets/calibration-report-template.md` — 校准模式下对话展示的校准报告模板。执行"步骤 6d"时作为格式基准。

## 工作流

### 步骤 1：初始化与信息扫描

1. 确认文档范围和目标读者。
2. 扫描当前工作目录，自动识别以下文件：
   - PRD：`prd.md`, `README.md`, `design*.md`, `需求*.md`
   - 接口：`api*.md`, `swagger*.json`, `*.yaml`, `interface*.md`
   - 测试用例：`*spec.js`, `*test.js`, `__tests__/` 目录
   - 图片资源：`assets/`, `images/`, `切图/`, `pics/`, `*.png`, `*.jpg`, `*.webp`, `*.gif`
3. 若发现相关文件，读取并提取关键信息；若无，通过对话收集。
4. 加载 `references/information-extraction.md` 执行结构化提取。

### 步骤 2：识别项目类型

根据文件特征或用户输入判断项目类型。展示识别结果并确认。

识别信号：
- `package.json` 依赖 `@qnpm/react-qunar` / `react` → H5 活动页
- `package.json` 依赖 `react-native` → React Native
- `package.json` 依赖 `@tarojs` / `miniprogram` → 微信小程序
- 存在 `*.ets` 文件或依赖 `@qunar/react_native_openharmony` → 鸿蒙 ArkTS
- 存在 `app.js` / `pom.xml` / 无前端视图文件 → BFF / Node 中间层

### 步骤 3：确定章节清单

加载 `references/template-structure.md`，根据项目类型筛选必含和可选章节。展示拟生成的章节清单，确认或调整。

默认章节筛选规则：
- **H5 活动页**：功能概述、接口、状态机、主组件 State、目录结构、关键交互设计、切图与热区映射、CMS 可配 Props、图片 URL 列表
- **React Native 组件**：功能概述、接口、状态机、目录结构、关键交互设计、CMS 可配 Props
- **微信小程序**：功能概述、接口、状态机、主组件 State、目录结构、关键交互设计、CMS 可配 Props、切图与热区映射
- **鸿蒙 ArkTS**：功能概述、接口、目录结构、关键交互设计、类型映射、状态管理
- **BFF / Node**：功能概述、接口、目录结构、状态机、数据流

### 步骤 4：逐章节生成

按以下优先级逐章生成：

1. 功能概述
2. 接口定义
3. 状态机 / 流程图
4. 主组件 State / Props（如适用）
5. 目录结构
6. 关键交互设计
7. 切图与热区映射（如适用）
8. CMS 可配 Props（如适用）
9. 图片 URL 列表（如适用）

每章生成规则：
- 优先从已扫描的文档中提取事实，严禁编造不存在的信息
- 事实缺失时，基于 `references/project-patterns.md` 推断并标注【待确认】
- 复杂逻辑使用 Mermaid 图表示
- 代码示例使用 Markdown 代码块，注明语言类型
- 接口字段、State 字段、图片编号需在全文保持一致

### 步骤 5：整合与输出

1. 合并所有章节为完整 Markdown 文档，以 `assets/design-template.md` 为格式基准。
2. 检查一致性：接口字段名、State 字段名、图片编号是否前后对应。
3. 输出到 `skill/<project-name>-design.md` 或用户指定路径。
4. 在文档顶部插入 `**日期**：YYYY-MM-DD`，作为后续校准的基准时间戳。
5. 提示用户 review 并标记【待确认】项。

### 步骤 6：Git 校准与一致性校验（校准模式专用）

当用户通过独立校准命令触发时，跳过步骤 1~5，直接执行本步骤。

#### 6a：定位现有文档与解析 Git 范围

1. 扫描 `skill/<project-name>-design.md` 或用户指定路径的现有文档。
2. 解析 Git 扫描范围（优先级从高到低）：
   - 用户显式指定：解析 commit 区间（如 `a1b2c3d..HEAD`）或时间范围
   - 文档头部日期：读取文档顶部的 `**日期**：YYYY-MM-DD`，执行 `git log --since="文档日期"`
   - 兜底策略：若以上均无效，询问"从哪个时间点或 Commit 开始校准？"
3. 执行 `git log --oneline --name-only <范围>` 和 `git diff <base>..<head>`，提取变更文件清单与具体代码 diff。
4. 加载 `references/git-diff-analysis.md` 执行结构化提取。

#### 6b：提取代码事实

从 diff 中结构化提取以下代码真实状态：

| 提取维度 | 来源示例 |
|---|---|
| 接口变更 | `+ export const fetchNewApi` / `- deleteOldApi` |
| State/Props 变更 | `+ const [newState, setNewState]` |
| 目录结构变更 | `+ src/components/NewComp/` |
| 类型变更 | `+ interface NewProps { ... }` |
| 事件/交互变更 | `+ onClick={handleSomething}` |
| 配置变更 | `+ cmsConfig.xxx` |

#### 6c：文档-代码 Diff

将 6b 提取的代码事实与现有技术文档逐项比对，分类标注：

- **文档已过时**：文档存在，但代码中已删除或已修改
- **文档缺失**：代码中存在，但文档未覆盖
- **文档多余**：文档描述的功能在代码中无任何实现痕迹
- **文档一致**：文档与代码匹配

#### 6d：生成校准报告（对话展示）

在对话中按 `assets/calibration-report-template.md` 的结构展示校准报告，**不直接修改原文**，先供用户 review。

#### 6e：输出更新后的完整文档

用户确认校准报告后：

1. **版本备份**：将当前文档复制为 `skill/<project-name>-design.v<N>.md`（N 为当前版本号，从 1 递增）
2. **插入变更日志**：在文档最顶部插入 `## 文档变更日志` 表格，记录本次校准的日期、Git 范围、变更摘要
3. **应用修正**：根据校准结果更新文档内容，删除过时描述，补充缺失内容，移除多余内容
4. **覆盖输出**：将更新后的完整文档覆盖原文件
5. **完成提示**：告知用户备份文件路径，提示 review 剩余的【待确认】项

## 输出规范

- 语言：简体中文
- 格式：Markdown
- 代码块需标注语言类型（javascript、typescript、java、kotlin 等）
- 表格对齐使用标准 Markdown 语法
- Mermaid 图使用代码块包裹，标注 `mermaid`
- 所有【待确认】项需用粗体标注并集中列出

## 禁止事项

- 禁止编造不存在的接口 URL、字段名、业务逻辑
- 禁止在未经用户确认的情况下假设技术栈
- 禁止输出与输入源矛盾的信息
- 禁止在校准阶段忽略 git 中已删除的接口、字段或组件
- 禁止将 commit message 中的个人备注直接作为文档事实，必须结合 diff 验证
