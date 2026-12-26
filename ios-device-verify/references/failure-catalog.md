# iOS Failure Catalog

Use this reference when an iOS build, installation, launch, UI test, RN reload, or evidence path behaves unexpectedly.

This catalog assumes physical-iPhone verification through WDA. If WDA cannot be installed, signed, started, transported, or made `ready=true`, stop verification and report the environment failure. `idb`, XCUITest, simulators, `devicectl`-only checks, and OCR-only checks are not fallbacks.

## Device And Destination

### USB data link is absent or unstable

Automatic preflight result:

```text
stage: usb
failure_class: USB_DATA_LINK_ABSENT_OR_UNSTABLE
likely_cause: data cable is the first suspect; Mac/phone USB port remains possible
product verification: not run
```

The skill probes USB for several samples and requires three consecutive successful observations:

```bash
ioreg -p IOUSB -l -w 0 | rg 'SupportsIPhoneOS'
/Users/qitmac001356/tools/pmd3-venv/bin/pymobiledevice3 usbmux list --usb --simple
/Users/qitmac001356/tools/tidevice311-venv/bin/tidevice list --json
```

Expected:

- `ioreg` contains `SupportsIPhoneOS`.
- The usbmux USB list contains the target UDID.
- `tidevice` reports `conn_type=usb`.

If not, stop verification. Tell the user to replace the cable with a known-good charging-and-data cable and connect directly to a Mac USB port. Network-only CoreDevice visibility, charging, and a previously successful run do not satisfy this gate.

### iPhone shows charging but USB data is absent

This means:

```text
power path: working
USB data path: missing
```

It is a power-only connection, not a valid developer connection. A charge-only cable, damaged data pins, a power-only hub/port, or a damaged iPhone port can all produce it.

The correct skill action is:

1. Stop before DDI and WDA installation.
2. Tell the user the data cable is the first suspect.
3. Keep the same Mac USB port.
4. Replace only the cable with a known-good charging-and-data cable.
5. Rerun `scripts/wda_preflight.sh check`.

If the replacement cable passes, the original cable is confirmed faulty. If the replacement also fails, continue with the Mac port or iPhone port.

Software cannot distinguish the cable from a bad Mac port or phone port in a single observation. The automatic action is still to stop and prioritize the cable rather than continue into misleading WDA runner/install errors.

### USB data probes pass but the CoreDevice tunnel stays disconnected

Observed state:

```text
ioreg: SupportsIPhoneOS present
pymobiledevice3: target UDID listed over USB
tidevice: conn_type=usb
devicectl ddiServices: contentIsCompatible=true, isUsable=true
xcodebuild -showdestinations: target iPhone present
devicectl list: ddiServicesAvailable=false, tunnelState=disconnected
wda_preflight: stage=detect
```

This combination means the physical USB data path is healthy and Xcode can still identify the device, but the user-level CoreDevice tunnel is stale. Do not replace the cable again based solely on the tunnel error.

Safe repair:

1. Confirm all three USB probes above still pass.
2. Terminate only the current user's `CoreDeviceService` process and let launchd restart it.
3. Wait a few seconds and rerun `xcrun devicectl list devices -v`.
4. Require `ddiServicesAvailable=true`, `tunnelState=connected`, and a non-empty `tunnelIPAddress`.
5. Rerun `scripts/wda_preflight.sh check`; only then run `scripts/wda_preflight.sh start`.

Verified result after restarting the stale service: `ddi=true`, `tunnel=connected`, the tunnel IPv6 address appeared, preflight passed, and the pinned runner produced both `ServerURLHere` and `/status ready=true`.

### USB and `device info details` are connected, but `devicectl list` stays disconnected

Observed with Xcode 27.1 / devicectl 651.13.5 and an iOS 17.5.1 physical iPhone:

```text
USB probes: pass
devicectl device info details: state=connected, ddi=true, tunnel IP present
devicectl list: state=disconnected, ddi=false, tunnel=disconnected
wda_preflight: stage=detect
```

`devicectl list` can read a cached state and does not necessarily initiate the
RemoteServiceDiscovery tunnel. Calling `device info details` opens the device
service path and wakes the same tunnel; an immediately following `list` then
reports `connected`, `ddi=true`, and a tunnel IPv6 address. `xcodebuild
-showdestinations` seeing the device is not enough by itself.

Safe repair:

1. Keep the USB data cable connected and the iPhone unlocked.
2. Run `xcrun devicectl device info details --device <UDID> --json-output -`.
3. Run `devicectl list` and require connected + DDI + tunnel IP.
4. Run `wda_preflight.sh check`, then `start`; if the state drops between
   separate commands, run `device info details` and the preflight command in
   the same shell invocation.

Do not use `pymobiledevice3 remote browse --native` as a repair. The native
userspace RSD client competes with Apple `remoted` for the device's single RSD
connection and can make devicectl look disconnected again.

Also inspect port 8100 before WDA startup. A stale `tidevice relay 8100 8100`
process can remain alive for hours while `/status` returns
`Connection reset by peer`; stop it before starting the pinned runner, then
create a fresh relay only after `ServerURLHere` appears.

### `devicectl` sees the device but `xcodebuild` cannot find a destination

Diagnosis:

```bash
xcrun devicectl list devices -v
xcodebuild \
  -workspace App.xcworkspace \
  -scheme App \
  -showdestinations
```

Look for:

```text
transportType=localNetwork
tunnelState=disconnected
ddiServicesAvailable=false
```

Action:

- Connect USB first.
- Toggle iPhone Wi-Fi and local-network settings.
- Re-run `devicectl -v` and `xcodebuild -showdestinations`.
- If destination remains unavailable, use compile-only `-sdk iphoneos CODE_SIGNING_ALLOWED=NO` instead of repeatedly changing project configuration.

### WDA `/status` is unreachable

Check the external runner first:

```bash
WDA_URL=http://127.0.0.1:8100 \
  scripts/ios_wda.sh wait-ready 120
```

Common causes:

- WebDriverAgentRunner is not built, signed, or running.
- The installed WDA icon was opened manually, but XCTest never ran `UITestingUITests.testRunner`.
- The device is locked.
- Port 8100 is not forwarded.
- `WDA_URL` points at the wrong host or base path.
- The selected USB or network transport cannot reach the runner.

A running device-side `WebDriverAgentRunner-Runner` process does not prove WDA is ready. Require both `ServerURLHere->...:8100<-ServerURLHere` in the xcodebuild log and a successful `/status` response.

For USB presence, prefer:

```bash
ioreg -p IOUSB -l -w 0 | rg 'iPhone|SupportsIPhoneOS'
tidevice -u <UDID> list --json
```

`system_profiler SPUSBDataType -json` can return an empty array while `ioreg` shows the iPhone and `tidevice` reports `conn_type: usb`.

Repair the WDA runner or its transport once. If `/status` still does not return `ready=true`, stop verification and report the WDA environment failure.

### Long fixture batch loses WDA after the test execution allowance

Typical symptoms after a long physical-device batch:

```text
curl: (7) Failed to connect to <tunnel-ip> port 8100
Restarting after unexpected exit, crash, or test timeout
WDA_BOOTSTRAP_FAILED
stage: runner
command: stale WDA/Xcode process detected
```

The current pinned preflight starts WDA with `default-test-execution-time-allowance 1800`. XCTest can restart the runner after that allowance while the original `xcodebuild` process and `devicectl diagnose` child remain alive. The device UI and target app can still be healthy, but the old WDA URL stops accepting connections.

Verified recovery:

1. Preserve completed fixture evidence and record the first unfinished fixture.
2. Quit only the matching WDA `screen` and terminate that screen's `xcodebuild` and `devicectl diagnose` children.
3. Run `scripts/wda_preflight.sh check`; it should return `WDA_PREFLIGHT_OK` after stale processes are removed.
4. Run `scripts/wda_preflight.sh start`.
5. Close the stale session, create a fresh session for the same target bundle, confirm `activeAppInfo.bundleId`, and resume only the remaining fixtures.
6. Merge the pre-interruption and resumed capture summaries by fixture name.

Do not classify this transport/runtime interruption as a product failure. For large fixture sets, split the batch below 25 minutes or restart WDA between chunks.

### WDA provisioning profile is expired or excludes the device

Typical install errors:

```text
0xe8008011: This provisioning profile has expired.
0xe8008012: This provisioning profile cannot be installed on this device.
```

`codesign --verify` can still pass because the signature is intact. The embedded development profile is the failing layer. Inspect it structurally:

```bash
python3 scripts/wda_runner_profile.py inspect \
  --app "$WDA_RUNNER_APP" \
  --device "$IOS_DEVICE_UDID"
```

Exit 10 means expired; exit 11 means `ProvisionedDevices` does not contain the target UDID.

Required response:

1. Run `scripts/wda_preflight.sh start`. With the default `WDA_AUTO_RENEW=1`, it attempts one isolated Automatic Signing rebuild with `-allowProvisioningUpdates` and `-allowProvisioningDeviceRegistration`.
2. The candidate is built in a new staging derived-data path, checked for profile validity, Team ID, and codesign, then proved through the normal install/readiness gate.
3. The pinned runner config is updated only after the candidate reaches `/status ready=true`.
4. If the result is `WDA_RENEWAL_NEEDS_USER_AUTHORIZATION`, ask the user to reauthenticate the existing Apple ID in Xcode, satisfy 2FA, or approve the keychain prompt, then run `scripts/wda_preflight.sh renew`.

Do not uninstall and reinstall the expired runner package; that leaves the same expired profile embedded. Do not retry automatic renewal indefinitely.

### Device rejects the pinned WDA runner with `MIInstallerErrorDomain code 13`

Typical log:

```text
无法安装“WebDriverAgentRunner-Runner”
MIInstallerErrorDomain
operation_errorCode = 13
```

This is an install-stage failure, even when the app was never manually uninstalled. `test-without-building` still installs the runner referenced by the selected `xctestrun`, and it can replace a different WDA build with the same bundle ID.

Required response:

1. Do not try another `derived-*` runner.
2. Run `scripts/wda_preflight.sh check`.
3. Confirm the pinned xctestrun and executable hashes and the Apple Team ID.
4. Reconnect USB or restore a connected CoreDevice tunnel.
5. Retry `scripts/wda_preflight.sh start` once with the pinned runner.
6. If install still fails, stop verification and report the install-stage error.

### Xcode 27 WDA renewal fails on `/usr/local/include`

Typical build error:

```text
error: include location '/usr/local/include' is unsafe for cross-compilation
[-Werror,-Wpoison-system-directories]
```

The inherited `WebDriverAgentRunner` project setting treats warnings as errors. The renew command must pass `GCC_TREAT_WARNINGS_AS_ERRORS=NO` to `xcodebuild`. This override applies only to the verification runner build; it does not modify WDA source or the target App.

Verified on Xcode 27.1: with the override, the renewed runner reached `TEST BUILD SUCCEEDED`, installed on the physical device, emitted `ServerURLHere`, and passed the `/status ready=true` gate.

### Multiple WDA build directories exist

Do not choose by `find ... | head -1`, newest modification time, or a directory named `fresh`. Those rules can silently switch the installed runner while the physical device remains unchanged.

Use only [wda-known-good-runner.env](wda-known-good-runner.env). Updating the pin requires a successful physical-device WDA run and new hashes for both the xctestrun and runner executable.

### WDA runner reaches DTX but capability handshake times out

Diagnostic:

```text
ConnectionError: DTX capability handshake timed out
```

On macOS, check the host automation authorization:

```bash
sudo /usr/bin/automationmodetool enable-automationmode-without-authentication
/usr/bin/automationmodetool
```

The expected authentication state is `DOES NOT REQUIRE user authentication`. The separate line `Automation Mode is disabled` can remain and is not enough to conclude WDA is blocked. A verified iOS 17.5 path is `xcodebuild test-without-building` for WDA plus `tidevice relay 8100 8100`.

Do not run `/usr/bin/automationmodetool -s YES` as a normal fix. It creates the host-wide enabled state and launches the visible macOS `AutomationModeUI`; this confused the user and was not required for a working iOS 17.5.1 WDA. If host Automation Mode was intentionally enabled, disable it with:

```bash
/usr/bin/automationmodetool -s NO
```

Before retrying, verify USB through `ioreg` and `tidevice list`. A relay error of `UsbmuxReplyCode.ConnectionRefused` before `ServerURLHere` means the device-side WDA server is not listening yet, not that the relay tunnel is misconfigured.

If USB is confirmed and repeated DTX/testmanager attempts still end with `Exiting due to IDE disconnection`, reboot the physical iPhone once, unlock it, wait for DDI recovery, and rerun the exact xcodebuild plus relay chain. This cleared the stale XCTest session on iOS 17.5.1.

### WDA coordinate tap returns `unknown command`

Current WDA uses:

```text
POST /session/<id>/wda/tap
```

Older clients may send `/wda/tap/0`, which recent WDA versions return as `Unhandled endpoint`.

### WDA returns an invalid or inactive session

The target app may have restarted or the old session may have expired:

```bash
export WDA_URL='http://127.0.0.1:8100'
export IOS_BUNDLE_ID='<bundle-id>'
ios_wda.sh close
ios_wda.sh session
ios_wda.sh app
```

The wrapper retries an invalid session once, but an explicit reset is more deterministic after an app relaunch.

### WDA tap succeeds but UI does not change

Confirm:

1. `/wda/activeAppInfo` reports the intended foreground bundle.
2. WDA source contains the expected control.
3. The coordinate is UIKit points, not screenshot pixels.
4. No alert or debug overlay is intercepting the tap.
5. A post-action screenshot shows the expected state.

An HTTP success only proves WDA accepted the action.

### Screenshots are slow or fail on a physical device

Use:

```bash
xcrun devicectl device capture screenshot \
  --device <UDID> \
  --destination /tmp/ios.png
```

Wireless CoreDevice screenshots can take one to three seconds. Frequent interaction should use USB.

Capture screenshots only as lifecycle evidence after WDA is ready. A screenshot does not replace the WDA interaction and assertion.

## Build And Signing

### Old Pods deployment target fails under a newer Xcode

Pass a supported deployment target for the verification build:

```bash
xcodebuild ... IPHONEOS_DEPLOYMENT_TARGET=15.0
```

Do not edit every Pod unless the project task explicitly requires a permanent migration.

### Global code-signing override breaks static libraries

Diagnostic examples:

```text
An empty code signing identity is not valid when signing a binary
for the 'Static Library' product type
```

Action:

- Remove global `CODE_SIGNING_ALLOWED=YES` or provisioning overrides.
- Preserve the project’s known-good team and signing settings.
- Use the deployment-target override only when needed.

### A native build succeeds but the UI still has old behavior

Diagnose in this order:

1. Confirm the changed files require a native build.
2. Confirm the built `.app` timestamp.
3. Reinstall the artifact.
4. Verify the installed bundle ID.
5. If RN code also changed, verify a unique log in the fresh bundle.

Build success alone says nothing about the running process.

## Launch And Deep Links

Complete the WDA readiness gate before using these commands for verification.

### The app opens on its home page instead of the requested page

Do not launch with `--payload-url`. Use:

```bash
xcrun devicectl device process launch \
  --device <UDID> \
  --terminate-existing \
  <bundle-id>
sleep 1
xcrun devicectl device process openURL \
  --device <UDID> \
  '<scheme://...>'
```

Then wait for an expected page marker.

Check:

- Scheme spelling for iOS versus Android
- URL encoding of nested JSON
- Current LAN IP and Metro port
- Whether the page name is registered in the host
- Whether the host consumed the URL while already running

### Deep link works only in one launch state

Test both:

- Cold launch followed by `openURL`
- Already-running app followed by `openURL`

If only one works, inspect the host’s URL routing lifecycle. Do not “fix” it by requiring the broken launch path.

## Legacy Physical XCUITest

### Runner exits with code 74 after about 30 seconds

This is a historical physical-device runner failure. It is not a workflow to recover into physical XCUITest.

Diagnostic shape:

```text
Running tests...
Exiting due to IDE disconnection.
The test runner exited with code 74 before establishing connection.
```

Likely device side:

```text
[DTXConnection] Connection peer refused channel request
```

Actions:

- Preserve and inspect `.xcresult` diagnostics.
- Stop trying to stabilize the physical XCUITest runner.
- Use WDA for physical taps, gestures, and text input.
- Use deterministic deeplinks or test hooks when a real gesture is not required.
- If WDA cannot be made ready, stop verification and report the environment failure.

Do not reopen the same already-excluded checks unless the environment changed:

- Firewall configuration
- `usbmuxd`
- Unexpected permission dialogs
- DDI compatibility

DDI can be reported compatible while the DTX test runner channel still rejects the connection.

## RN And Metro

### RN code change has no visible effect

Verify freshness:

1. Check Metro `/status`.
2. Add a unique temporary log in the changed code.
3. Restart the app.
4. Reopen the target deep link.
5. Confirm the log appears.

If absent, inspect:

- Online versus localhost bundle
- Static checked-in bundle versus dynamic Metro bundle
- Cached QP package
- Wrong hybrid ID or page
- Wrong host IP
- Duplicate Metro process on another port

### A checked-in bundle MD5 did not change

That file may be a static artifact and irrelevant to Metro. Inspect the actual bundle URL requested by the host and the network/log evidence.

### QRN console prints an `rn.qunar.com` bundle URL while Metro is serving the page

`bundleURL###` and `moduleURL` can show the host's default or remote bundle URL even when a local Metro/dev-server path is active. Do not use those lines alone to conclude that local code was not loaded.

Resolve the discrepancy with stronger runtime evidence:

- Check the Metro terminal or Metro request log for the device request.
- Add a fresh unique marker to the current bundle and observe it through the correct channel.
- Prefer an observable runtime state change when RN console output is not available in `devicectl --console`.
- Reconcile user-confirmed local requests with the stronger evidence instead of dismissing them based on the default URL line.

### RN `console.log` is absent from `devicectl --console`

RN console output commonly goes to Metro. Check the Metro process log. Use native `--console` for native stdout.

### Hermes CDP is unavailable

If `/json/list` is empty, the host is not exposing an inspector. Do not spend time trying `Runtime.evaluate`. Restart and reopen the page after JS changes.

### Fast Refresh does not update the host

Some QRN or hybrid hosts do not support reload. Perform a full app restart and reopen the deeplink. Confirm the new bundle with a unique log.

### Local server is already connected

If the user confirms direct refresh works, restart the app and reopen the page. Do not automatically rebuild the host, repackage a QRN bundle, or overwrite the QP cache.

### QP package overwrite changes nothing

Do not assume the package is the active source. First prove the running page requests that package. Cache overwrite is a last resort after local server paths are exhausted.

## React Native Event And Native Bridge

### Event fields become `null` after `setState`

React Native may pool synthetic events. Extract all needed `nativeEvent` fields synchronously:

```ts
onEvent={(event) => {
  const payload = { ...event.nativeEvent };
  setState(payload);
}}
```

Do not read `event.nativeEvent` later inside a state updater.

### Child action fires a stale parent callback

Check event propagation and native event registration:

- Child and parent may be subscribed to the same bubbling native event.
- Removing a public parent prop does not remove an old native registration automatically.
- Verify handler counts for child and parent separately.

### A command exists but has no effect

Check all architecture dispatch paths:

- Paper
- Fabric
- Legacy manager delegate
- New view manager delegate

A method name in TypeScript or a view manager header is not proof that the native implementation performs the operation.

### Native callback never fires, but a programmatic test passes

Inspect the SDK header for the exact selector and callback contract. A guessed selector can compile but never be called. Programmatic bridge invocation bypasses the broken native delegate path.

## UI Automation

### Test taps an element that exists but does nothing

Check `isHittable`, not only `exists`. Typical causes:

- Covered by an alert or overlay
- `pointerEvents='none'`
- Off-screen
- Zero-size or transparent container
- Duplicate matching element

### Test asserts a value that cannot change

Trace which state the action mutates and which state renders the assertion. Common failure:

- Button A updates array A.
- Test asserts count B rendered from array B.

Fix the assertion or the action, not the timeout.

### Drag start is unstable

- Use the real handle element when available.
- Use normalized coordinates only as fallback.
- Prefer `pressForDuration:thenDragToCoordinate:`.
- Record screen scale and verify points versus pixels.
- Save before and after screenshots.

### Pixel coordinates hit the wrong place

Convert:

```text
points = pixels / scale
```

For a 3x screenshot, 1125 x 2436 pixels corresponds to 375 x 812 points. A UIKit gesture needs points or normalized points, not screenshot pixels.

## OCR And Visual Evidence

### OCR is slow

- Compile the Vision helper once.
- Use accurate mode.
- Resize to about 750 px wide.
- Serialize OCR calls.
- Avoid running multiple OCR jobs in parallel.

### Fast OCR misses Chinese text

`.fast` can be useful for raw speed but is not acceptable for full-screen Chinese acceptance. Use `.accurate`.

### UI test uses fixed long sleeps

Replace with screenshot and OCR polling. Exit immediately when the target marker appears. On timeout, print the latest OCR and screenshot path.

### Status bar spinner is treated as an app loading failure

The gray activity ring is a system network indicator. Look for page content, app-specific not-found/error text, and the expected route state.

### Screenshot is covered by an alert

Identify the alert owner. Temporary host-alert dismissal is allowed only for known test-host warnings. Do not dismiss system permission prompts or leave alert dismissal in production.

## Layout And Lifecycle

### Full-screen sheet enters the status bar

Avoid assuming:

```ts
Dimensions.get("window").height - statusBarHeight
```

equals the page’s usable height in a nested hybrid host. Measure the page root in window coordinates and subtract the status-bar height from its measured bottom edge. Re-measure on layout and dimension changes.

### UI is correct before detach and wrong after reattach

Verify:

- State is not destroyed on detach unless the owner is removed.
- One-time ready callbacks are not re-emitted.
- Layout-dependent native objects are refreshed after reattach.
- A stale cleanup path does not remove data still needed for reinsertion.

### A screen looks correct in isolation but fails on a large demo page

Use a minimal isolated harness for ambiguous callbacks, timeout counts, and error attribution. Large demo pages often mount several components that share the same event or global state.

## Process, Logs, And System Load

### Long-running test disappears when the tool session ends

Use `screen`, `tmux`, or another durable process manager. Redirect large output to a file and inspect with `tail` or `rg`.

### Build, screenshot, and OCR are all unexpectedly slow

Check:

- `mds_stores`
- `mdworker_shared`
- Spotlight indexing
- External or Time Machine volumes
- Wireless CoreDevice transport
- Repeated fixed scripts in the build

Do not attribute system-wide slowness to the tested change without controls.

### The crash log is not in the legacy MobileDevice directory

Use `devicectl device info files --domain-type systemCrashLogs` and copy the concrete file path.

### A flow reportedly worked before, but there is no current evidence

Search local session records with bounded JSONL parsing or narrow `rg` extraction. Do not scan an entire large session file and do not treat a remembered command as current device state.

## Completion Failures

### The “final” build still contains a test hook

Search every changed repository:

```bash
rg -n 'IOS_VERIFY|VERIFY_MODE|testAction|verificationAction|injectedFailure' .
```

Remove hooks, rebuild, reinstall, and repeat the critical path.

### A compile or non-WDA pass is reported as a WDA physical-device pass

Separate the evidence labels:

- Source compile
- Build-for-testing
- Physical install
- WDA `/status ready=true`
- WDA session and action response
- Post-action physical-device screenshot
- Physical real-gesture pass through WDA
- Android or cross-platform unverified

Never collapse them into one “passed”. A simulator, `idb`, XCUITest, screenshot, OCR, or programmatic callback result is not a WDA physical-device pass.

## Reliable Session Controller

### `prepare` stops with `DEVICE_LOCKED`

Another session still owns the same UDID. Do not delete the lock manually
without checking its owner.

```bash
python3 scripts/ios_session.py list
python3 scripts/ios_session.py status --session-id '<owner-session-id>'
python3 scripts/ios_session.py cleanup --session-id '<owner-session-id>'
```

The lock is released automatically when a failed preparation reaches
`BLOCKED_INFRA` or after an explicit cleanup. A terminal session lock is safe
to replace on the next prepare.

### A case returns `INCONCLUSIVE` and WDA is rebuilt

Infrastructure failed after the case had already started. The case may have
changed app state before the failure, so it is not safe to replay blindly.
Rebuild is for the next case.

Continue from the next unexecuted case. Replay the inconclusive case only when
its setup resets to a known state or the case is explicitly idempotent.

### A case returns `BLOCKED_INFRA` instead of `FAIL_PRODUCT`

The command output matched a known WDA, CoreDevice, DTX, or transport failure,
or WDA was unhealthy when the case timed out. Read:

- `result.json` for `blocked_stage` and `blocked_code`.
- `events.jsonl` for recovery attempts.
- `wda.env`, runner log, and relay log for the transport actually used.

Fix that layer before rerunning the case. Do not record it as a product
regression.

### Two devices collide on port 8100

Do not start multi-device work with a shared state file or fixed local port.
Use `ios_session.py`; each session allocates a free local port and owns its
relay, WDA state file, and session cache.

### Cleanup returns `CLEANUP_INCOMPLETE`

The runner or relay was not confirmed stopped, so the controller deliberately
kept the device lock. Do not delete the lock file and do not start another
session on that UDID. Inspect `events.jsonl`, stop the reported screen or
xcodebuild process for that exact UDID, then rerun:

`screen -X quit` alone can leave `tidevice relay` children alive. Match relay
processes by the exact UDID and local port, and verify with `pgrep`; do not
judge cleanup from `screen -ls` alone.

```bash
python3 scripts/ios_session.py cleanup --session-id '<session-id>'
```
