# iOS Device Toolchain

Use this reference for physical-iPhone build, install, WDA transport, logging, and crash collection. This skill does not use a simulator path, and no non-WDA physical UI driver is a valid fallback.

## 1. Discover The Real State

Run all discovery commands before changing build settings.

```bash
xcrun devicectl list devices -v
xcrun xctrace list devices
```

For a project:

```bash
xcodebuild \
  -workspace App.xcworkspace \
  -scheme App \
  -showdestinations
```

Check these device fields in `devicectl list devices -v`:

- `hardware.reality`: must be `physical`
- `transportType`: `usb`, `localNetwork`, or `sameMachine`
- `tunnelState`
- `ddiServicesAvailable`
- `developerModeStatus`

`devicectl` visibility is not proof that Xcode can build or test against the device. A paired phone on `localNetwork` can be visible while DDI is unavailable.

If the device is physically connected but not visible in USB-related tools, test `usbmuxd` independently. A broken `usbmuxd` can block WDA transport while CoreDevice commands still see the phone. Reconnect USB or restart the system service.

### Distinguish Same-Name Official And Beta Apps

Several installed apps can share one visible name, so `devicectl device info apps` output must be compared field by field instead of matched by name:

```bash
xcrun devicectl device info apps --device "$IOS_DEVICE_UDID" \
  --include-all-apps --json-output /tmp/ios_apps.json

python3 - <<'PY'
import json
data = json.load(open('/tmp/ios_apps.json'))
apps = data.get('result', {}).get('apps', data.get('apps', []))
for app in apps:
    bid = app.get('bundleIdentifier', '')
    name = str(app.get('name', ''))
    if 'qunar' in bid.lower() or '去哪儿' in name:
        print(bid, '|', name, '|', app.get('version'),
              '|', app.get('bundleVersion'),
              '| builtByDeveloper=', app.get('builtByDeveloper'))
PY
```

Reading the result:

- `builtByDeveloper=true` marks a developer/internal-test signed build; `false` marks an App Store build.
- For 去哪儿旅行, `com.qunar.iphoneclientdev` is the beta channel and `com.qunar.iphoneclient8` is the official channel (observed 2026-12-23 on iPhone Duo `00008160-0018391A22800036`, iOS 27.2.1: official `5.3.33.20851`, beta `5.3.33.20852`).
- Version and build numbers change every release. Rank the evidence as `builtByDeveloper`, then bundle-ID suffix, then build number, and re-read the metadata each run.
- Container access is usually denied for both builds, so `Info.plist` and certificate-level proof is not available by default. Report it as unverified rather than inferring it.
- Both bundles register the same `qunariphone://` scheme and `devicectl device process openURL` prefers the official app. To exercise the beta build, launch it explicitly with `devicectl device process launch --device "$IOS_DEVICE_UDID" --terminate-existing <beta-bundle-id>` and confirm the foreground bundle ID in the WDA session.
- A related internal beta distribution tool may be installed as `com.qunar.managebeta` (Jeeves); its presence explains why beta builds exist without TestFlight. It is not the verification target.

## 2. WDA Readiness Gate

Before behavioral verification:

1. Confirm the target is a physical iPhone.
2. Require a stable USB data link: `SupportsIPhoneOS` in `ioreg`, the target UDID in usbmux USB, and `tidevice conn_type=usb`.
3. Run `scripts/wda_preflight.sh check`.
4. If WDA is not already running from the pinned runner, run `scripts/wda_preflight.sh start`.
5. If the embedded development profile is expired or excludes the target device, allow `start` to perform its one isolated Automatic Signing renewal. Do not uninstall the old runner package as an expiry fix.
6. Proceed only after the script reports `WDA_PREFLIGHT_OK` and writes a reachable `WDA_URL`.
7. If USB is absent or unstable, stop at `stage: usb` and tell the user to replace the data cable first. If another setup step fails, stop and report the exact error.

An iPhone showing “charging” only proves the power path. If USB enumeration is still absent, classify the link as power-only and keep WDA stopped. To confirm the cable, keep the Mac port unchanged and replace only the cable.

A deeplink or test hook may choose the page state, but it must still be exercised and asserted through WDA. `devicectl`-only screenshots, OCR, a programmatic callback, `idb`, XCUITest, and simulators are not fallbacks.

The runner is pinned by path, xctestrun SHA256, executable SHA256, Team ID, and codesign identity in [wda-known-good-runner.env](wda-known-good-runner.env). Do not choose a runner with `find`, directory ordering, or modification time.

Read [wda-automation.md](wda-automation.md) for installation, runner startup, relay or CoreDevice tunnel choices, and fail-fast recovery.

## 3. Build For A Physical Device

Prefer the workspace and scheme already used by the repository. Reuse one DerivedData directory for incremental builds.

```bash
xcodebuild \
  -workspace longtrip.xcworkspace \
  -scheme longtrip \
  -configuration Debug \
  -destination 'id=<UDID>' \
  -derivedDataPath build/DD-device \
  build \
  IPHONEOS_DEPLOYMENT_TARGET=15.0 \
  -quiet
```

Notes:

- Use a deployment target supported by the installed Xcode and software. `15.0` is an example, not a universal value.
- Do not globally force `CODE_SIGNING_ALLOWED=YES`. It can break static-library Pod targets and override the project’s known-good signing configuration.
- If the destination is temporarily unavailable, a compile-only check can still be useful:

```bash
xcodebuild \
  -sdk iphoneos \
  CODE_SIGNING_ALLOWED=NO \
  IPHONEOS_DEPLOYMENT_TARGET=15.0 \
  build
```

- A no-code-change build can vary significantly in duration. Do not infer optimization from one pair of runs.
- `COMPILER_INDEX_STORE_ENABLE=NO` is not a universal speedup. Measure with repeated, alternating runs before adopting it.
- If builds, screenshots, and OCR all become slow, inspect `mds_stores`, `mdworker_shared`, Spotlight, external volumes, and system load before changing build flags.

## 4. Install, Launch, And Open URLs

Find the installed app:

```bash
xcrun devicectl device info apps --device <UDID>
```

Install:

```bash
xcrun devicectl device install app \
  --device <UDID> \
  build/DD-device/Build/Products/Debug-iphoneos/App.app
```

Launch or restart:

```bash
xcrun devicectl device process launch \
  --device <UDID> \
  --terminate-existing \
  <bundle-id>
```

Launch with test environment:

```bash
xcrun devicectl device process launch \
  --device <UDID> \
  --terminate-existing \
  -e '{"IOS_VERIFY_MODE":"fault","IOS_VERIFY_CASE":"timeout"}' \
  <bundle-id>
```

Open a scheme:

```bash
xcrun devicectl device process openURL \
  --device <UDID> \
  '<scheme://...>'
```

Do not use:

```bash
xcrun devicectl device process launch --payload-url ...
```

That path can place the URL only in cold-start launch options. If the host does not consume it, the app opens on its normal home page and looks like a broken scheme.

Common launch order:

1. `process launch --terminate-existing` when the code change is RN-only.
2. Wait for the app process to start.
3. `process openURL` to navigate to the target page.
4. Poll for expected on-screen text.

When a native change was made, install the new `.app` before this sequence.

## 5. Screenshots

Physical device:

```bash
xcrun devicectl device capture screenshot \
  --device <UDID> \
  --destination /tmp/ios.png
```

Interpretation:

- A gray activity spinner in the status bar is a system network indicator, not automatically an app loading state.
- Wireless CoreDevice screenshots commonly take 1.2 to 3.0 seconds. USB is faster for repeated capture.
- Treat screenshot timestamps and OCR output as evidence, not just visual confirmation during the session.

## 6. WDA Transport

WDA must expose port 8100 through one working path:

- `tidevice relay 8100 8100` when usbmux forwarding reaches the runner.
- The CoreDevice `tunnelIPAddress` directly when localhost relay fails.

Set `WDA_URL` to the working endpoint and require `/status ready=true` before creating a session. If no transport reaches the runner after one bounded repair, stop verification.

WDA coordinates use integer UIKit points. A WDA screenshot uses native pixels; do not pass screenshot pixels or normalized values to `tap`.

## 7. Physical-Device UI Interaction

Use WDA for every physical-device tap, swipe, text input, or UI assertion.

- `devicectl` has no tap command.
- Do not use `idb` or either simulator or physical-device XCUITest as a fallback.
- Prefer a deeplink or URL/environment test hook when no real user gesture is required.

Start with:

```bash
export WDA_URL='http://127.0.0.1:8100'
export IOS_BUNDLE_ID='<bundle-id>'
scripts/ios_wda.sh wait-ready 120
scripts/ios_wda.sh session
scripts/ios_wda.sh window
scripts/ios_wda.sh source json /tmp/wda-source.json
```

Then interact:

```bash
scripts/ios_wda.sh tap 200 400
scripts/ios_wda.sh swipe 195 720 195 210 0.6
scripts/ios_wda.sh type 'hello'
```

WDA coordinates use integer UIKit points. A WDA screenshot uses native pixels; do not pass screenshot pixels or normalized values to `tap`.

For runner setup, session recovery, and RN accessibility caveats, read [wda-automation.md](wda-automation.md).

On macOS, persist automation authorization before debugging runner transport:

```bash
sudo /usr/bin/automationmodetool enable-automationmode-without-authentication
/usr/bin/automationmodetool
```

If WDA reaches DTX but logs `DTX capability handshake timed out`, this host authorization gate is a primary cause. On iOS 17+, `xcodebuild test-without-building` for WDA plus `tidevice relay 8100 8100` is a verified forward path.

## 8. Out-Of-Scope Fallbacks

Simulator automation, simulator XCUITest, physical-device XCUITest, and `idb` UI interaction are outside this skill. Do not use them when WDA is unavailable. Preserve any existing evidence, report the WDA environment failure, and leave the behavioral case unverified.

## 9. Logs

Use the correct channel:

- App stdout: `devicectl process launch --console`
- RN `console.log`: Metro terminal or Metro log file
- Physical unified log: Console.app or `log collect` through the project’s supported device workflow
- WDA failures: `/tmp/codex-wda-runner.log`, relay log, and `/status` response

Confirm the process and predicate before trusting a log search. A clean log from an old process is not evidence for the new build.

Long-running Metro, log, or test processes should run in a durable session or detached process:

```bash
screen -dmS ios-metro zsh -lc 'cd /path/to/rn && npm start > /tmp/metro.log 2>&1'
screen -ls
```

Use `tail`, `rg`, and bounded output rather than loading a large log into the conversation.

## 10. Crash And Device Logs

List crash logs:

```bash
xcrun devicectl device info files \
  --device <UDID> \
  --domain-type systemCrashLogs \
  -s <keyword>
```

Copy one crash log:

```bash
xcrun devicectl device copy from \
  --device <UDID> \
  --domain-type systemCrashLogs \
  --source '<remote-file>' \
  --destination /tmp/<local-file>.ips
```

The destination must be a concrete file path. A directory can fail with `Is a directory`.

Stop a stale device process:

```bash
xcrun devicectl device process signal \
  --device <UDID> \
  --pid <pid> \
  --signal 9
```

Do not rely on the legacy `~/Library/Logs/CrashReporter/MobileDevice/` directory as the primary source; it is often empty on current Xcode versions.

When the user says a flow “worked yesterday,” inspect the local Codex session records rather than relying on memory. Parse JSONL line by line, or use bounded `rg` extraction for command text; do not load a large session file wholesale.

## 11. Test-Host Alerts

QRN and other test hosts can present `UIAlertController` or `RCTAlertController` overlays that cover the app:

- Precision or debug warnings
- Invalid native return-value alerts
- Test-host-only diagnostics

A temporary automation build may dismiss only known host alerts. Never dismiss arbitrary system permission dialogs. Remove alert-dismissal code from production and final verification builds.
