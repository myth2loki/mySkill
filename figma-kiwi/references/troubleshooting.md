---
title: figma-kiwi 排障
---

# 排障

按错误信息对号入座。

## `找不到 Chrome 调试端口`

Chrome 未授权远程调试。步骤：

1. 打开 `chrome://inspect/#remote-debugging`
2. 勾选 **Allow remote debugging for this browser instance**
3. 端口应立刻出现在 `9222`（`lsof -nP -iTCP:9222 -sTCP:LISTEN` 可验证），一般无需重启浏览器

注意：Chrome 136+ 的 `/json/version`、`/json/list` 等 HTTP 发现端点返回 **404**，这是正常现象，不代表调试不可用。真正的入口是 `DevToolsActivePort` 文件第二行的 `/devtools/browser/<uuid>` 路径，脚本读的就是它。

## `要允许远程调试吗？` 弹窗未自动点击

`figma-kiwi` 默认会在连接 CDP 时并行调用辅助功能点击器，只处理 Chrome 原生远程调试授权对话框。先检查：

```bash
swift -e 'import ApplicationServices; print(AXIsProcessTrusted())'
```

返回 `false` 时，在“系统设置 → 隐私与安全性 → 辅助功能”中勾选 `ChatGPT.app` 或 `Codex.app`，然后重试。也可以手动运行：

```bash
bash ~/.codex/skills/figma-kiwi/scripts/allow-chrome-remote-debugging.sh --wait-ms 12000
```

- 输出 `CHROME_REMOTE_DEBUG_CONSENT=clicked`：已找到目标弹窗并点击“允许 / Allow”。
- 输出 `CHROME_REMOTE_DEBUG_CONSENT=not_found`：当前没有弹窗；如果 CDP 仍然卡住，检查 Chrome 是否显示在另一块屏幕或对话框已被其他进程关闭。
- 明确不需要自动点击时，给 `figma-kiwi.mjs` 加 `--no-auto-allow`。

## `需要 Node.js 22.15+`

系统默认 Node 可能是 18。脚本会在加载 `node:zlib` 的 zstd 前先判定版本，错误信息会打印当前 `node` 的绝对路径，并提示本机 Node 22 路径。不要先被 Node 18 的 `SyntaxError: ... does not provide an export named 'zstdDecompressSync'` 误导。用 nvm 切换，或直接指定：

```bash
nvm use 22
# 或
~/.nvm/versions/node/v22.22.2/bin/node ~/.codex/skills/figma-kiwi/scripts/figma-kiwi.mjs ...
```

22 以下是硬门槛：需要原生 `WebSocket` 全局对象，以及 `zlib.zstdDecompressSync`。装 `ws` 模块只能解决前者。当前脚本已把判定放在协议依赖加载之前，因此 Node 18 会得到明确诊断，而不是模块导入阶段的 `SyntaxError`。

## `没抓到 fig-wire 帧` / `没抓到任何帧`

按可能性排查：

1. **该 Chrome 没登录 Figma**，或账号没有这个文件的权限（页面会停在登录/申请页）。让用户在同一个 Chrome 里打开一次该文件确认能看到内容。
2. **加载没完成** —— 加大 `--wait`（大文件给到 60）。
3. **Figma 改了协议**，fig-wire 魔数或帧结构变了。检查方式：`--keep-tab` 保留标签页，用 CDP 抓几帧看头 8 字节是否仍是 `fig-wire`。

## 只拿到 `3000–5000` 个节点 / 目标节点不在首块

大文件可能返回 `nodeChangeSendMethod: "chunked"`。此时第一个
`NODE_CHANGES` 只是初始同步的首块，不能据此判断节点不存在；目标节点可能在
后续块，而后续块由一个 zstd 流跨多个 WebSocket 帧发送。

当前脚本会：

1. 按 zstd continuation block 重组跨帧数据；
2. 保留独立连接直到 `--wait` 结束，不再收到第一个大帧后 2 秒关闭；
3. 完成重组后再执行 `--node` 过滤。

判断是否真的完整：查看 `initialNodeCountFromServer`，与最终
`coverage.json.nodeCount` / `scenegraph.json` 数量对比。只看到首块时不要报告
`coverage=PASS` 已覆盖目标节点。

查询结果中只有 `phase: "REMOVED"` 的节点不算可读节点。脚本会忽略删除占位；
目标是删除占位时会明确报“没找到关注节点”，应重新复制当前可见图层的局部链接。

## `zstd 失败` / 解压报错

帧不是 zstd 流。正常帧要么以 `28 B5 2F FD`（zstd 魔数）开头，要么是 `fig-wire` 头。文本帧（opcode 1，常以 `99 EB 2C 6A` 开头）不是场景图数据，跳过即可，脚本已自动忽略。

## `按 --node 过滤: 0 / N`

节点不在抓到的数据里，通常是抓帧时间不够或该节点在未加载的页面。去掉 `--node` 先看全量有没有这个 id；也可以用 `grep` 在 `scenegraph.json` 里搜。

### Chrome 能选中节点，但只解码到 `JOIN_START`

典型表现：

- Chrome 能正常打开文件，URL 中的节点已选中，右侧属性可见。
- 抓到 200+ 帧，但最终只解码 `{"JOIN_START":1}`。
- 没有 `SCENE_GRAPH_REPLY`，过滤时报“没找到关注节点”。

已在只读文件会话中复现：Figma UI 显示
`You can only view and comment on this file`，但节点仍可浏览、属性可读、Export
面板可用。只读文件也可能走这条路径；这不等于节点不存在。

同一权限和同一节点在多次运行中结果会变化：

- 新建标签页：`JOIN_START` only。
- `--attach-current`：仍可能只有 `JOIN_START`。
- 关闭同文件重复标签页后：可能变成 `USER_CHANGES + JOIN_START`，但依然没有目标节点。

`JOIN_START` 只是连接建立，`USER_CHANGES` 只是增量，都不等于完整场景图。Figma
可能复用已有协作会话或本地缓存，从而不向页面自己的 WebSocket 重放完整场景。

正确处理不是继续加 `--wait`，而是建立独立连接：

1. 从 `Network.webSocketWillSendHandshakeRequest` 取当前 multiplayer 请求头。
2. 原样保留查询字符串，只正则替换 `tracking_session_id`。
3. 使用同一组 `Cookie`、`Origin: https://www.figma.com` 和 `User-Agent` 新建
   `ws` 连接。
4. 等待新的 `fig-wire` schema、`JOIN_START` 和大块 `NODE_CHANGES` /
   `SCENE_GRAPH_REPLY`。

不要设置 `version=0`。实测它会把正常 zstd schema 改成不可直接解码的 wire 数据。
也不要用 `URL.searchParams.set()`，它会把裸参数
`file-load-streaming-compression` 改成带 `=`，并改变冒号编码，服务端会静默只回
`JOIN_START`。

先按证据类型定性，不要混用：

| 证据 | 能证明什么 | 不能证明什么 |
| --- | --- | --- |
| `SCENE_GRAPH_REPLY` / `NODE_CHANGES` | 本次抓到目标节点的全量或节点变更数据 | 仍需做 `coverage.md=PASS` 与节点计数复核 |
| 仅有 `JOIN_START` | WebSocket 已连接、协作会话已加入 | 任何页面结构、尺寸、文案、显隐 |
| 仅有 `USER_CHANGES` | 抓帧期间发生过的增量变化 | 完整节点树或未变化节点 |
| 当前 Chrome 选中态、属性面板、Export 面板、截图 | 当前页面可见体验与资源导出入口 | 未展示节点的完整结构 |
| 仓库内旧 `scenegraph.json` | 历史结构、尺寸的交叉复核 | 当前设计仍有效、当前资产仍正确 |

处理规则：

1. 默认让脚本自动执行独立连接兜底，不需要手工重试 5 次。
2. 成功时立即反馈普通连接消息、独立连接帧数、大帧数、最终节点数和输出路径。
3. 如果独立连接失败，先检查握手请求里是否带 `Cookie`；CDP 页面主线程繁忙时不要依赖
   `Runtime.evaluate` 或 `Storage.getCookies`，应直接复用握手请求头。
4. `--attach-current` 只用于排除“后台标签页未加载”这一类问题；实测在已激活且选中
   目标节点的只读 Figma 标签页上仍可能只返回 `JOIN_START`，所以它不是一个通用修复。
5. 用现有 Chrome 截图/检查 `page_info`，确认节点标题、尺寸、选中态和 Export 面板。
6. 查找仓库内已有的完整 `scenegraph.json`，确认其中精确包含目标节点且节点可见。
7. 旧场景图只用于结构和尺寸交叉复核，不能作为当前资产的视觉事实。
8. 需要下载资源时，转 `figma-download-resource`，使用其 `--scene` 兜底参数跳过实时
   Kiwi 抓取，但仍然通过 Chrome 的 Export UI 完成 3x PNG 下载。
9. 如果当前 Chrome 没有可用截图或 Export 证据，官方 MCP 也不可用，且旧 scene 与
    当前设计是否一致无法确认，报告 `EXTRACTION_BLOCKED` 并停止实现。必须把每个数值
    的 provenance 标成“当前实时场景 / 当前截图 / 旧快照”，不能把三者混成一个证据。

不要因为 Kiwi 失败就断言节点不存在，也不要用相似图标或旧 CDN 地址替代。

## 节点数两次运行不一致

正常。multiplayer 是流式增量协议，`USER_CHANGES` 数量随抓帧时长和当时协作状态浮动。全量以 `NODE_CHANGES` / `SCENE_GRAPH_REPLY` 为准。要更完整就加大 `--wait`。

## 依赖

`scripts/package.json` 固定两个依赖：

- `kiwi-schema@0.5.0`：解码 schema 与消息。
- `ws@8.18.3`：建立可自定义 Cookie/User-Agent/Origin 的独立 WebSocket。

依赖已随 skill 安装。若需重装：

```bash
cd ~/.codex/skills/figma-kiwi/scripts
/Users/qitmac001356/.nvm/versions/node/v22.22.2/bin/npm install --no-audit --no-fund
```

若需升级依赖，先按用户偏好直连测速 `registry.npmjs.org`，直连可用就不要开代理：

```bash
cd ~/.codex/skills/figma-kiwi/scripts && npm install --no-audit --no-fund
```
