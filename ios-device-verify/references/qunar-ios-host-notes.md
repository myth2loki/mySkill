# Qunar iOS Host Notes

Use this reference only when the user explicitly selects the local longtrip/QRN test host or when project instructions explicitly name that host.

The default iOS verification target is the installed official **去哪儿旅行** app. Do not use or install a longtrip test host merely because its workspace or prebuilt artifact exists. If 去哪儿旅行 is absent or ambiguous, stop with `TARGET_APP_NOT_FOUND` as defined in the main skill.

The facts below are observed project details, not a default app-selection policy. Re-check bundle IDs, ports, paths, and branch state before use.

## Hybrid IDs

- A QRN project is identified by a unique hybrid ID (`hybridId`), such as `gl_home_rn`, `mavericks_rn`, or `f_q_design_demo_rn`. The hybrid ID is not a repository name and not a source path; confirm the source repository for each task.
- A QRN deep link takes the hybrid ID in `hybridId=<id>`, not the repository path.

## Known Hosts

Explicit test-host facts observed on 2026-11-14:

- iOS longtrip workspace: `longtrip.xcworkspace`
- Scheme used for the current build: `longtrip`
- Product: `longtrip.app`
- Test bundle ID: `com.wgyw.wqqgy.gywg.TestAnrgy`
- iOS scheme: `qunariphone`
- Android schemes commonly differ: `qunaraphone`, `qunarphone`
- gl_home_rn hybrid ID (QRN project unique id, not the repository name): `gl_home_rn`
- gl_home_rn target page: `QDestination`
- q-design-example hybrid ID: `f_q_design_demo_rn`
- q-design-example generic render page: `ExampleRender`

When this test host is explicitly selected, confirm it is installed:

```bash
xcrun devicectl device info apps --device "$IOS_DEVICE_UDID"
```

Do not copy the Android scheme onto iOS or reuse an old LAN address.

## RN Dev Server

Current QRN-style Metro command:

```bash
cd /path/to/q-design-example
./node_modules/.bin/react-native start \
  --port 8111 \
  --config qrn.metro.config.js
```

Status:

```bash
curl -sS 'http://<current-lan-ip>:8111/status'
```

Expected:

```text
packager-status:running
```

The q-design example may have no Hermes inspector at `/json/list`. Do not assume CDP is available. For a JS change, restart and reopen the deeplink, then confirm a unique log in the Metro output.

## Deep-Link Pattern

Use URL-encoded `initProps`:

```text
qunariphone://react/open?hybridId=<id>&pageName=<page>&host=<lan-ip>&port=8111&qrcodeType=qrn-debug&initProps=<encoded-json>
```

For deterministic tests, add a parameter such as:

```json
{
  "title": "verify",
  "param": {
    "name": "target",
    "verificationCase": "fault"
  }
}
```

The page should silently ignore the parameter when absent or invalid.

## Longtrip Build, Explicit Test Host Only

Use one persistent DerivedData directory:

```bash
cd /path/to/longtriplib
xcodebuild \
  -workspace longtrip.xcworkspace \
  -scheme longtrip \
  -configuration Debug \
  -destination "id=$IOS_DEVICE_UDID" \
  -derivedDataPath build/DD-device \
  build \
  IPHONEOS_DEPLOYMENT_TARGET=15.0 \
  -quiet
```

Product:

```text
build/DD-device/Build/Products/Debug-iphoneos/longtrip.app
```

Do not add a global code-signing override. Reuse the project’s established signing configuration.

Do not build or install this product for default 去哪儿旅行 verification.

## Local Server Refresh Discipline

When the physical device is already connected to a local server and the user confirms direct refresh works:

1. Restart the app.
2. Reopen the target deeplink.
3. Poll for target text.
4. Confirm a unique log from the changed bundle.

Do not automatically rebuild the host, repackage QRN, or overwrite the QP cache during that loop.

## QP Cache Last Resort

If there is no usable local server and the host refuses the newest JS, a QP cache overwrite may be required. This is a last resort.

Observed old-format QRN package shape:

- A small binary header such as `qpQ...`
- A UTF-8 JSON manifest
- `files[]` entries with start and length offsets `sl`
- Segment bytes concatenated after the manifest

An old investigation found that the endpoint accepted a rewritten package when manifest segment offsets were recalculated for the new segment lengths. That does not make hand-editing the format a supported contract.

Safe sequence:

1. Confirm the app is actually using that cache path.
2. Back up the current package.
3. Prefer the official QRN packaging path.
4. If a controlled package experiment is unavoidable, verify every offset against the generated manifest.
5. Copy the package with `devicectl device copy to`.
6. Restart and verify a unique fresh-bundle log.

Device-side app data is accessible through:

```bash
xcrun devicectl device copy from \
  --device "$IOS_DEVICE_UDID" \
  --domain-type appDataContainer \
  --domain-identifier "$IOS_BUNDLE_ID" \
  --source '<relative-path>' \
  --destination /tmp/backup
```

Check `devicectl device copy from --help` and the current QRN host layout before using hard-coded paths.

## Gateway And Page Debugging

Some local Qunar business pages depend on a gateway distribution response. Before testing the target UI:

- Confirm the page actually reached the target route.
- Check whether the host received a distribution page type or an error payload.
- Capture the fallback request and response rather than guessing from a loading screen.
- Keep debug-only force-page switches disabled or restore them before commit and release.

Business-specific API fallback logic belongs in the project notes, not in the generic iOS toolchain instructions.

## Known Test Noise

- gl_home_rn full TypeScript check has an observed baseline of existing `TS8010` errors in `src/Page/GreatCenter/index.js`.
- eslint can fail on an existing `originalKeywordKind` parser/deprecation issue.
- q-design-example full TypeScript checking can surface broad dependency errors unrelated to the current page.
- Prefer focused checks plus a successful bundle load and fresh-bundle log when the repository baseline is already red.

Report baseline noise separately; do not call it a regression from the current change.
