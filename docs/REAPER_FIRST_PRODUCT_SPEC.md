# DAW_AI: REAPER-first product map

Status: working product/design specification  
Checked: 2026-07-25

This document deliberately defers Spotify, YouTube, Yandex Music and any
dedicated external player. The first product loop is local-first and
REAPER-first.

## Product promise

DAW_AI helps a producer move from intention to a safe, reviewable change in
the currently open REAPER project:

`inspect context -> describe intent -> preview proposal -> apply -> compare -> undo or save version`

The assistant is not the DAW replacement and must not silently mutate the
project. Every mutating operation needs a visible target, a short change
summary, an Apply action, and a reversible history entry.

## What the current REAPER layer can do

### Project and transport

- Read connection/health status, project tempo, time signature and tracks.
- Set project name, BPM and time signature.
- Play, stop and record through the transport layer.
- Render the whole project or a beat range to WAV/MP3.

### Tracks, MIDI and composition

- Add audio, MIDI and bus tracks.
- Read MIDI notes from a track, optionally by beat range.
- Write notes to a track and create the first MIDI item when needed.
- Generate chord progressions from tonic/mode/Roman numerals.
- Generate basslines from a progression.
- Generate genre drum patterns.
- Export standalone MIDI without a live REAPER connection.
- Write articulation events through keyswitch, CC/UACC and program change.
- Keep channel-per-note articulation visibly marked as unsupported for now.

### Plugins and sound design

- Scan and cache the installed plugin catalog.
- Suggest installed or REAPER-stock plugins for EQ, dynamics, reverb, delay,
  synth, sampler, drums and amp-sim roles.
- Load a plugin onto a track.
- Set plugin parameters by raw/normalized value or semantic target.
- Create basic parametric ReaEQ bands.
- Save and restore a single plugin snapshot.
- Save and restore a complete track FX-chain snapshot.
- Refuse or warn on snapshot restore when plugin identity/order does not
  match.

## What the first five designs must cover

Each concept is a complete desktop-first application shell, not just a chat
card. The concepts may differ in visual language, but they all contain the
same functional coverage.

1. **Launchpad** — recent projects, REAPER connection state, privacy mode,
   create/open project, recovery and recent versions.
2. **Session Workspace** — wide horizontal chat/composer, selected-track
   context, current proposal, transport strip, activity feed and Apply/Undo.
3. **Arrangement** — timeline-oriented view with tracks, MIDI clips, markers,
   loop range, selection context and pending AI changes.
4. **Track / FX Inspector** — selected track, plugin chain, parameters, EQ
   proposal, role-based plugin suggestions and A/B bypass.
5. **MIDI / Composition** — progression, bassline and drum-pattern builders,
   generated phrase preview, articulation map and write-to-track confirmation.
6. **Versions / Review** — change list, before/after, affected tracks,
   confidence, preview render, restore and named snapshots.
7. **Library** — local audio/MIDI, generated artifacts, prompts, plugin
   catalog, FX-chain snapshots and provenance.
8. **Settings / Diagnostics** — REAPER path and connection test, model
   provider/key status, local-vs-remote processing, data deletion, logs,
   audio/MIDI paths, hotkeys and reduced-transparency mode.

## AI action contract

Every assistant action should be rendered as an action card with:

- target: project, track, clip, MIDI range, plugin or chain;
- operation: inspect, create, modify, render or restore;
- exact proposed changes;
- source/context used;
- risk level and unsupported limitations;
- Preview, Apply, Edit and Reject controls;
- an automatic history entry after Apply.

Examples:

- “Make the kick less muddy” -> selected track + proposed ReaEQ bands ->
  preview -> apply -> A/B bypass -> version entry.
- “Give me a four-bar minor bassline” -> tonic/mode/style controls -> MIDI
  preview -> write to selected MIDI track -> undo.
- “Save this vocal chain as intimate-vocal” -> chain diff -> snapshot name ->
  save -> restore test later.

## Safety and connection states

The UI must distinguish:

- `Connected` — REAPER reachable and distant API enabled.
- `REAPER not running` — show executable/path hint and retry.
- `Distant API disabled` — show exact setup guidance.
- `Connected, no project context` — require the user to open a project.
- `Write pending approval` — no mutation has happened yet.
- `Applied` — show affected objects and Undo.
- `Partially supported` — show the unsupported field instead of silently
  dropping it.

Live tests must use a disposable REAPER project. The currently open project
is never an acceptable target for an automated smoke test.

## Deferred platform ideas

Keep these ideas for a later integration layer, without building them into the
REAPER-first MVP:

- Spotify: OAuth, reference cards, metadata, playlists and official links.
- YouTube: reference search, official embed, playlists and timestamp notes.
- Yandex Music: pending an official integration decision from the user.
- A future beautiful player: separate product surface with its own legal and
  playback constraints.

These platforms must not be treated as downloadable audio inputs to REAPER.
Full analysis remains available for user-owned local files.

## Recommended implementation order

1. Connection/health surface and read-only project context.
2. Wide Session Workspace with proposal cards and history.
3. Track + plugin inspection and reversible EQ/parameter proposals.
4. MIDI/composition builders with explicit write confirmation.
5. Snapshots, versions and restore flows.
6. Library and diagnostics.
7. Only after the local loop is reliable: external platform references.
