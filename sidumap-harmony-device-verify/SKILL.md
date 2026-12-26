---
name: sidumap-harmony-device-verify
description: "在鸿蒙真机上闭环验证 siduMap/周边游（Harmony 宿主 + QRN/HBC）改动，含 hdc 设备与装包、scheme 直达、uitest 交互/布局/截图、hilog 断言、Metro/QP bundle 来源证明和临时验证清理。触发词：在鸿蒙上测试改动、鸿蒙真机验证、HarmonyOS 真机、com.qunar.hos、hdc、uitest、hilog。"
---

# siduMap 鸿蒙真机验证闭环

## When to use

- 用户要求在鸿蒙真机上验证 siduMap/周边游改动。
- 需要验证 Harmony 宿主装包、QRN Metro bundle、QP/HBC、页面交互、截图、布局或日志。
- 不适用于纯 JS 单测、纯静态检查；Harmony-only 源码补丁排查可先用 `c-waterflow-harmony-patch-verify`。

## Inputs / context to gather

- HDC 默认路径：`/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc`。若 `hdc` 已在 `PATH`，直接使用。
- 本机当前验证快照：设备 `ALN-AL00`、`OpenHarmony-7.0.0.111`，序列号 `LNG0223823000685`，宿主 `com.qunar.hos`，`EntryAbility`，版本 `2.4.40`，屏幕 `1260x2720`。每次执行都要重新确认，不把快照写死。
- Harmony 宿主仓：`/Users/qitmac001356/Documents/dev/hmProjects/qunar_hos_app`。
- QRN Harmony 宿主仓：`/Users/qitmac001356/Documents/dev/hmProjects/m_hos_qrn_hos`。
- QRN 调试配置仓：`/Users/qitmac001356/Documents/dev/hmProjects/m_hos_debug_setting`。
- RN 业务仓按任务确认，例如 `gl_home_rn`、`mavericks_rn`；不要默认所有 QRN 页面都在同一个仓库。

## Procedure

1. 先确认设备、前台和宿主，避免测到错误安装或旧进程：
   ```bash
   HDC="/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"
   "$HDC" list targets -v
   "$HDC" -t <serial> shell param get const.product.model
   "$HDC" -t <serial> shell param get const.ohos.fullname
   "$HDC" -t <serial> shell hidumper -s RenderService -a screen
   "$HDC" -t <serial> shell bm dump -n com.qunar.hos | rg 'versionName|versionCode|EntryAbility|mainElement'
   "$HDC" -t <serial> shell aa dump -l | rg -A12 'bundle name \[com.qunar.hos\]'
   ```
   前台证据要求 `EntryAbility` 所在 mission 的 `app state #ACTIVE`。只有设备已连接或进程存活不算页面已打开。

2. 按改动类型决定是否重装：
   - 只改 `gl_home_rn` 的 JS/TS：不要重编宿主。执行 `aa force-stop com.qunar.hos` 后重新打开目标页，避免命中 `QRNInstanceCache` 的旧 RN 实例。
   - 改动 `.ets`、Harmony 原生依赖、资源、`module.json5` 或 HAR/HSP：先重编 HAP，再安装。
   - 单个已签名产物：
     ```bash
     "$HDC" -t <serial> install -r /path/to/package.hap
     ```
   - 去哪儿多 HAP/HSP 产物按 `qunar_hos_app/install.sh` 的文件发送和 `bm install -p` 流程处理，但不要直接执行原脚本里的 `bm uninstall`；默认覆盖安装以保留登录态。签名不一致先停下报告，未经用户明确要求不得卸载或清数据。

3. 配置 Harmony QRN 调试地址：
   - Harmony 的 `useMetro`、`host`、`port`、`debugMode` 来自 `qrnDebugInfo`，由 `m_hos_debug_setting` 的 QRN 调试页或扫码写入；不要假设普通页面 scheme 里的 `host/port` 会自动切换 Metro。
   - 调试页可直达：`qunarphone://debugSetting/QrnDevPage`。先用 `bm dump -n com.qunar.hos` 确认宿主 `"debug": true`；`QRNInstanceManager` 的 Metro 分支受 `GlobalEnv.isRelease()` 门控，非 debug 宿主即使页面里写了 `useMetro=true` 也不会走本地 Metro。
   - 调试配置中 `useMetro=true` 后，`QRNInstanceManager` 实际请求：
     `http://<host>:<port>/index.bundle?platform=harmony&dev=true&minify=false`
   - 设备无法访问 Mac 局域网 IP 时，先解决设备到 Metro 的连通性，不要把 Mac 的 `127.0.0.1` 当成设备地址。
   - 记录验证前的原配置；测试结束恢复，不要把临时 Metro 配置留在设备上。

4. 用 scheme 直达目标页。含 `&` 的 URL 必须连同远端 shell 的双引号一起传给设备：
   ```bash
   "$HDC" -t <serial> shell 'aa start -a EntryAbility -b com.qunar.hos -m entry -U "qunarphone://react/open?hybridId=gl_home_rn&pageName=QDestination&initProps=<encoded-json>"'
   ```
   Harmony 宿主同时注册了 `qunarphone` 和 `qunaraphone`，优先使用当前代码实际生成的 scheme。`qrcodeType=qrn-debug` 由调试设置扫码逻辑消费，不等于普通 `aa start` 会自动保存调试配置。

5. 证明设备实际加载目标代码，不要复用 Android 的 `qploaduse.qpUrl` 口径：
   - 先取非阻塞日志，不要用会持续阻塞的裸 `hilog`：
     ```bash
     "$HDC" -t <serial> shell hilog -x | rg 'QRNInstanceManager|createMetroInstance|createQPInstance|\[QP\]|JSPackagerClient|#RNOH_JS|RNOHError|JSApplicationError|FATAL'
     ```
     当前 OpenHarmony 7.0 的 `hilog` 不能把 `-x` 和 `-z` 组合，会报 `Mutlti commands can't be used in combination [CODE: -31]`；二选一使用。
   - Metro 路径应看到 `QRNInstanceManager 走metro服务`，Metro 端收到 `platform=harmony` 请求。用设备配置的同一 host/port 下载 bundle，记录 URL、HTTP 状态和 SHA-256。
   - 同时做设备侧网络证据：先用 `hdc shell ifconfig` 取设备 IP，再在 Mac 上执行 `lsof -nP -iTCP:8111 | rg '<设备IP>|LISTEN'`，确认设备与 Metro 存在 `ESTABLISHED` 连接。`JSPackagerClient` 的日志出现说明进入了 dev bundle 路径；其中 `Websocket connection failed {"code":200...}` 是 debugger websocket 失败，不代表 bundle 没下载。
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
     默认导出可看到系统弹窗；只需目标窗口时加 `-b com.qunar.hos`。布局 `bounds` 与截图都使用设备像素坐标，当前设备是 `1260x2720`，不要套用 iOS 的 pt 换算。
   - 根据布局中的 `text`、`description`、`accessibilityId` 和 `bounds` 计算点击中心，再调用：
     ```bash
     "$HDC" -t <serial> shell uitest uiInput click <x> <y>
     "$HDC" -t <serial> shell uitest uiInput swipe <from_x> <from_y> <to_x> <to_y> 600
     ```
   - 滑动手势的起点必须落在 `dumpLayout` 里实际可滚动节点的 `bounds` 内；从底部浮层或页面外区域起手可能完全不滚动。
   - 页面加载用轮询布局/截图并等待目标文案，不写死长 `sleep`。点击后必须重新导出布局，断言本次操作真正改变的节点或状态，不能只断言按钮仍存在。
   - 视觉验收优先 OCR、布局树和几何检查；中间截图只落盘，避免逐张 `view_image`。

7. 收尾：
   - 删除设备临时文件，例如 `hdc shell rm -f /data/local/tmp/harmony-verify.png`。
   - 删除临时探针、测试入口和额外日志；`rg` 复核源码和 bundle 中无探针标记。
   - 恢复 `qrnDebugInfo` 原值，保留用户登录态和宿主安装。
   - 记录设备型号、OpenHarmony 版本、宿主包名/版本、scheme、bundle URL、bundle SHA-256、关键 `hilog`、布局/截图路径和未验证项。

## Pitfalls and fixes

- 本机并发执行多条 `hdc` 命令时可能瞬时打印 `Connect server failed`；串行执行后重试，不要立刻判定设备断开。
- `hilog -x` 与 `-z` 在当前 OpenHarmony 7.0 不能组合；用 `hilog -x | rg ...` 读取非阻塞全量缓冲，或单独用 `-z <n>` 取尾部。
- `aa start -U` 的 URL 含 `&` 时若没有远端双引号，设备 shell 会把参数截断；始终使用 `hdc shell 'aa start ... -U "..."'`。
- `QRNInstanceCache` 会按 `hybridId` 复用实例。JS 改动后未重启就重进页面，可能仍跑旧 bundle。
- Harmony 当前没有与 Android 完全同形的 `qploaduse.ext.qpUrl` 证据链；不要把 Android 日志格式硬套到 Harmony。Metro 用调试配置 + 请求 + 唯一页面 marker，QP 用 `[QP]` URL + 页面 marker/缓存版本共同证明。
- `env:PRD`、`qpInfo` 和页面里显示的 `qpVersion` 不能单独证明当前跑的是线上 QP；它们可能是页面状态或宿主 DeviceInfo。必须结合设备到 Metro 的连接、bundle hash 和实际执行日志判断。
- 临时 `console.log` 在鸿蒙 `hilog` 中可能看不到；验证路径用 `console.warn`，日志标签通常是 `#RNOH_JS`。探针必须带唯一前缀并完整清理。
- 点“保存并重启”后若 `hdc` 报 `communication channel is being established`，该次点击可能没有执行；先确认进程退出/重启完成，再重新打开目标页，不要直接归因于配置无效。
- `bu-harmony.json` 和 Harmony bundle 很大；源码检索限定 `gl_home_rn/src`，排除 `bu-harmony.json`、`*.bundle`、`*.hbc` 和 `node_modules`。
- `qunar_hos_app/install.sh` 会先卸载应用，可能清掉登录态和本地配置；日常验证默认不用该脚本的卸载步骤。
- 系统权限框、宿主调试浮层或其他窗口会挡住 `uitest` 点击；先用未过滤的 `dumpLayout` 检查顶层窗口，再定位目标节点。
- 不要把 `uitest` 元素存在等同于可点击；结合 `enabled`、`clickable`、`hitTestBehavior`、遮挡窗口和点击后的新布局判断。

## Verification checklist

- `hdc list targets -v` 显示目标设备 `Connected`，型号和系统版本已记录。
- `aa dump -l` 显示 `com.qunar.hos:entry:EntryAbility` 为前台 `ACTIVE`。
- 宿主版本、scheme、设备像素尺寸和测试配置已记录。
- Metro/QP 来源证据完整，并有当前代码独有 marker 在页面或日志中命中。
- Metro 证据同时包含设备 IP 到 `8111` 的连接、bundle SHA-256、代码 marker 和 `#RNOH_JS` 执行记录，未依赖 `env:PRD`/`qpInfo` 判断。
- 关键交互通过真实 `uitest uiInput` 执行，操作后的布局/状态断言命中。
- 截图非黑、尺寸正确，目标文案/节点可见且无遮挡。
- `hilog` 无新增 `FATAL`、`RNOHError`、`JSApplicationError`。
- 临时探针、mock、设备临时文件、调试配置均已清理或恢复；源码、bundle、`hilog` 中临时标记均为 0。
- 结论明确区分“真机已通过”“仅 Metro dev bundle 验证”“仅静态推断”和“release HBC 未验证”。
