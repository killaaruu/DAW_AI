# ADR: FL Studio command transport boundary

Status: provisional decision
Date: 2026-07-25
Scope: DAW_AI's optional, user-installed FL Studio integration

## Context

The official FL Studio surfaces expose useful local scripting hooks, but they
do not establish a general-purpose DAW_AI network API. The embedded scripting
runtime, version-specific callbacks, and target-selection behavior must be
verified on a real FL Studio installation before we claim a live bridge.

The transport must therefore be bounded, local, auditable, and safe when the
target disappears mid-operation. It must not accept arbitrary Python or
silently mutate a user's project.

## Options considered

| Option | Strength | Blocking risk |
| --- | --- | --- |
| Loopback TCP/Unix socket | Low latency and request/response semantics | Embedded runtime support, port ownership, authentication and lifecycle are unverified |
| MIDI/SysEx | Uses an official controller-oriented surface and works across process boundaries | Small payloads, device routing/setup, acknowledgement and escaping are constrained |
| File drop | No listening port, easy audit/backup, works with a user script polling a folder | Polling latency, atomicity and stale-command handling need a tested protocol |

## Decision

For the first live prototype, keep MIDI export/import as the reliable fallback
and prototype either MIDI/SysEx or the bounded file-drop command envelope in
`daw_mcp.backends.flstudio.filedrop`. The choice between those two remains a
live-test decision. Do not implement or advertise
TCP/Unix IPC until a disposable-project test proves that the target FL Studio
version can host and safely lifecycle that transport.

The file-drop module is framing only: it writes one approved command to a
same-directory temporary file and atomically renames it, refuses overwrites,
and maps a missing acknowledgement to `unknown`. The optional fixed health
controller is the only current consumer; it polls that fixed directory from
FL Studio's `OnIdle` callback and accepts `health` only.

The current controller protocol is deliberately health-only. Every future
mutation must use a versioned command, bounded payload, operation id, explicit
approval, target identity, and an acknowledgement with `applied`, `rejected`,
or `unknown` status. A timeout is never interpreted as success.

## Acceptance criteria for choosing a live transport

1. A user-installed script can receive one health request and return a bounded
   status response without network exposure.
2. Duplicate operation ids are detected and do not apply twice.
3. Interrupted writes/reads produce `unknown` rather than a false success.
4. The adapter targets a disposable project and records FL Studio version,
   edition, OS, script version, and transport used.
5. The ordinary CI suite remains offline; live tests are explicit opt-in only.

Until these criteria are logged, `Capability.LOCAL_IPC` stays unverified and
the product must present MIDI export/import or manual Piano Roll script use as
the fallback.
