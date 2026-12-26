# iOS Automation Playbook

Use this reference after selecting the test surface. The goal is deterministic navigation, an assertion tied to the changed state, and evidence that survives the session.

## 1. Classify The Change Before Building

```bash
git diff --name-only
```

Typical classification:

| Change | Default action |
|---|---|
| `.js`, `.jsx`, `.ts`, `.tsx` | Restart app; reload RN bundle |
| `.m`, `.mm`, `.swift`, `.h` | Native rebuild and install |
| `Podfile`, `Podfile.lock`, Xcode project/workspace | Native rebuild and install |
| Native images, storyboards, plists | Native rebuild and install |
| Mixed RN and native | Native rebuild; then reload the newest JS |

Do not rebuild merely because an RN page behavior changed. Do not trust RN behavior after a native build without confirming the bundle was refreshed.

## 2. Know Whether The Binary And Bundle Are Fresh

Native freshness:

- Record the build artifact path.
- Reinstall the `.app`.
- Verify the installed bundle ID.
- Launch from the new install.

RN freshness:

- Confirm the host page points to the intended Metro host and port.
- Add one uniquely named temporary or permanent debug log in the changed code.
- Restart the app and reopen the page.
- Confirm the unique log appears before trusting the UI result.

If the debug log does not appear, the app is running stale JS, an online bundle, a static package, or a different page entry.

## 3. Prefer Deterministic Entry Over Screen Taps

Run `scripts/wda_preflight.sh check` and `start` before using any entry path below. An expired or device-incompatible embedded profile is handled by `start`'s one bounded renewal attempt; do not uninstall the previous runner. Do not continue unless the pinned runner reports `WDA_PREFLIGHT_OK` and `/status ready=true`. Then use the shortest route to the target state:

1. Native deep link to the page.
2. Page parameters that select the target state.
3. Launch environment plus a temporary test hook.
4. Physical-device WDA element interaction.
5. Physical-device WDA coordinate interaction only when no stable element exists.

This ordering is only for choosing a navigation mechanism. Every verification path remains physical-iPhone + WDA. If WDA cannot be installed or made ready, stop verification and report the environment failure.

RN hosts commonly accept:

```text
pageName=<page>
initProps=<URL-encoded JSON>
```

Build the URL with a structured encoder:

```bash
python3 - <<'PY'
import json
from urllib.parse import quote

props = {"title": "verify", "param": {"case": "fault"}}
print(quote(json.dumps(props, separators=(",", ":")), safe=""))
PY
```

Do not manually escape nested JSON or copy a stale LAN address from an earlier session.

Current host IP:

```bash
ipconfig getifaddr en0
ipconfig getifaddr en8
```

Use the interface that the device can reach.

## 4. Test Hooks Must Be Deterministic And Removable

A good hook:

- Applies only when a unique environment variable or URL parameter is present.
- Does nothing when the value is absent.
- Never causes a blank page on malformed input.
- Runs through the same production path whenever possible.
- Can run with and without the parameter for an A/B comparison.
- Has a unique marker that can be searched before delivery.

Example for a fault case:

```text
IOS_VERIFY_MODE=map_timeout
IOS_VERIFY_CASE=denied
IOS_VERIFY_CASE=invalid_payload
```

If a timeout callback is under test, isolate it in a minimal harness. A large demo page can have multiple components that register the same callback and make the result ambiguous.

Before delivery:

```bash
rg -n 'IOS_VERIFY|VERIFY_MODE|verificationAction|testAction|injectedFailure' <changed-repos>
```

Remove hooks, debug panels, forced data, test alerts, and synthetic callbacks. Rebuild the final signed artifact and repeat the critical smoke path.

## 5. Page Waiting With Screenshot And OCR

Do not use fixed long sleeps. Use a bounded polling loop:

```text
open URL
  -> capture screenshot
  -> OCR
  -> expected text found? return
  -> timeout? print current OCR and fail
```

Use `scripts/ios_device.sh open-wait` or `restart-open-wait`.

Vision settings that have worked well:

- Recognition level: `.accurate`
- Languages: `zh-Hans`, `en-US`
- Maximum image width: about 750 px
- OCR lock: one process at a time
- Poll delay: about 0.4 seconds after each screenshot attempt

Do not use `.fast` for Chinese full-screen acceptance. It is much faster but can miss most text.

Do not compile a `swift -e` Vision script on every call. Precompile `vision_ocr.swift`.

Measurements from the original QRN investigation:

- `swift -e`: about 1.56 seconds
- Precompiled accurate OCR: about 0.59 to 0.63 seconds
- Two concurrent OCR sessions: 35 to 52 seconds due to contention
- Fixed restart plus 18-second wait plus OCR: 27.47 seconds
- OCR polling with immediate exit: 8.96 seconds

These numbers are context, not universal benchmarks. Compare under the same device, image, entry point, and system load, with at least three runs.

## 6. Assert The Correct State

Before writing an assertion, read the data flow from the action to the rendered output.

Bad assertion:

```text
Tap button A
Assert counter B
```

This fails even when the implementation is correct if button A changes state A and counter B is fed by state B.

Prefer assertions that combine:

- Visible state: expected text, count, selected state, error message
- Native state: event sequence, callback count, process log, crash absence
- Persistence state: value after navigation or relaunch

For UI automation:

- `exists=true` proves the node exists, not that a user can interact with it.
- Use `isHittable` when the node may be covered, off-screen, or inside `pointerEvents='none'`.
- Use accessibility identifiers for stable controls.
- Use normalized coordinates only as a fallback.
- On a physical iPhone, inspect WDA source before choosing a coordinate or element.
- Do not treat a successful WDA HTTP response as proof that the target state changed.

For layout acceptance:

- Check status bar and safe-area clearance.
- Check that fixed controls and cards do not overlap.
- Check dynamic text at the longest expected value.
- Check screenshots at multiple widths when responsiveness matters.

## 7. Gestures

Physical-device gestures use WDA only:

```bash
ios_wda.sh window
ios_wda.sh tap 200 400
ios_wda.sh swipe 195 720 195 210 0.6
ios_wda.sh tap-hold 195 423 1.0
```

Use integer UIKit points from `/window/size` or WDA source, not screenshot pixels or normalized values.

A coordinate is not stable merely because it worked once. Record:

- Screen points and scale
- Normalized start and end
- Element identifier when available
- Before and after screenshot

Avoid claiming a gesture passed when only a programmatic callback was invoked. Preserve the WDA action response together with the post-action UI evidence. If WDA cannot execute the gesture, the case is unverified and the run ends at the environment failure.

## 8. Native Callback And Event Verification

Verify the native selector or delegate against the SDK header before debugging the JS layer.

For a callback that should fire on real interaction, test at three levels:

1. SDK delegate called
2. Native event emitted once
3. RN handler and UI state updated

A programmatic bridge call can prove wiring, but not that the SDK delegate selector is correct.

React Native event rules:

- Read `nativeEvent` synchronously.
- Do not defer access to pooled `SyntheticEvent` fields inside `setState`.
- Preserve the event payload before scheduling state updates.
- Check parent and child event propagation when a child handler appears to fire the parent handler.

Native command rules:

- Verify both Paper and Fabric command paths when the bridge supports both.
- A view manager method can exist while the native implementation is still a stub.
- Do not infer implementation from a shared method name.

## 9. RN And Hybrid Host Checks

Metro status:

```bash
curl -sS 'http://<host>:<port>/status'
```

Expected:

```text
packager-status:running
```

For QRN-style hosts:

```bash
./node_modules/.bin/react-native start \
  --port 8111 \
  --config qrn.metro.config.js
```

Bundle URL:

```text
http://<host>:<port>/index.bundle?platform=ios&dev=true
```

Important distinctions:

- The dynamic Metro bundle includes current source changes.
- A checked-in `biz.*.ios.bundle` or package is a static artifact.
- A static file’s unchanged MD5 does not prove Metro is serving stale code.
- RN `console.log` usually goes to Metro, not the native app stdout.
- `devicectl process launch --console` is useful for native stdout, not as the primary RN log channel.
- QRN `bundleURL###`, `moduleURL`, or an `rn.qunar.com` URL in the console is not authoritative for the active bundle; local Metro can be serving the page while those default URLs are still printed. Use the Metro request log, a fresh unique marker, or observable runtime behavior instead.

If the host does not expose a Hermes inspector at `/json/list`, do not rely on CDP `Runtime.evaluate`. Reopen the deep link after RN changes.

If Fast Refresh is unavailable, restart the app and reopen the page. Confirm a unique log from the changed file.

When a local server is already connected and the user confirms direct refresh works, prefer app restart plus deep link. Do not automatically rebuild, repackage, or overwrite a QP cache.

QP cache overwrite is a last resort:

- Confirm there is no usable local server.
- Back up the original package.
- Understand the host package format before rewriting it.
- Prefer the host’s supported bundling path over hand-editing manifests.
- Reopen the page and verify a unique fresh-bundle log.

## 10. Evidence Package

For each critical case, retain at least one of:

- Screenshot with expected text or visual state
- OCR output with expected phrase
- Native/RN event log with reason and payload
- WDA status/source/action response plus a post-action screenshot
- Crash log or unified log excerpt
- Build artifact and install confirmation

Name evidence by case, not by step order alone:

```text
location-denied-final.png
center-camera-event-final.log
map-ready-after-reattach.png
```

## 11. Continuous Learning

After solving a new iOS issue that is verified, reusable, and non-obvious, append it to [learning-log.md](learning-log.md) before finishing the task:

```bash
python3 scripts/append_ios_learning.py \
  --title 'WDA runner does not become ready' \
  --area wda \
  --symptom 'ServerURLHere appears but localhost status remains unavailable' \
  --cause 'The selected usbmux relay cannot reach the WDA listener' \
  --fix 'Use the verified CoreDevice tunnel IPv6 or stop and report the environment failure' \
  --evidence 'Exit code 74 and DTX connection error in Session log'
```

Rules:

- Record only reproduced or evidence-backed lessons.
- Include the trigger, root cause, fix, and evidence.
- Generalize project-specific names when the lesson applies beyond one app.
- Do not record secrets, user coordinates, device identifiers, or private tokens.
- If a lesson repeats or has broad impact, promote it into this playbook, `device-toolchain.md`, or `failure-catalog.md`.
- Keep the chronological log as evidence and keep canonical procedures curated.
