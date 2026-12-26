# Reliable Physical-Device Session

Use `scripts/ios_session.py` for multi-step verification. Keep
`wda_preflight.sh`, `ios_wda.sh`, and `ios_device.sh` as low-level adapters.
The session controller must not weaken the mandatory WDA or Target App gates.

## Why A Session Layer Exists

The failure is usually not a product assertion failure. One of four layers
breaks before or during a case:

1. USB, pairing, CoreDevice DDI, or tunnel.
2. Pinned WDA runner signing, installation, or startup.
3. WDA transport or UI session.
4. Target app, bundle, display, Metro, or runtime provenance.

The controller keeps these layers separate, gives every run its own state, and
records a result that does not mix infrastructure failure with product failure.

## Commands

Prepare a session and run the built-in UI canary:

```bash
python3 scripts/ios_session.py prepare \
  --device '<udid>' \
  --bundle-id '<bundle-id>'
```

If `--bundle-id` is omitted, the Target App Gate requires exactly one installed
app whose visible name is `去哪儿旅行`. Multiple matches or no match produce
`TARGET_APP_NOT_FOUND`; do not install or substitute another app.

Add a project-specific runtime proof when code freshness matters:

```bash
python3 scripts/ios_session.py prepare \
  --device '<udid>' \
  --bundle-id '<bundle-id>' \
  --runtime-check-command 'node tools/verify_device_bundle.mjs'
```

Run one case. The command receives `IOS_DEVICE_UDID`, `IOS_BUNDLE_ID`,
`IOS_SESSION_ID`, `WDA_URL`, and `WDA_SESSION_FILE`:

```bash
python3 scripts/ios_session.py run \
  --session-id '<session-id>' \
  --case-id 'tap-confirm' \
  -- scripts/run_one_case.sh
```

Rebuild WDA at a safe boundary:

```bash
python3 scripts/ios_session.py recover \
  --session-id '<session-id>' \
  --reason manual
```

Always clean up:

```bash
python3 scripts/ios_session.py cleanup --session-id '<session-id>'
```

Inspect one session or aggregate metrics:

```bash
python3 scripts/ios_session.py status --session-id '<session-id>'
python3 scripts/ios_session.py list
python3 scripts/ios_session.py summary
```

## Session State

Default state root:

```text
${TMPDIR:-/tmp}/ios-device-verify/
```

Each session has an isolated directory:

```text
sessions/<session-id>/
  session.json
  result.json
  events.jsonl
  wda.env
  wda.session
  canary-source.json
  <case>.stdout.log
  <case>.stderr.log
```

The device lock prevents concurrent sessions on one UDID. The local WDA port is
allocated dynamically, so different devices do not share port 8100. A short
global control lock serializes only WDA installation/startup and stop against
the shared DerivedData path; cases on different devices can still run
concurrently.

State progression:

```text
CREATED -> RUNNER/CONTROL/RUNTIME READY -> READY
READY -> RUNNING -> READY
any active state -> RECOVERING -> READY | BLOCKED_INFRA
READY | BLOCKED_INFRA -> CLEANED
cleanup failure -> CLEANUP_INCOMPLETE (device lock remains)
```

## Exit Codes And Results

`ios_session.py run` returns:

| Exit | Case result | Meaning |
|---|---|---|
| `0` | `PASS` | Case completed and assertions passed |
| `1` | `FAIL_PRODUCT` | Case ran with a healthy WDA session and failed |
| `2` | `BLOCKED_INFRA` | A device, runner, control, or runtime gate failed |
| `3` | `INCONCLUSIVE` | Infrastructure failed during the case; WDA was rebuilt |

Do not rerun a state-changing case automatically after `INCONCLUSIVE`. Rebuild
the session and resume from the next unexecuted case unless the case has an
explicit idempotent reset.

## Bounded Recovery

The controller permits only bounded recovery:

- One pinned-WDA restart for `transport`, `runner`, or `ready` failures.
- One CoreDeviceService recovery when all USB probes pass but DDI/tunnel fail,
  and no other session is active.
- One WDA session recreation after a stale session.
- One app relaunch and foreground verification after an app mismatch.
- Proactive WDA recycle at a case boundary after 20 cases or 20 minutes.

No retry is allowed for a missing USB data path, device Trust denial, Xcode
account failure, or a provisioning profile that does not contain the device.
Those states require a human action and must remain `BLOCKED_INFRA`.

If infrastructure fails during a case, the current case becomes
`INCONCLUSIVE`. The controller may rebuild WDA for the next case but must not
blindly replay the current one.

## Required Project Proof

The built-in canary proves that the target app is foregrounded and WDA can
query the window and UI tree. It does not prove that a changed RN bundle or
native binary is running.

For changed code, pass `--runtime-check-command`. The command must exit zero
only after proving the expected installed binary or device-loaded bundle,
including the current Metro URL and a bundle hash or code marker when
applicable. A successful launch alone is not proof.

## Completion Evidence

Before reporting completion, preserve:

- `session.json` and `result.json`.
- WDA runner log, relay log, and pinned runner hashes.
- The canary UI source.
- Each case's stdout/stderr logs and required screenshots/UI trees.
- Recovery attempts and the final classification.

Run `cleanup` even after product failure. A skipped cleanup can leave WDA,
relay processes, a session cache, or a device lock behind.
