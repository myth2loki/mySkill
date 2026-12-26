# SiduMap iOS Case Study

Use this reference only for SiduMap-related work or when a similar map/native-view bridge problem needs a concrete example. General iOS testing guidance lives in the other references.

## Project Entry Points

The repository-specific paths and bundle IDs may change. Read the current workspace instructions before running commands.

```bash
export IOS_DEVICE_UDID='<current physical iPhone>'
export IOS_BUNDLE_ID='<current longtrip test bundle>'
```

Generic map harness:

```text
qunariphone://react/open?...&hybridId=f_q_design_demo_rn&pageName=ExampleRender...
```

aroundCity:

```text
qunariphone://react/open?...&hybridId=gl_home_rn&pageName=QDestination...
```

Use the current LAN address. Do not reuse `100.80.141.48` or another stale IP without checking `ipconfig getifaddr <interface>`.

## Verification Matrix

### aroundCity

| Case | Setup | Evidence |
|---|---|---|
| Capability gate | Open `QDestination` | AroundCity renders and `apiVersion=3` passes |
| Map ready | Cold launch | Tiles and bubbles render before the JS timeout |
| Bubble interaction | Trigger product bubble path | Selected state and detail sheet update |
| Blank map click | Trigger `onClickedMapBlank:` | Selection clears and list restores |
| Center focus | Select POI | Target remains inside visible map area |
| Reset | Return from detail/reset | Full marker bounds fit again |
| Location success | Authorized device | Authorized state plus coordinates |
| Location denied | Denied or injected denial | False update followed by permission error |

### q-design-example

| Case | Setup | Evidence |
|---|---|---|
| Bubble event | Create one bubble and trigger native click | Child count increments; map-level legacy count remains zero |
| Bubble payload | Same click | No legacy business ID payload |
| Blank map event | Trigger native blank click | Map count increments; latitude and longitude present |
| Invalid bubble | `latitude/longitude=999` | No visible bubble |
| Anchor and zIndex | Out-of-range values | Values clamp without crash |
| Animate camera | `animateToRegion(..., 13, true)` | One final `animateToRegion` event |
| Center camera | `centerTo` with unequal insets | One final `centerTo` event; target moves toward visible center |
| Fit | Fit one or more bubbles | Correct final zoom and fit/reset reason |
| Route | Two valid points, one invalid point, invalid color | Invalid point skipped; fallback color renders |
| Boundary query | Query Haidian | Polylines returned and drawn |
| Boundary lock | Lock Haidian | Camera fits district and movement is constrained |
| Boundary unlock | Unlock after delay | Boundary remains and movement constraint is removed |
| Lifecycle | Remove and reinsert host view | Bubble remains; `onMapReady` count stays one |
| Ready timeout | Suppress `onMapReady` | One map-ready timeout error; no duplicate |
| Location success | Authorized | Authorized update |
| Location denied | Injected denial | False update then permission error |
| Location timeout | Suppress delivery | Timeout error after the configured interval |

## Camera Event Assertions

Capture the full reason sequence, not only the last value:

- `gesture`
- `fit`
- `reset`
- `centerTo`
- `animateToRegion`
- `userLocation`

A single programmatic command should produce one final event with that reason. Repeated `gesture` values after a command indicate missing debounce or an early reason reset.

## Map-Specific Native Lessons

### Map-ready event may arrive before the RN prop is attached

The native map can finish loading before React mounts `onMapReady`. Cache the load-finished state and emit once when the prop setter is attached, otherwise JS waits for its timeout and reports a false map failure.

### Ready timeout should not depend on callback identity

An inline callback can change identity on every render and reset the timeout. Store the latest handler in a ref and depend only on whether a handler exists.

### Test the timeout in an isolated harness

A large demo page can mount multiple maps. If one map emits ready and another owns the error callback, the evidence is ambiguous. Render one map instance that only owns the timeout path.

### Camera change callbacks can fire repeatedly

Debounce the final `regionDidChangeAnimated` event and preserve the programmatic reason until the debounce fires. Otherwise a single `centerTo` becomes several `gesture` events.

### Initial zoom limits may be zero

SDK map instances can expose `minZoomLevel` and `maxZoomLevel` as zero before initial configuration. Clamp to valid defaults before `centerTo`, fit, or padding compensation.

### Fit can fail silently with invalid zoom limits

If fit captures zero-valued limits, it may compute no useful camera. Use valid fallback limits during initialization and fit.

### Bubble event propagation can reach a stale parent handler

Remove the map-level legacy marker event from the public contract. Keep the child bubble event payload-free if that is the established contract. Verify parent and child handler counts independently.

### SDK callback names must match headers

For Baidu Map iOS, blank-map click is `mapView:onClickedMapBlank:`. A similarly named or guessed selector can compile but never fire. Always inspect the SDK header before instrumenting the RN layer.

### Bubble tap has multiple native paths

`mapView:clickAnnotationView:` and `mapView:didSelectAnnotationView:` are different callbacks. For RN-controlled selected visuals, prefer RN state rendering over relying on SDK `setSelected:` animation.

### RN content can be stretched wider than its visual box

Both platforms can stretch a bubble content view to the host width. Measure the visible content bounds rather than using the raw root bounds.

Android:

- Measure content bounds.
- Build a bitmap at that size.
- Translate the canvas by the content origin.
- Recompute anchor against the clipped content box.

iOS:

- Find the visible content rect inside the stretched root.
- Clip or frame the content view using that rect.
- Compute `centerOffset` from the content size and anchor.

Log the complete evidence:

```text
rawBounds
contentBounds
annotationBounds
anchor
centerOffset
```

If content bounds are much narrower than raw bounds, clipping is mandatory.

### iOS annotation autoresizing can create a layout loop

Do not retain `UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight` after adding a content view to an annotation. A bounds KVO update can repeatedly stretch the content until it grows far beyond the screen.

Add reentrancy protection around frame updates and synchronize the content, marker container, and annotation frames explicitly.

### Do not add native scale animation on selected bubbles

RN repaint should control selected size and style. Native scaling can move the visual bubble away from its anchor even when the geographic coordinate is correct.

### Fit padding must use visual bounds, not the stretched root

For anchor `(ax, ay)` and content size `(w, h)`:

```text
top = ay * h
bottom = (1 - ay) * h
left = ax * w
right = (1 - ax) * w
```

Take the per-edge maximum across bubbles and add it to base viewport padding. Keep the geographic drag boundary based on coordinates only.

The map view can have a negative offset relative to the host window. For top padding, calculate the tab-bar bottom edge in window coordinates minus the map top edge in window coordinates. Use `max(existingFallback, measuredValue)` when Android has already accepted a larger fallback.

### Invalid marker bounds can collapse fit

During React selected-state transitions, old and new branches can momentarily unmount. Do not fall back to the stretched full-width root. Return no bounds for the transient marker, skip it, and fit again after layout.

Add a minimum usable viewport so left and right insets cannot reduce the map width to a few points.

### Camera centering and bubble anchor are independent

If `centerTo` logs show the geographic target is centered but the bubble appears offset, inspect bitmap/content bounds and anchor. Do not keep changing camera logic.

### Programmatic camera commands must respect fit limits

`fitToMarkers` establishes zoom bounds. `centerTo` should clamp the requested zoom to those bounds. Log:

```text
requestedZoom
focusZoom
zoomRange
final camera zoom
```

### Explicit commands can conflict with center constraints

Padding compensation and center-boundary constraints can move the target away from the intended visual center. Acceptance should inspect the target’s final screen coordinates, not only whether `setCenterCoordinate` was called.

### Marker visibility and display priority need lifecycle synchronization

When a marker is created before its `visible` or priority state is applied, update the already-created annotation/overlay as well as the data object. On iOS, map display priority and hidden state can otherwise remain stale even though the RN prop changed.

### Fit needs a second pass after selection transitions

When returning from detail or switching selected state, the first layout may contain incomplete marker bounds. Re-fit after the next layout or force-update when necessary.

### Image failure must render an explicit placeholder

An image `onError` callback that only calls `forceUpdate` can leave a blank box. Enter a failed state and render a deterministic placeholder on both platforms.

## Event Contract Fixes From This Case

- Remove public map-level `onMarkerPress`; keep the bubble-level callback.
- If a callback contract says payload-free, verify that no legacy `markerId` or business payload remains.
- `onMapPress` should represent blank-map clicks only. Bubble and blank-map events must be mutually exclusive.
- Extract event payloads synchronously because RN synthetic events are pooled.
- Verify one ready event per instance and no re-emission after reattach.

## Final Cleanup For This Case

```bash
rg -n 'SIDU_VERIFY|verificationAction|mapTestAction|cameraEvents|locationEvents' <changed-repos>
git diff --check
```

Then rebuild the signed app, reinstall, and enter aroundCity once more. Temporary map test panels and environment actions may exist only in verification builds.
