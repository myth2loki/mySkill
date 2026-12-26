---
name: qrn-android-host-debug
description: 真机优先排查或修改 Android QRN 宿主的调试 host/port，并验证页面实际加载的 bundle 来源；适用于 com.Qunar、com.qunar.moudle 等宿主，不用于 iOS 或普通 RN 工程配置。
---

# QRN Android Host Debug

## Subagent 执行

- 本 skill 被加载且需要实际检查或修改 Android 真机宿主配置、验证 bundle 来源时，主 agent 必须先完整读取并解释本 `SKILL.md`，再调用 `spawn_agent`；不得把读取、总结或解释本 skill 指令的工作委派给 subagent。
- 必须使用 `agent_type: "worker"` 和 `fork_turns: "all"`，任务书必须自包含（设备、包名、`hybridId`、只读或修改边界、断言、证据和验收口径）。主 agent 负责明确上述内容；worker 负责设备检查、配置读取或经授权的修改、App 重启、scheme、logcat 和 bundle 来源验证。
- worker 必须返回设备序列号、精确包名、配置备份与变更、`qploaduse.ext.qpUrl`、bundle hash、代码 marker、实际命令、退出码和未验证项。worker 不是唯一操作者，不得回退或覆盖他人改动。
- 同一 Android 设备、App 进程、宿主配置和 Metro 实例只能有一个 worker 写入状态，禁止并发修改或验证同一目标。
- 主 agent 必须复核修改授权、配置结构、重启后的实际加载来源和完整 `qpUrl -> bundle hash -> code marker` 证据链，区分“已通过/失败/未验证”后汇总，不得仅转述 worker 结论。
- 只有用户明确要求不使用 subagent，或任务仅是解释流程、不需要连接设备时，才由主 agent 直接处理。

## 适用边界

仅用于 Android 真机上的 QRN 宿主调试：定位 host/port 存储位置、在明确要求时修改配置，以及确认页面是否真的加载了目标本地 bundle。iOS、鸿蒙和普通 RN 工程的启动配置不在本 skill 范围内。

## 设备优先级

- 有可用 Android 真机时，默认使用真机。不要因为模拟器已经启动、自动化更容易或权限尚未处理就改跑模拟器。
- 真机 USB 调试、授权或安装未就绪时，先处理真机链路；这些是前置问题，不是降级到模拟器的理由。
- 只有用户明确要求模拟器、没有可用真机、任务专门验证模拟器行为，或真机路径不可行且用户接受限制时，才使用模拟器。
- 使用模拟器时先说明具体原因，并在交付中标注为模拟器证据，不能表述为真机验证。

## 核心事实

- 工作区的 `~/.qrndebugrc-<hybridId>` 是 QRN CLI 配置，只保存 `pageName`、`debugMode`、`splitMode`、`initProps` 等字段，不保存可固定连接的 host/port。`qrn run` 会从本机网卡选择 host，并通过 `--port` 或从 `8111` 开始扫描端口。
- Android 宿主的 QRN host/port 可能保存在 App 私有 `SharedPreferences` 中。先确认是 `com.Qunar` 大客户端还是 `com.qunar.moudle` 等测试宿主，不能混用。
- scheme 中带了 `host`、`port` 不代表宿主会采用；当宿主已固定调试地址时，必须以重启后的 `qploaduse.ext.qpUrl` 为准。

读取、字段结构、实测值和修改步骤见 [references/qunar-android-hosts.md](references/qunar-android-hosts.md)。

## 工作流

1. 确认设备、包名、`hybridId` 和用户是否只要求排查。只读任务不要修改手机配置。
   - **查找 Android 测试 App 必须先从 `com.Qunar` 开始**：存在 `com.Qunar` 时默认优先用它作为宿主，不要一上来就用 `com.qunar.moudle` 等其他宿主。只有 `com.Qunar` 未安装、不可用，或用户明确要求用某个测试宿主时，才改查 `com.qunar.moudle` 等。
   - `com.Qunar` 通常是不可调试包（`adb shell run-as com.Qunar ...` 会报 `package not debuggable`），但这不构成跳过它的理由：仍可用 scheme 启动，并通过 `adb logcat` 里的 `qploaduse.ext.qpUrl` 验证它实际加载的 bundle 来源；需要改调试地址时优先走宿主内自带的 QRN 调试入口。
2. 测试前先检测已有 Metro：检查 `8111` 的 `/status`、监听进程、`screen -ls` 和当前 QRN 配置。已有一个能正常返回 `packager-status:running` 的实例时直接复用，不要另起第二个 Metro。
3. 只有在没有可用 Metro、现有实例已死亡，或确认当前实例服务的是错误工程且用户接受重启时才启动新实例；优先重启原实例，不要换端口制造并行 Metro。
4. 用 `adb shell run-as <package>` 确认私有目录可访问。该方法只适用于可调试包；失败时不要声称能直接读取 release App。
5. 先读取现有 XML，区分 `debug_http_host` 与 `key_js_bundle_load_way_data` 中对应 `hybridId` 的条目，再判断哪个值控制当前页面。
6. 只有用户明确要求修改时才落配置。优先使用宿主自带的 QRN 调试界面；必须直接改 XML 时，先备份并 `am force-stop`，按结构化 JSON 修改目标条目，校验后再启动。
7. 修改成功后不要停在“文件已变”或“App 已重启”。继续验证 `qploaduse.ext.qpUrl` 的 host/port、按同一 URL 下载 bundle 的哈希，以及当前代码独有 marker。

## 安全约束

- 禁止用 `qunarAutoTest/openSchema`、`DevSchemaProcessorActivity` 或类似 scheme 注入 QRN 调试地址。实测会改写宿主 `SharedPreferences` 与 HybridId 列表，并可能导致白屏。
- 不要在 App 运行中直接改 `SharedPreferences`，否则内存配置可能回写覆盖文件。
- 不要手工重排 XML 转义后的 JSON 字符串；使用结构化解析和序列化，并保持 XML 转义有效。
- `bundleFrom=online`、页面成功打开、scheme 返回 `Starting` 都不能证明本地代码来源，必须回到 `qpUrl -> bundle hash -> code marker` 验证链。
