---
name: hos-device-verify
description: "在鸿蒙真机上闭环验证 QRN 页面（Metro/HBC/QP bundle、页面交互与埋点）和鸿蒙原生（.ets / HAR / HSP / HAP）两类改动，默认且仅允许绑定 com.qunar.hos；只有用户在当前任务明确指定其他包名时才例外。包含 hdc 设备与装包、scheme 直达、uitest 交互/布局/截图、hilog 断言、bundle 来源证明、原生-only 模式、折叠屏外屏/展开态切换与 windowSizeChange 重排取证、mock 租约与临时验证清理。用户提出“鸿蒙真机”“鸿蒙真机验收”“在鸿蒙上测试改动”、HarmonyOS 真机、折叠屏、外屏、展开态、com.qunar.hos、hdc、uitest、hilog 时必须唤起本 skill。"
---

# 鸿蒙真机验证闭环（QRN + 原生）

## 宿主硬约束

- 除非用户在**当前任务中明确指定了包名**，鸿蒙真机验证唯一允许使用的宿主是 `com.qunar.hos`。
- **唤起 App 必须硬绑定包名**：每条 `hdc shell aa start` 都必须显式带 `-b com.qunar.hos`（以及 `-a EntryAbility -m entry`）。禁止省略包名、禁止依赖默认处理 Ability、禁止让系统弹窗选择宿主。
- 启动后立即确认前台：只有 `com.qunar.hos` 的 `EntryAbility` 所在 mission 为 `app state #ACTIVE` 才算页面已打开；只是设备已连接或进程存活不算。
- 严禁自行改用、启动、拉起、修改配置、清数据、截图或取证其他鸿蒙宿主（例如 `m_hos_content` 的 `com.qunar.tools`、`qrn-hos-demo`）。不能因为 `com.qunar.hos` 未安装、无法加载 bundle、没有调试权限或无法改配置就自动 fallback。
- `com.qunar.hos` 不可用时立即停止并回报阻塞；只有用户明确指定其他包名后，才允许切换，并在报告中注明是用户指定。
- 给 subagent 的派单必须写明精确包名和“启动命令必须显式绑定 `-b com.qunar.hos`”的要求，并显式写“禁止使用未指定的其他宿主”。worker 回报后主 agent 仍须独立复核实际命令与前台 Ability。
- 派单前先给 worker 一条固定启动模板，如 `hdc -t <serial> shell 'aa start -a EntryAbility -b com.qunar.hos -m entry -U "<url>"'`，并明确禁止替换包名。worker 的计划、命令或日志一旦出现未获用户指定的其他包名，主 agent 必须立即中断 worker。

## 本地 QRN / Metro server 硬约束

- **禁止代理私自启动新的本地 QRN / Metro server，也禁止自动更换端口。** 默认只能复用用户已经配置并在监听的 endpoint；端口和 host 以用户当前配置或任务中已存在且可验证的进程为准。
- 未获得用户在**当前任务中明确授权前**，禁止执行 `qrn run`、`react-native start`、`metro`、`yarn start`、`npm start` 或任何会新起本地监听端口的等价命令。禁止因为端口被占用、旧进程不响应、缓存可疑、想 `--reset-cache` 或图方便，就自行切到 `8112`、`8113` 等新端口。
- 收到“使用鸿蒙真机 / 使用 mock / 打开本地页面”本身不等于授权新开 server。只能使用用户已配置好的地址，不得重新配置 host/port。
- 开工前先只读盘点：`lsof -nP -iTCP:<用户指定端口> -sTCP:LISTEN`、既有进程的 PID / 命令 / cwd（`lsof -a -p <pid> -d cwd -Fn` 确认它指向目标 QRN 工程源码仓）、端口。若用户指定端口没有现成 server、或既有 endpoint 从真机不可达，必须停在 `BLOCKED`，回报缺少什么和需要用户启动哪一个端口；不得自行补一个 server。
- 给 subagent 的派单必须逐字写明：**“只允许复用端口 `<用户指定端口>` 的现有进程；禁止启动任何新 QRN/Metro server，禁止使用 `8112/8113` 等未指定端口，也禁止重启或杀掉现有 server。”** 同时要求 worker 回报它实际执行的完整 server 相关命令。
- 主 agent 在 worker 运行期间必须检查监听端口与进程命令。只要发现未获授权的端口、新的 `qrn run` / `react-native start` 进程或 screen 会话，立即 `interrupt_agent`，只杀死该 worker 新建的 server/screen，再把结果告知用户；不得把该轮验证继续当作有效证据。
- 性能、缓存、热更新或 bundle marker 不对，也不能成为新开 server 的理由。先确认现有端口是否仍指向当前仓库、是否只是 bundle 尚未重新编译；解决不了就回报阻塞。

## QRN IP / 端口预检

- 启动 App 前必须确定期望的 Metro origin：从当前实际使用的网络出口取 IP，并记录正在监听的目标端口；用 `curl -fsS http://<EXPECTED_IP>:<PORT>/status` 确认返回 `packager-status:running`。不得使用历史 IP、Loopback、`0.0.0.0` 或未监听的端口作为期望值。
- **候选 IP 顺序固定为 VPN 优先、`en0`/`en8` 兜底**：先用 `ifconfig` 枚举所有 `utun*` IPv4，再结合默认路由、`scutil --nwi` 或当前隧道状态确认实际 VPN 地址；随后记录 `en0` / `en8` 的 IPv4。
- 对每个候选 IP，都必须从鸿蒙设备侧探测可达性，再决定 `EXPECTED_IP`。**本机实测限制**：OpenHarmony 7.0.0.130 设备上的 toybox **没有 `curl` / `wget` / `nc`**，只有 `ping` 与 `netstat`。因此设备侧预检只能用 `hdc shell 'ping -c 2 -W 2 <candidate_ip>'` 验证路由可达（ICMP 不证明端口可达）；端口可达性必须在页面启动后用设备侧 `netstat -tn | rg '<mac_ip>:<port>'` 的 `ESTABLISHED` 与 Mac 侧 `lsof -nP -iTCP:<port> | rg '<设备IP>'` 共同证明。**不得声称做过设备侧 HTTP 探测。**
- 选择规则：VPN 候选 ping 通时使用 VPN IP；VPN 不通或本机没有 VPN 时，探测 `en0`/`en8`，连通则使用其 IP；都不通才停止并回报 `BLOCKED: Harmony device cannot reach Metro origin`。若使用了 `en0`/`en8` 兜底，必须同时记录 VPN 候选失败结果。
- 选定 `EXPECTED_IP` 后，scheme 的 `host`、QRN 调试配置里的 `host`、Metro 监听、设备侧探测和最终实际请求 URL 都必须匹配这个地址。
- **配置核对（鸿蒙无 `run-as` 等价手段）**：`qrnDebugInfo` 由 `PersistentStorage.persistProp('qrnDebugInfo', '')`（`m_hos_debug_setting/debug_setting/src/main/ets/pages/Index.ets:8`）持久化在应用 preferences；实测 `hdc shell ls /data/app/el2/100/base/com.qunar.hos/preferences` 返回 `Permission denied`。因此只能用下面两种方式核对目标 hybridId 的 `host` / `port`：
  - 打开 `qunarphone://debugSetting/QrnDevPage`，用 `uitest dumpLayout -b com.qunar.hos` 读列表文本；
  - 或从 `hilog` 的 `QRNInstanceManager` / `[QP]` 日志取实际 URL。
  - 两种都拿不到时必须写 `PREFS_UNREADABLE`，不得声称已经检查或修改过配置。
- `qrnDebugInfo` **只由扫码链路写入**：`QRNDebugUtil.saveQRNDebugInfo` 仅在 scheme 同时含 `react/open` 与 `qrcodeType=qrn-debug` 且带 `hybridId` / `host` / `port` 时写入 AppStorage，并且只在 `Index.ets` 的 `scanBy()` 扫码结果分支里调用；保存成功时**不会**再转发打开页面。普通 `aa start -U` 不会保存调试配置。
- 仅把 `host` / `port` 写进 scheme 不算通过；scheme 参数可能被宿主既有配置覆盖。必须以设备侧 `netstat` + Mac 侧 `lsof` + Metro 请求 + bundle SHA-256 + 源码 marker 共同确认。
- 配置与期望 origin 不匹配，或实际请求仍指向历史机器 IP、其他端口时，立即停止测试并回报 `BLOCKED: com.qunar.hos QRN origin mismatch`；不得截图冒充本地 mock，不得改走其他宿主。
- 最终证据必须同时记录：VPN 是否开启、全部候选网卡及 IP、每个候选的设备侧 ping 结果、最终选用的网卡与 `EXPECTED_IP:PORT`、Metro `/status`、QrnDevPage/dumpLayout 读到的配置（读不到写 `PREFS_UNREADABLE` 与原因）、scheme 参数、启动后设备侧 `netstat` / `hilog` 中的实际 URL 和匹配结论。

## Subagent / Worker 执行

- 本 skill 被加载且需要实际执行鸿蒙真机验证时，主 agent 必须先完整读取并解释本 `SKILL.md`，再写自包含任务文件并用 `spawn_agent` 启动 `agent_type: "worker"`；不得把读取、总结或解释本 skill 指令的工作委派给 worker，也不得用 `worker_thread.py` 的 ephemeral thread 替代本 skill 指定的 `spawn_agent` worker。
- 默认使用文件式低上下文启动：任务文件写到 `~/.codex/subagent-tasks/<basename>.json`，以 `task_name: "filetask_<唯一标识>"`、`agent_type: "worker"`、`fork_turns: "none"` 启动。worker 按全局 `AGENTS.md` 的 `filetask_` 规则读取任务，并写 `~/.codex/subagent-tasks/<basename>.result.json`；不得依赖 `spawn_agent` 的 `message` 传关键要求。
- 只有文件发现协议不可用时才回退到 `spawn_agent + fork_turns: "all"`，回退任务书仍须自包含。不得把 `"all"` 作为默认方案。
- 主 agent 在进度说明里必须显式声明「本次使用 hos-device-verify skill」，否则用户无法判断 skill 是否生效。
- 派单前主 agent 必须自己复核宿主（`hdc shell bm dump -a | rg -i 'com.qunar'` + `bm dump -n com.qunar.hos` 的 `versionName` / `"debug"`），不能把未复核的包名结论写进任务书；worker 回报后主 agent 还要独立复核前台 ACTIVE。
- 任务文件必须自包含（设备序列号、包名、入口、用例、断言、证据目录和验收口径），并逐字写入本 skill 的硬门禁：只允许 `com.qunar.hos`、固定启动模板、只复用用户指定端口、禁止新开/重启 QRN 或 Metro server、禁止切换宿主，以及主 agent 持有的 mock 租约 ID。worker 只能校验现场一致，不得自行恢复。
- worker 负责构建或安装、QRN bundle 来源证明、scheme、真实 `uitest` 交互、`hilog`、截图；它不拥有 mock 清理权。
- worker 是本次设备执行的最终层：不重新加载本 skill、不调用 subagent、不创建新 thread 或 visual reviewer。需要视觉判断时只保存原始截图和路径并交回主 agent。
- worker 必须把设备序列号、精确包名、前台 Ability、实际 bundle URL、bundle hash、代码 marker、实际命令、退出码、截图路径、断言结果和未验证项写入正式验证报告；结果 JSON 写入固定结果文件，其 `artifacts` 必须指向报告和截图。worker 不是唯一操作者，不得回退或覆盖他人改动。
- 同一鸿蒙设备、App 进程、Metro 实例和 `hilog` 取证窗口只能有一个 worker 写入状态，禁止并发操作同一设备。
- 主 agent 必须打开结果文件，复核 bundle 来源链、目标页面、真实交互、日志和截图证据，区分“已通过/失败/未验证”后汇总，不得仅转述 worker 结论。复核或终止 worker 后必须删除任务文件和结果文件；目录为空时一并删除。
- 只有用户明确要求不使用 worker，或任务仅是解释流程、不需要连接设备时，才由主 agent 直接处理。

## When to use

- 用户要求在鸿蒙真机上验证 QRN 页面改动或鸿蒙原生改动；不限业务域，周边游（siduMap QRN 项目）只是其中一个业务实例。
- 需要验证 Harmony 宿主装包、QRN Metro bundle、QP/HBC、页面交互、截图、布局或日志。
- 需要验证鸿蒙折叠屏外屏 ↔ 展开切换、`windowSizeChange` 重排、WaterFlow 列数变化或展开后快速滑动闪动。
- 只改了 `.ets` / 原生资源 / `module.json5` / HAR/HSP / C++，用户要求“验证原生”“鸿蒙原生”“只看原生”时，走下面的**原生-only 模式**，不要套 QRN 流程。
- 不适用于纯 JS 单测、纯静态检查。

## 原生-only 模式（.ets / HAP 改动，不涉及 RN）

### 何时进入

- 改动只有原生侧：`.ets`、原生资源、`module.json5`、HAR/HSP、C++，且不需要验证 RN 页面或 QRN bundle。
- 用户明确说“验证原生”“鸿蒙原生”“只看原生”。

### 必须跳过（不要做）

- 不打开 `qunarphone://debugSetting/QrnDevPage`，不改 `qrnDebugInfo`，不碰 Local Server / Host / Port，不点“保存并重启”。**本轮实测教训：为了“顺便看页面”去改 QRN 调试配置，会在用户设备上留下持久化的 `qrnDebugInfo` 与 `currentHybridId` 改动。**
- 不跑 `scripts/verify_harmony_qrn_source.sh`，不做 Metro / bundle SHA / marker / QP / HBC 来源证明。
- 跳过 Procedure 的步骤 3 与步骤 5；`QRN IP / 端口预检` 整节不适用，`本地 QRN / Metro server 硬约束` 只保留“不要新开 server”这条底线（原生验证根本不需要 Metro）。

### 仍然适用

- 宿主硬约束：只允许 `com.qunar.hos`、启动命令显式 `-b com.qunar.hos`、启动后复核前台 `ACTIVE`。
- Procedure 步骤 1（设备/前台/宿主版本）、步骤 2（重编与安装）、步骤 6（`uitest` 交互/布局/截图）、步骤 8（收尾清理）。
- Subagent 派单规范、mock 租约、验收范围与取证预算。

### 验证 m_hos_content（content 模块）原生改动

- `m_hos_content/content` 是 **HAR 模块**：`content/src/main/module.json5` 为 `"type": "har"`，`oh-package.json5` 的 name 是 `@qunar/content`；`shared` 变体整段被注释掉，模块自己没有 Ability 与页面注册，**不能单独安装或启动**。
- 宿主通过 `qunar_hos_app/build-profile.json5` 的 modules 里 `"name": "content", "srcPath": "../m_hos_content/content"` 把它编进 `com.qunar.hos`，`qunar_hos_app/entry/oh-package.json5` 依赖 `"@qunar/content": "latest"`。
- 因此验证 content 原生改动的固定顺序是：改 `m_hos_content/content` → 在 `qunar_hos_app` 构建（宿主会编译 `../m_hos_content/content`）→ 安装宿主产物到 `com.qunar.hos` → 在宿主内间接进入 content 页面。
- 不要构建或安装 `m_hos_content` 自身：`AppScope/app.json5` 的 bundleName 是 `com.qunar.tools`，且它的 `build-profile.json5` 里 `signingConfigs` 是空数组、products 却引用 `signingConfig: "default"`。
- 不要改 `qunar_hos_app/content`：该目录只有 `BuildProfile.ets`、`build`、`oh_modules`、`oh-package-lock.json5`，是宿主侧构建产物目录，不是源码。
- 入口：宿主内 `m_hos_debug_setting/debug_setting/src/main/ets/pages/ContentHomePage.ets` 提供 content 调试入口（按 `footPrint_*` id 打开 native 视频/图文详情页）；正式入口以 content 代码里的路由注册为准，先读代码确认，不要凭页面名猜 scheme。
- 报告必须写清“改的是 `m_hos_content/content`，跑的是宿主 `com.qunar.hos`（间接运行）”，不能写成“装了 content”。

### 构建与安装（已实测事实）

- `qunar_hos_app` 根目录**没有** `hvigorw`（`find . -maxdepth 3 -name 'hvigorw*'` 无命中），而 `buildDebugHap.sh` 里写的是 `./hvigorw clean --mode project -p product=default -p buildMode=debug assembleApp --verbose-analyze --parallel --incremental --daemon`；直接跑该脚本会因为缺 `./hvigorw` 失败。命令行构建用 DevEco 自带 `/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw`，或先确认仓库里 `hvigorw` 的来源，不要假设它存在。
- 产物路径（来自 `buildDebugHap.sh`）：`${module}/build/${product}/outputs/default/${module}-${product}-signed.hap`（entry）与 `...-signed.hsp`（其他模块），汇总到 `build/outputs/hosHsp_<yyyyMMdd_HHmmss>/` 并打成同名 zip。
- `build-profile.json5` 的 `signingConfigs` 有 `release` / `inner` / `default`；`buildDebugHap.sh` 用 `PRODUCT=default`（debug 签名）。
- 安装：单包 `hdc -t <serial> install -r <file.hap>`；多 HAP/HSP 用 `hdc file send` 到 `/data/local/tmp/<dir>` 后 `bm install -p <dir>`（`bm install -p` 支持目录与多路径，`-r` 为覆盖安装）。
- **不要**执行 `install.sh` 或 `buildDebugHap.sh` 尾部的安装步骤：它会 `bm uninstall -n com.qunar.hos`，清掉登录态与本地配置。默认覆盖安装；签名不一致先停下报告，未经用户明确要求不得卸载或清数据。

### 原生断言与取证

- 版本核对：`bm dump -n com.qunar.hos` 的 `versionName` / `versionCode` / `"debug"`。注意 debug 包版本号可能不变，**不能只靠版本号证明装的是新包**。
- 唯一 marker：在真实代码路径加一条带唯一前缀的原生日志（或编译期注入的构建标识），`hilog` 命中即证明跑的是本次构建；测完删除，并确认源码与 `hilog` 中 marker 均为 0。
- `hilog` 可用过滤（设备实测）：`-x` 非阻塞、`-T <tag>`（最多 10 个）、`-D <domain>`（最多 5 个）、`-P <pid>`（最多 5 个）、`-L <level>`、`-e <regex>`、`-t <type>`、`-a/-z <n>`；`-x` 与 `-z` 不能组合。断言优先用 tag / domain / level 收窄，不要全量 dump。
- 崩溃取证：`hdc shell ls /data/log/faultlog` 返回 `Permission denied`，但 `hdc file recv /data/log/faultlog <本地新建目录>` **可用**（实测取回 `faultlogger/cppcrash-com.qunar.hos-*` 等 46 个文件）。目标用新建目录；实测指向 `/tmp/...` 时曾报 `SlaveCheck CheckLocalPath error: File exists, path:/tmp`。不要用 `hdc shell` 读 faultlog，也不要因为 `ls` 被拒就判“没有崩溃日志”。
- 页面与交互仍用 `uitest dumpLayout` + `uiInput`，坐标是设备像素（当前设备 `1260x2720`）。

### 原生-only 验收清单（在通用 checklist 之外）

- 未触碰 QRN 调试页与 `qrnDebugInfo`；设备上的 `qrnDebugInfo` / `currentHybridId` 与验证前一致。
- 新包已覆盖安装，`bm dump` 的版本与 debug 状态已记录，唯一原生 marker 在 `hilog` 命中。
- 目标交互通过真实 `uitest uiInput` 执行，并断言到本次改动真正改变的 state。
- `hilog` 无新增 `FATAL`；需要崩溃证据时已用 `hdc file recv` 取回 faultlog，并确认没有本次新增的 `com.qunar.hos` 崩溃。
- 临时日志与开关已删除，源码与 `hilog` 中 marker 为 0，`git diff --check` 通过。
- 结论区分“原生真机已通过 / 仅构建通过 / 未验证”。

## Inputs / context to gather

- HDC 默认路径：`/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc`。若 `hdc` 已在 `PATH`，直接使用。
- 本机当前验证快照（每次执行都要重新确认，不把快照写死）：设备 `ALN-AL00`、`OpenHarmony-7.0.0.130`，序列号 `LNG0223823000685`，宿主 `com.qunar.hos` `2.4.42`、`"debug": true`、`EntryAbility`，屏幕约 `1260x2720`（以 `hidumper -s RenderService -a screen` 实测为准）。
- 本机可折叠真机快照（每次执行都要重新确认）：设备 `GRL-AL10`、`OpenHarmony-7.0.0.111`，序列号 `2SR0224906004629`，宿主 `com.qunar.hos`；外屏逻辑尺寸约 `1008x2232`，展开约 `2048x2232`；`hidumper -s RenderService -a screen` 仍返回物理面板 `2232x3184`，不能用它判断当前形态。
- Harmony 宿主仓：`/Users/qitmac001356/Documents/dev/hmProjects/qunar_hos_app`。
- QRN Harmony 宿主仓：`/Users/qitmac001356/Documents/dev/hmProjects/m_hos_qrn_hos`。
- QRN 调试配置仓：`/Users/qitmac001356/Documents/dev/hmProjects/m_hos_debug_setting`。
- QRN 工程用**唯一 id（`hybridId`）**标识，例如 `gl_home_rn`、`mavericks_rn`；它不是仓库名，也不等于源码路径（`gl_home_rn` 的源码仓在 `/Users/qitmac001356/Documents/dev/rnProjects/gonglue/gl_home_rn`）。承接任务时先确认 `hybridId` → 源码仓的对应关系，不要默认所有 QRN 页面都在同一个仓库。
- content 模块源码在 `/Users/qitmac001356/Documents/dev/hmProjects/m_hos_content/content`（HAR，`@qunar/content`），由 `qunar_hos_app` 通过 `srcPath: "../m_hos_content/content"` 编进 `com.qunar.hos`；验证它必须走宿主，见「原生-only 模式」。
- **代码位置已迁移**：`QRNInstanceManager` 的实现现在在 `@qunar/qrn_lib`（`m_hos_qrn_hos/qrn_hos/Index.ets` 只是转发导出），本地 `oh_modules/.ohpm/@qunar+qrn_lib@*/oh_modules/@qunar/qrn_lib/src/main/ets/rn/` 下只有 `QRNInstanceManager.d.ets` 声明；旧路径 `m_hos_qrn_hos/qrn_hos/src/main/ets/rn/QRNInstanceManager.ets` 已不存在，不要按旧路径找源码。

## 折叠屏真机验证（外屏 ↔ 展开）

### 切换形态与确认尺寸

- 本机可折叠设备实测：折叠到外屏执行 `hdc -t <serial> shell hidumper -s DisplayManagerService -a '-p'`，展开执行 `hdc -t <serial> shell hidumper -s DisplayManagerService -a '-y'`。两者是**动作命令**，不是只读查询；不同系统版本的参数语义可能变化，先确认当前设备效果。
- **禁止把 `-a '-p'` 放进轮询循环**：每执行一次就再折叠一次，会把刚展开的设备折回去，导致后续截图和布局全部落在错误形态。切换动作只执行一次，随后用只读方式确认：
  - `hdc -t <serial> shell uitest dumpLayout -p /data/local/tmp/layout.json`，解析根节点或目标页面 `bounds` 的宽度（`GRL-AL10` 外屏约 `1008`，展开约 `2048`）；
  - 或看应用侧 `windowSizeChange` 日志（实测会依次打印 `2048, 2232` / `1008, 2232`）。
- **不要用 `hidumper -s RenderService -a screen` 判断折叠形态**：它返回的是物理面板分辨率（本机恒为 `2232x3184`），真实用户形态切换只反映在窗口逻辑尺寸上。曾因把 RenderService 的恒定分辨率当门禁，导致真机切外屏一直无法通过。
- 折叠切换期间 `windowSizeChange` 可能连续触发多次，并出现中间尺寸；等待连续两次 `dumpLayout` 根宽度一致（或日志收敛）再断言，不要在第一次事件就截图。
- 手势坐标必须按当前形态重新取：外屏 x 在 `0..1008`，展开 x 在 `0..2048`，不要复用切换前的坐标。

### 瀑布流 / 列表展开重排排查

适用现象：外屏启动 → 不重启直接展开 → 列数变化（如 2→3 列）→ 快速上滑时卡片闪烁、上下跳动。

- 先检查 `windowSizeChange` 回调是否同时做了多件事：重算列数（`columnsTemplate` / 列数状态）、`scrollEdge(Edge.Top)` / `scrollToIndex` 等重置滚动、刷新或重建数据源。`CWaterFlowView` 的 `windowSizeChangeCb` 会把 `frNumber` 从 2 列切到 3 列并调用 `scroller.scrollEdge(Edge.Top)`；展开后页面会回到顶部，这类重置会放大“上下移动一小段”的观感。验收时必须把“滚动位置重置”和“卡片闪烁”分开取证。
- 展开后单卡不一定变窄：本机实测外屏 `1008` 宽 2 列时 `FlowItem` 宽约 `465px`，展开 `2048` 宽 3 列时约 `649px`。单卡变宽后按图片比例算出的高度也变化，整表需要重新测量；不能只断言列数，还要断言 `FlowItem` 的宽度、高度和 y 边界。
- 外层 `Scroll` + 内层 `WaterFlow`（含 `nestedScroll` 滚动交接）场景，快速上滑时同时记录 `onScroll` / `onReachEnd` / 分页增量日志；若 `onDataAdd`、卡片复用池或整表替换与惯性滑动重叠，列为可疑点逐一排除。
- 断言口径：
  - 展开后 `WaterFlow` 与 `FlowItem` 的 x 边界按 2 列→3 列变化（本机外屏示例 `x=28/516`，展开示例 `x=28/700/1371`），无缺列、无空项；
  - 静止时两张连续 `dumpLayout` 的 `FlowItem` bounds 相同；
  - 快速上滑使用 `uitest uiInput dircFling 2 <velocity>`（direction `2` 为上滑）或 `uitest uiInput fling <from_x> <from_y> <to_x> <to_y> <velocity>`，先用 `uitest uiInput -h` 确认当前参数；断言 `FlowItem` 的 y 不应反向回跳、不应整行闪空；
  - 单张 `screenCap` 约 1-2 秒，抓不到亚秒级闪烁；只用首尾截图不能证明“没有闪”，没有连续帧或录屏证据时把闪烁项标为“未验证”。

## Procedure

1. 先确认设备、前台和宿主，避免测到错误安装或旧进程：
   ```bash
   HDC="/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"
   "$HDC" list targets -v
   "$HDC" -t <serial> shell param get const.product.model
   "$HDC" -t <serial> shell param get const.ohos.fullname
   "$HDC" -t <serial> shell hidumper -s RenderService -a screen
   "$HDC" -t <serial> shell bm dump -n com.qunar.hos | rg 'versionName|versionCode|EntryAbility|mainElement|"debug"'
   "$HDC" -t <serial> shell aa dump -l | rg -A12 'bundle name \[com.qunar.hos\]'
   ```
   前台证据要求 `EntryAbility` 所在 mission 的 `app state #ACTIVE`。

2. 按改动类型决定是否重装：
   - 只改 QRN 工程（`hybridId` 如 `gl_home_rn`、`mavericks_rn`）对应源码仓的 JS/TS：不要重编宿主。执行 `aa force-stop com.qunar.hos` 后重新打开目标页，避免命中按 `hybridId` 缓存的 `QRNInstanceCache` 旧 RN 实例。
   - 改动 `.ets`、Harmony 原生依赖、资源、`module.json5` 或 HAR/HSP：先重编 HAP，再安装。
   - 单个已签名产物：
     ```bash
     "$HDC" -t <serial> install -r /path/to/package.hap
     ```
   - 去哪儿多 HAP/HSP 产物按 `qunar_hos_app/install.sh` 的文件发送和 `bm install -p` 流程处理，但不要直接执行原脚本里的 `bm uninstall`；默认覆盖安装以保留登录态。签名不一致先停下报告，未经用户明确要求不得卸载或清数据。

3. 配置 Harmony QRN 调试地址：
   - Harmony 的 `useMetro`、`host`、`port`、`debugMode` 来自 `qrnDebugInfo`（AppStorage + `PersistentStorage` 持久化），由 `m_hos_debug_setting` 的 QRN 调试页或**扫码**写入；不要假设普通页面 scheme 里的 `host/port` 会自动切换 Metro。
   - 调试页可直达：`qunarphone://debugSetting/QrnDevPage`。先用 `bm dump -n com.qunar.hos` 确认宿主 `"debug": true`；`QRNInstanceManager` 的 Metro 分支受 `GlobalEnv.isRelease()` 门控，非 debug 宿主即使页面里写了 `useMetro=true` 也不会走本地 Metro。
   - 调试配置中 `useMetro=true` 后，`QRNInstanceManager` 实际请求：
     `http://<host>:<port>/index.bundle?platform=harmony&dev=true&minify=false`
   - 设备无法访问 Mac 局域网 IP 时，先解决设备到 Metro 的连通性，不要把 Mac 的 `127.0.0.1` 当成设备地址。
   - 记录验证前的原配置（QrnDevPage 列表 dump 或截图）；测试结束恢复，不要把临时 Metro 配置留在设备上。

4. 用 scheme 直达目标页。含 `&` 的 URL 必须连同远端 shell 的双引号一起传给设备，并且必须硬绑定包名：
   ```bash
   "$HDC" -t <serial> shell 'aa start -a EntryAbility -b com.qunar.hos -m entry -U "qunarphone://react/open?hybridId=gl_home_rn&pageName=QDestination&initProps=<encoded-json>"'
   ```
   Harmony 宿主同时注册了 `qunarphone` 和 `qunaraphone`，优先使用当前代码实际生成的 scheme。`qrcodeType=qrn-debug` 由调试设置**扫码**逻辑消费，普通 `aa start` 不会保存调试配置。

5. 证明设备实际加载目标代码，不要复用 Android 的 `qploaduse.qpUrl` 口径：
   - 先取非阻塞日志，不要用会持续阻塞的裸 `hilog`：
     ```bash
     "$HDC" -t <serial> shell hilog -x | rg 'QRNInstanceManager|createMetroInstance|createQPInstance|\[QP\]|JSPackagerClient|#RNOH_JS|RNOHError|JSApplicationError|FATAL'
     ```
     当前 OpenHarmony 7.0 的 `hilog` 不能把 `-x` 和 `-z` 组合，会报 `Mutlti commands can't be used in combination [CODE: -31]`；二选一使用。
   - 可直接跑只读脚本完成来源核对（不启动任何 server）：
     ```bash
     scripts/verify_harmony_qrn_source.sh --serial <serial> --host <EXPECTED_IP> --port 8111 --marker <source-only-marker>
     ```
     退出码：`0` PASS、`2` BLOCKED（设备/Metro/可达性/bundle 下载不满足）、`3` FAIL（bundle 无目标 marker）、`4` 参数错误。加 `--strict` 会把“设备侧无 ESTABLISHED 连接 / hilog 无 QRN 关键字”升级为 FAIL。
   - Metro 路径应看到 `QRNInstanceManager 走metro服务`，Metro 端收到 `platform=harmony` 请求。用设备配置的同一 host/port 下载 bundle，记录 URL、HTTP 状态和 SHA-256。
   - 同时做设备侧网络证据：`hdc shell ifconfig` 取设备 IP → 设备侧 `netstat -tn | rg '<mac_ip>:<port>'` 与 Mac 侧 `lsof -nP -iTCP:8111 | rg '<设备IP>'` 双向确认 `ESTABLISHED`。`JSPackagerClient` 的日志出现说明进入了 dev bundle 路径；其中 `Websocket connection failed {"code":200...}` 是 debugger websocket 失败，不代表 bundle 没下载。
   - QP/HBC 路径从 `[QP] createQPInstance 开始加载 qp, hybridId ..., url: ...` 提取目标 URL。该日志只证明目标 URL，不单独证明 QP 一定走了网络而非本地缓存。
   - 最终以页面里的当前代码独有可见标记、布局节点或临时 `hilog` 标记证明实际执行；只看到 URL、`bundleFrom` 或 HTTP 200 都不够。
   - 不要把页面调试浮层里的 `env:PRD`、`qpInfo` 当作 bundle 来源证据：它们可能来自 Redux 的 `envGetter(state)` 和宿主 `DeviceInfo`，本地 Metro bundle 也会显示 PRD。以设备到 Metro 的连接、bundle SHA-256、源码 marker 和 `#RNOH_JS` 执行日志为准。
   - 鸿蒙 QAV 原始事件可能不打印到 `hilog`。需要验证去重、停留时长或分支时，在真实代码路径加带唯一前缀的临时 `console.warn`（例如 `HARMONY_TEMP_VERIFY`），记录 `allow=true/false`、业务 key 和停留时长；`console.log` 可能只进 Metro 终端，不出现在 `hilog`。测完立即删除，并检查源码、bundle、`hilog` 中标记均为 0。
   - Metro dev bundle 通过不等于 release/minified HBC 已修复；发布包另做 HBC/灰度证据。

6. 用 `uitest` 驱动和断言：
   - 截图：
     ```bash
     "$HDC" -t <serial> shell uitest screenCap -p /data/local/tmp/harmony-verify.png
     "$HDC" -t <serial> file recv /data/local/tmp/harmony-verify.png /tmp/harmony-verify.png
     ```
   - 导出布局：
     ```bash
     "$HDC" -t <serial> shell uitest dumpLayout -p /data/local/tmp/harmony-layout.json
     "$HDC" -t <serial> file recv /data/local/tmp/harmony-layout.json /tmp/harmony-layout.json
     ```
     默认导出可看到系统弹窗；只需目标窗口时加 `-b com.qunar.hos`。布局 `bounds` 与截图都使用设备像素坐标，不要套用 iOS 的 pt 换算。
   - 根据布局中的 `text`、`description`、`accessibilityId` 和 `bounds` 计算点击中心，再调用：
     ```bash
     "$HDC" -t <serial> shell uitest uiInput click <x> <y>
     "$HDC" -t <serial> shell uitest uiInput swipe <from_x> <from_y> <to_x> <to_y> 600
     ```
   - 滑动手势的起点必须落在 `dumpLayout` 里实际可滚动节点的 `bounds` 内；从底部浮层或页面外区域起手可能完全不滚动。
   - 页面加载用轮询布局/截图并等待目标文案，不写死长 `sleep`。点击后必须重新导出布局，断言本次操作真正改变的节点或状态，不能只断言按钮仍存在。
   - 视觉验收优先 OCR、布局树和几何检查；中间截图只落盘，避免逐张 `view_image`。

7. 业务断言按鸿蒙实际能力写：
   - 不要照搬 Android 的原生模块 / 桥接断言：先确认鸿蒙侧是否真有对应实现。以周边游 QRN 项目（siduMap）为例，鸿蒙侧**没有** siduMap 原生地图模块（`rg -i 'SiduMap' --glob '*.ets'` 在 `hmProjects` 下无命中），因此**不得照搬** Android 的 `SiduMapModule` / `SiduMapEvent` / `cameraChange reason=fit` / `fitToMarkers` / `mapStyleApplied` / v3 契约断言。
   - 断言锚点必须是本次操作真正改动的 state 渲染出来的东西；先读代码确认数据流，再决定盯哪个节点或日志。
   - 埋点、去重、停留时长、分支类断言用带唯一前缀的临时 `console.warn` 探针（见步骤 5），并在收尾清零。

8. 收尾：
   - 删除设备临时文件，例如 `hdc shell rm -f /data/local/tmp/harmony-verify.png`。
   - 删除临时探针、测试入口和额外日志；`rg` 复核源码和 bundle 中无探针标记。
   - 恢复 `qrnDebugInfo` 原值，保留用户登录态和宿主安装。
   - 记录设备型号、OpenHarmony 版本、宿主包名/版本、scheme、bundle URL、bundle SHA-256、关键 `hilog`、布局/截图路径和未验证项。

## mock 租约

- 临时 mock / 验证入口按“功能任务租约”管理：同一功能任务的鸿蒙（以及同一功能的 Android / iOS）多轮迭代和多个 worker 只登记、备份和恢复一次；worker 不得在单端结束、单轮快速验证结束或自己退出时清理。
- 租约开始（主 agent）：把被改文件清单与 `shasum -a 256` 基线写入证据目录 `mock-lease/baseline.sha256`，并保存原始字节副本；租约 ID 写进任务文件。
- 每台设备或每轮迭代开始前执行一次 status/verify：核对当前文件 SHA 与基线一致、必要 marker 存在；一致就继续，不重新写入、备份或恢复。
- 迭代期保持 mock 常驻；只有当前任务范围内的端都完成或用户明确终止后，由主 agent 释放一次并执行 check-clean：按基线**原始字节**还原（不得写死 `true` / `false` 之类硬编码值），复核 SHA 与基线一致，`rg` 确认探针 marker 在源码、bundle、`hilog` 中均为 0，`git diff --check` 通过。
- 恢复动作只执行一次；生产态 clean smoke 按端各做一次。

## 验收范围与取证预算

- 验收只覆盖本次改动真正改变的状态和必须保持不变的行为。核心用例只验证目标操作前后的状态和对应事件/日志增量，不要把相邻页面、后续流程或整条业务链路扩成完整回归矩阵。
- 分“迭代快速验证”和“最终验收”两层。迭代期只采核心状态截图/UI 数据、必要的 bundle marker 和交互结果，修一次验一次；完整无障碍、几何报告、崩溃对照和正式报告放到最后一个迭代后的最终验收，不每轮重跑。
- 同一 URL 且同一 SHA 的 runtime bundle 只下载、计算和保存一次，后续用 SHA 与已有证据路径引用；只有 SHA 变化才新增 bundle 证据。
- 包名、前台 Ability、Metro PID/cwd/port/status、设备 IP 等稳定事实，在同一次运行且设备、App、bundle、服务或输入状态没有变化时只确认一次并复用；不要每个交互步骤重复执行整套预检。
- 按“最少决定性证据”取证：每个关键状态保留必要的一份截图和一次布局 dump；`hilog` 只提取点击前后的增量，不反复读取全量缓冲。
- 每个等待/轮询阶段在任务中预设上限，例如最多 2-3 次或 60-90 秒。超过预算仍没有决定性进展，就停止并报告未验证，不靠无限等待掩盖测试入口或断言设计问题。
- 结果分类必须区分 `FAIL_PRODUCT`、`FAIL_ENV` 和 `INVALID_ASSERTION`。锚点选错、采样混入无关像素、动态文本未归一化或证据链不足属于 `INVALID_ASSERTION`，修断言后重验，不得记成产品失败。
- 用户要求“停止验证”时立即 `interrupt_agent`，停止本次 worker 启动的 `hilog`、截图、布局轮询和其他后台取证进程；不得杀掉此前已有的 Metro 或用户进程。保留已经产生的证据，不再追加截图或日志，并在结论中把未执行的核心断言明确标为“未验证”。
- 停止时只拿到部分截图或中间状态，不等于验收通过。最终必须区分“已通过/失败/未验证”，并说明停止发生在哪个交互步骤。

## 脚本

- `scripts/verify_harmony_qrn_source.sh`：只读核对设备在线、Metro 监听与 `/status`、设备侧 ICMP 可达、bundle 下载 + SHA-256 + 源码 marker 计数、设备侧 `netstat` / Mac 侧 `lsof` 连接、`hilog` QRN 关键字命中。**不启动、不重启、不杀任何 server，不改设备配置。**
  ```bash
  scripts/verify_harmony_qrn_source.sh --serial <serial> --host <EXPECTED_IP> --port 8111 --marker <source-only-marker> [--out <dir>] [--strict]
  ```
  `HDC_BIN` 可覆盖 hdc 路径；marker 用源码唯一串或模板片段，不用运行时拼接后的完整文案。

- `scripts/hos_verify.py`：真机验证加速器（默认优先用它驱动每步操作与断言）。**断言主通道**＝常驻 `hilog` 流（host 侧 tail 文件，命中即返回）+ `uitest dumpLayout` 布局树文本断言；**兜底通道**＝截图 + tesseract OCR（全局串行锁，等价的旧流程）。布局阶段（默认 5s）未命中会自动切到截图 OCR，不丢旧方式。
  ```bash
  HV=scripts/hos_verify.py; E=<证据目录>; S=<serial>
  $HV -s $S -e $E log start                       # 常开日志流 -> $E/hilog.stream
  $HV -s $S -e $E wait '目标文案' --timeout 20     # 布局树先断言，超时自动切截图+OCR
  $HV -s $S -e $E log mark before-tap             # 操作前打游标
  $HV -s $S -e $E tap '目标文案'                   # dumpLayout 找节点 + uitest uiInput click
  $HV -s $S -e $E log wait '唯一 marker' --mark before-tap --timeout 10
  $HV -s $S -e $E shot final                      # 最终视觉证据 -> $E/screenshots/final.png
  $HV -s $S -e $E log stop; $HV -s $S -e $E clean # 收尾：停流、清设备临时文件
  ```
  - 退出码：`wait` 命中 0 / 超时未命中 2；`log wait`、`log grep` 命中 0 / 未命中 1。
  - 输出会标明命中通道 `channel=layout` 或 `channel=ocr`；证据落在 `$E/{hilog.stream,commands.log,layouts/,screenshots/,ocr/}`。
  - `wait --ocr-only` 可强制走旧的截图 OCR 通道；`--no-ocr` 只走布局通道；`--filtered` 只取当前包窗口（默认 `com.qunar.hos`）。
  - 每次 `hdc` 调用都会记入 `$E/commands.log`（含耗时）；`wait` 的 elapsed 可直接用于验收速度对比。

## Pitfalls and fixes

- 本机并发执行多条 `hdc` 命令时可能瞬时打印 `Connect server failed`；串行执行后重试，不要立刻判定设备断开。
- `hilog -x` 与 `-z` 在当前 OpenHarmony 7.0 不能组合；用 `hilog -x | rg ...` 读取非阻塞全量缓冲，或单独用 `-z <n>` 取尾部。
- `aa start -U` 的 URL 含 `&` 时若没有远端双引号，设备 shell 会把参数截断；始终使用 `hdc shell 'aa start ... -U "..."'`。
- `QRNInstanceCache` 会按 `hybridId` 复用实例。JS 改动后未重启就重进页面，可能仍跑旧 bundle。
- Harmony 当前没有与 Android 完全同形的 `qploaduse.ext.qpUrl` 证据链；不要把 Android 日志格式硬套到 Harmony。Metro 用调试配置 + 请求 + 唯一页面 marker，QP 用 `[QP]` URL + 页面 marker/缓存版本共同证明。
- 设备侧没有 `curl` / `wget` / `nc`，不能做设备侧 HTTP 端口探测；只能 `ping` + 启动后的 `netstat` / `lsof`。不要写“设备侧 curl 探测通过”这种不存在的证据。
- 应用 preferences 不可读（`Permission denied`）；`qrnDebugInfo` 只能通过 QrnDevPage 布局或 `hilog` 核对，读不到就写 `PREFS_UNREADABLE`。
- `qrcodeType=qrn-debug` 只在**扫码**结果里由 `QRNDebugUtil.saveQRNDebugInfo` 消费；用 `aa start -U` 传它不会保存调试配置，保存成功时也不会打开页面。
- `QRNInstanceManager` 实现已迁移到 `@qunar/qrn_lib`，本地只有 `.d.ets`；不要再按 `m_hos_qrn_hos/.../rn/QRNInstanceManager.ets` 找源码。
- 鸿蒙没有对应原生实现时，不要照搬 Android 的原生桥/契约断言（例如周边游的 siduMap 地图桥/契约/相机断言）。
- `env:PRD`、`qpInfo` 和页面里显示的 `qpVersion` 不能单独证明当前跑的是线上 QP；它们可能是页面状态或宿主 `DeviceInfo`。必须结合设备到 Metro 的连接、bundle hash 和实际执行日志判断。
- 临时 `console.log` 在鸿蒙 `hilog` 中可能看不到；验证路径用 `console.warn`，日志标签通常是 `#RNOH_JS`。探针必须带唯一前缀并完整清理。
- 点“保存并重启”后若 `hdc` 报 `communication channel is being established`，该次点击可能没有执行；先确认进程退出/重启完成，再重新打开目标页，不要直接归因于配置无效。
- `bu-harmony.json` 和 Harmony bundle 很大；源码检索限定在目标 QRN 工程源码仓的 `src`（如 `gl_home_rn` 的 `src`），排除 `bu-harmony.json`、`*.bundle`、`*.hbc` 和 `node_modules`。
- `qunar_hos_app/install.sh` 会先卸载应用，可能清掉登录态和本地配置；日常验证默认不用该脚本的卸载步骤。
- 系统权限框、宿主调试浮层或其他窗口会挡住 `uitest` 点击；先用未过滤的 `dumpLayout` 检查顶层窗口，再定位目标节点。
- 不要把 `uitest` 元素存在等同于可点击；结合 `enabled`、`clickable`、`hitTestBehavior`、遮挡窗口和点击后的新布局判断。
- 原生-only 验证误开 QRN 调试页并改 `qrnDebugInfo` / `currentHybridId`：这些是持久化配置，改完不会自动回滚。原生验证不要碰 QRN 调试页；已经改过就明确报告改动内容并询问是否回滚。

## Verification checklist

- 记录精确包名与来源；未获用户明确指定时必须为 `com.qunar.hos`。出现其他包名即判流程失败。
- 逐条审计 worker 执行过的启动命令，必须存在显式 `-b com.qunar.hos`；缺一即判流程失败。前台 Ability 也必须独立复核为 `com.qunar.hos` 的 `EntryAbility` 且 `ACTIVE`。
- 记录 VPN 与 `en0`/`en8` 候选 IP 的设备侧 ping 结果、最终 `EXPECTED_IP:PORT`、Metro `/status`、QrnDevPage 或 `hilog` 读到的配置（读不到写 `PREFS_UNREADABLE`）、scheme 参数，以及启动后设备侧 `netstat` / `hilog` 中的实际 URL；匹配结论明确为 `PASS` 才能开始截图。
- 未出现未授权端口或新起的 `qrn run` / `react-native start` / screen 会话；worker 报告写清了 server 命令 / PID / 端口。
- `verify_harmony_qrn_source.sh` 输出 `PASS`（或手工证据等价），bundle SHA-256 可复算且源码 marker 命中；仅看到 `bundleFrom` 或 HTTP 200 不算通过。
- Metro 证据同时包含设备到 Metro 的连接、bundle SHA-256、代码 marker 和 `#RNOH_JS` 执行记录，未依赖 `env:PRD`/`qpInfo` 判断。
- 关键交互通过真实 `uitest uiInput` 执行，操作后的布局/状态断言命中。
- 截图非黑、尺寸正确，目标文案/节点可见且无遮挡。
- `hilog` 无新增 `FATAL`、`RNOHError`、`JSApplicationError`。
- 折叠屏用例：已记录当前逻辑尺寸与列数；没有用 `RenderService screen` 的物理分辨率或 `-a '-p'` 轮询判断形态；涉及外屏启动→不重启展开的列表重排时，2→3 列与 `FlowItem` bounds 有布局证据，滚动位置重置/闪烁分开验收。
- mock 租约已按基线字节还原并复核 SHA；临时探针、mock、设备临时文件、调试配置均已清理或恢复；源码、bundle、`hilog` 中临时标记均为 0；`git diff --check` 通过。
- 结论明确区分“真机已通过”“仅 Metro dev bundle 验证”“仅静态推断”和“release HBC 未验证”。
