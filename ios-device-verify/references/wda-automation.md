# WDA Physical-Device Automation

Use this reference for every physical-iPhone verification run in this skill. WDA is mandatory for taps, swipes, text input, element inspection, and UI assertions, and must be ready before the target page is tested. Simulator and non-WDA physical-device UI drivers are out of scope.

## Contract

WDA is an external XCTest runner:

- It does not modify or link into the application under test.
- It does not change the app's Podfile, native project, binary, bundle ID, or production package.
- It requires a separately built and signed `WebDriverAgentRunner` on a physical test device.
- It uses XCTest/accessibility to interact with the foreground UI.
- It is verification infrastructure, not a production dependency.

Keep `devicectl` for installation, launch, URL opening, screenshots, logs, and crash collection. It is not a substitute for WDA. A deterministic deeplink or removable URL/environment hook may reach a known page state, but the resulting UI must still be exercised and asserted through WDA.

## Mandatory Bootstrap

The run is blocked until `WDA_URL/status` returns `ready=true`. If WDA is missing, install it. If installation, signing, runner startup, transport, or the readiness check fails, stop verification and report the exact command, failing step, and original error. Do not continue with screenshots, OCR, a deeplink, a programmatic callback, `idb`, XCUITest, or a simulator as a fallback.

Use this failure shape:

```text
WDA_BOOTSTRAP_FAILED
device: <UDID or device name>
stage: detect|usb|install|sign|runner|transport|ready
command: <last attempted command>
error: <original stderr or log excerpt>
product verification: not run
```

Set explicit inputs:

```bash
export IOS_DEVICE_UDID='<udid>'
export WDA_HTTP_TIMEOUT=90
```

The known-good runner is pinned in [wda-known-good-runner.env](wda-known-good-runner.env). Do not search other `WebDriverAgent` build directories.

### 1. Run the pinned preflight

```bash
scripts/wda_preflight.sh check
```

`check` verifies:

- The runner path exists.
- The `xctestrun` and runner executable match the pinned SHA256 values.
- The runner passes `codesign --verify --deep --strict`.
- The Team ID matches the pinned Apple development team.
- The embedded provisioning profile is unexpired and includes the target UDID.
- A physical iPhone is connected, booted, and developer mode is enabled.
- A stable USB data link is present: `SupportsIPhoneOS`, a usbmux USB UDID, and `tidevice conn_type=usb`.
- CoreDevice reports DDI available, tunnel connected, and a tunnel IP.
- `xcodebuild -showdestinations` contains the selected device.
- No stale WDA `xcodebuild` or diagnostics process is running.

If the device has only `transportType=localNetwork` and no stable USB enumeration, the preflight fails at `stage: usb` before any runner is installed. It must tell the user that the data cable is the first suspect, require a known-good charging-and-data cable, and leave `product verification: not run`.

If the user reports that the iPhone screen shows charging, record:

```text
power_path: present
usb_data_path: absent
```

That is a power-only connection. It strongly prioritizes the cable because charging can work while data pins are missing or damaged, but it does not physically distinguish the cable from a bad Mac/phone port. The next controlled action is:

1. Keep the same Mac USB port.
2. Replace only the cable with a known-good charging-and-data cable.
3. Rerun `scripts/wda_preflight.sh check`.
4. A pass after the swap confirms the original cable; a failure keeps the run blocked and moves diagnosis to the Mac port or phone port.

USB stability requires three consecutive successful probes:

```text
ioreg SupportsIPhoneOS > 0
pymobiledevice3 usbmux list --usb --simple contains the target UDID
tidevice conn_type = usb
```

Software cannot distinguish a bad cable from a bad Mac or phone port in one sample. The skill therefore stops on a missing/unstable data link and prioritizes cable replacement instead of misclassifying it as a WDA failure.

### 2. Start only the pinned runner

After `check` passes:

```bash
scripts/wda_preflight.sh start
```

`start` invokes `xcodebuild test-without-building` with the pinned `xctestrun` and derived-data path. `test-without-building` still installs the runner, so an install failure is part of the preflight.

### Bounded profile renewal

An embedded Apple Development profile can expire without changing any pinned file hash. `codesign --verify` also continues to pass for an expired profile. Before launching WDA, `start` therefore inspects the app's `embedded.mobileprovision` and checks both `ExpirationDate` and `ProvisionedDevices`.

When the structured profile probe returns exit 10 for expiry or exit 11 for device exclusion, `start` performs at most one isolated renewal:

1. Rebuild `WebDriverAgentRunner` with `CODE_SIGN_STYLE=Automatic`, the pinned Team ID and account-specific product bundle ID, using both `-allowProvisioningUpdates` and `-allowProvisioningDeviceRegistration`.
2. Build under a new staging derived-data path. Do not overwrite or uninstall the current runner first.
3. Inspect the generated profile, run strict codesign verification, check the Team ID, and compute fresh `xctestrun` and executable SHA256 values.
4. Start the candidate through the normal preflight, install transport, and `/status ready=true` gate.
5. Only after readiness succeeds, atomically promote the candidate hashes and paths into [wda-known-good-runner.env](wda-known-good-runner.env).

If automatic renewal fails before activation, the previous pin remains unchanged. The staging derived-data path and build log are retained for diagnosis.

The build attempt is bounded by `WDA_RENEW_BUILD_TIMEOUT` (600 seconds by default). A timeout returns `WDA_RENEWAL_TIMED_OUT`; it does not retry or update the pin.

The renewal command passes `GCC_TREAT_WARNINGS_AS_ERRORS=NO` to the WDA build. On Xcode 27.1, the inherited project setting promotes the `/usr/local/include` cross-compilation warning (`-Wpoison-system-directories`) to an error in `WebDriverAgentRunner/UITestingUITests.m`. This override applies only to the rebuilt verification runner, not to the target App.

This can run without user interaction when Xcode already has a valid Apple ID session. Stop and ask the user only when automatic signing reports `WDA_RENEWAL_NEEDS_USER_AUTHORIZATION`: open Xcode's Accounts settings, reauthenticate the existing Apple ID, satisfy 2FA, or approve the keychain prompt, then rerun `scripts/wda_preflight.sh renew`.

Do not uninstall and reinstall the old `WebDriverAgentRunner-Runner.app` as an expiry fix. The package still embeds the same expired profile. Use `WDA_AUTO_RENEW=0` only when an explicit `scripts/wda_preflight.sh renew` is preferred.

The script fails immediately on:

- `MIInstallerErrorDomain`
- `无法安装“WebDriverAgentRunner-Runner”`
- `0xe8008011` (expired provisioning profile)
- `0xe8008012` (profile does not include the device)
- `Exiting due to IDE disconnection`
- `TEST EXECUTE FAILED`
- A readiness timeout

It probes these endpoints in order:

1. `http://[<CoreDevice tunnelIP>]:8100`
2. `http://127.0.0.1:8100`
3. The URL printed by `ServerURLHere->...<-ServerURLHere`

The first endpoint whose `/status` returns `ready=true` is written to:

```text
${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env
```

Load it for subsequent interactions:

```bash
source "${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env"
```

### 3. Host automation authorization

On macOS, persist the no-authentication policy once:

```bash
sudo /usr/bin/automationmodetool enable-automationmode-without-authentication
/usr/bin/automationmodetool
```

The expected authentication state is `DOES NOT REQUIRE user authentication`. `Automation Mode is disabled` can remain and does not by itself block WDA.

Do not run `/usr/bin/automationmodetool -s YES` during normal WDA setup. It opens the visible macOS `AutomationModeUI` and is unrelated to starting the iPhone runner.

### 4. Enforce readiness and preserve provenance

After `start` reports `WDA_PREFLIGHT_OK`:

- Keep the printed runner log path.
- Keep the pinned xctestrun and executable hashes in the final evidence.
- Launch the explicit target App, create a WDA session bound to its bundle ID, and only then open the target deeplink.
- Do not confuse this with cold-start deeplink ordering inside `devicectl`: the WDA session operation itself can relaunch the target and restore its home page, so it must finish before the final `openURL`.
- State the actual `WDA_URL` used for the test.

If `start` exits non-zero, stop verification and report WDA as unavailable. Do not open the target page as a substitute test.

Stop the pinned runner when it is no longer needed:

```bash
scripts/wda_preflight.sh stop
```

## Session Lifecycle

Load the pinned runner state and set the target bundle:

```bash
source "${TMPDIR:-/tmp}/ios-device-verify-wda-pinned.env"
export IOS_BUNDLE_ID='com.example.app'
```

Create a session:

```bash
ios_wda.sh session
ios_wda.sh app
ios_wda.sh window
```

### Route and evidence ordering

Use this order for every physical-device UI case:

1. Launch the selected target App by explicit bundle ID.
2. Create the WDA session with the same `IOS_BUNDLE_ID`.
3. Open the target page with `devicectl device process openURL`.
4. Confirm the target bundle and a unique route anchor in WDA source/OCR.
5. Collect the route screenshot and WDA source from that same session and foreground page.

Creating a WDA session after `openURL` can relaunch the App and return the host to its home page. A home source collected afterward is navigation side-effect evidence, not evidence of the target page. If an invalid session forces `close -> session`, treat that as a reset: repeat `openURL`, re-confirm the route anchor, and discard route screenshots/source collected before the session recreation. Recover a cached session with an existing valid session ID; do not silently create a fresh one after opening the page.

Close it when finished or after restarting the target app:

```bash
ios_wda.sh close
```

The wrapper caches the session ID per `WDA_URL` and bundle. If WDA reports an invalid session, the wrapper clears the cache and retries once. A restored app process commonly invalidates the old session; `close` followed by `session` is the deterministic reset.

For batch or multi-device work, use `scripts/ios_session.py`. It gives every run
its own `WDA_SESSION_FILE`, runner state, local port, and device lock. The
low-level cache now includes the session ID and runner-state fingerprint so a
rebuilt runner cannot reuse an old session ID.

## Interaction

Coordinates are integer UIKit points from the WDA screen, not screenshot pixels or normalized values:

```bash
ios_wda.sh tap 200 400
ios_wda.sh swipe 195 720 195 210 0.6
ios_wda.sh tap-hold 195 423 1.0
ios_wda.sh type 'siduMap'
ios_wda.sh press home
```

Read the UI tree before choosing an element strategy:

```bash
ios_wda.sh source json /tmp/wda-source.json
ios_wda.sh source xml /tmp/wda-source.xml
```

WDA screenshots are native pixels, while `/window/size` is UIKit points. Never feed a screenshot pixel coordinate directly to `tap`.

Current WDA releases expose coordinate taps at `POST /session/<id>/wda/tap`. Older clients that send `/wda/tap/0` may receive `unknown command`.

## React Native And Hybrid Pages

RN wrapper nodes may expose a useful accessibility label while the actual hittable child is a different element. Treat `visible`, `enabled`, and `hittable` as separate facts.

- Prefer a stable `testID`/accessibility identifier when the same control must be targeted repeatedly.
- Confirm the identifier in the WDA source before writing a selector.
- If the wrapper is not hittable, tap its visible child or use a coordinate derived from the WDA source.
- For WebView content, coordinate taps are often more reliable than a partial accessibility tree.
- Do not add WDA code to the production app. A test-only accessibility identifier is acceptable when it improves repeated verification and has no behavioral side effect.

## Recovery

### `/status` is unreachable

The runner is not running, not signed, or not reachable through the selected tunnel. Check the WDA build/run log, device lock state, USB transport, and port forward. Perform one bounded repair, then stop verification if readiness still fails. Do not switch to `devicectl`-only checks, physical XCUITest, `idb`, or a simulator.

### Profile expired or target device missing

Use the structured probe instead of matching only the installer error:

```bash
python3 scripts/wda_runner_profile.py inspect \
  --app "$WDA_RUNNER_APP" \
  --device "$IOS_DEVICE_UDID"
```

Exit codes:

- `0`: profile is unexpired and contains the target device.
- `10`: profile is expired.
- `11`: profile does not contain the target device.
- `12`: profile is missing or cannot be parsed.

For exit 10 or 11, `wda_preflight.sh start` attempts the renewal above once. If automatic renewal cannot authenticate, rerun only after the Xcode account issue is resolved:

```bash
scripts/wda_preflight.sh renew
```

A device-side `WebDriverAgentRunner-Runner` process by itself is not enough. Verify USB with `ioreg` and `tidevice list`, then check the xcodebuild log for `Running tests...` followed by `ServerURLHere`. `tidevice relay` logging `UsbmuxReplyCode.ConnectionRefused` before `ServerURLHere` means port 8100 is not listening yet; do not treat it as a relay configuration failure.

If repeated attempts with confirmed USB and `xcodebuild test-without-building` still end in `Exiting due to IDE disconnection`, DTX rejection, or an unidentified XCTest session, reboot the physical iPhone once, unlock it, wait for DDI to recover, and repeat the exact runner command. On iOS 17.5.1 this cleared the stale `testmanagerd`/XCTest state; the next run produced `ServerURLHere` and `/status ready=true` on the first poll.

### A session returns an invalid or inactive ID

Close the cached session and create a new one:

```bash
ios_wda.sh close
ios_wda.sh session
```

### Tap succeeds but the UI does not change

1. Read `/wda/activeAppInfo` to confirm the foreground bundle.
2. Read the WDA source and verify the expected element.
3. Confirm the coordinate is in UIKit points.
4. Check alerts or debug overlays that may intercept the tap.
5. Preserve the WDA response and a screenshot; a successful HTTP response is not proof of the intended state transition.

### Multiple devices or runners

Use one explicit `WDA_URL` and, when needed, a separate `WDA_SESSION_FILE` per device. Do not reuse a session across target bundles or devices.

## Cleanup

```bash
ios_wda.sh close
```

Terminate or remove the WDA runner when the test device is no longer being used for automation. Keep WDA out of the target app's production build and final release evidence unless the user explicitly asks for the test runner to remain installed.
