# daw-mcp

An MCP server that turns an AI agent into a music producer/songwriter working
inside a real DAW — compose (chords/progressions/basslines/drums), control
arbitrary VST/AU plugins semantically (EQ, synths, reverb, drum samplers),
snapshot/restore full plugin chains, and render — all from a chat.

Primary target: **REAPER** (near-total ReaScript coverage). **FL Studio** is a
secondary, local-first target: standard MIDI export/import is the reliable
fallback, and the new official Piano Roll/controller-script adapters are being
implemented behind explicit capability gates. Live FL Studio behavior is never
claimed without a versioned disposable-project smoke test. See
`docs/FL_STUDIO_IMPLEMENTATION_PLAN.md` and the integration research for the
legal and technical boundary.

Full architecture and phased build plan:
`/home/k1lla/.claude/plans/logical-crunching-minsky.md`

## Why one MCP server

MCP (Model Context Protocol) is a universal stdio connector. Registering
`daw-mcp` once makes its tools available to **Claude Code, Claude Desktop,
Codex CLI, and OpenCode** simultaneously — no per-agent integration needed.

## Setup

### 1. Install

**If your project directory lives on a slow/network-backed filesystem**
(notably: WSL's `/mnt/c/...` — see "Performance" below), put the venv
somewhere native instead of inside the project:

```bash
mkdir -p ~/.venvs && virtualenv ~/.venvs/daw-mcp   # or: python3 -m venv, if ensurepip is available
~/.venvs/daw-mcp/bin/pip install -e /path/to/DAW_AI
```

(`-e` keeps the project source where it is — only installed *dependencies*
need to live on fast storage.) Otherwise, a plain in-project venv is fine:

```bash
python3 -m venv .venv   # or: virtualenv .venv  (if ensurepip is unavailable)
.venv/bin/pip install -e .
```

### 2. REAPER: enable the distant API (required for `reapy`)

With REAPER running:

```bash
<path-to-venv>/bin/python -c "import reapy; reapy.configure_reaper()"
```

Restart REAPER once after this.

### 3. Register the MCP server with each agent

**Claude Code:**

```bash
claude mcp add daw -- <path-to-venv>/bin/python -m daw_mcp.server
```

**Claude Desktop** — add to its MCP config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "daw": {
      "command": "<path-to-venv>/bin/python",
      "args": ["-m", "daw_mcp.server"]
    }
  }
}
```

**Codex CLI** — add the same shape to `~/.codex/config.toml` (or
`.codex/config.toml` for a trusted project) under `[mcp_servers.daw]`.

**OpenCode** — add to its MCP server config using the same command/args.

**Optional: limit which tools load** by setting `DAW_MCP_PROFILE` in the
server's environment (e.g. `DAW_MCP_PROFILE=core,compose` for a
composition-only session — `claude mcp add daw --env DAW_MCP_PROFILE=core,compose -- ...`).
Unset or `full` registers everything (the default). See "Token economy"
below.

**FL Studio backend:** set `DAW_MCP_BACKEND=flstudio` in the MCP server
environment. This currently exposes the verified MIDI/Piano Roll foundation
and returns explicit unsupported errors for REAPER-only operations. Use
`backend_status` first, then preview with `prepare_flstudio_piano_roll_script`
or install the generated script with
`install_flstudio_piano_roll_script(..., approved=true)` after reviewing the
target and notes. FL Studio itself must be installed and licensed separately;
live script consumption is an explicit opt-in verification step.

### 4. Verify

Ask any connected agent to call the `ping` tool. Expect: `"pong from daw-mcp"`.

### 5. Once REAPER is actually installed: run the live smoke test

Every unit test in `tests/` runs against mocked reapy objects (no REAPER
needed), which is exactly why a handful of raw ReaScript calls in
`daw_mcp/backends/reaper/backend.py` are marked `VERIFY-ON-FIRST-LIVE-RUN`
in comments — assumptions about REAPER's own API that could only ever be
confirmed against the real thing. `tests/test_live_reaper.py` exercises all
of them in one pass — non-standard time signatures, note read/write,
articulation CC/Program-Change events, EQ + semantic param binary search,
the plugin catalog scan, and rendering — using only REAPER's own bundled
ReaEQ, so no purchased plugin is required:

```bash
DAW_MCP_LIVE=1 <path-to-venv>/bin/python -m pytest tests/test_live_reaper.py -v -s
```

Run this against a **scratch/throwaway project** — it adds tracks, notes,
and changes tempo/time signature, and doesn't undo any of it afterward.
Set `DAW_MCP_LIVE_PLUGIN=<a plugin you own>` (e.g. `Serum`,
`FabFilter Pro-Q 3`) to additionally check state-chunk snapshot/restore
and semantic param resolution against a real VST — REAPER's own stock FX
aren't VST/CLAP and may not expose the `vst_chunk` those checks need.

Once this passes, delete the corresponding `VERIFY-ON-FIRST-LIVE-RUN`
comments in `backend.py` and the plan doc — they're confirmed.

### 6. (Optional) Run the chat app instead of an external agent

```bash
<path-to-venv>/bin/pip install -e ".[chat]"
export ANTHROPIC_API_KEY=...   # or `ant auth login`
<path-to-venv>/bin/uvicorn chat_app.backend.server:app --reload
```

Open `http://localhost:8000`. See "Status" below (Phase 8) for what this
does and its current limitations.

### 7. (Optional) Run the real desktop app

`desktop/` wraps the same chat app in an actual native window (Tauri) —
play/stop/record and the project-status panel talk to REAPER directly,
bypassing the LLM/MCP path entirely; the chat itself still goes through the
agent. See the plan doc's Ф9 section for the full architecture.

```bash
<path-to-venv>/bin/pip install -e ".[chat,desktop]"   # adds pyinstaller
cd desktop
pyinstaller backend.spec --distpath src-tauri/binaries --noconfirm
cargo tauri dev   # needs Rust + Tauri's system deps — see plan doc Ф9
```

#### Cutting a real release (installer + auto-update)

Releases build automatically via `.github/workflows/release.yml` on any
`git push --tags` matching `v*` (Linux/Windows/macOS, including both Mac
architectures) — `tauri-action` builds the installer, signs the updater
artifact, and publishes a GitHub Release with the `latest.json` manifest
the app checks on startup.

One-time setup before the first tag push: add two **repository secrets**
(Settings → Secrets and variables → Actions) —

- `TAURI_SIGNING_PRIVATE_KEY` — contents of the updater keypair's private
  key file (generated once via `cargo tauri signer generate`, kept outside
  the repo — see the plan doc for exactly where this session's copy lives)
- `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` — its password

This signing key only proves *update integrity* (self-generated, free) —
it is **not** the same as a paid Apple Developer ($99/yr, needed for
macOS notarization) or Windows EV code-signing certificate (~$300+/yr).
Without those, installers show an "unknown publisher" warning on first
run — completely normal for an indie/personal app; add real certs later
only if that ever needs to change.

## Performance: keep the venv off `/mnt/c` under WSL

This project's own dev environment is WSL with the project at
`/mnt/c/Users/k1lla/Desktop/DAW_AI` — a Windows drive mounted via 9p/drvfs,
which is dramatically slower than native Linux storage for the many-small-
file access patterns of Python package imports. Confirmed directly:
importing `daw_mcp.server` with the venv on `/mnt/c` took **74-83 seconds**
(mostly pure I/O wait — `mcp`'s own dependency tree, e.g. pydantic/starlette,
is just a lot of files); the *identical* install on a native-filesystem venv
(`~/.venvs/daw-mcp`) takes **~4.5 seconds** — a 16-18x difference for the
exact same packages. That gap was large enough to make `claude mcp list`'s
connection health-check fail outright ("Failed to connect") even though the
server was never actually broken — it just hadn't finished importing yet.

Two fixes are already in the code regardless of where the venv lives (worth
keeping even on fast storage): `music21` (in `daw_mcp/compose/theory.py`,
~35s to import alone — it builds a large corpus metadata cache) and `reapy`
(which attempts an actual network connection to a running REAPER at import
time and waits out a real timeout, ~17s, if none is running) are both
imported **lazily**, inside only the specific tool functions that need them
— so `ping`, `compose_drums`, `export_midi`, and friends never pay either
cost. But on `/mnt/c` even the lazy, deferred imports were still too slow in
absolute terms — hence: **put the venv on native storage** (Setup step 1).

## Token economy

`daw-mcp` exposes a compact ~25 tool DSL (not a raw 600+ ReaScript dump),
lets you register only the tool profiles a session needs via
`DAW_MCP_PROFILE` (see Setup step 3), and returns compressed summaries
instead of full track/FX dumps. For terminal-heavy agent work alongside
this project, install [`rtk`](https://github.com/rtk-ai/rtk) (`rtk init -g`)
to cut bash-output tokens 60-90%.

## Status

**Phase 1** — a REAPER backend (`daw_mcp/backends/reaper/backend.py`) on top
of `reapy`, exposing `create_project`, `add_track`, `load_plugin`,
`set_plugin_param`, `write_notes`, `read_notes`, `set_eq`, `render` as MCP
tools alongside `ping`. Covered by mock-based unit tests
(`tests/test_reaper_backend.py`) since no REAPER install is available yet —
**live verification against a real REAPER instance is still pending** (see
the plan doc's "VERIFY-ON-FIRST-LIVE-RUN" notes for the handful of spots —
the render action ID, the tempo/time-signature marker call, and one raw
`TrackFX_GetNamedConfigParm` tuple-unpack — that need a live check before
being trusted).

Note: `reapy`'s distant API proxies the *entire* raw ReaScript API, not just
its pythonic wrappers — so no separate Lua/JSON-IPC bridge is needed or
maintained here.

**Phase 2** — Ядро A, the composition engine (`daw_mcp/compose/`): music
theory (`theory.py`, on `music21`) turns a key/mode/roman-numeral
progression into voice-led chords; `drums.py` resolves genre pattern roles
(house four-on-the-floor, trap half-time) via the GM drum map; `bassline.py`
derives a bass part from chord roots; `midi_export.py` (on `mido`) writes a
standalone `.mid` file (tempo maps, non-standard time signatures like 7/8).
New MCP tools: `compose_progression`, `compose_bassline`, `compose_drums`,
`list_drum_patterns`, `export_midi`. Fully covered by 17 tests running
against the real `music21`/`mido` installs (no DAW needed for this layer) —
these caught three real bugs during development (see the plan doc's "Ф2,
найдено при реализации"): `music21`'s own `bVI`/`bVII` in a minor key
double-flattens relative to the pop/EDM convention every producer actually
means, a chord-octave-targeting bug that silently no-op'd on exact-octave
shifts, and a voice-leading bug that let multiple voices collapse onto the
same note.

**Phase 3** — Ядро D, plugin inventory/knowledge (`daw_mcp/plugins/`):
`catalog.py` scans REAPER's installed plugins (`EnumInstalledFX`) and caches
the result to `data/plugin_catalog.json` (gitignored, machine-specific) so
the agent isn't re-scanning every conversation; `knowledge.py` holds a
curated DB of what well-known plugins (FabFilter, Valhalla, Serum, Kontakt,
Addictive Drums, Arturia, Neural DSP) are good for — category, tier, when to
use/avoid — plus a param-name-signature heuristic classifier for unlisted
plugins, and a selection function that picks the best installed match for a
musical role, falling back to REAPER's stock plugins, and **never proposing
something that isn't actually installed**. New MCP tools:
`refresh_plugin_catalog`, `list_installed_plugins`, `suggest_plugin_for_role`.
17 tests, offline except the (mocked) catalog scan. The exact
`EnumInstalledFX` return shape and REAPER's precise stock-reverb name
("ReaVerbate" vs "ReaVerb") are additional VERIFY-ON-FIRST-LIVE-RUN items
(see the plan doc) — the scan has a defensive iteration cap regardless, and
stock-name fallback tries candidates in order rather than asserting one.

**Phase 4** — Ядро B, unified plugin control (`daw_mcp/plugins/registry.py`,
`articulations.py`): a semantic-name synonym table ("cutoff" -> freq/fc/...,
"resonance" -> res/q, ...) resolves to a concrete param on any plugin
instance; `set_param_by_target_value` sets a param to an actual target unit
value (e.g. 1000 Hz) via binary search against the plugin's own
formatted-value readout — robust to unknown/nonlinear tapers without
needing to know the curve. Discovered mappings persist to
`data/plugin_profiles.json` so a plugin is only resolved once. New MCP
tools: `set_plugin_param_target`, `write_notes_with_articulation` (the
articulation/expression-map layer REAPER itself lacks). "keyswitch", "uacc"
(CC32), and "program_change" are all wired end-to-end — the latter two via
`daw_mcp.commands.ControlEvent` and a raw `MIDI_InsertCC` call, since
reapy has no `add_note`-equivalent wrapper for CC/PC (VERIFY-ON-FIRST-LIVE-
RUN). "channel" is the one remaining honest gap: it would need a per-note
MIDI channel that `NoteEvent` doesn't represent yet, left open rather than
faked.

Also in this phase: the "short keyword collides as a substring" bug (`q`
inside `freq`) turned up a *third* time (Ф1's ReaEQ band matching, Ф3's
param classifier, now Ядро B's own synonym resolution) — consolidated once
into `daw_mcp/plugins/paramnames.py`, shared by all three, with token-
boundary matching (not just exact-string) so compound names like
"Band 1 Q" still resolve correctly. 74 tests total, all offline except the
mocked catalog scan.

**Phase 5** — Ядро C, plugin/FX-chain state-chunk snapshots
(`daw_mcp/chains/store.py`): captures/restores a plugin's full opaque
internal state via REAPER's `vst_chunk` NamedConfigParm — the only way to
recall a loaded Kontakt library, a dialed-in Serum patch, or an Arturia
preset selection, none of which the VST preset API can reach. A snapshot
is always paired with plugin identity + platform and refuses to restore
onto a mismatched plugin (`can_restore`); whole-track chains restore
position-by-position onto already-loaded plugins. New MCP tools:
`save_plugin_snapshot`, `restore_plugin_snapshot`, `save_chain_snapshot`,
`restore_chain_snapshot`, `list_snapshots`, `delete_snapshot`. No new
"semantic overlay" mechanism was needed — Ядро B's `set_plugin_param_target`
already works on a freshly-restored plugin exactly as it would on any other
loaded instance, so restoring and semantically tweaking compose for free.
92 tests total (20 new), all passing in ~9s from the native venv.

**Phase 6** — token economy. Most of it was already in place by construction
(a ~25-tool DSL, not a raw ReaScript dump; compact summary returns, never
full track/FX state; lazy imports; a native venv). The new piece: **tool
profiles** via a `DAW_MCP_PROFILE` env var (`core` | `compose` | `plugins`
| `chains`, comma-separated, or `full`/unset for everything — `core` is
always included), resolved once at server startup, so a session that only
composes can skip the context cost of chain-snapshot/plugin-inventory tool
schemas entirely. New meta-tool: `list_active_profiles`.

Genuine *runtime* dynamic tool add/remove was investigated and rejected:
FastMCP exposes `add_tool`/`remove_tool`, but neither it nor its
`ToolManager` sends an MCP `tools/list_changed` notification, so a
connected client has no confirmed way to learn new tools appeared without
reconnecting — building that would mean hand-constructing raw protocol
notifications against an unverified client-support assumption. Resolving
the profile at process startup (before any client connects) gets the same
practical benefit with zero protocol risk.

98 tests total, all passing. See README's "Setup" for how to set
`DAW_MCP_PROFILE` when registering the server with an agent.

**Phase 7 (FL Studio foundation)** — the capability-bounded backend seam,
official API research, MIDI validation, and offline tests are now in place.
The implementation is deliberately incremental: standard MIDI is the current
fallback; Piano Roll scripting, controller scripting, local transport, and
live QA are tracked in `docs/FL_STUDIO_IMPLEMENTATION_PLAN.md`. FLP binary
parsing/editing is intentionally outside the production path; MIDI and
official user scripts are the supported integration boundary.

**Phase 8** — the project's own chat app (`chat_app/`), so you don't need
Claude Code/Desktop/Codex/OpenCode to use this at all. Backend
(`chat_app/backend/agent.py`): a `DawProducerAgent` that spawns the same
`daw-mcp` server as a subprocess and drives it via the Anthropic Python
SDK's beta **Tool Runner** + its MCP conversion helper
(`anthropic.lib.tools.mcp.async_mcp_tool`) — no hand-rolled MCP client or
tool-use loop. Model defaults to `claude-opus-4-8`; the system prompt is
cache-annotated (`cache_control: {"type": "ephemeral"}`) since it's
identical on every turn. `chat_app/backend/server.py` is a small FastAPI
app exposing this over a WebSocket, serving `chat_app/frontend/` (a
single-file HTML/JS chat UI) as static files.

**Message-history design note:** the Tool Runner does *not* mutate the
`messages` list you pass in (it copies it at construction) — multi-turn
continuity is reconstructed manually in `agent.py`, mirroring the SDK's own
documented `pause_turn` recovery pattern (append each yielded message, then
`await runner.generate_tool_call_response()`).

**Honesty check:** no `ANTHROPIC_API_KEY` or `ant` CLI profile was
available in this dev environment, so **the actual Anthropic API
integration has never been exercised live** — only against verified SDK
*source* (`tool_runner`'s real keyword signature, and confirming
`generate_tool_call_response` is an `async def` by reading
`anthropic/lib/tools/_beta_runner.py` directly) and a mocked client in
`tests/test_chat_agent.py`. Set `ANTHROPIC_API_KEY` and run
`uvicorn chat_app.backend.server:app --reload` to try the conversation
flow for real.

**The frontend, however, has been visually verified**, not designed blind:
no Chrome DevTools/Playwright MCP was connected in this session, but
`playwright` installs as a plain pip package and headless Chromium ran
without needing the `--with-deps` system libraries (confirmed directly —
`--with-deps` itself failed, needing sudo, so the plain browser install was
tested before trusting it). That let the real running app get screenshotted
and iterated on (an EQ-bars mark, an empty state with example prompts,
gradient/soft-shadow message bubbles, pill-shaped tool-call chips, a
floating composer, checked in both light and dark) — including catching
and fixing a first-attempt icon that rendered as an unrecognizable blob
before the fix was visible. Still a v0 relative to real usage (no live
conversations run through it yet), but not a guess.

`pip install -e ".[chat]"` to get the extra dependencies
(`anthropic[mcp]`, `fastapi`, `uvicorn`) — kept optional so agent-only users
of `daw-mcp` don't need them. 103 tests total.

FL Studio work is now active but still capability-gated — see the roadmap for
the full history and the running list of
VERIFY-ON-FIRST-LIVE-RUN items across every phase.
