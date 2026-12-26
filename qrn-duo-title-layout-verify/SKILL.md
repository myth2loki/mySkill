---
name: qrn-duo-title-layout-verify
description: Verify QRN, React Native, and foldable Duo page title spacing with a physical target device preferred, real-route measurements, screenshots, and reproducible layout probes. Use for safe-area title margins, 20pt horizontal spacing, broken page routes, or quantitative title regression testing.
---

# QRN Duo Title Layout Verify

Use this skill when a QRN/React Native page title must be verified against foldable-device safe areas or a fixed horizontal inset such as 20pt.

The goal is not merely to inspect style code. Produce actual rendered-page evidence, or clearly downgrade the conclusion when the route cannot render.

## Device Priority

When a usable physical target device is available, use the physical device for runtime layout measurement and screenshots. Do not choose a simulator or emulator merely because it is already booted or easier to automate.

- If physical-device automation is not ready, set up the required iOS WDA or Android `adb` path first.
- Use a simulator or emulator only when the user explicitly requests it, no usable physical device is available, the task specifically targets simulated foldable behavior, or the physical path is impossible and the user accepts that limitation.
- State the exception and label the evidence as simulator/emulator evidence.

## Mandatory Order

1. Check whether the page is registered and whether the route name is correct.
2. If a red screen says `"<name>" has not been registered`, inspect exports and Router registration before debugging bundle, styles, or native code.
3. For QRN pages that exist but are missing from the Router, check whether the class lacks a default export.
4. Only after confirming the route exists, investigate runtime errors and layout measurements.

## Local QRN Server

A project path containing Chinese characters or spaces can break Metro/QRN with:

```text
TypeError [ERR_INVALID_CHAR]: Invalid character in header content ["X-React-Native-Project-Root"]
```

Use a real ASCII copy, not only a symlink, because Metro may resolve the symlink back to the original path. Keep dependencies available from the ASCII path, run the QRN server, and require:

```text
packager-status:running
```

before reloading the app.

The actual QRN debug port is whatever the host Debug VC is configured to use. Do not assume `8081`.

## Real-Page Measurement

Measure actual rendered nodes with `measureInWindow` against the content safe area:

```text
leftGap  = probeStartX - safeAreaLeft
rightGap = safeAreaRight - (probeEndX + probeWidth)
```

Passing threshold is generally `expectedInset ± 1pt`.

Place zero-width probes at the actual title-content boundaries:

- Use a real content row with full width, horizontal inset, and `justifyContent: 'space-between'` for centered title bars.
- Do not place probes on the outer page root when padding exists on an inner row.
- Do not place zero-width probes directly in a centered column; they collapse into the middle and create false failures such as `191/191`.
- Do not place probes directly at an assumed 20pt coordinate; that is self-fulfilling and does not test the rendered layout.

For each final measurement, capture:

- measured `leftGap` and `rightGap`;
- a probe screenshot showing the values;
- a clean screenshot without debug overlays;
- the Duo state: `outer`, `innerPortrait`, or `innerLandscape`.

## Broken or Data-Failed Pages

- Render the real title bar before loading/error branches so the header remains measurable.
- If the full route cannot render, mount the production Header component with mocked props.
- Do not substitute a generic fake title bar; the same production component must be used.
- Label evidence as `ROUTE-VERIFIED`, `HEADER-VERIFIED`, or `UNVERIFIED`. Never present header-only evidence as full-page acceptance.

## Cleanup

Runtime probes, mock audit pages, and probe-only tests are verification tools. Remove them before final delivery unless the user explicitly asks to keep them. Preserve the production layout fixes discovered by the probes.

Read [references/verification-checklist.md](references/verification-checklist.md) for commands, failure patterns, and a reusable measurement checklist.
