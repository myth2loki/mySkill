---
name: context-ledger
description: 自动归档 Codex 压缩前会话、抽取内联图片并生成可精确回读的上下文索引；用于压缩后恢复状态、检索历史证据和按需查看原图。
---

# Context Ledger

## 用途

当 Codex 即将自动或手动压缩上下文时，`PreCompact` Hook 会把当前 transcript 原样归档到当前工作目录，并生成逐行索引。压缩完成后，`SessionStart(source=compact)` Hook 会向下一轮模型请求注入一份摘要索引（快照路径、digest、精确检索命令），告诉模型去哪里恢复精确信息。

这套机制保证的边界是：

- 活跃上下文只保留状态摘要和检索入口
- 原始消息、工具参数、工具输出、错误原文和内联图片保存在本地归档中
- 需要核对细节时，按行号或全文搜索回到原始记录
- 需要查看图片时，按 `images.jsonl` 定位已抽取文件，再按需调用图片查看工具
- 不把模型生成的摘要当作唯一事实源

## 自动压缩策略

自动压缩阈值以 `~/.codex/config.toml` 的 `model_auto_compact_token_limit` 为准（当前为 `150000`）。`PreCompact` Hook 会先归档完整 transcript，再交给 Codex 生成活跃上下文摘要，因此不需要手工调用本 skill，也不牺牲原始细节。

已经打开的 thread 会保留创建时的压缩阈值；修改配置后，新 thread 立即使用新阈值，
旧 thread 不会在运行中被强制改值。不要为了刷新阈值重启正在执行任务的 app-server。

## 恢复流程

上下文压缩后，先读取 Hook 注入的 `Context ledger snapshot`。如果摘要不足以继续任务，按以下顺序操作：

1. 查看快照摘要：`digest --snapshot <snapshot_dir>`
2. 有图片时先查图片索引：`images --snapshot <snapshot_dir>`
3. 全文搜索原始会话：`search --snapshot <snapshot_dir> --query "<关键词或原文>"`
4. 按命中的行号读取原文：`get --snapshot <snapshot_dir> --line <line>`
5. 需要周边上下文时：`range --snapshot <snapshot_dir> --start <n> --end <m>`
6. 对关键事实必须使用原始记录，不得从摘要推断或补写

默认账本目录是当前工作目录下的 `<cwd>/.codex/context-ledger`，每个 session 落盘到：

```text
<cwd>/.codex/context-ledger/<session_id>/snapshot-<timestamp>-<sha>-<trigger>/
```

不再使用 `~/.codex/context-ledger` 全局兜底。`CONTEXT_LEDGER_HOME` 仅作为显式覆盖保留。
目录会出现在 git 工作区，建议在项目 `.gitignore` 中忽略 `.codex/`。

## 精确检索

脚本位置：

```text
scripts/context_ledger.py
```

常用命令：

```bash
python3 scripts/context_ledger.py digest --session <session_id>
python3 scripts/context_ledger.py search --session <session_id> --query "接口字段"
python3 scripts/context_ledger.py get --session <session_id> --line 123
python3 scripts/context_ledger.py range --session <session_id> --start 120 --end 130
python3 scripts/context_ledger.py images --session <session_id>
python3 scripts/context_ledger.py extract-images --session <session_id>
python3 scripts/context_ledger.py verify --session <session_id>
python3 scripts/context_ledger.py prune --session <session_id> --keep 2
```

使用 `--json` 可获得机器可读输出。`search` 直接扫描归档原文，索引只负责定位，不替代原文。

## 图片恢复

`PreCompact` 归档 transcript 后，会扫描其中的 `input_image`：

- `data:image/...;base64,...` 解码到 `images/<sha256>.<ext>`，相同内容只保存一份
- `images.jsonl` 为每次图片出现记录行号、状态、MIME、字节数、尺寸、SHA256 和快照内相对路径
- `http(s)` 图片只记录 URL，不在 Hook 中联网下载
- `file://` 图片记录源路径；损坏或不支持的图片记录 `error`/`unsupported`，不阻断归档

压缩后不要把图片行交给 `get`：该命令会原样输出整段 base64。应使用
`images --snapshot <snapshot_dir> --json` 获取 `resolved_path`，只在确实需要视觉细节时
再查看对应本地文件。旧快照可用 `extract-images` 补建图片目录和索引。

## 自动 Hook

用户级 Hook 配置位于 `~/.codex/hooks.json`：

- `PreCompact`：归档到 `<cwd>/.codex/context-ledger/<session_id>/` 并建索引
- `Stop`：读取当前 turn 的 `task_complete.time_to_first_token_ms`；超过 8 秒时通过本机 app-server 的 `thread/compact/start` 触发压缩
- `SessionStart` 匹配 `startup|clear|resume|compact`：执行孤儿账本清理
- `SessionStart(source=compact)`：另外注入一次快照摘要和检索命令

`SessionStart(source=resume)` 只执行孤儿账本清理，不再次注入快照摘要。Resume
恢复的是同一个 thread，先前的压缩注入仍在 transcript 中；重复注入会让上下文随每次
resume 线性增长。

Hook 首次运行前需要在 Codex 的 `/hooks` 页面审查并信任。Hook 失败时不要阻断原始任务；优先继续工作，并明确记录账本尚未生成。

### 首字延迟触发压缩

`Stop` hook 以异步方式运行，不阻塞当前回复。它只处理与 hook 输入 `turn_id` 匹配的
`event_msg.payload.type=task_complete`，等待 transcript 落盘后再读取
`time_to_first_token_ms`。

- 默认阈值：`8000ms`
- 阈值环境变量：`CONTEXT_LEDGER_TTFT_COMPACT_THRESHOLD_MS`
- transcript 等待时间：`CONTEXT_LEDGER_TTFT_WAIT_SECONDS`，默认 6 秒
- 桌面 IPC 控制 socket：`CONTEXT_LEDGER_DESKTOP_IPC_SOCKET`，默认 `~/.codex/ipc/ipc.sock`
- app-server 控制 socket：`CONTEXT_LEDGER_APP_SERVER_SOCKET`，默认 `~/.codex/app-server-control/app-server-control.sock`
- thread writer lock 目录：`CONTEXT_LEDGER_THREAD_WRITER_LOCK_ROOT`，默认 `$CODEX_HOME/thread-writer-locks`
- Codex 可执行文件：`CONTEXT_LEDGER_CODEX_BIN`，默认从 `PATH` 查找 `codex`
- 去重状态：`<cwd>/.codex/context-ledger/ttft-compactions/<session_id>.json`

超过阈值时先读 `~/.codex/thread-writer-locks/<session_id>.lock` 并用 `lsof`/`ps`
确认 writer owner。只有确认没有 owner，或 owner 是 managed daemon 时，才允许走
app-server daemon 的 `thread/resume` + `thread/compact/start`。如果 owner 是桌面
App 自己的 app-server，则只尝试桌面 IPC 的 `thread-follower-compact-thread`；该
通道不可用时记录 `status=pending-owner`，**不得回退到 daemon**，否则会触发
`already has an active writer`。`codex queue` 不能替代 compact 控制通道：它会把
`/compact` 当作普通用户消息投递给模型，不会执行压缩。

同一 session 的同一 turn 只触发一次；owner 未知、owner IPC、daemon 或 Python
`websockets` 不可用时只写 `hooks.log`，不阻断用户任务。

手动预演：

```bash
printf '%s\n' '{"session_id":"<id>","turn_id":"<turn>","transcript_path":"<path>","hook_event_name":"Stop"}' \
  | python3 scripts/context_ledger.py hook-ttft-compact --dry-run
```

## 保留与清理

快照完整包含 transcript，因此同一 session 的旧快照通常是重复数据。每次生成新快照后，脚本默认保留最新 2 份，可用 `CONTEXT_LEDGER_KEEP_SNAPSHOTS` 调整；更早的快照会自动删除，但必须同时满足：

- 最新快照通过 `verify`
- 待删快照通过 `verify`
- 待删 transcript 是新 transcript 的逐字节前缀
- 待删快照不在保留数量内

手动预览冗余清理，不删除任何文件：

```bash
python3 scripts/context_ledger.py prune --session <session_id> --keep 2
```

确认输出后执行清理：

```bash
python3 scripts/context_ledger.py prune --session <session_id> --keep 2 --apply
```

### 孤儿账本自动清理

Codex 删除 session 时没有删除级联 Hook，因此需要根据 manifest 中的
`source_path` 判断源 transcript 是否仍然存在。源 transcript 已不存在的账本
称为孤儿账本。

自动清理在两种时机执行：

- 每次成功归档 transcript 后
- 每次 `SessionStart`，包括启动、清空、恢复和压缩

首次发现源 transcript 缺失时，只会在
`<cwd>/.codex/context-ledger/orphan-state/` 记录缺失时间，不会立即删除。默认等待
24 小时，给误删或临时移动留下恢复窗口；可用
`CONTEXT_LEDGER_ORPHAN_GRACE_HOURS` 调整。超过宽限期后，下一次归档或
`SessionStart` 会自动删除全部快照和 latest 指针。

预览孤儿账本，不写入标记、不删除文件：

```bash
python3 scripts/context_ledger.py prune --orphans
```

立即执行默认宽限期清理：

```bash
python3 scripts/context_ledger.py prune --orphans --apply
```

跳过宽限期并立即清理，只用于已经确认源 session 永久删除的场景：

```bash
python3 scripts/context_ledger.py prune --orphans --orphan-grace-hours 0 --apply
```

整个 session 的记录只有在任务已结束、不再需要账本离线恢复时才可清除。先 dry-run，再显式 purge：

```bash
python3 scripts/context_ledger.py prune --session <session_id> --purge
python3 scripts/context_ledger.py prune --session <session_id> --purge --apply
```

源 transcript 在 24 小时内仍被修改时，purge 会拒绝执行；确认任务确实结束后才使用 `--allow-active`。purge 只删除 `<cwd>/.codex/context-ledger` 下的快照和指针，不删除 `~/.codex/sessions` 里的 Codex 原始 transcript。

## 维护约束

- 不手工删除单个 `transcript.jsonl`、`index.jsonl` 或 `digest.md`
- `images/` 与 `images.jsonl` 是派生数据；需要重建时使用 `extract-images`
- 清理必须删除整个快照，或使用上面的 `prune` 命令
- 不手工修改 `index.jsonl` 或 `manifest.json`
- 每次归档都要保持 `sha256`、行数和索引一致
- 若 transcript 格式变化，先运行 `verify`，再按新记录类型扩展解析字段
