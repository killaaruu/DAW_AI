# FL Studio: legal and technical integration research

Checked: 2026-07-25

This is product/engineering research, not legal advice. Image-Line's current
Terms of Use and any third-party plugin/sample licenses remain controlling.

## Executive conclusion

FL Studio is a viable secondary backend for DAW_AI if we use the user's own
locally installed and licensed FL Studio, install a user script with explicit
consent, and keep project/audio data local by default. The strongest path is a
small in-process FL Studio adapter:

1. DAW_AI generates an operation preview and a command payload.
2. A user-installed FL Studio MIDI/controller script receives the command via a
   local bridge or a deliberately constrained MIDI/loopback protocol.
3. The script calls Image-Line's documented Python modules.
4. FL Studio performs the mutation and reports a compact status/result.

For v1, the safe baseline should be MIDI import/export plus a Piano Roll script.
The live bridge should be prototyped behind a capability flag until the exact
FL Studio build, embedded Python behavior, IPC transport, undo semantics, and
failure recovery are tested on a disposable project.

## Verified official capabilities

### MIDI Controller Scripting (Python)

Image-Line documents event-driven Python scripts installed in the user's FL
Studio data directory. The documented modules include `playlist`, `channels`,
`mixer`, `patterns`, `arrangement`, `ui`, `transport`, `device`, `plugins`,
`general`, and `launchMapPages`. The API includes callbacks for project load,
refresh, idle, dirty mixer/channel state, and transport/controller events.

The documented plugin surface includes plugin discovery/name/parameter count,
parameter names and normalized values, parameter writes, value strings, preset
navigation, and plugin position lookup. The transport surface includes play,
stop, record, save, pattern/channel/track/tempo navigation and common UI
commands. This is enough to build a useful control adapter, but not evidence of
a stable, general-purpose external automation API.

Official reference:
https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/midi_scripting.htm

### Piano Roll Scripting API

Image-Line documents `.pyscript` files that run from the Piano Roll Scripts
menu. The API can create, modify, and delete notes and markers, with fields for
pitch, time, length, velocity, pan, release, pitch offset, slide, portamento,
mute, selection and related note data. It also supports script-generated
dialogs. This is the cleanest official route for DAW_AI composition operations
that target the currently open Piano Roll.

Official reference:
https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm

### FL Studio Remote scripting

FL Studio Remote can trigger custom `.pyscript` functions, with parameters and
CC-derived values. It is useful as a user-facing macro/control surface and as a
reference implementation for small script commands, but it is not by itself an
external DAW_AI protocol.

Official reference:
https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fl_studio_remote_scripting_api.htm

### MIDI interchange

FL Studio officially imports `.mid` files from the File menu, Piano Roll,
Channel Rack, Browser, or desktop. Import can create one channel per track,
route new channels to mixer tracks, import time signatures, and load note data.
CC automation may need a separate Event Editor import. This gives DAW_AI a
robust, transparent fallback even when live scripting is unavailable.

Official reference:
https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/automation_midiimport.htm

## Unofficial/offline project-file tooling

PyFLP is an unofficial GPLv3 Python parser/editor for `.flp` and preset files.
Its current documentation lists project settings, arrangements, channels,
patterns/notes, mixer, automation and selected native/VST features, and advises
backing up and opening the modified project in FL Studio to verify it. FLP is
not an official public interchange format, and feature coverage/version
compatibility must be treated as best-effort.

References:

- https://pyflp.readthedocs.io/en/latest/
- https://pyflp.readthedocs.io/en/latest/reference/project.html
- Official FLP overview: https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fformats_open_flp.htm

Recommended use: read-only project inspection, metadata/sample-path reports,
and carefully scoped offline transformations on a copied project. Do not make
raw FLP byte editing or PyFLP save the foundation of live production changes.

## Proposed DAW_AI capability matrix

| Capability | Technical route | Recommendation |
|---|---|---|
| Compose drums/bass/melody | DAW_AI IR -> MIDI export/import; later Piano Roll script | Ship MIDI fallback now; live script prototype next |
| Edit notes in current Piano Roll | Official Piano Roll Scripting API | Prototype and then ship with explicit target/preview |
| Rename/mute/select channels/tracks | MIDI Controller Script API | Ship after live smoke tests |
| Transport, tempo, save | MIDI Controller Script API | Ship after safety/undo tests |
| Read/write mixer and plugin parameters | `mixer`/`plugins` API | Prototype; plugin-specific behavior must be surfaced |
| Plugin inventory and semantic controls | Script-side enumeration + adapter profiles | Later; never assume VST parameter semantics |
| Full FX-chain state snapshots | No verified official equivalent | Reject for v1; retain REAPER-only feature |
| Render/export | Possible via UI/controller commands, not yet verified as a reliable headless API | Manual export first; automate only after tests |
| Full project creation from outside FL | MIDI import or PyFLP copy/template | Use templates + MIDI; avoid general FLP synthesis |
| Mobile/control surface | FL Studio Remote scripts | Optional companion, not core bridge |

## Recommended architecture

Keep the existing DAW-agnostic command/IR layer. Add an `FLStudioBackend` with
explicit capability discovery rather than pretending parity with REAPER.

Suggested phases:

1. **Offline contract:** export standard MIDI and optionally generate a report
   of the intended channels/notes. The user imports it into FL Studio.
2. **Piano Roll adapter:** ship a `.pyscript` that applies a signed, bounded
   operation to the currently selected Piano Roll. Require a visible preview,
   target confirmation, operation id, and an undo/rollback instruction.
3. **Controller adapter:** add a user-installed MIDI/controller script for
   transport, channel, playlist, mixer and plugin actions. Start with read-only
   health/status and a small mutation set.
4. **Local IPC:** test localhost command transport from DAW_AI to the script.
   If embedded Python networking is not stable across supported FL versions,
   use MIDI/SysEx or file-drop commands with sequence numbers and acknowledgements.
5. **Template workflow:** create a project from a user-provided FLP template,
   import generated MIDI, and let the user save a new copy in FL Studio.

The script should never accept arbitrary Python from the model. Use a small
allowlisted command schema, validate ranges, include a nonce/operation id, and
return `accepted`, `applied`, `rejected`, or `unknown` rather than claiming
success after a transport timeout.

## Legal/product boundaries

Image-Line's Terms of Use grant a personal, limited, non-exclusive,
non-transferable, non-rentable license to use the software personally on one or
more computers. They prohibit duplication, renting/leasing, alteration,
reverse-engineering, decompilation, derivative works, making the product
available through a service bureau/application-service-provider-like business,
redistributing licenses/keys/accounts, and unauthorized copies.

Product implications:

- Do not bundle, patch, crack, rehost, or remotely operate a copy of FL Studio
  as a DAW service for third parties.
- Do not ask users for Image-Line passwords, unlock keys, or account tokens.
- Do not distribute FL Studio binaries, factory content, demo songs, presets,
  or sample packs with DAW_AI.
- A local tool that sends commands to the user's own running licensed FL Studio
  is materially lower risk, but the Terms do not expressly grant a third-party
  automation product a blanket endorsement. For a commercial release, obtain
  written clarification from Image-Line about distributing a companion script
  and local IPC integration.
- Academic/trial licenses have additional non-commercial restrictions. The UI
  must not imply that a trial/academic FL Studio license is suitable for paid
  output.
- Image-Line's content terms require significant transformation and prohibit
  isolated redistribution/resale of unmodified Digital Content, and demo songs
  have stricter restrictions. DAW_AI should track user provenance/rights and
  never train on or redistribute FL Studio factory/FL Cloud content.
- User audio, projects, plugin state, and samples remain local by default. If
  an external model is used, require an explicit action, disclose exactly what
  leaves the machine, and avoid sending private audio/project files unless the
  user has rights and has consented.
- VST/AU/third-party plugin licenses are separate. Never copy plugin binaries,
  presets, sample libraries, or opaque state blobs between users or machines.

The Terms of Use are the controlling text and should be rechecked before
release:
https://www.image-line.com/image-line-software-eula/

## Risks and failure modes

- FL Studio's scripting API is versioned by Image-Line and exposed as a
  controller scripting surface; functions can be added, changed, or behave
  differently by edition/version/platform.
- The API often addresses selected/current objects. A stale selected Piano Roll
  or channel can make a valid command mutate the wrong target.
- Script execution is event-driven and may be unsuitable for large batches or
  blocking network calls. Use short bounded operations and acknowledgements.
- MIDI transport has limited payload/typing and may reorder or lose commands;
  SysEx/file-drop protocols require framing, sequence ids and retries.
- Plugin parameter indexes and names are not semantic contracts. Maintain
  per-plugin adapters and expose uncertain controls as best-effort.
- FLP projects do not necessarily contain referenced samples; zipped project
  files are a separate packaging workflow. Missing samples and version drift
  must be reported rather than silently repaired.
- Save/render and plugin loading can be destructive or expensive. Require
  approval, write new copies, and use disposable projects in tests.

## Decision

**Ship now:** FL Studio as an offline MIDI/template target, plus project
inspection/read-only reporting.

**Prototype next:** official Piano Roll script adapter and a narrow controller
script adapter for transport/channel/playlist operations.

**Ship later:** mixer/plugin parameter control after versioned live tests;
local IPC after proving embedded-script reliability.

**Reject for current scope:** FL Studio cloud/service execution, bundling or
rehosting FL Studio, arbitrary `.flp` byte hacking, bypassing activation, and
full opaque plugin-chain snapshot parity with REAPER.

## Sources checked

- Image-Line MIDI Scripting API: https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/midi_scripting.htm
- Image-Line Piano Roll Scripting API: https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm
- Image-Line FL Studio Remote scripting: https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fl_studio_remote_scripting_api.htm
- Image-Line MIDI import: https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/automation_midiimport.htm
- Image-Line Terms of Use: https://www.image-line.com/image-line-software-eula/
- PyFLP documentation: https://pyflp.readthedocs.io/en/latest/
