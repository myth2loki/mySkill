---
name: android-device-verify
description: 在 Android 物理真机上闭环验证 QRN（React Native）页面与 Android 原生（Java/Kotlin/资源/Gradle）改动的完整流程，默认且仅允许绑定 com.Qunar；只有用户在当前任务明确指定其他包名时才例外。不限业务域，周边游（siduMap QRN 项目）只是其中一个业务实例。包含 QRN bundle 来源证明、mock 页面验证、双端 mock 现场租约、原生日志与布局断言、事件根字段兼容，以及地图类专项（百度 mapStyleApplied、v3 契约检查、fit/zoom 夹紧诊断）。用户提出“安卓真机”、“安卓真机验收”或“安卓真机测试”时必须唤起本 skill；其他触发词包括“在安卓上测试改动”、Android 原生验证、QRN 页面验证、com.Qunar、确保用mock数据、bundleFrom=online。
---

# Android 真机验证闭环

## 宿主硬约束

- 除非用户在**当前任务中明确指定了包名**，Android 真机验证唯一允许使用的宿主是 Qunar 大客户端 `com.Qunar`。
- **唤起 App 必须硬绑定包名**：每条 `adb shell am start` / `am start-activity` / monkey 或其他启动命令都必须显式带 `-p com.Qunar`，并在命令末尾指定 `com.Qunar`。禁止省略包名、禁止依赖默认处理 App、禁止让系统弹窗选择宿主。
- 启动后立即执行 `adb shell dumpsys activity activities | rg 'topResumedActivity|mResumedActivity'`；前台包名不是 `com.Qunar`（用户明确指定包名的场景则为其指定包名）时，立即停止，不得截图、改配置或继续取证。
- 严禁自行改用、启动、拉起、修改配置、清数据、截图或取证 `com.qunar.moudle` 或其他宿主。不能因为 `com.Qunar` 未安装、无法加载 bundle、没有调试权限或无法改配置就自动 fallback。
- `com.Qunar` 不可用时立即停止并回报阻塞；只有用户明确指定其他包名后，才允许切换，并在报告中注明是用户指定。
- 给 subagent 的派单必须写明精确包名和“启动命令必须显式绑定 `-p com.Qunar` / 包名参数”的要求，并显式写“禁止使用未指定的其他宿主”。worker 回报后仍须独立复核实际命令与前台包名。
- 派单前先给 worker 一条固定启动模板，如 `adb -s <serial> shell 'am start -a android.intent.action.VIEW -d "<url>" -p com.Qunar com.Qunar'`，并明确禁止替换包名。worker 的计划、命令或日志一旦出现未获用户指定的其他包名，主 agent 必须立即中断 worker，不再让它继续操作设备。
- 验证 `com.Qunar` 能否加载本地 bundle 时，只允许尝试绑定 `com.Qunar` 的 scheme、只读状态检查和日志；不得用 `run-as` 改其他宿主、不得改走测试宿主。绑定失败就回报 `BLOCKED: com.Qunar 无法加载目标本地 bundle`。

## 本地 QRN / Metro server 硬约束

- **禁止执行代理私自启动新的本地 QRN / Metro server，也禁止自动更换端口。** 默认只能复用用户已经配置并在监听的 endpoint；端口和 host 以用户当前配置或任务中已存在且可验证的进程为准。
- 未获得用户在**当前任务中明确授权前**，禁止执行 `qrn run`、`react-native start`、`metro`、`yarn start`、`npm start` 或任何会新起本地监听端口的等价命令。禁止因为端口被占用、旧进程不响应、缓存可疑、想 `--reset-cache` 或图方便，就自行切到 `8112`、`8113` 等新端口。
- 收到“使用 Android 真机 / 使用 mock / 打开本地页面”本身不等于授权新开 server。若用户已明确说 `com.Qunar` 或当前环境已经配置好本地地址，只能使用该地址，不得重新配置 host/port，也不得通过 Flutter `debug_setting/SchemeWidget` 偷偷持久化另一个端口。
- 开工前先只读盘点：`lsof -nP -iTCP:<用户指定端口> -sTCP:LISTEN`、既有进程的 PID / 命令 / cwd / 端口，并从目标包运行后的 `qploaduse.ext.qpUrl` 反查实际 endpoint。若用户指定端口没有现成 server、或既有 endpoint 从真机不可达，必须停在 `BLOCKED`，回报缺少什么和需要用户启动哪一个端口；不得自行补一个 server。
- 给 subagent 的派单必须逐字写明：**“只允许复用端口 `<用户指定端口>` 的现有进程；禁止启动任何新 QRN/Metro server，禁止使用 `8112/8113` 等未指定端口，也禁止重启或杀掉现有 server。”** 同时要求 worker 回报它实际执行的完整 server 相关命令。
- 主 agent 在 worker 运行期间必须检查监听端口与进程命令。只要发现未获授权的端口、新的 `qrn run` / `react-native start` 进程或 screen 会话，立即 `interrupt_agent`，只杀死该 worker 新建的 server/screen，再把结果告知用户；不得把该轮验证继续当作有效证据。
- 性能、缓存、热更新或 bundle marker 不对，也不能成为新开 server 的理由。先确认现有端口是否仍指向当前仓库、是否只是 bundle 尚未重新编译；解决不了就回报阻塞。

## QRN IP / 端口预检

- 启动 App 前必须先确定期望的 Metro origin：从当前实际使用的网络出口取 IP，并记录正在监听的目标端口；用 `curl -fsS http://<EXPECTED_IP>:<PORT>/status` 确认返回 `packager-status:running`。不得使用历史 IP、Loopback、`0.0.0.0` 或未监听的端口作为期望值。
- **候选 IP 顺序固定为 VPN 优先、`en0` 兜底**：先用 `ifconfig` 枚举所有 `utun*` IPv4，再结合默认路由、`scutil --nwi` 或当前隧道状态确认实际 VPN 地址；随后记录 `en0` 的 IPv4。不得使用历史 IP、Loopback 或 `0.0.0.0`。
- 对每个候选 IP，都必须从物理 Android 设备侧探测同一个 Metro 端口，再决定 `EXPECTED_IP`。可使用设备端 `curl -fsS --max-time 3 http://<candidate_ip>:<PORT>/status`；没有 `curl` 时用 `toybox nc -z -w 3 <candidate_ip> <PORT>` 或等价只读探针，并优先确认 `/status` 返回 `packager-status:running`。
- 选择规则：VPN 候选连通时使用 VPN IP；VPN 不通或本机没有 VPN 时，探测 `en0`，连通则使用 `en0` IP；VPN 与 `en0` 都不通才停止并回报 `BLOCKED: Android cannot reach Metro origin`。若使用了 `en0` 兜底，必须同时记录 VPN 候选失败结果和 `en0` 成功结果。
- 选定 `EXPECTED_IP` 后，scheme 的 `host`、QRN 配置里的 `host`、Metro 监听、设备侧探测和最终 `qploaduse.ext.qpUrl` 都必须匹配这个地址。
- 对目标包做只读 QRN 配置检查：先执行 `adb shell run-as com.Qunar ls shared_prefs`。若包可调试且命令成功，再读取该包自己的 preferences，按 hybridId 结构化核对 `debug_http_host` 与 `key_js_bundle_load_way_data` 中的 `host` / `port`，并与期望 origin 比较。
- `com.Qunar` 不可调试时（`run-as: package not debuggable`）必须明确记录“App 私有 QRN 配置不可读”，不得声称已经检查或修改过配置。这种场景只能继续验证 scheme 是否生效，并以启动后的 `qploaduse.ext.qpUrl` 作为最终判据。
- 仅把 `host` / `port` 写进 scheme 不算通过；scheme 参数可能被宿主既有配置覆盖。启动后必须归一化解析最新 `pageload_monitor/qploaduse` 的 `ext.qpUrl`，确认协议、host、port 三项都与期望 Metro origin 完全匹配。
- 配置与期望 origin 不匹配，或 `qploaduse.ext.qpUrl` 仍指向 `rn.qunar.com`、历史机器 IP、其他端口时，立即停止测试并回报 `BLOCKED: com.Qunar QRN origin mismatch`；不得截图冒充本地 mock，不得改走其他宿主。
- `qrcodeType=qrn-debug` 在 `com.Qunar` 可能先进入 Flutter `debug_setting/SchemeWidget`，只配置调试参数而不直接消费目标页 `initProps`，随后看到的可能不是目标页面。若用户已确认本地配置完成，直达目标 RN 页应从 scheme 移除 `qrcodeType=qrn-debug`，保留用户给定 host/port 与 URL 编码的 `initProps`，并以页面 UI marker 和只读 route props 日志确认参数确实到达；禁止借此另开端口或重写既有配置。
- 最终证据必须同时记录：VPN 是否开启、全部候选网卡及 IP、每个候选的 Android 设备侧探测结果、最终选用的网卡与 `EXPECTED_IP:PORT`、Metro `/status`、`com.Qunar` 配置路径与读取结果（不可读时写明原因）、scheme 参数、启动后 `qploaduse.ext.qpUrl` 的归一化结果和匹配结论。

## Subagent / Worker 执行

- 本 skill 被加载且需要实际执行 Android 真机验证时，主 agent 必须先完整读取并解释本 `SKILL.md`，再写自包含任务文件并用 `spawn_agent` 启动 `agent_type: "worker"`；不得把读取、总结或解释本 skill 指令的工作委派给 worker，也不得用 `worker_thread.py` 的 ephemeral thread 替代本 skill 指定的 `spawn_agent` worker。
- 默认使用文件式低上下文启动：任务文件写到 `~/.codex/subagent-tasks/<basename>.json`，以 `task_name: "filetask_<唯一标识>"`、`agent_type: "worker"`、`fork_turns: "none"` 启动。worker 按全局 `AGENTS.md` 的 `filetask_` 规则读取任务，并写 `~/.codex/subagent-tasks/<basename>.result.json`；不得依赖 `spawn_agent` 的 `message` 传关键要求。
- 只有文件发现协议不可用时才回退到 `spawn_agent + fork_turns: "all"`，回退任务书仍须自包含。不得把 `"all"` 作为默认方案，也不得把 `fork_turns: "none"` 用于没有固定文件发现规则的任务。
- 主 agent 在进度说明里必须显式声明「本次使用 android-device-verify skill」，否则用户无法判断 skill 是否生效。
- 派单前主 agent 必须自己用大小写不敏感的包名查询复核宿主（见 Inputs），不能把未复核的包名结论写进任务书；worker 回报后主 agent 还要用 `mResumedActivity` 复核实际前台包。
- 任务文件必须自包含（设备序列号、包名、入口、用例、断言、证据目录和验收口径），并逐字写入本 skill 的硬门禁：只允许 `com.Qunar`、固定启动模板、只复用用户指定端口、禁止新开/重启 QRN 或 Metro server、禁止切换宿主，以及主 agent 持有的 mock 租约 ID。worker 只能校验现场一致，不得自行恢复。
- worker 负责构建或安装、QRN bundle 来源证明、deeplink、真实交互、logcat、截图和契约检查；它不拥有 mock 清理权。
- worker 是本次设备执行的最终层：不重新加载本 skill、不调用 subagent、不创建新 thread 或 visual reviewer。需要视觉判断时只保存原始截图和路径并交回主 agent，由主 agent 在需要时使用 visual reviewer。
- worker 必须把设备序列号、精确包名、前台 Activity、`qploaduse.ext.qpUrl`、bundle hash、代码 marker、实际命令、退出码、截图路径、断言结果和未验证项写入正式验证报告；结果 JSON 写入固定结果文件，其 `artifacts` 必须指向报告和截图。worker 不是唯一操作者，不得回退或覆盖他人改动。
- 同一 Android 设备、App 进程、Metro 实例和 logcat 取证窗口只能有一个 worker 写入状态，禁止并发操作同一设备。不同设备只有在包、端口、输出目录和证据完全隔离时才可以并行。
- worker 的任务文件必须带上“只复用用户指定端口，禁止新开 server/换端口”，且主 agent 要持续审计监听端口；发现私开端口立即中断并清理。worker 报告中没有写清 server 命令/PID/端口的，不得验收通过。
- 主 agent 必须打开结果文件，复核 bundle 来源链、目标页面、真实交互、日志和截图证据，区分“已通过/失败/未验证”后汇总，不得仅转述 worker 结论。复核或终止 worker 后必须删除任务文件和结果文件；目录为空时一并删除。
- 只有用户明确要求不使用 worker，或任务仅是解释流程、不需要连接设备时，才由主 agent 直接处理。

## When to use

- 用户要求"在安卓上测试改动"或 QRN 页面 / Android 原生改动完成后需要真机回归；不限业务域，周边游（siduMap QRN 项目）只是其中一个业务实例。
- 专项是北京周边游/AroundCityQA 的 NBY 埋点触发时机与 payload 时，用 `skills/aroundcity-tracking-android-verify/SKILL.md`（本 skill 只负责通用装包、bundle 来源与页面/原生验证）。
- 不适用：纯 JS 逻辑单测、纯文档改动。

## Inputs / context to gather

- 默认且唯一宿主：`com.Qunar`。只有用户在当前任务明确指定其他精确包名时才例外；任何加载失败都不得成为切换宿主的理由。每个包都要单独看自己的 `shared_prefs`，不能互相套用。
- 查已装包必须大小写不敏感，并显式确认目标包存在：`adb shell pm list packages | rg -i 'qunar'`，再用 `adb shell dumpsys package <pkg>` 复核。不要用 `rg "qunar"` 这类大小写敏感过滤（会漏掉 `com.Qunar`），也不要凭一次过滤结果下「只装了 X」的结论。
- 设备常见为 Honor TFY-AN00 / OPPO `PEDM00`（`84d6920d`）；以 `adb devices` 实际序列号和 `dumpsys package` / `mResumedActivity` 验证的包名为准。Metro 服务 `qrn run` 端口 8111。
- Android 原生仓：`~/Documents/dev/projects/llamaProjects/m_adr_spiderman_atom_longtrip_bak的副本/m_adr_spiderman_atom_longtrip`（注意：源码在嵌套模块子目录 `m_adr_spiderman_atom_longtrip/` 内，外层直接跑 `nl src/...` 会全部 not found；先 `rg --files | rg 'customMap2/SiduMap.*\.kt'` 定位）。
- QRN 工程用**唯一 id（`hybridId`）**标识，例如 `gl_home_rn`、`mavericks_rn`；它不是仓库名，也不等于源码路径。`gl_home_rn` 的源码仓在 `~/Documents/dev/rnProjects/gonglue/gl_home_rn`（siduMap 工作区内的 symlink）。承接任务时先确认 `hybridId` → 源码仓的对应关系，不同 QRN 页面可能在不同仓库。

## Procedure

1. 构建：`export JAVA_HOME=/Users/qitmac001356/Library/Java/JavaVirtualMachines/ms-17.0.17/Contents/Home; ./gradlew :app:assembleDebug --no-daemon`；装包 `adb install -r app/build/outputs/apk/debug/app-debug.apk`。
   - 首次启动 App 前必须完成上面的「QRN IP / 端口预检」；origin 不匹配时不得进入页面或截图。
2. 证明设备真的加载目标 Metro bundle：
   - 优先运行 `node tools/verify_android_qrn_source.mjs --serial AQHP6R2122002776 --expected-origin http://<LAN_IP>:8111 --marker <source-only-marker>`；脚本从 `adb logcat -d -b all -v brief` 提取最新 `pageload_monitor/qploaduse` 的 `ext.qpUrl`（归一化 `：＆／？`），校验 origin，按同一 URL 下载后输出 SHA256/size，并统计源码 marker。
   - `bundleFrom=online` 只是统计分类，**不能**当作远程 bundle 证据；本地 Metro 包也可能出现该值。`bBundle_request_time` 含 8111 只作辅助信号。
   - 找不到 `qploaduse` 时不要用 `-b main`/`-b system` 或 `-t 5000`；改用 `adb logcat -d -b all -v brief`。marker 用源码唯一串（如 `AroundCity`）或模板片段，不用运行时拼接后的完整文案。
   - 本机下载 `qploaduse.qpUrl` 超时但设备端可访问时，不要判 bundle 来源失败：`adb shell curl -fsS '<url>' -o /data/local/tmp/bundle.js`，再 `adb shell sha256sum /data/local/tmp/bundle.js` 与 `adb shell grep -c '<marker>' /data/local/tmp/bundle.js`。
3. 用 deeplink 进目标 QRN 页（示例：周边游 `gl_home_rn` 的 `QDestination`）：默认只允许 `com.Qunar`，启动命令必须硬绑定包名：`adb shell 'am start -a android.intent.action.VIEW -d "qunaraphone://react/open?hybridId=gl_home_rn&pageName=QDestination&host=<LAN_IP>&port=8111&qrcodeType=qrn-debug" -p com.Qunar com.Qunar'`。启动后立即用 `dumpsys activity activities` 确认 `topResumedActivity` / `mResumedActivity` 的包名是 `com.Qunar`，不要拿系统下载管理页或其他宿主当页面证据。只有用户在当前任务明确指定其他包名时，才可替换上述两处 `com.Qunar`。以下步骤 4-8 以周边游 siduMap 地图页为专项示例；其他 QRN 页面或 Android 原生改动沿用同一证据链（入口 → 真实交互 → logcat 断言 → 截图 → 收尾），把断言换成目标改动真正改变的状态。
4. 交互驱动：`input swipe` 拖图、`input tap 996 1122` 复位、`input tap 996 1272` 定位。
5. logcat 断言事件链（过滤词 `SiduMapModule|SiduMapEvent|SiduMapView: onMapStatusChangeFinish|fitToMarkers`）：
   - `getCapabilities` 门禁日志 `apiVersion=3 locationAuthorized=...`
   - `SiduMapEvent: userLocationUpdate authorized=... hasCoordinate=...`
   - `SiduMapEvent: cameraChange reason=gesture|reset|userLocation|fit zoom=...`；单点 fit 的 `singleMarkerMaxZoom=14` 必须有 `reason=fit zoom=14.0`
   - `SiduMapView: fitToMarkers: count=N, ...`
   - 验证 `initRegion`/`zoomLevel` 时，预期顺序是默认 `zoom=12.0` -> 配置的 `zoom=9.0 center=...` -> 约 2.5-3 秒后 `zoom=5.6873846` + `cameraChange reason=fit`；`zoomLevel` 只保证初始相机，之后会被自动 `fitToMarkers` 覆盖。
6. 截图：`adb exec-out screencap -p > /tmp/xxx.png`，确认选中态/取消态气泡数量、无残影、比例尺正常。
7. 若验证百度地图样式：记录 `MAPV2_MAP_STYLE_ID`（默认 `13c3ed789f95370490f0d774c0b91075`），成功必须看到 `D/SiduMapView: mapStyleApplied styleId=... hasUpdate=false path=/data/user/0/<package>/files/sc_sty_....sty`，并确认设备上的 `.sty` 文件与目标底图截图。`mapStyleApplied` 只在实例初始化打印，当前 logcat 无新行时引用已保存日志，不能判失败。
8. 收尾检查：项目若提供 `tools/check-sidumap-contract.mjs` 这类契约脚本就跑它（周边游期望 `SiduMap contract check passed (11 commands, apiVersion 3).`）；RN `tsc --noEmit` 只看新增错误（`gl_home_rn` 基线有 5 个既有 TS8010 于 src/Page/GreatCenter/index.js）；相关仓 `git diff --check` 干净。
9. iOS 范围以用户当前任务和适用项目规则为准，不能从本 skill 自动推断“iOS 不用测”：
   - 当前任务明确限定只验 Android，或明确延后 iOS 时，只执行 Android，并把 iOS 记为“已延期”或“未验证”。
   - 改动涉及共享 RN 布局、交互、数据流、生命周期或原生桥接，且当前任务没有明确延期时，完成 Android 阶段后仍需按适用的 iOS 验收规则补做验收。
   - 需要 iOS 真机时使用 `ios-device-verify`。目标 App 必须来自用户当前任务或适用项目规则，不得自行替换宿主或把代码编译成功当成真机验收。

## Efficiency plan

- 复用本机既有产物（周边游专项示例）：`~/Documents/dev/aiProjects/siduMap/android-verify/` 历史截图可作 before/after 对照。
- 一次装包后所有验证点做完再收尾，避免重复 assemble。
- 临时 mock 按“功能任务租约”管理：同一功能任务的 Android / iOS、多轮迭代和多个 worker 只登记、备份和恢复一次；worker 不得在单端结束、单轮快速验证结束或自己退出时清理。
- 迭代期保持 mock 常驻。每台设备或每轮迭代开始前执行一次 `mock-session status/verify`，核对文件 SHA、原始备份和必要 marker；一致就继续，不重新写入、备份或恢复。
- 当前任务范围内的 Android / iOS 都完成或用户明确终止后，由主 agent 释放一次并执行 `check-clean`；恢复动作只执行一次，生产态 clean smoke 按端各做一次。

## 验收范围与取证预算

- 验收只覆盖本次改动真正改变的状态和必须保持不变的行为。核心用例只验证目标操作前后的状态和对应事件/日志增量，不要把相邻页面、后续流程或整条业务链路扩成完整回归矩阵。
- 分“迭代快速验证”和“最终验收”两层。迭代期只采核心状态截图/UI 数据、必要的 bundle marker 和交互结果，修一次验一次；完整无障碍、几何报告、崩溃对照和正式报告放到最后一个迭代后的最终验收，不每轮重跑。
- 同一 URL 且同一 SHA 的 runtime bundle 只下载、计算和保存一次，后续用 SHA 与已有证据路径引用；只有 SHA 变化才新增 bundle 证据。
- 包名、前台 Activity、Metro PID/cwd/port/status、设备 `qploaduse` origin 等稳定事实，在同一次运行且设备、App、bundle、服务或输入状态没有变化时只确认一次并复用；不要每个交互步骤重复执行整套预检。
- 按“最少决定性证据”取证：每个关键状态保留必要的一份截图和一次 UI dump；`logcat` 用时间戳、行号或 `-T`/计数偏移提取点击前后的增量，不反复读取并解析全量日志。只采集本次断言需要的 tag，不要为了等状态持续 dump 整棵 UI 树或连续截图。
- 每个等待/轮询阶段在任务中预设上限，例如最多 2-3 次或 60-90 秒。超过预算仍没有决定性进展，就停止并报告未验证，不靠无限等待掩盖测试入口或断言设计问题。
- 结果分类必须区分 `FAIL_PRODUCT`、`FAIL_ENV` 和 `INVALID_ASSERTION`。锚点选错、采样混入无关像素、动态文本未归一化或证据链不足属于 `INVALID_ASSERTION`，修断言后重验，不得记成产品失败。
- worker 任务只写本次目标行为、核心断言、必要证据、mock 租约校验要求和停止条件，不堆无关 UI 矩阵或非必要产物；同时仍须保留 `com.Qunar` 硬绑定、只复用既有 Metro、bundle 来源证明这些硬门禁。
- 用户要求“停止验证”时立即 `interrupt_agent`，停止本次 worker 启动的 logcat、screen、uiautomator dump 循环和其他后台取证进程；不得杀掉此前已有的 Metro 或用户进程。保留已经产生的证据，不再追加截图或日志，并在结论中把未执行的核心断言明确标为“未验证”。
- 停止时只拿到部分截图或中间状态，不等于验收通过。最终必须区分“已通过/失败/未验证”，并说明停止发生在哪个交互步骤。

## Pitfalls and fixes

- 下列条目多来自周边游（siduMap 地图页）与 QRN 排查，通用原则对任意 QRN / Android 原生改动同样适用；专项断言只在该业务触及时使用。
- 用 `adb shell pm list packages | rg "qunar"`（大小写敏感）过滤 → 漏掉大客户端 `com.Qunar`，误判「设备只装了 `com.qunar.moudle`」，并把错误包名写进 subagent 任务书。必须 `rg -i` 并单独确认目标包存在。
- deeplink 冷启动被 `jumpError: openDefaultNativeErrorPage ... NoDataTipActivity` 拦截，表面像崩溃 → RN Activity 仍在栈里，`adb shell input keyevent 4` 返回即回地图页，不要直接判定页面失败。
- 页面停在「拼命加载中…」不等于 bundle 加载失败 → `Destination` 只有 `travelhy_api_dist_v2` 返回 `data` 后才结束 loading，网关约 80s 超时才走直连兜底；把路由、bundle 来源、业务渲染分开证明。
- 百度地图 SDK 无底图加载失败真实回调 → onMapLoadError 不可依赖；底图失败态按 JS 10 秒 onMapReady 超时 + 改 key 重挂载的口径验证。
- 单点 fit 只夹 zoom 时百度 SDK 可能不回调 `onMapStatusChangeFinish` → 收紧 zoom 区间前设置 `cameraChangeReason`，动画后 `CAMERA_ANIMATION_MS + 250ms` 用 `scheduleCameraChangeFallback(cameraRequestId, reason)` 补发，且只补同 requestId/同 reason。
- 症状“无法继续放大/缩小越界”先查 `fitToMarkers` 的 zoom 区间，不要只看 `interactiveEnabled`：默认 `minScale=0.5/maxScale=2`，可放大范围只有 `fitZoom±1`；原生日志 `fitToMarkers: ... fitZoom=..., minZoom=..., maxZoom=...` 才是真值。`centerTo` 的请求 zoom 也会被夹到当前 fit 区间。
- 症状：`zoomLevel` 明明生效，最终视野却不是配置值 -> 先找自动 fit。AroundCity 有两条自动 fit：初始 marker load 后 `FIT_AFTER_MARKER_COMMIT_MS=900`，以及定位授权刷新 `fitRequestKey`；两者都走 `fitToMarkers`，early guard 是 `if (skipFit || !mapReady || markers.length === 0) return;`。
- 把 `skipFit=true` 的“应该保持初始 zoom”说成真机已证 -> 本次只做了源码路径确认；必须冷启动看到 `zoom=9` 且没有 `cameraChange reason=fit` 才能这样说。
- 想“默认 zoom=5 但保留 fit 中心”时只改 `zoomLevel` 或用 `centerTo(..., 5)` -> 自动 fit 会覆盖，且 `fitZoomRange.minScale=1` 会把 5 夹回约 5.687；当前 API 需要给 `fitToMarkers` 增加 `zoom` 参数并单独放行范围，且必须同步 iOS。
- Android 定位错误事件可能把字段放在 SyntheticEvent 根上（`event.code`）→ wrapper 用 `readNativeEventPayload` 按 `event.nativeEvent ?? event.nativeEvent_ ?? event` 统一读取。
- 临时验证页/入口旁路/`suppressMapReadyForVerification` 容易混进最终包 → 等整轮双端验证结束、mock 租约释放后只重编和 grep 一次：`SiduMapVerify|siduV3Test|skipDistApi|sidumap_verify_map_error|suppressMapReadyForVerification`，并做一次 clean smoke。
- 大客户端首次截图抓到系统下载管理页 `com.browser2345_oem/...DownLoadPagerActivity` → 每一步先看 `mResumedActivity`；不是 `com.Qunar/com.mqunar.react.base.stack.container.QReactNativeActivity1` 就重新拉起 scheme。
- worker 发现端口占用或当前 Metro 响应慢，就自行 `qrn run --port 8112/8113 --reset-cache` → 严重流程违规。立即中断 worker、只清理它新建的进程和 screen，告知用户；后续任务仍只能复用用户指定端口，禁止用新端口产生的 bundle 取证。
- 为验证 mock 临时把 `USE_MOCK` 改成 `true` 后盲目恢复 `false` → 当前工作树原值可能是 `Platform.OS === 'ios'`；由主 agent 在租约开始时保存原始字节，双端结束后恢复原始字节并核对 SHA，不能写死 `false`。若仓库有 `tools/mock-session.mjs`，使用 `begin -> seal -> 每设备/每轮 status+verify -> 整轮结束 release -> check-clean`；worker 只执行 `status/verify`。
- 当前 logcat 没有新的 `mapStyleApplied` 就判样式失败 → 该日志只在百度地图实例初始化时打印；引用保存的日志、`.sty` 文件和截图。
- 症状：`uiautomator dump` 显示目标元素 `clickable="true"` 但 `input tap` 点到正文/回到列表 → 元素被裁在内容区上沿，clickable 不代表可命中；先核对 bounds 是否整体落在可视内容区（如 `detailCommentsEntry` top≥1562），向下回滚后重新 dump 再点。
- iOS 模拟器热进程可用不代表冷启动可验证 → iOS 27 上 `BMKMapView` 可能因 Metal `Depth32Float`+`Stencil8` 校验失败 `SIGABRT`；冷启动前关闭百度地图 Metal 或改用真机，不要拿 device-only App 冒充 simulator 产物。[ad-hoc note]
- zsh 里 `status` 是只读变量，`status=$?` 报 `read-only variable: status` → 用 `code=$?`。

## Verification checklist

- 标为地图/周边游专项的条目（`check-sidumap-contract.mjs`、`cameraChange reason=fit`、`SiduMap` 契约、`mapStyleApplied`）只在对应业务触及时适用；通用条目对所有 QRN / Android 原生改动都适用。
- 记录精确包名与来源；未获用户明确指定时必须为 `com.Qunar`。出现其他包名即判流程失败，不能用“测试宿主”“大客户端无法加载”等理由解释。
- 逐条审计 worker 执行过的启动命令，必须存在显式 `-p com.Qunar` 和包名参数；缺一即判流程失败。前台 Activity 的包名也必须独立复核为 `com.Qunar`。
- 记录 VPN IP 与 `en0` IP 的真机侧逐项连通性、最终 `EXPECTED_IP:PORT`、`/status`、`com.Qunar` 私有 QRN 配置实际读取结果、scheme 的 host/port，以及启动后 `qploaduse.ext.qpUrl` 归一化后的 host/port；只有 VPN 优先且实际选中地址的匹配结论明确为 `PASS` 才能开始截图。私有配置不可读时必须写明 `RUN_AS_DENIED`，并用 `qploaduse` 完成运行态验证。
- `verify_android_qrn_source.mjs` 输出 `[PASS]`，`qploaduse.qpUrl` 指向目标 Metro origin，SHA256 可复算且源码 marker 命中；仅看到 `bundleFrom=online` 不算通过。
- 目标交互路径全部走通且对应事件/日志断言命中。
- 点击类验证：目标元素 bounds 整体在可视内容区；点击后前台 Activity 变化（如 `HyWebActivity01`）且 logcat 出现目标 URL/`onPageStarted`。只有 `clickable="true"` 不算通过。
- 截图确认视觉状态符合预期（气泡数量、选中残影、视野比例尺）。
- logcat 无 `FATAL EXCEPTION`。
- `check-sidumap-contract.mjs` 通过且 `cameraChange reason=fit` 命中（涉及单点 fit 时）。
- 涉及缩放边界时记录原生 `fitZoom/minZoom/maxZoom`，结论以真机日志为准。
- 验证初始 zoom 时同时记录 `initRegion` 配置、`zoomLevel` 首次生效日志、自动 fit 日志与最终相机；只看到首次 zoom 不等于最终视野正确。
- 若声称 `skipFit` 可保持 zoom，必须给出冷启动证据（`zoom=9` 且无 `reason=fit`）；否则标源码级推断。
- 大客户端验证记录精确包名 `com.Qunar`、版本、`mResumedActivity`、`USE_MOCK` 恢复值、`mapStyleApplied ... hasUpdate=false`、`.sty` 路径与截图。
- 最终包中无临时验证钩子；iOS 结论标注为真机/真实 simulator-slice，冷启动已单独验证（如涉及地图）。
- `tsc --noEmit` 无新增错误；四仓 `git diff --check` 干净。
- Related rollout: `rollout_summaries/2026-12-03T13-12-49-OVKQ-sidumap_android_zoom_prop_and_fit_override.md`（zoomLevel 初始生效、fit 覆盖、skipFit/固定 zoom 5 设计）。
