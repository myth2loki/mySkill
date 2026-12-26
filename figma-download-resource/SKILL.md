---
name: figma-download-resource
description: Download selected Figma nodes as 3x PNG resources without REST or MCP quotas. Node discovery and validation always go through figma-kiwi, never Figma MCP or REST. Use when reading a Figma layout identifies icons or images to implement, especially in Qunar projects.
---

# Figma Download Resource

Download one Figma node as PNG assets by combining `figma-kiwi` node discovery with the Figma web Export panel. This does not consume Figma REST or MCP asset quotas.

## Read Channel

Whenever a Figma URL is involved, node discovery and validation go through `figma-kiwi` only. Do not use Figma MCP (`get_design_context` / `get_metadata` / `get_screenshot`) or Figma REST to locate or verify the node. The Chrome Export panel is used for the export action itself, not as a design-data source. Use `figma-kiwi` directly for structure-only reading; this skill only adds the 3x PNG export on top.

## Use This Skill When

- A selected Figma node or icon must be exported as actual PNG files.
- The required output is a `3x` PNG raster asset.
- The node must be identified and verified before download.
- Reading a Figma layout reveals an icon or image that will be used in code.

Do not use this skill for reading design structure alone; use `figma-kiwi`. Do not use it for SVG or PDF export unless the script is extended and tested for that format.

## Required Environment

- Chrome is running with remote debugging enabled and is logged into Figma with access to the file.
- On macOS, the `figma-kiwi` preflight automatically clicks Chrome's native
  remote-debugging consent dialog when ChatGPT/Codex has Accessibility permission.
  The helper verifies that the dialog disappears and retries both the click and
  CDP connection on transient failures.
- Node.js `v22.15+` is available.
- `browser-use` is installed and can attach to the existing Chrome instance.

The script auto-detects the known local Node and `browser-use` locations. Override them with `FIGMA_NODE_BIN` or `BROWSER_USE_BIN` when needed.

On the current macOS environment the executable is
`/opt/homebrew/bin/browser-use`, which may not be in `PATH`. The installed harness can
use Python stdin mode rather than the generic `browser-use connect/state` subcommands.
For this workflow, run the bundled `figma_export_runtime.py` through the harness; do not
block on CLI commands that are absent from this harness version.

## Workflow

Run the entry script with a Figma node URL or file URL plus `--node`. Prefer passing the local output directory as a new, non-existing resource package:

```bash
bash "$HOME/.codex/skills/figma-download-resource/scripts/download-figma-resource.sh" \
  "https://www.figma.com/design/<fileKey>/<name>?node-id=823-8718" \
  --out ./figma/assets/aroundcity-stay-sparkle \
  --name icon-stay-sparkle
```

The script will:

1. Read and validate the selected node with `figma-kiwi`; its macOS consent helper
   presses the exact “允许 / Allow” button, confirms the dialog is gone, and retries
   transient CDP connection failures.
2. Open the node in the existing Chrome session while a second consent helper runs
   concurrently for the `browser-use` CDP connection.
3. Remove stale export rows, add one PNG export row, and set the scale to `3x`.
4. Extract the PNG from the Figma ZIP regardless of the ZIP's filename encoding.
5. Write `png/<name>@3x.png` and generate `manifest.json`.
6. Verify PNG signatures, pixel dimensions, and SHA-256 hashes.

## Actual Export Mechanism

The PNG is not produced by a REST image endpoint. After node validation, the script
uses `browser-use` against the existing Chrome session and performs the same actions
as a user:

1. Open the selected Figma node.
2. Click `Add export settings`.
3. Keep the format as PNG.
4. Set the export scale.
5. Click `Export`.
6. Intercept the downloaded ZIP and extract the PNG.

When diagnosing a failure, distinguish these two stages:

- `figma-kiwi` validation failed: Chrome UI export has not started yet.
- Chrome opened the node but the Export panel/button failed: this is a browser
  automation issue.

Do not describe a failed Kiwi step as “the Figma export failed”; they are different
stages.

## Viewer-Only / `JOIN_START` Fallback

On some files, Figma opens normally in Chrome and the target node is
visible/selectable, but `figma-kiwi` receives hundreds of multiplayer frames and
decodes only `JOIN_START`, with no complete scene graph. The preferred policy is to
retry immediately for up to 5 attempts rather than spending time investigating
permissions, tabs, or cache behavior between attempts.

Run each attempt as a separate command and report user-visible progress after every
result:

```text
第 2/5 次：198 帧、2 个 WebSocket、仅 JOIN_START，未拿到场景，立即重试
```

On success, report the message types, target node count, downloaded PNG dimensions,
and output path. Only after 5 failed attempts should you inspect a provided full
scene and use the fallback below.

Before using the fallback:

1. Open the node in Chrome and confirm its title, dimensions, selection, and Export
   panel.
2. Confirm an existing full `scenegraph.json` contains exactly the requested node and
   that the node is visible.
3. Treat the existing scene as structural evidence only. The current Chrome node and
   current exported PNG remain the visual/resource source of truth.
4. Only reuse a scene captured from the same `fileKey` and `node-id`, and state in the
   report that it is a reused capture. A scene from another file, another node, or an
   unverified older revision must not stand in for current design facts; report
   `EXTRACTION_BLOCKED` instead.

Then run:

```bash
bash "$HOME/.codex/skills/figma-download-resource/scripts/download-figma-resource.sh" \
  "<figma-node-url>" \
  --node <node-id> \
  --scene /path/to/full/scenegraph.json \
  --out ./figma/assets/<resource-package> \
  --name <resource-name>
```

`--scene` skips only the live Kiwi capture. The script still validates that the node
exists and is visible, and still downloads the PNG through the real Chrome Export UI.

## Export Geometry

Do not assume `3x PNG dimensions == exported frame size × 3`. Figma can include child
layers that overflow the selected frame. In that case the PNG is larger than the frame,
and the image may also contain transparent padding.

After export, check both:

- PNG dimensions from the file itself.
- Alpha bounding box when the image has transparency.

Example: an `18×18` frame exported to `63×63` because its image child extended to about
`20.917pt`. The alpha bbox was `55×47px`, so blindly rendering at `18×18` would shrink
the visible icon.

## Qunar / QRN Handoff

- Export only the exact Figma node that will be implemented.
- After export, immediately use `$qunar-cdn-upload` for every PNG that will appear in the app.
- Use the returned `https://s.qunarzz.com/...` URL in code; do not commit the local PNG or add it to the bundle unless the user explicitly requests offline assets.
- If Figma returns a direct `.png` instead of a ZIP, the bundled finalizer supports both formats.
- Re-download the uploaded CDN URL and compare its SHA-256 with the exported PNG.

Tell the user the final path and actual pixel dimensions. Figma rounds fractional vector sizes to whole pixels, so a `12.60 x 11.15` node can export as `38 x 34` at 3x.

## Safety And Failure Handling

- Do not overwrite an existing resource package. The script fails when the output directory already exists; pass `--force` only when the user explicitly wants replacement.
- The script closes only the Figma tab it created and restores Chrome's download behavior when finished.
- If node validation fails, stop. Do not export a guessed layer.
- If export permission is unavailable, report that the current Figma account/file role cannot export.
- If the Figma Export UI changes, use `browser-use` to inspect the current accessible labels and update `scripts/figma_export_runtime.py` rather than weakening node or download verification.
