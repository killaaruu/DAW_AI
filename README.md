# daw-mcp

An MCP server that turns an AI agent into a music producer/songwriter working
inside a real DAW — compose (chords/progressions/basslines/drums), control
arbitrary VST/AU plugins semantically (EQ, synths, reverb, drum samplers),
snapshot/restore full plugin chains, and render — all from a chat.

Primary target: **REAPER** (near-total ReaScript coverage). **FL Studio** is
supported best-effort: offline `.flp` project generation, plus live
transport/mixer control (FL Studio's external API is a controller-scripting
sandbox and cannot drive plugins/notes live — see the plan doc for the full
reality check).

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

### 4. Verify

Ask any connected agent to call the `ping` tool. Expect: `"pong from daw-mcp"`.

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

`daw-mcp` exposes a compact ~30-40 tool DSL (not a raw 600+ ReaScript dump),
loads tool profiles lazily, and returns compressed deltas instead of full
track/FX dumps. For terminal-heavy agent work alongside this project, install
[`rtk`](https://github.com/rtk-ai/rtk) (`rtk init -g`) to cut bash-output
tokens 60-90%.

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
articulation/expression-map layer REAPER itself lacks — only the
"keyswitch" method is wired end-to-end; UACC/PC/channel methods are
represented as data but need a CC/PC MIDI event kind this project's
note-only model doesn't have yet, left open rather than faked).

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

See the plan doc's "Фазовая реализация" section for what's next (Ф6 —
token-economy pass: tool profiles, compressed responses, `rtk`).
