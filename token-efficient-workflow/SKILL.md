---
name: token-efficient-workflow
description: 控制 Codex token 消耗并治理长会话。适用于 token 花费异常、单会话很长、测试或日志产生大量工具往返、上下文持续膨胀，以及需要临时 worker、隔离图片或 OCR 审查、生成交接、压缩当前会话或按阶段切换到新 thread 的任务。
---

# Token Efficient Workflow

目标是用更少的模型往返和活跃上下文完成同样的工作，同时保留可复查证据。

## 成本原则

优先减少以下两项，而不是只更换模型或降低验证标准：

1. 单次模型请求携带的上下文。
2. 一个任务中的模型请求次数。

工具输出先落盘并在本地处理。模型只读失败摘要、关键堆栈和证据路径。验证由批处理脚本内部循环，不要让模型在每次命令、截图或 OCR 后重新判断。

视觉准确性优先。需要模型理解图片内容或判断视觉状态时，交给多模态大模型处理。像素、几何或元素树脚本只做辅助取证，不能替代模型对图片的判断。

## 与设备验收 skill 协作

当本 skill 与 Android、iOS 或其他物理设备验收 skill 同时加载时，按以下优先级执行：

1. 用户在当前任务中的平台范围、明确延期和限制。
2. 适用的 `AGENTS.md`、项目规则和设备验收安全门禁。
3. 平台验收 skill 的执行方式、证据要求和完成门禁。
4. 本 skill 的上下文与请求次数优化。

本 skill 只优化上下文和请求次数，不得减少必要断言、设备与代码来源证明、真实交互、原始证据保存或清理检查。

- 平台 skill 要求通过 `spawn_agent` 执行物理设备验收时，该 worker 是设备执行层，不能用 `worker_thread.py`、普通 ephemeral thread 或只读审计替代。
- 此时默认使用文件式 `spawn_agent` worker：主 agent 写自包含任务文件，以 `task_name: "filetask_<唯一标识>"`、`agent_type: "worker"`、`fork_turns: "none"` 启动。worker 通过全局 `AGENTS.md` 的 `filetask_` 规则读取任务并写结果，不继承主会话历史，也不依赖不可读的 `message`。
- `worker_thread.py` 的 ephemeral worker 仍是通用独立任务方案，但不能替代平台 skill 指定的 `spawn_agent` worker。文件发现协议不可用时，才回退到 `spawn_agent + fork_turns: "all"` 并接受继承历史成本。
- 主 agent 必须先加载平台 skill 并下发精确任务。设备 worker 直接完成清单，不再次加载同一平台 skill，不调用 subagent，不创建 ephemeral thread 或视觉 reviewer；需要视觉判断时保存原始证据并交回主 agent。
- 设备 worker 达到上下文或请求限制时，不得递归委派。它应完成当前原子用例、执行必要清理，并返回包含已完成项、失败项、剩余项和证据路径的检查点 JSON。主 agent 复核后，才可串行派发下一段同设备验证。
- 通用 ephemeral worker 的并发规则不能覆盖设备验收 skill 的独占约束。不同设备只有在设备、端口、会话和证据目录完全隔离时才能并行。

## 文件式 subagent 交接

需要 `spawn_agent` worker 时，默认用本机文件承载任务书和结构化结果。这个方案不依赖 `fork_turns: "none"` 下不可读的 `message`：worker 通过 canonical `task_name` 的 basename 找到固定任务文件。它不改变 worker 的职责和验收门禁。

固定路径与生命周期：

- 任务文件：`~/.codex/subagent-tasks/<basename>.json`
- 结果文件：`~/.codex/subagent-tasks/<basename>.result.json`
- 每个 worker 使用唯一 `task_name`，避免并发覆盖。
- 主 agent 使用 `task_name: "filetask_<唯一标识>"` 和 `fork_turns: "none"` 启动 worker；任务正文放在文件中，不放进可能不可读的 `message`。
- worker 从文件读取完整任务，并把详细结果写入结果文件。worker 的最终回复只返回状态、关键结论、证据路径和结果文件路径，避免把大段过程重新灌入主上下文。
- 主 agent 必须打开结果文件并独立复核关键证据，不能把“结果文件已生成”当成通过。
- 主 agent 复核或终止 worker 后必须删除任务文件和结果文件；目录为空时一并删除。需要长期保留的结论、截图、日志或其他证据，先写入仓库或正式验证目录。

任务文件仍须自包含，至少写明目标、仓库与基线、设备或入口、执行步骤、关键断言、证据保存位置、权限边界、停止条件，以及失败或超时时也要写回结果文件的要求。不要只写一个文件名让 worker 猜上下文。

边界与教训：

- `fork_turns: "none"` 下 `message` 正文仍可能进入当前 provider 无法读取的 `encrypted_content`，所以不能声称任务消息可读。已验证可行的原因是 worker 能看到 canonical task name，并按 `filetask_` 规则读取磁盘文件。
- 文件协议避免继承完整主会话历史，也避免把长任务和长结果放进模型消息；它不是“零上下文”，worker 仍会加载系统规则、适用的 `AGENTS.md`、skill 和任务文件。
- 只有文件发现协议不可用，或普通非文件式 `spawn_agent` 无法改用文件时，才回退到 `fork_turns: "all"`。回退会继承主会话历史，必须明确承担这部分 token 成本。
- 文件式交接不能把平台 skill 指定的 `spawn_agent` worker 替换成 ephemeral thread、普通会话或只读审计。
- worker 不递归调用 subagent，不修改其他 worker 的任务或结果文件，不回退其他人的改动。详细过程写入结果文件或正式证据目录，不追加到共享任务文件。

## 决策规则

默认限制：

- 活跃上下文：`150000 token`
- 单会话模型请求：`50`

达到任一限制时：

1. 剩余工作如果能写成有边界的子任务，立即交给文件式 `spawn_agent` worker；任务不要求 `spawn_agent` 且更适合虚拟 thread 时，再交给 ephemeral worker thread。
2. 剩余工作必须依赖当前交互上下文时，生成交接并压缩当前 thread。
3. 不因达到阈值而新建持久化主 thread。

ephemeral worker 不需要等待大阶段结束。只要同时满足以下条件就可以立即创建：

1. 子任务有明确目标、输入、验收条件和停止条件。
2. 子任务不需要用户在当前对话里连续追问。
3. 执行期间不会与其他 worker 同时修改同一工作区。

持久化主 thread 只在用户可见的主对话确实需要跨阶段继续时轮换。阈值触发的交接不代表立即轮换。禁止仅因为达到 token 或请求数限制就创建新的持久化主 thread，也禁止在一个 turn 尚未结束时创建会继续修改同一代码区域的并行 thread。

## 工作流程

1. 尽量把同一场景的命令、等待、OCR、断言和日志收集封装成一次命令。只让模型读取最终摘要。
2. 上下文接近限制时，把继续任务所需的信息写入交接文件，详细格式见 [references/handoff-schema.md](references/handoff-schema.md)。
3. 持续在当前 thread 工作，并依赖 `context-ledger` 的归档与压缩能力保留精确事实源。
4. 大阶段完成且仍需继续时，先预演，再写入 pending 轮换请求：

```bash
python3 scripts/thread_rotation.py --dry-run
python3 scripts/thread_rotation.py --prepare
```

不要在旧 thread 的当前 turn 内直接创建或归档 thread。`--prepare` 只写请求；当前 turn 真正结束后，已安装的 `Stop` Hook 才执行 `thread/start -> turn/start -> thread/archive(old)`。存在 pending 请求时，Hook 会跳过旧的 TTFT 压缩，避免两个操作同时修改旧 thread。

Hook 命令变化后，Codex 会将其视为新的未信任 Hook。首次使用前必须在桌面端 `/hooks` 页面审查并信任；未信任时不要宣称自动轮换已经生效。

默认从 `CODEX_THREAD_ID` 读取旧 thread，从 `~/.codex/token-efficient-workflow/handoffs/<thread-id>.json` 读取交接文件。

检查当前会话是否触及限制：

```bash
python3 scripts/session_budget.py
```

该脚本只给出 `continue` 或 `offload_or_compact`，不会创建 thread。

## 临时 worker thread

使用 `scripts/worker_thread.py` 把有边界的子任务交给全新的 ephemeral thread：

```bash
python3 scripts/worker_thread.py --manifest /absolute/path/worker.json --dry-run
python3 scripts/worker_thread.py --manifest /absolute/path/worker.json --timeout 900
```

适合立即 offload 的任务包括：

- 独立验证、真机日志分析和失败原因提取
- 有明确范围与验收条件的代码子任务
- 视觉截图审查
- 文档、埋点或配置的只读审计
- 需要多轮工具调用但不需要用户实时参与的工作

worker 使用 `thread/start(ephemeral=true)`，不继承主会话历史，也不进入常规会话列表。脚本等待 worker 完成后只把结构化结果和结果文件路径返回主会话。完整原始输出保存到 `~/.codex/token-efficient-workflow/ephemeral-workers/`。

执行约束：

- `mode="read-only"` 的 worker 可以并行。
- `mode="workspace-write"` 的 worker 对同一工作区串行执行，脚本用文件锁阻止并发写入。
- 一个 worker 必须在清单里写明目标、相关上下文、验收条件和停止条件。
- 设备验收的清单必须写入平台硬门禁、允许的设备/入口、禁止端口或禁止替换 App 等边界；ephemeral worker 不继承主会话历史，不能假设它知道主会话里的规则。
- worker 禁止再次创建 thread、调用 subagent、递归加载同类 skill 或继续委派。
- ephemeral thread 完成后不能从会话列表恢复。需要保留的信息必须写入仓库或结果文件。
- manifest 是临时传输文件，worker 完成或终止后删除；脚本生成的 `~/.codex/token-efficient-workflow/ephemeral-workers/<worker_id>.json` 保留作为审计记录。
- 用户仍需要继续对话的主 thread 必须保持持久化，不能用 ephemeral thread 代替。

清单格式见 [references/ephemeral-worker-manifest.md](references/ephemeral-worker-manifest.md)。

运行在 `worker_thread.py` 创建的 ephemeral worker 内时，当前 thread 已经是最终执行层。禁止再次 offload、创建 thread、启动视觉 reviewer、调用 subagent 或继续委派；直接完成清单并返回一次 JSON。

## 证据分工与 OCR 边界

- 结构事实：WDA 元素树、logcat、运行时 bundle/二进制来源、像素几何和相机参数等可复算数据。平台 API 直接给出精确结构时，以该结构为断言事实源。
- 文本识别：OCR 用于平台 skill 明确要求的页面等待、文本定位和辅助文案断言。OCR 命中只证明相应文本可被识别，不能单独证明布局、层级、遮挡或整体视觉正确。
- 视觉验收：最终判断页面是否“看起来正确”、元素是否重叠或被裁切、间距和样式是否符合期望时，把相关原始截图交给 `visual_review_thread.py`。本地 OCR 结果不能冒充多模态视觉结论。
- 平台验收 skill 指定 OCR 轮询时，保留该等待流程；最终结果仍以 WDA/日志/几何等结构事实和必要的视觉 reviewer 结论交叉验证。

## 图片与视觉审查隔离

截图进入普通长会话后会在后续每次模型请求中重复携带。所有需要提交给模型理解的图片，包括视觉验收和图片 OCR，默认通过 ephemeral visual worker 处理。主会话只接收结构化文本、状态和证据路径，不直接加载图片。

图片入口遵循以下规则：

- 截图、相册或视觉工具先把图片保存为本地原图，只向主会话返回路径和元数据，不返回 base64、图片内容或缩略图。
- 主会话不得为了判断页面直接调用 `view_image`；不要把图片贴进当前对话。需要判断时写入清单并调用 `visual_review_thread.py`。
- 用户直接粘贴进当前会话的图片已经进入主上下文，无法事后撤销。立即把可用原图落盘，后续只把路径交给 visual worker，禁止再次把同一图片加载进主会话。
- 本地 OCR 可用于平台 skill 要求的等待、定位和辅助断言，但不得用来代替最终视觉判断。需要模型读图时，不先缩放、压缩或用本地 OCR 改写原图；直接把原始图片提交给 visual worker。像素脚本只用于尺寸、颜色或几何辅助取证。

使用 `scripts/visual_review_thread.py` 创建临时视觉审查 thread：

```bash
python3 scripts/visual_review_thread.py --manifest /absolute/path/review.json --dry-run
python3 scripts/visual_review_thread.py --manifest /absolute/path/review.json --timeout 300
```

脚本通过 `thread/start` 创建 `ephemeral=true` 的全新 thread：

- 不继承主会话历史或图片上下文。
- 不进入常规会话列表。
- 只读、无文件修改能力。
- 原始截图以 `detail="original"` 交给多模态模型，不先缩放或改写。
- 按“视觉审查单元”拆分，不是机械地一图一 worker：独立单图可单独处理；需要对比的期望图、实际图和关联状态必须放进同一个 worker。
- 模型直接判断视觉、文本、颜色、间距、裁切、遮挡、层级和交互状态。
- 支持 `visual_acceptance` 和 `ocr_extract` 两种任务。前者返回 `pass/fail/unverified` 与 findings；后者返回文字块、不确定项和 `complete/unverified`。
- 完整结果落盘，主会话只接收限长结构化结果和文件路径。

清单格式见 [references/visual-review-manifest.md](references/visual-review-manifest.md)。WDA 或元素树能直接给出精确结构时可以作为事实源；从截图读字或判断文字是否可见时使用 `ocr_extract`；判断页面是否“看起来正确”时使用 `visual_acceptance`。两者都不得用本地 OCR 结果冒充模型结论。

缓存键由图片 SHA-256、规范化清单、任务类型、Prompt 版本和输出 Schema 版本共同决定。同一输入重复提交时直接返回缓存结果，不再启动模型；解析失败的输出不写入缓存。完整审查记录保存在 `~/.codex/token-efficient-workflow/visual-reviews/`，缓存保存在 `visual-review-cache/`。

默认最多同时运行 `2` 个视觉 worker，可通过 `TOKEN_WORKFLOW_VISUAL_CONCURRENCY` 调整，范围 `1-16`。并发槽已满时返回 `blocked`，不得绕过脚本继续并发调用。同一缓存键使用文件锁去重，避免相同截图同时触发两次模型请求。

视觉或 OCR reviewer 无法判断时返回 `unverified`。不得将缺少期望图、截图分辨率不足、状态不匹配、文字歧义或局部不可见的场景自动判为通过或完整识别。

运行在 `visual_review_thread.py` 创建的临时 reviewer thread 内时，当前 thread 已经是最终视觉审查层。禁止再次调用该脚本、创建下一层 thread 或继续委派，直接审查已附加的原始图片并返回一次 JSON。

视觉 thread 是临时 worker 的专用形式；如果任务只包含截图和视觉判断，优先使用专用脚本，不要把它放进通用代码 worker。

## 轮换不变量

- 持久化主 thread 使用 `thread/start` 创建空 thread，不使用 `fork`，避免继承旧历史。
- 每个任务同时只保留一个活动 thread。
- 新 thread 必须读取交接文件并以仓库当前状态为准，不依赖旧对话记忆。
- 新 thread 的首条继续任务未被接受时，保留旧 thread，不归档。
- 首条任务确认接受后再归档旧 thread。
- 归档失败时保留新 thread并明确报告旧 thread尚未归档，禁止重复创建第三个 thread。
- 重复执行同一旧 thread 的轮换必须保持幂等；已经完成时直接返回已有新 thread。
- 不修改全局 Hook 或压缩阈值，除非用户明确要求启用自动 Hook。

## 交接内容

交接文件应控制在一个很小的 JSON 文档内，只写继续任务所必需的状态：

- 目标与当前阶段
- 已确认事实
- 修改文件与证据路径
- 已通过、失败和未验证项
- 下一步动作与停止条件
- `"continue": true`

不要复制完整日志、源码、工具输出或聊天摘要。需要复核原文时写本地路径和关键定位信息。
