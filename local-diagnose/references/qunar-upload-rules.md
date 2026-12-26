# qunar-dev-center Session 上报规则

qunar-dev-center(Electron 客户端)定时扫描本机 session 上报到服务端。本工具的 `--check-upload` 复刻其判定逻辑。本文档在用户深入问「为什么没上报」「上报规则」「.qunar-workspace」时加载。

## 目录

1. [三道关卡](#三道关卡)
2. [路径读取机制](#路径读取机制cwd-从哪来)
3. [git 优先于 workspace](#git-优先于-workspace关键陷阱)
4. [漏报分析](#漏报分析)
5. [让 session 上报的方式](#让-session-上报的方式)
6. [前置开关](#前置全局开关)
7. [源码位置索引](#源码位置索引)

## 三道关卡

一条 session 要被上报,必须同时通过:

### ① 目录归属关
文件必须在固定扫描根下(不可配置):
- `~/.claude/projects/**/*.jsonl`(Claude)
- `~/.codex/sessions/**/*.jsonl`(Codex)
- Windows 配了 `wslHomePath` 时额外加 WSL 下同名目录
- opencode 走 `~/.local/share/opencode/opencode.db`

### ② 上下文解析关
从 jsonl 内容解析 cwd(见下),路径须 `existsSync` 真实存在,且:
- 向上能找到 `.git`(返回 git 上下文)**或**
- 目录下有 `.qunar-workspace` 标记文件(返回 workspace 上下文)
- 两者都无 → `context_unresolved` 跳过

### ③ git remote 白名单关
- **git 上下文**:`remote.origin.url` 须含 `gitlab.corp.qunar.com`(硬编码白名单)。无 remote 或不在白名单 → `git_remote_not_allowed` 跳过。
- **workspace 上下文**:直接放行,不查白名单(旁路)。

## 路径读取机制(cwd 从哪来)

qunar 的 `findPathCandidates`(sessionContextResolver.ts:42-89):
- 对 jsonl **全文每一行做深度递归遍历**,收集 7 个 key:`cwd` / `workingDirectory` / `working_directory` / `workspacePath` / `workspace` / `projectPath` / `projectRoot` / `repoRoot`
- 值须「像路径」(含 `/` 或 `\` 或 `X:\`)
- **收集全部候选,去重保序**
- `resolveSessionContextFromContent` 取**第一个 `existsSync=true` 的候选**,后面全忽略
- **优先级 = jsonl 中出现顺序,无权重**

支持 WSL 路径映射:`/mnt/x/...` → `X:\...`,以及 `wslHomePath` 映射。

## git 优先于 workspace(关键陷阱)

`resolveSessionContextFromStartPath` 先 `findGitRoot`,找到 git 就返回 git 上下文;**找不到 git 才检查 `.qunar-workspace`**。

后果:目录**既是 git 仓库又有 `.qunar-workspace`** 时,qunar 按 git 上下文处理,workspace 旁路**不生效**。即使建了 `.qunar-workspace`,只要目录是 git 仓库,仍走 git + 白名单判定。

## 漏报分析

本工具的漏报分析识别这类 session:
- cwd 不过关(被过滤不上报)
- 但实际改了 qunar 仓库的文件(Edit/Write/apply_patch,文件路径落在 remote 含 `gitlab.corp.qunar.com` 的仓库)

这类 session 对 qunar 仓库有真实代码贡献,却被服务端漏掉。判定方式:对被过滤 session 的每个改动文件找 git root + remote,有命中白名单的即标记为漏报。

## 让 session 上报的方式

| 方式 | 前提 | 适用 |
|------|------|------|
| 改 git remote | origin 含 `gitlab.corp.qunar.com` | 仓库本就是 qunar 的,remote 没配对 |
| 建 `.qunar-workspace` | 目录**非 git 仓库** | 纯本地目录、非 qunar 仓库想当 workspace 上报 |
| 在 qunar 仓库子目录工作 | cwd 在 qunar 仓库内 | 正常场景(findGitRoot 向上找到 qunar .git) |

**注意**:
- 建 `.qunar-workspace` 只对**非 git 目录**生效(git 优先)
- 无手动绑定机制(Settings 无 projectBindings 等配置项)
- 改源码白名单或环境变量均不支持(非用户方式)

## 前置全局开关

除三关外,还需满足:
- `settings.reporting.enabled === true`(默认 true)
- `settings.user.username` 非空(**默认空字符串,没配 username 不上报**)
- 文件 mtime/size/sha1 有变化(否则 `unchanged` 跳过,不重复上报)

## 上报数据结构

metadata 不直接含 cwd,解析后转为:
- `git`: `{ remoteUrl }`(单仓库)
- `context`: workspace 类型含 `rootPath` + `repos[{name, relativePath, remoteUrl}]`
- `relativePath`:相对 session root(`~/.claude/projects/` 或 `~/.codex/sessions/`),非相对 git 仓库
- 无 `sessionId` / `sessionBeginTime` 字段(metadata 里没有)

## 源码位置索引(qunar-dev-center 仓库)

| 关注点 | 文件:行 |
|---|---|
| 调度入口 / 前置开关 | `electron/sessionUploadService.ts:54-55, 116-391` |
| 扫描目录构建 | `src/lib/features/sessions/core/sessionFiles.ts:45-60` |
| 扫描 + 过滤主逻辑 | `src/lib/features/sessions/upload/scanner.ts:134-327` |
| 上下文解析(抽 cwd) | `electron/sessionContextResolver.ts:42-89, 200-231` |
| git root + remote 解析 | `src/lib/utils/gitInfo.ts:21-105` |
| 白名单判断 | `src/lib/utils/gitInfo.ts:114-127` |
| workspace 子 repo 收集 | `electron/sessionContextResolver.ts:123-150` |
| 上报元数据结构 | `src/lib/features/sessions/upload/metadata.ts:3-16` |
| 默认白名单(硬编码) | `src/lib/config.ts:10` |
| settings schema | `src/lib/features/settings/settingsSchema.ts` |
