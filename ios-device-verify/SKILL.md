---
name: ios-device-verify
description: Verify iOS native (Objective-C/Swift/Info.plist/project) and React Native/QRN page changes on a physical iPhone with WDA as the mandatory UI driver. Invoke whenever the user requests “iOS真机”, “iOS真机验收”, or “iOS真机测试”. Defaults to the installed 去哪儿旅行 app and fails rather than installing or substituting another app unless the user explicitly names one. Use for builds, deeplinks, WDA setup and automation, screenshots, OCR, logs, crashes, and native callbacks.
---

# iOS Device Verify

Use this skill to turn an iOS change into a repeatable verification loop and evidence-backed result. A compile is not a UI pass; a programmatic callback is not a native gesture pass.

This skill verifies physical iPhones only. WDA is the mandatory UI driver for every device-verification run.

## Subagent / Worker 执行

- 本 skill 被加载且需要实际执行 iOS 真机验证时，主 agent 必须先完整读取并解释本 `SKILL.md`，再写自包含任务文件并用 `spawn_agent` 启动 `agent_type: "worker"`；不得把读取、总结或解释本 skill 指令的工作委派给 worker，也不得用 `worker_thread.py` 的 ephemeral thread 替代本 skill 指定的 `spawn_agent` worker。
- 默认使用文件式低上下文启动：任务文件写到 `~/.codex/subagent-tasks/<basename>.json`，以 `task_name: "filetask_<唯一标识>"`、`agent_type: "worker"`、`fork_turns: "none"` 启动。worker 按全局 `AGENTS.md` 的 `filetask_` 规则读取任务，并写 `~/.codex/subagent-tasks/<basename>.result.json`；不得依赖 `spawn_agent` 的 `message` 传关键要求。
- 只有文件发现协议不可用时才回退到 `spawn_agent + fork_turns: "all"`，回退任务书仍须自包含。不得把 `"all"` 作为默认方案，也不得把 `fork_turns: "none"` 用于没有固定文件发现规则的任务。
- 任务文件必须自包含（目标设备、目标 App、入口、用例、断言、证据目录和验收口径），并写入本 skill 的硬门禁：Target App Gate、WDA preflight/ready 门禁、只复用现有 Metro 服务、禁止新开端口或替换 App，以及主 agent 持有的 mock 租约 ID。worker 只能校验现场一致，不得自行恢复。
- worker 负责执行 Target App Gate、WDA preflight、真实交互、截图、OCR、日志、崩溃取证和 session 清理；它不拥有 mock 清理权。
- worker 是本次设备执行的最终层：不重新加载本 skill、不调用 subagent、不创建新 thread 或 visual reviewer。需要视觉判断时只保存原始截图和路径并交回主 agent，由主 agent 在需要时使用 visual reviewer。
- worker 必须把设备与 bundle ID、WDA 状态、实际命令、退出码、关键日志、截图路径、断言结果和未验证项写入正式验证报告；结果 JSON 写入固定结果文件，其 `artifacts` 必须指向报告和截图。worker 不是唯一操作者，不得回退或覆盖他人改动；临时测试 hook 必须记录，但只能由主 agent 在整轮双端验证结束后释放。
- 同一物理设备、WDA runner、端口和 session 只能有一个 worker 写入状态，禁止并发操作同一设备。不同物理设备只有在 session、端口和证据目录完全隔离时才可以并行。
- 主 agent 必须打开结果文件，复核目标 App、WDA `ready` 状态、运行代码来源、真实交互证据和清理结果，区分“已通过/失败/未验证”后汇总，不得仅转述 worker 结论。复核或终止 worker 后必须删除任务文件和结果文件；目录为空时一并删除。
- 只有用户明确要求不使用 worker，或任务仅是解释流程、不需要连接设备时，才由主 agent 直接处理。

## Target App Gate

Resolve the target app before launching the product or starting a WDA session.

- If the user explicitly names the app or bundle ID to use, use that exact target.
- Otherwise, use only the installed official **去哪儿旅行** app.
- Discover installed apps with `xcrun devicectl device info apps --device "$IOS_DEVICE_UDID"`. Select by the visible app name `去哪儿旅行`; do not infer the official app from a bundle-ID prefix alone.
- If 去哪儿旅行 is not installed, stop immediately with `TARGET_APP_NOT_FOUND` and `product verification: not run`. If multiple plausible bundles are present, first resolve them with the 正式版/Beta 版 rules below; stop only when they still cannot be told apart.
- Never substitute 去浪, `longtrip`, a QRN demo host, a local test host, or another prebuilt `.app`.
- Do not install any app by default or merely because a matching build artifact exists. Installing is allowed only when the user explicitly asks for that app or installation.

Report a missing default target as:

```text
TARGET_APP_NOT_FOUND
device: <UDID or device name>
requested: 去哪儿旅行
found: <matching app entries or none>
action: stopped without installing or substituting another app
product verification: not run
```

### 区分正式版与 Beta 版（同名 App）

One device can carry two apps whose visible name is both `去哪儿旅行`. The home-screen label cannot tell them apart, so resolve them from install metadata before choosing a target:

```bash
xcrun devicectl device info apps --device "$IOS_DEVICE_UDID" \
  --include-all-apps --json-output /tmp/ios_apps.json
```

List every candidate with `bundleIdentifier`, `version`, `bundleVersion`, and `builtByDeveloper`. Observed on 2026-12-23 on iPhone Duo `00008160-0018391A22800036`:

| Field | 正式版 | Beta 版 |
|---|---|---|
| `bundleIdentifier` | `com.qunar.iphoneclient8` | `com.qunar.iphoneclientdev` |
| `builtByDeveloper` | `false` | `true` |
| `bundleVersion` | `5.3.33.20851` | `5.3.33.20852` |

- Beta is the entry with `builtByDeveloper=true`, meaning a developer/internal-test signed build rather than an App Store build.
- A `dev` bundle-ID suffix marks the internal channel; the beta build number is normally one ahead of the official build.
- Version and build numbers drift with every release. Judge by `builtByDeveloper` first, then the bundle-ID suffix, and only then the build number. Never hard-code a build number as the criterion.
- Do not claim package-internal proof unless it was read: the app containers are usually not accessible, so certificate or `Info.plist` evidence stays unverified unless explicitly collected.
- Both bundles register `qunariphone://`. `devicectl device process openURL` prefers the official app, so reaching the beta build requires `devicectl device process launch --device "$IOS_DEVICE_UDID" --terminate-existing com.qunar.iphoneclientdev`, and the WDA session must confirm the foreground bundle ID.
- Command detail and JSON parsing live in [references/device-toolchain.md](references/device-toolchain.md) section 1.

## Mandatory WDA Gate

Before opening the target page for verification:

1. Complete the Target App Gate.
2. Confirm a physical iPhone is connected and unlocked.
3. Run `scripts/wda_preflight.sh check`.
4. If WDA is not already running from the pinned runner, run `scripts/wda_preflight.sh start`.
5. If `check` reports `WDA_PROVISIONING_PROFILE_EXPIRED` or `WDA_DEVICE_NOT_PROVISIONED`, `start` still owns the bounded repair: it attempts one isolated Automatic Signing renewal before install. Use `scripts/wda_preflight.sh renew` only when an explicit rebuild is required.
6. Only when renewal returns `WDA_RENEWAL_NEEDS_USER_AUTHORIZATION` should the agent ask the user to sign in or satisfy 2FA/keychain authorization. Missing accounts and expired Apple ID sessions cannot be repaired by the skill.
7. Proceed only after the script reports `WDA_PREFLIGHT_OK` and prints a reachable `WDA_URL`.
8. Launch the selected target App, create a WDA session bound to its bundle ID, and only then open the target deeplink. Creating or recreating a WDA session after `openURL` can relaunch or reset the host to its home page.
9. If setup, signing, installation, runner startup, tunnel creation, or readiness fails, stop verification immediately and report the exact failing step and original error.

Never substitute a simulator, `idb`, physical-device XCUITest, `devicectl`-only screenshots, OCR-only checks, or a programmatic callback for a WDA-backed physical-device test. A deeplink may enter the page, but it does not bypass the WDA gate.

On failure, report `WDA_BOOTSTRAP_FAILED` with the target device, failure stage (`detect`, `usb`, `install`, `sign`, `runner`, `transport`, or `ready`), command, original error, and `product verification: not run`.

The preflight must observe a stable USB data link before DDI or WDA installation:

- `ioreg` contains `SupportsIPhoneOS`.
- `pymobiledevice3 usbmux list --usb --simple` contains the target UDID.
- `tidevice list --json` reports `conn_type=usb`.

If the link is absent or unstable, stop at `stage: usb`, tell the user that the data cable is the first suspect, and require a known-good charging-and-data cable before rerunning preflight. Network-only CoreDevice visibility does not bypass this gate.

If all three USB data probes pass but `devicectl list devices -v` still reports `ddiServicesAvailable=false` and `tunnelState=disconnected`, do not keep blaming or replacing the cable. This can be stale user-level `CoreDeviceService` state. Terminate only the current user's `CoreDeviceService` process, allow launchd to restart it, wait a few seconds, and require all three recovery signals before rerunning preflight:

- `ddiServicesAvailable=true`
- `tunnelState=connected`
- non-empty `tunnelIPAddress`

`ddiServices` reporting `isUsable=true` and `xcodebuild -showdestinations` seeing the device do not prove the tunnel is connected. They can both be true while the CoreDevice tunnel remains disconnected.

If the iPhone displays “charging” while all three USB data signals are absent, treat that as a power-only observation: the cable/port can supply power but is not carrying USB data. Stop verification and ask the user to keep the same Mac USB port and replace only the cable with a known-good data cable.

Do not discover, sort, or choose a WDA runner by directory scan or modification time. The skill pins the known-good runner and hashes in [references/wda-known-good-runner.env](references/wda-known-good-runner.env). A hash, Team ID, or codesign mismatch blocks the run.

The pin includes an embedded-profile probe. An expired profile or a profile whose `ProvisionedDevices` excludes the target iPhone is a signing-infrastructure failure, not a product failure. Do not uninstall and reinstall the old runner package to "refresh" it: the embedded profile is still expired.

`devicectl` remains allowed only for lifecycle evidence: install, launch, open URL, screenshot, log, and crash collection. It is not a UI-test driver.

| Need | Allowed tool |
|---|---|
| Physical-device UI, layout, tap, swipe, text input, element inspection, or assertion | WDA |
| App install, launch, URL opening, screenshot, log, or crash collection | `devicectl` after the WDA gate is ready |
| Native or project-file change | Rebuild and install the signed host, then set up WDA before testing |
| RN-only behavior | Restart the app and reload the newest bundle, then verify through WDA |
| Deterministic branch or fault injection | URL/environment test hook, still exercised and asserted through WDA |

If a control is difficult to target reliably, add a removable deterministic URL/environment entry rather than asking a human to tap. The same hook should run both the normal path and the target branch for an A/B comparison.

## Shared RN Changes

When a shared React Native change affects both iOS and Android:

- Run both platforms at acceptance checkpoints, not after every intermediate edit.
- For low-risk copy, color, or local spacing changes, verify one representative platform first and run the other platform's critical smoke before closing.
- For shared layout, interaction, lifecycle, data-flow, native-bridge, or SDK-rendering changes, bring both platforms in at the first meaningful checkpoint because divergence is more likely.
- Define the same critical cases for both platforms. Do not treat “Android fully verified, iOS to be audited later” as completion.
- If the user explicitly sequences Android first, finish that phase but keep a concrete pending iOS case list. Run the iOS backfill before declaring the shared change complete unless the user explicitly defers it.
- Separate shared behavior from platform-native exceptions. Run shared layout/data flows at the same checkpoint; give native bridge, SDK rendering, permissions, and hardware paths their own platform-specific cases.

## Preflight

Before feature verification, complete the WDA gate and verify the runtime inputs. Report failures as environment issues rather than product failures:

- `wda_preflight.sh check` reports `WDA_PREFLIGHT_OK`.
- Stable USB enumeration is present for the target iPhone.
- `WDA_URL/status` returns `ready=true`; a runner process or installed icon alone is insufficient.
- The target selected in the Target App Gate is installed and is the one in the foreground; confirm bundle ID and app name.
- Before starting or restarting Metro, check whether an existing instance is already serving the expected workspace: inspect the configured host/port, `/status`, listener process, and existing screen/process ownership. Reuse a healthy instance instead of starting a second Metro. Only start a new one when none is usable, or restart the existing instance after confirming it serves the wrong workspace.
- The device is running the expected bundle/binary. For RN, confirm current Metro host/port and a code marker or bundle hash rather than relying on a successful launch.
- The deep link reaches the target route and the expected visible anchor appears. A wait-text timeout with a correct screenshot is an assertion mismatch, not automatically a page failure.
- Required input state is explicit: mock versus real API, logged-in state, location permission, purchase state, and test-only hooks.

Preflight should normally take under a minute. Cache stable facts in the current run and repeat only the checks affected by a device, app, bundle, server, or input-state change; do not rebuild the entire environment description before every prompt.

If WDA setup or a WDA request fails, make one bounded diagnosis, preserve the evidence, and repair the runner or transport. If it still cannot become ready, terminate verification. Do not fall back to another device surface or mix environment failure into product timing.

## Verification Loop

1. Read the repository instructions, complete the Target App Gate, and identify the current host LAN IP, target device, and existing local server.
2. Classify the changed files with `git diff --name-only`. Separate JS/TS/resource changes from native or project-file changes.
3. Complete the pinned WDA gate with `wda_preflight.sh`. If it cannot be completed, stop and report the environment failure.
4. Replace manual navigation with the shortest deterministic entry: deep link, URL parameters, launch environment, or a temporary test hook.
5. Use the order `launch target App -> create WDA session -> open target page`. If the session is recreated, repeat the page-opening step and discard route evidence collected before recreation.
6. Drive the required interaction through WDA and assert the state that the action actually changes. Capture a screenshot plus the relevant native/RN event, log, or data value.
7. For source-level mock data, keep one feature-task lease across every in-scope iOS and Android worker and iteration. Mock stays resident; workers run `status`/`verify` only and never restore when one platform, one quick iteration, or their own task ends. After the last iteration/platform finishes or the user stops verification, the main agent releases once, runs `check-clean`, and then runs the final production smoke once per in-scope platform. RN-only cleanup reloads the latest bundle by restarting the App; rebuild and reinstall only when native or project files changed.
8. Report passed, failed, and unverified cases separately. A skipped physical case is not a pass.
9. State whether evidence came from a physical device, a native rebuild, or only an app restart. Include the WDA status and action evidence used for the assertion.

When the validation repository provides `tools/mock-session.mjs`, the main agent owns `begin`, `seal`, `release`, and `check-clean`; every worker receives the lease ID and runs `status`/`verify` only.

## 验收范围与取证预算

- 验收只覆盖本次改动真正改变的状态和必须保持不变的行为。例如改动是“取消选中时不重复 zoom/center”，核心用例就只验证“选中 -> 取消选中”以及取消操作后的相机日志增量，不要把详情、列表、全屏弹层等相邻流程扩成完整回归矩阵。
- 分“迭代快速验证”和“最终验收”两层。迭代期只采核心状态截图/WDA source、必要的 bundle marker 和交互结果，修一次验一次；完整无障碍、几何报告、崩溃对照和正式报告放到最后一个迭代后的最终验收，不每轮重跑。
- 同一 URL 且同一 SHA 的 runtime bundle 只下载、计算和保存一次，后续用 SHA 与已有证据路径引用；只有 SHA 变化才新增 bundle 证据。
- Target App Gate、WDA preflight/ready、Metro PID/cwd/status 等稳定事实，在设备、App、bundle、服务或输入状态没有变化时只确认一次并复用；不要在每个交互步骤前重新检查整套环境。
- 按“最少决定性证据”取证：每个关键状态保留必要的一份截图、一份 WDA source/OCR；日志用时间窗或字节偏移提取操作前后的增量，不长时间裸存与断言无关的全量 syslog。不要为了等待状态反复拉整棵 UI 树或连续截图 OCR。
- 每个等待/轮询阶段在任务中预设上限，例如最多 2-3 次或 60-90 秒。超过预算仍没有决定性进展，就停止并报告未验证，不靠无限等待掩盖测试入口或断言设计问题。
- worker 任务只写本次目标行为、核心断言、必要证据、mock 租约校验要求和停止条件，不堆无关 UI 矩阵或非必要产物；同时仍须保留 Target App Gate、WDA gate、bundle provenance 和 WDA session 清理这些硬门禁。
- 结果分类必须区分 `FAIL_PRODUCT`、`FAIL_ENV` 和 `INVALID_ASSERTION`。锚点选错、把 RN 嵌套 `Text` 的无障碍聚合误当独立节点缺失、渐变采样混入正文笔画或证据链不足属于 `INVALID_ASSERTION`，修断言后重验，不得记成产品失败。
- 用户要求“停止验证”时立即 `interrupt_agent`，停止本次 worker 启动的 WDA、relay、syslog、screen 和 session/lock；不得杀掉此前已有的 Metro 或用户进程。保留已经产生的证据，不再追加截图或日志，并在结论中把未执行的核心断言明确标为“未验证”。
- 停止时只拿到部分截图或中间状态，不等于验收通过。最终必须区分“已通过/失败/未验证”，并说明停止发生在哪个交互步骤。

## Preferred Tool

For multi-step or batch verification, use the session controller. It keeps the
existing low-level tools but adds a per-device lock, isolated state, dynamic
WDA port, bounded recovery, case classification, and evidence layout:

```bash
python3 scripts/ios_session.py prepare \
  --device '<udid>' \
  --bundle-id '<bundle-id>'

python3 scripts/ios_session.py run \
  --session-id '<session-id>' \
  --case-id '<case-id>' \
  -- <case-command>

python3 scripts/ios_session.py cleanup --session-id '<session-id>'
```

The controller does not bypass the Target App Gate or mandatory WDA Gate.
Use `--runtime-check-command` when changed RN code or a rebuilt binary must be
proved as the code actually running on the device. Read
[references/reliability-session.md](references/reliability-session.md) before
changing session recovery, batch execution, or result classification.

Use `scripts/ios_enter.sh` instead of composing `launch`, WDA session, syslog,
and `openURL` by hand:

```bash
export IOS_DEVICE_UDID='<udid>'
export IOS_BUNDLE_ID='<bundle-id>'

scripts/ios_enter.sh enter '<url>' '<syslog-file>' '<expected-text>' 30 '<screenshot>'
scripts/ios_enter.sh stop-syslog '<syslog-file>'
```

The helper verifies WDA is actually ready, closes a stale session, explicitly
launches the target App, creates a new WDA session, confirms the foreground
bundle, starts one unbuffered syslog (reused within the task), and only then
opens the URL and runs the optional OCR wait. It prints `[SYSLOG] pid=... log=...
offset=...`; later iterations read from that offset instead of launching a new
syslog collector.

The low-level scripts below remain the canonical adapters and may be called
directly for focused diagnosis or repair.

Use `scripts/ios_device.sh` only for physical-device lifecycle operations:

```bash
export IOS_DEVICE_UDID='<udid>'
export IOS_BUNDLE_ID='<bundle-id>'

ios_device.sh devices
ios_device.sh launch
ios_device.sh launch-env '{"TEST_MODE":"fault"}'
ios_device.sh open '<scheme://...>'
ios_device.sh capture /tmp/ios.png
ios_device.sh ocr /tmp/ios.png
ios_device.sh open-wait '<scheme://...>' '期望文案' 20 /tmp/ios.png
ios_device.sh restart-open-wait '<scheme://...>' '期望文案' 20 /tmp/ios.png
```

`ios_device.sh install` is not part of the default workflow. Use it only when the user explicitly requests installation of the selected app.

If `IOS_DEVICE_UDID` is unset, the script attempts to select the first available physical iOS device. Set it explicitly when multiple devices are connected.

Use `scripts/ios_wda.sh` for the mandatory WDA gate and every physical-device UI interaction:

```bash
export IOS_BUNDLE_ID='<bundle-id>'

scripts/wda_preflight.sh check
scripts/wda_preflight.sh start
scripts/wda_preflight.sh renew
source "${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env"

ios_wda.sh wait-ready 120
ios_wda.sh session
ios_wda.sh app
ios_wda.sh window
ios_wda.sh source json /tmp/wda-source.json
ios_wda.sh tap 200 400
ios_wda.sh swipe 195 720 195 210 0.6
ios_wda.sh type 'hello'
ios_wda.sh close
```

`wda_preflight.sh start` starts only the pinned runner, rejects hash/signature/install/DTX failures, probes localhost, device LAN, and the CoreDevice tunnel, and writes the working `WDA_URL` to the state file. If the embedded profile is expired or excludes the target device, `start` performs at most one isolated Automatic Signing rebuild, proves the candidate through the normal install/readiness gate, and only then atomically updates the pin. Set `WDA_AUTO_RENEW=0` to disable that repair. Stop WDA with `scripts/wda_preflight.sh stop`.

WDA is the only supported physical-device UI driver in this skill. It is a separate signed XCTest runner, not a dependency linked into the target app. Read [references/wda-automation.md](references/wda-automation.md) before setting up, troubleshooting, or scripting WDA. If WDA installation or startup fails, do not continue with verification.

## Hard-Won Rules

- Do not use `devicectl process launch --payload-url` to open a scheme. Use `process openURL`; the payload form can start the app on its home screen and look like a scheme failure.
- Never create or recreate a WDA session after opening the target page and continue treating earlier route evidence as product evidence. Session creation can relaunch or reset the host to its home page. Use `launch target App -> create WDA session -> process openURL`; the screenshot and WDA source must be collected from the same session and the same foreground route. If a new session is unavoidable, reopen the target URL and discard screenshots/source collected before the reset unless the case itself is testing that reset.
- `devicectl` can see a device while `xcodebuild` has no usable destination. Check verbose transport/DDI state before blaming the project.
- `devicectl` has no tap command. Use WDA for taps, gestures, text input, element inspection, and UI assertions.
- Do not use `idb`, simulator XCUITest, or physical-device XCUITest as a fallback. If WDA cannot run, verification is blocked.
- `test-without-building` skips compilation but still installs the runner referenced by the selected `xctestrun`. It can replace a different WDA runner even when the app was never manually uninstalled.
- A WDA provisioning-profile expiry (`0xe8008011`) or device exclusion (`0xe8008012`) is handled by rebuilding and signing a staging runner, not by uninstalling the old WDA package. User interaction is required only for an invalid Apple ID/Xcode account session, 2FA, or a keychain authorization prompt.
- Long physical fixture batches can exceed the pinned runner's `default-test-execution-time-allowance` (1800 seconds in the current preflight). WDA may restart internally while the original `xcodebuild` and diagnostics remain alive, producing `curl: (7) Failed to connect` and a stale-process preflight failure. Stop the old screen/xcodebuild/diagnostics, rerun `wda_preflight.sh check` and `start`, create a fresh session, and resume only the remaining fixtures. Keep large batches below 25 minutes or restart WDA between chunks.
- Do not choose among multiple WDA build directories. Pin one runner path, xctestrun hash, executable hash, and Team ID.
- A phone visible on `localNetwork` does not prove the data cable works. Require `SupportsIPhoneOS`, a USB usbmux UDID, and `tidevice conn_type=usb`.
- USB probes all passing with `ddiServicesAvailable=false` and `tunnelState=disconnected` point to stale CoreDevice state, not the cable. Restart the user-level `CoreDeviceService` once, require `ddi=true` and `tunnel=connected`, then rerun the pinned WDA preflight.
- On Xcode 27.1 / devicectl 651.13.5, CoreDevice can lazily establish the RSD tunnel: `devicectl list` may stay `disconnected`, while `xcrun devicectl device info details --device <UDID>` returns `connected`, `ddi=true`, and a tunnel IP. In that state, run `device info details` immediately before `wda_preflight.sh check/start` in the same shell command. Do not run `pymobiledevice3 remote browse --native` as a repair; its native RSD client can compete with Apple `remoted` and evict devicectl.
- “Charging” proves only the power path. It does not prove the cable can carry data and must not be used as evidence that the device is ready for WDA.
- WDA does not require a target-app dependency, but it does install a separately signed XCTest runner and needs a reachable WDA server. Keep it out of production builds.
- On macOS hosts, WDA/XCTest may stop at a DTX capability handshake until Automation Mode authorization is persisted with `/usr/bin/automationmodetool enable-automationmode-without-authentication`.
- Page waits must poll screenshot and OCR until the expected text appears. Do not encode fixed `sleep 14/18/20` waits.
- Vision OCR must be accurate and serialized. Precompile the helper, cap screenshot width near 750 px, and avoid concurrent OCR sessions.
- OCR polling and text recognition are operational checks for waiting, locating text, and supporting copy assertions. They do not by themselves prove layout, spacing, occlusion, hierarchy, or overall visual correctness. Preserve WDA/log/geometry assertions and use an independent visual reviewer for the final visual judgment when the token-efficient workflow is active.
- Verify that the app actually loaded the new bundle or binary. A successful launch does not prove fresh code is running.
- `exists == true` does not mean an element is hittable. Check `isHittable` for covered or `pointerEvents='none'` content.
- Preserve the state changed by the action under test. Do not assert a different counter, cache, or sibling UI branch.
- Extract React Native `SyntheticEvent` fields synchronously; pooled events can become `null` if read later inside a state updater.
- Distinguish a programmatic handler call from a real native gesture or SDK delegate callback.
- Temporary environment hooks, debug panels, forced alerts, and injected data must be removed before the final production check. Source-level mock files follow the batch lease: one backup/apply, worker-only integrity checks across devices, then one main-agent restore and hash check.
- Two installed apps can share the visible name `去哪儿旅行`. Distinguish the beta build by `builtByDeveloper=true` plus a `dev` bundle-ID suffix, not by the home-screen label or a remembered build number, and always launch the beta build by explicit bundle ID.

## Continuous Learning

This skill is a living verification system. Whenever work produces a new iOS lesson that is verified, reusable, and non-obvious, append it before finishing the task:

```bash
python3 scripts/append_ios_learning.py \
  --title '<short lesson>' \
  --area '<device|build|wda|xcuitest|rn|ui|ocr|logging|native>' \
  --symptom '<observable failure>' \
  --cause '<verified cause>' \
  --fix '<repeatable action>' \
  --evidence '<command, log, screenshot, or result>' \
  --scope general \
  --tags 'tag1,tag2'
```

Rules:

- Append only reproduced or evidence-backed lessons, not guesses.
- Treat a user correction, a repeated debugging dead end, or a resolved platform-specific surprise as a learning trigger.
- Do not append routine setup commands or duplicate an existing lesson.
- Record the symptom, cause, fix, and evidence so the next agent can judge relevance.
- Generalize app-specific names when the lesson applies to other iOS projects.
- Do not store secrets, private tokens, user coordinates, or unnecessary device identifiers.
- If a lesson repeats or has broad impact, promote it into `failure-catalog.md`, `automation-playbook.md`, or `device-toolchain.md`.
- Keep the skill entrypoint concise; put detailed discoveries in the appropriate reference.

## References

Read only the references needed for the current test:

- [references/device-toolchain.md](references/device-toolchain.md): physical-device lifecycle commands, builds, logs, crashes, pinned WDA transport boundaries, and transport failures.
- [references/wda-automation.md](references/wda-automation.md): mandatory WDA installation and startup, readiness gate, session lifecycle, physical-device taps, gestures, text input, RN caveats, fail-fast recovery, and cleanup.
- [references/wda-known-good-runner.env](references/wda-known-good-runner.env): the pinned WDA runner path, hashes, signing team, architecture, and timeouts.
- [references/automation-playbook.md](references/automation-playbook.md): deterministic entry points, RN bundle checks, OCR polling, UI assertions, gestures, event verification, and test-hook cleanup.
- [references/reliability-session.md](references/reliability-session.md): session lifecycle, device locking, dynamic WDA ports, bounded recovery, result codes, and reliability metrics.
- [references/failure-catalog.md](references/failure-catalog.md): symptom-to-diagnosis guide for recurring iOS build, automation, device, RN, and evidence failures.
- [references/learning-log.md](references/learning-log.md): chronological, evidence-backed lessons automatically appended after new verified discoveries.
- [references/qunar-ios-host-notes.md](references/qunar-ios-host-notes.md): observed longtrip, QRN, gl_home_rn, Metro, and QP-cache facts for local Qunar hosts.
- [references/sidumap-case-study.md](references/sidumap-case-study.md): concrete end-to-end map verification matrix and map-specific native lessons; not required for unrelated iOS work.

## Completion Gate

Before reporting completion:

1. Complete every in-scope iOS and Android pass and iteration under the same mock lease; workers must not restore it between devices or quick iterations.
2. Release the lease once from the main agent, run `check-clean`, verify original file hashes, and search the changed repositories for temporary test hooks and verification-only flags.
3. Run the final production smoke once per in-scope platform. Use a restart and fresh bundle for RN-only cleanup; rebuild and reinstall only when native or project files changed.
4. Run the project’s available contract, type, bundle, and diff checks; report known baseline noise separately.
5. Keep screenshots and logs that identify the tested path and expected result.
6. Confirm that `wda_preflight.sh` passed, the pinned runner hash matched, and the tested interaction came from a ready WDA session.
7. State any unverified real gesture, hardware path, or Android counterpart explicitly. If WDA could not be installed or started, report the run as blocked by the WDA environment rather than as a product failure.
8. For multi-step runs, preserve `session.json` and `result.json`, then run
   `ios_session.py cleanup` so WDA, relay processes, session caches, and device
   locks are released.
