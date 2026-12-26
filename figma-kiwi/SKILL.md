---
name: figma-kiwi
description: 只要输入里出现 Figma 链接（figma.com/design、file、proto、board 等，含或不含 node-id），就直接用本 skill 读取设计数据（节点树、局部节点链接、覆盖复核、真实文案、尺寸、颜色、字体、矢量），不占 REST API 或 MCP 配额、不需要 Dev/Full 席位。不要先试 Figma MCP、REST、浏览器截图或反问用户。仅在用户明确要求用 MCP/REST，或只需要看图不需要结构化数据时例外。
metadata:
  short-description: 免配额读取 Figma 数据、生成局部链接并复核覆盖
---

# 触发规则（硬性）

只要用户消息、任务描述或待处理资料里出现 Figma 链接（`figma.com/design/...`、`figma.com/file/...`、`figma.com/proto/...`、`figma.com/board/...` 等，含或不含 `node-id`），读取设计数据的通道就固定是本 skill：

1. 直接运行 `figma-kiwi`。不要先调用 Figma MCP（`get_design_context` / `get_metadata` / `get_screenshot` / `get_variable_defs`）、Figma REST、浏览器截图，也不要先让用户贴图或确认通道。
2. 不要因为“MCP 可能更快”“当前有 View 席位”“只是先看一眼”而改走 MCP。本通道不占配额、不需要付费席位，结构化数据也比 MCP 更完整。
3. 链接带 `node-id` 就用 `--node` 精确抓取；不带 `node-id` 就整份抓取后用 `tree.txt` / `links.tsv` 定位目标节点，不要因此换通道或停下来反问。
4. 抓取失败时按 [references/troubleshooting.md](references/troubleshooting.md) 排障并重试，不得静默回退到 MCP、REST、截图或旧 `scenegraph.json` 冒充当前设计事实；确实拿不到就明确报 `EXTRACTION_BLOCKED`。
5. 只有两种例外：用户明确要求使用 Figma MCP / REST；或用户只要看图、不需要结构化数据（此时截图更快）。

# Subagent 执行

- 本 skill 被加载且需要实际执行 Figma 抓取、资产发现或覆盖复核时，主 agent 必须先完整读取并解释本 `SKILL.md`，再调用 `spawn_agent`；不得把读取、总结或解释本 skill 指令的工作委派给 subagent。
- 必须使用 `agent_type: "worker"` 和 `fork_turns: "all"`。任务中明确 Figma URL、目标节点、Node 22 路径、输出目录、所需选项、等待时长和验收口径。
- worker 负责运行 `figma-kiwi`、整理输出并返回命令、退出码、输出目录、关键日志、`coverage` 状态和失败项。worker 不是唯一操作者，不得回退或覆盖他人改动。
- 主 agent 必须独立复核 `coverage.md=PASS`、节点数量一致性、目标根节点、全部容器分支和资产交接状态，区分“已通过/失败/未验证”后汇总，不得仅转述 worker 结论；失败时通过 `followup_task` 补充或停止，不得用旧 scene、相似图标或旧 CDN 地址代替当前设计事实。
- 只有用户明确要求不使用 subagent，或任务仅是解释用法、不需要执行抓取时，才由主 agent 直接处理。

# 环境预检（使用本 skill 的第一条命令）

读取 Figma 前必须先检查 Node 版本：

```bash
node -v
command -v node
```

- 最低要求：`Node v22.15+`。
- 本机已验证版本：`v22.22.2`，路径 `/Users/qitmac001356/.nvm/versions/node/v22.22.2/bin/node`。
- 系统默认 `node` 可能是 `v18.20.8`，不能直接执行本 skill；必须先 `nvm use 22`，或显式使用上面的 Node 22 绝对路径。
- 如果 `node -v` 不满足要求，不要继续执行脚本；先切换运行时，再运行 Figma 抓取命令。脚本自身也会在加载 `node:zlib` 的 zstd 前再次判定并打印当前路径与版本。

# Figma 设计稿数据读取（Kiwi 通道）

## 什么时候用它

需要 Figma 设计稿的节点结构、真实文案、尺寸、颜色、字体、矢量数据时，**一律用本 skill**（见顶部「触发规则（硬性）」），不要走 Figma MCP 或 REST API。

原因：Figma 的 Tier 1 端点（`GET file` / `file nodes` / `image`）对 **View 与 Collab 席位限 20 次/月**，官方还注明高峰时可能只有 2 次；MCP server 走同一套配额；官方 desktop server 则要求 Dev/Full 席位。OSS 里的报错长相各不相同——`429 Rate limit exceeded`、`You've reached the Figma MCP tool call limit`、`Token expired`——根因往往都是这个。

本通道改用编辑器自己的 WebSocket（`wss://www.figma.com/api/multiplayer/<fileKey>`），用 Kiwi 协议解码完整场景图：**不占配额、不需要付费席位**。

因此“先用 MCP 试一次、失败再换 Kiwi”也是错的：MCP 一旦调用就消耗配额，且失败结果不能当作设计事实。MCP 报配额/席位/token 错误时，正确动作是直接用本 skill，而不是重试 MCP。

## 用法

```bash
node ~/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs <figma-url | fileKey> [选项]
```

常用：

```bash
# 整份设计稿 + 节点树
node ~/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs \
  "https://www.figma.com/design/<fileKey>/<name>?node-id=606-25254" \
  --out ./figma-dump --tree

# 只要某个节点子树
node ~/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs "https://www.figma.com/design/<fileKey>" \
  --node 606-25254 --out ./figma-dump --tree

# 只要真实文案（最常用）
node ~/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs "https://www.figma.com/design/<fileKey>" \
  --text-only --out ./figma-dump
```

| 选项 | 说明 |
| --- | --- |
| `--out <dir>` | 输出目录，默认 `./figma-dump` |
| `--node <id>` | 只导出该节点及其子树，id 写 `606-25254` 或 `606:25254` 都行 |
| `--text-only` | 只输出 `text.txt` |
| `--tree` | 额外输出 `tree.txt`（节点树 XML） |
| `--wait <sec>` | 抓帧等待秒数，默认 35。**加大可获得更完整的增量数据** |
| `--port <n>` | Chrome 调试端口，默认自动发现 |
| `--no-auto-allow` | 禁用 Chrome 远程调试授权弹窗自动点击（排障用） |
| `--keep-tab` | 抓完不关标签页（调试用） |
| `--no-independent-fallback` | 禁用独立 multiplayer 连接兜底（仅协议排障） |

如果 Chrome 能正常选中节点、属性面板也可读，但实时抓取只解码
`JOIN_START`、`USER_CHANGES` 或缺少目标节点，脚本会自动改用**独立 multiplayer
连接**：复用当前握手请求的 Cookie/User-Agent，换一个新的 `tracking_session_id`，
再建立一条 WebSocket 接收完整同步。不要改 `version`，也不要用 `URL` /
`URLSearchParams` 重新序列化握手地址；必须保留裸参数
`file-load-streaming-compression` 和 `scenegraph-queries-initial-nodes` 的原始编码。

成功日志应包含大帧，例如：

```text
普通连接只收到连接/增量状态，改用独立 multiplayer 连接请求完整同步
独立 multiplayer 连接完成：收到 9 帧，Cookie 25 条
独立 multiplayer: 大帧=1
```

Figma 在大文件上可能使用 `nodeChangeSendMethod=chunked`：一个 zstd 流会拆成
多个 WebSocket 帧，单条 `NODE_CHANGES` 只包含前 `3000–5000` 个节点。脚本会按
zstd block 重组连续帧，不会因为看到第一个大帧就提前结束独立连接。只看到第一个
大帧、但节点总数远小于场景元数据里的 `initialNodeCountFromServer` 时，说明分块
没有闭合，不能拿这份 partial scene 做设计审计；如果节点仍然缺失，应重新打开
目标图层或提供新的局部链接。

只有独立连接兜底也失败后，才按
[references/troubleshooting.md](references/troubleshooting.md) 进入截图、Export
或停止。此时截图只能当视觉参考，不能当结构化设计事实（尺寸、坐标、文案、字体仍以
`scenegraph.json` 为准）。没有当前设计证据时必须说明 `EXTRACTION_BLOCKED`，不得用旧 scene、
相似图标或旧 CDN 地址代替当前设计事实。

## Chrome 远程调试授权（macOS 默认自动化）

Chrome 157+ 在外部应用首次连接当前浏览器实例时，会弹出原生对话框“要允许远程调试吗？”。`figma-kiwi` 连接 CDP 前会并行启动 `scripts/allow-chrome-remote-debugging.sh`，短时轮询 Chrome 的辅助功能树：

- 只匹配标题或描述包含“远程调试 / 遠端偵錯 / remote debugging”的 Chrome 原生对话框。
- 只点击该对话框内的“允许 / 允許 / Allow”按钮，不做坐标点击，也不点击“取消”或“在设置中关闭”。
- 点击后不会立即假定成功，而是继续确认弹窗是否消失；弹窗仍在时最多重试点击 5 次，每次间隔约 0.55 秒。
- CDP 首次连接失败后会自动等待授权并重连，最多尝试 4 次；授权处理后仍失败才返回可操作错误。
- 输出 `CHROME_REMOTE_DEBUG_CONSENT=clicked` 才表示弹窗已消失；`clicked_unconfirmed` 表示已执行点击但弹窗未消失，`accessibility_denied` 表示系统辅助功能权限缺失。

前提是运行 Codex 的桌面进程已在 macOS“系统设置 → 隐私与安全性 → 辅助功能”中获得授权。当前本机应勾选 `ChatGPT.app` 或 `Codex.app`。权限不足时脚本会输出 `accessibility_denied`，不会绕过系统安全提示。

需要手动验证或排障时运行：

```bash
bash ~/.codex/skills/figma-kiwi/scripts/allow-chrome-remote-debugging.sh --wait-ms 12000
```

脚本输出 `CHROME_REMOTE_DEBUG_CONSENT=clicked` 表示已点击且确认弹窗消失；`not_found` 表示当前没有目标弹窗；`clicked_unconfirmed`（退出码 11）表示点击后弹窗仍在，应重新打开授权页或手动确认。

## 前置条件（两个，缺一不可）

1. **Chrome 开着远程调试**：地址栏打开 `chrome://inspect/#remote-debugging`，勾选 "Allow remote debugging for this browser instance"。若首次连接出现 Chrome 原生授权弹窗，macOS 且辅助功能已授权时，脚本会按上述规则自动点击“允许”。脚本自己从 `DevToolsActivePort` 发现端口，无需手动指定。同一个 Chrome 里要已登录 Figma 且有该文件权限。
2. **Node.js 22.15+**：依赖内置 `WebSocket` 与 `node:zlib` 的 zstd。脚本会在加载协议依赖前先判定运行时，并直接打印当前 `node` 路径、版本和本机 Node 22 的可执行路径提示；不要用系统默认 Node 18 直接启动。

脚本会**自己新建标签页**（`about:blank` → 导航 → 抓帧 → 关闭），不碰用户已打开的标签页。

## 输出

| 文件 | 内容 |
| --- | --- |
| `scenegraph.json` | 全量节点。每个节点含 `transform`（2×3 矩阵）、`size`、`visible`、`type`、`fillPaints`、`fontName`/`fontSize`、`derivedTextData.fontMetaData[].fontWeight`、`textData`、`vectorData`、`parentIndex` |
| `text.txt` | 每行 `节点id<TAB>真实文案` |
| `fonts.tsv` | 每个 TEXT 节点的字体事实：`id`、文案、`family`、`style`、`postscript`、`fontWeight`、`fontSize`、`lineHeight`。混合字体节点按 `fontMetaData` 输出多行 |
| `tree.txt` | 节点树 XML，结构与 Figma MCP `get_metadata` 同构；TEXT 节点额外输出 `fontWeight`，避免审计时丢失数字字重 |
| `links.md` | 按节点树层级生成的可点击局部 Figma 链接，命中目标节点后可快速查看子节点 |
| `links.tsv` | 机器可读的节点链接索引：`id`、类型、显隐、层级、父节点、名称和 URL |
| `coverage.md` | 抓取覆盖结论：状态、根节点、最大层级、类型分布、顶级分支和失败项 |
| `coverage.tsv` | 逐节点复核表：直接子级、整棵子树节点数、文本/图片/矢量/效果数量和局部链接 |
| `coverage.json` | 覆盖校验的机器结果，适合脚本做开发准入判断 |

`links.md` 和 `links.tsv` 默认自动生成，不需要逐层手动复制 Figma 链接。节点 ID 使用 `606:27325`，URL 中自动转换为 `node-id=606-27325`。

## 抓取后强制复核

1. `coverage.md` 必须是 `PASS`；`FAIL` 时禁止继续审计或开发。
2. 核对 `coverage.json.nodeCount`、`links.tsv` 数据行数和 `scenegraph.json` 节点数是同一个值。
3. 从 `coverage.tsv` 检查所有 `direct_children > 0` 的容器分支，不能只抽查顶级 Frame。
4. 关注节点模式下，根节点必须且只能是目标节点；出现其他根节点说明父子关系断裂。
5. 在 `figma-to-code` 的 `figma-audit.md` 中记录每个分支的复核结论，留下未复核项时不得开发。
6. 字体审计先读 `fonts.tsv`；`fontWeight` 为空时必须回到 `scenegraph.json` 的 `derivedTextData.fontMetaData` 复核，不能按 `fontName.style` 猜数字。

## 读数据时必须知道的五件事

1. **文案要用 `textData.characters`，不要用 `name`。** 设计师复制图层不改名是常态，实测 12 个 text 节点的 `name` 全叫「预订购票」，真文案只在 `characters` 里。
2. **坐标是相对的。** `transform.m02` / `m12` 就是相对父节点的 `x` / `y`，与 REST `relativeTransform`、MCP 节点树的坐标口径一致，不需要换算。
3. **颜色是 0–1 的 RGBA**，在 `fillPaints[].color`（`{r,g,b,a}`），乘 255 得常规色值。
4. **比 MCP 更完整。** MCP `get_metadata` 会省略 INSTANCE 子树，本通道给全量（实测同一子树 736 行 vs 465 行）。层级关系看 `parentIndex.guid`，同级顺序按 `parentIndex.position` 字典序。
5. **字体必须同时读 `family`、`style`、`postscript`、`fontSize` 和数字 `fontWeight`。** 数字字重在 `derivedTextData.fontMetaData[].fontWeight`，例如：

   ```json
   {
     "fontName": { "family": "PingFang SC", "style": "Semibold", "postscript": "PingFangSC-Semibold" },
     "derivedTextData": {
       "fontMetaData": [{ "key": { "family": "PingFang SC", "style": "Semibold" }, "fontWeight": 600 }]
     }
   }
   ```

   `fontName.style` 和 `fontWeight` 都必须保留。不要只凭 `Regular`、`Medium`、`Semibold` 等 style 名称映射数字，也不能因为代码通常省略字重就丢弃 Figma 已给出的 `fontWeight`。混合字体节点可能有多条 `fontMetaData`，必须逐条保留。

## 资产发现后的强制交接

读取布局时只要发现目标页面需要落地并会被代码引用的图标、矢量或图片：

1. 用 `$figma-download-resource` 按精确节点导出 3x PNG。
2. Qunar / QRN 项目用 `$qunar-cdn-upload` 上传。
3. 代码只使用返回的 CDN URL；本地导出文件只作为上传源，不进入业务仓库或 bundle。

不要把资源记成“后续再导出”，也不要用 SVG、文本字形或相似图标替代。纯结构读取、没有落地资产的任务不受此条影响。

## 边界

- 读到的数据是**编辑器同源**的，但 Figma 未公开保证该协议稳定；schema 是运行时自取的，Figma 升级后通常仍能自适应。
- 抓帧是**流式**的：`--wait` 越长，`USER_CHANGES` 增量越全。全量靠 `NODE_CHANGES` / `SCENE_GRAPH_REPLY`。节点数在两次运行间可能有小幅差异，属正常。
- 只想看图、不需要结构化数据时，直接截图或让用户贴图更快。

排障（抓不到帧、未授权、版本不匹配等）见 [references/troubleshooting.md](references/troubleshooting.md)。
