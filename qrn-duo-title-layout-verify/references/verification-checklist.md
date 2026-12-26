# QRN Duo Title Verification Checklist

## 1. Confirm Registration

- Search the page for `class`, `routeConfig`, `getName`, and `export default`.
- For QRN projects where the Router registers default-exported views, a named-only `QView` may exist in source but still fail with `has not been registered`.
- Add `export default PageClass` only when the page is intended to be reachable.
- Record the exact route name and minimal required params.

## 2. Start the Correct Bundle Source

- Confirm which local-server port the host Debug VC uses.
- Verify the server with `curl http://127.0.0.1:<port>/status`.
- If the project path causes `X-React-Native-Project-Root` errors, copy the project to a real ASCII path.
- Copy or hard-link `node_modules` so Metro resolves dependencies from that ASCII project root.
- Reset Metro cache after changing the project root.
- Reload the app and confirm the current page name in runtime logs.

## 3. Open the Real Route

Prefer the physical target device. Use the simulator command only under the documented simulator exception:

```bash
xcrun simctl openurl <UDID> \
  'QunariPhone://react/open?hybridId=<hybridId>&pageName=<PageName>&initProps=<encoded JSON>'
```

For iOS physical devices:

```bash
xcrun devicectl device process openURL --device <UDID> "<url>"
```

Do not use `--payload-url` for scheme navigation.

For Android physical devices, quote the complete remote command so a deeplink containing `&` is not split by the device shell:

```bash
adb shell 'am start -a android.intent.action.VIEW -d "<url>" <package>'
```

## 4. Measure the Real Header

- Identify the real content container that owns the title-bar padding.
- Add start/end zero-size probe nodes inside that row.
- Use `measureInWindow` for both probes and the top-level safe content area.
- Compute:

```text
leftGap  = startX - safeLeft
rightGap = safeRight - (endX + endWidth)
```

- Expected Duo example: `20 / 20`.
- Display a small debug result badge if visual confirmation is needed.
- Log page name, edge, probe X, safe bounds, and gap.

## 5. Common False Results

- `0 / 0`: probes are on the outer root while padding is on an inner row.
- `191 / 191`: zero-size probes are inside a centered or column layout and collapsed to the middle.
- `155 / 155`: probes are centered instead of occupying the row edges.
- One side correct, other side wrong: the probe is in the wrong action row or the content container does not span full width.
- `70.67` right gap: a search control is fixed to `width: 70%` instead of filling remaining space.
- Header width `70%` in an error state: the inactive/transparent header style overrides full width; force full width for the relevant device mode.

## 6. Layout Fix Patterns

- For a centered title bar, create:

```text
outer header: width 100%
inner content row: width 100%, flexDirection row,
  alignItems center, justifyContent space-between,
  paddingHorizontal expectedInset
```

- Put the back action, centered title, and symmetric right spacer in the content row.
- For split action rows, put left and right probes in the actual rows that own the corresponding edges.
- For `TouchableWithoutFeedback`, avoid attaching layout style to the wrapper when it changes child layout. Use a plain `View` for layout and an absolutely positioned touchable layer for click handling if needed.
- Do not use `flex: 1` on an inner header view unless its parent has a width/flex constraint; it can collapse the measured content width.

## 7. Evidence Collection

For each page and device state, record:

```text
page
routeName
duoState
expectedInset
safeLeft
safeRight
probeStartX
probeEndX
leftGap
rightGap
result
screenshot paths
```

Classify:

- `ROUTE-VERIFIED`: real route rendered and measured.
- `HEADER-VERIFIED`: production Header component rendered with mock page data.
- `UNVERIFIED`: route missing or header not measurable.

## 8. Final Cleanup

Remove:

- runtime probe components;
- debug badges and global metric logs;
- mock audit pages;
- probe-only tests and package scripts.

Keep:

- real spacing fixes;
- missing default exports needed by the production Router;
- loading/error behavior improvements that keep the real header visible.
