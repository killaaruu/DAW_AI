"""Entry point for the daw-mcp server.

Phase 1: a compact DSL of REAPER DSL tools (create_project, add_track,
load_plugin, set_plugin_param, write_notes, read_notes, set_eq, render) on
top of `daw_mcp.backends.reaper.ReaperBackend`. Phase 2 adds Ядро A — the
composition engine (compose_progression, compose_bassline, compose_drums,
export_midi) — theory + pattern generation is DAW-agnostic and fully
testable offline; only the write-to-track step touches the REAPER backend.
Any MCP client (Claude Code, Claude Desktop, Codex CLI, OpenCode) attaches
over stdio and gets the same tool set — see README.md for per-agent
registration.

Tool functions here are deliberately thin: build a daw_mcp.commands
dataclass (or run the compose/* generators) from the flat arguments an agent
can call comfortably, hand results to the backend, and return a compact
summary (never a full DAW-state dump, never a raw note dump for a
composition tool — see the plan's token-economy section).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from mcp.server.fastmcp import FastMCP

from daw_mcp import commands as cmd
from daw_mcp.chains import store as chain_store
from daw_mcp.compose import bassline, drums, ir, midi_export
# `theory` (and therefore music21) is imported LAZILY, inside the two tool
# functions that actually need it — see the note by those imports for why.
# `ReaperBackend` (and therefore reapy) is ALSO imported lazily, inside
# _get_backend() — reapy's own import attempts a network connection to a
# running REAPER and waits out a real timeout if none is running (confirmed
# ~17s on this machine), which otherwise delays every tool call, including
# ones that have nothing to do with REAPER (compose_drums, export_midi,
# list_installed_plugins reading a cache, ...). This is exactly the same
# lesson as the music21 fix above, applied to reapy.
from daw_mcp.plugins import articulations
from daw_mcp.plugins import catalog as plugin_catalog
from daw_mcp.plugins import knowledge as plugin_knowledge
from daw_mcp.backends.flstudio.controller_script import render_controller_health_script
from daw_mcp.backends.flstudio.installer import install_controller_script, install_piano_roll_script
from daw_mcp.backends.flstudio.piano_roll import PianoRollCommand, render_piano_roll_script

if TYPE_CHECKING:
    from daw_mcp.backends.base import DawBackend

# Cached inventory of installed plugins (see README/plan Ядро D) — gitignored
# since it's machine-specific. Scanning REAPER's full plugin list is slow
# and pointless to repeat every conversation, hence the cache.
_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
_CATALOG_PATH = os.path.join(_DATA_DIR, "plugin_catalog.json")
# Cached adapter profiles (Ядро B) — semantic_name -> param mapping per
# fx_ident, discovered once and reused (see registry.py).
_PROFILE_CACHE_PATH = os.path.join(_DATA_DIR, "plugin_profiles.json")
# Named plugin/chain state-chunk snapshots (Ядро C) — the universal
# "preset" for plugins whose real content isn't reachable via the preset
# API (Kontakt libraries, Serum patches, ...).
_CHAIN_STORE_PATH = os.path.join(_DATA_DIR, "chain_snapshots.json")

mcp = FastMCP(
    name="daw-mcp",
    instructions=(
        "Tools for acting as a music producer/songwriter inside REAPER or "
        "the capability-gated FL Studio backend: "
        "create/configure a project, add tracks, load plugins, set plugin "
        "params, compose chord progressions/basslines/drum patterns from "
        "music-theory intent (key/mode/roman numerals/genre pattern), "
        "write/read MIDI notes, set a basic EQ, render, and export a "
        "standalone .mid file. Assumes REAPER is running with reapy's "
        "distant API enabled (see README) for anything that touches a "
        "track; export_midi and list_drum_patterns work without REAPER."
    ),
)

# --- Token economy: tool profiles ------------------------------------------
#
# A session that only composes (no plugin-inventory or chain-snapshot work)
# shouldn't have to pay the context cost of ALL 25 tool schemas. Genuine
# runtime add/remove of MCP tools mid-session was investigated and rejected:
# FastMCP's add_tool/remove_tool exist, but neither this SDK version nor its
# ToolManager sends a `tools/list_changed` notification, so a connected
# client has no reliable way to learn new tools appeared without
# reconnecting — implementing that would need constructing raw MCP protocol
# notifications against an unverified client-support assumption. Instead,
# the active profile set is resolved ONCE at process startup (before any
# client connects) from the DAW_MCP_PROFILE env var — zero protocol risk,
# same effect for the common case (an agent/user picks a profile up front).
_ALL_PROFILES = {"core", "compose", "plugins", "chains"}


def _resolve_active_profiles() -> set[str]:
    raw = os.environ.get("DAW_MCP_PROFILE", "full").strip().lower()
    if raw in ("", "full", "all"):
        return set(_ALL_PROFILES)
    requested = {p.strip() for p in raw.split(",") if p.strip()}
    unknown = requested - _ALL_PROFILES
    if unknown:
        raise ValueError(
            f"Unknown DAW_MCP_PROFILE entries: {sorted(unknown)}. Valid: {sorted(_ALL_PROFILES)}"
        )
    return requested | {"core"}  # core (basic DAW control) is always active


_ACTIVE_PROFILES = _resolve_active_profiles()


def _tool(profile: str):
    """Like @mcp.tool(), but only actually registers the function if
    `profile` is in the active set — see the token-economy note above.
    """

    def decorator(fn):
        if profile in _ACTIVE_PROFILES:
            return mcp.tool()(fn)
        return fn

    return decorator


def _note_events_from_dicts(notes: list[dict[str, Any]]) -> list[cmd.NoteEvent]:
    """Shared {"pitch","start_beat","dur_beats","velocity","role"} dict ->
    cmd.NoteEvent conversion — every tool that accepts a raw note list uses
    this same shape.
    """
    return [
        cmd.NoteEvent(
            pitch=n["pitch"],
            start_beat=n["start_beat"],
            dur_beats=n["dur_beats"],
            velocity=n.get("velocity", 100),
            role=n.get("role"),
        )
        for n in notes
    ]


# Lazily constructed so importing this module (e.g. for tests) never touches
# reapy/REAPER.
_ALL_BACKENDS = {"reaper", "flstudio"}


def _resolve_backend_name() -> str:
    name = os.environ.get("DAW_MCP_BACKEND", "reaper").strip().lower()
    if name not in _ALL_BACKENDS:
        raise ValueError(
            f"Unknown DAW_MCP_BACKEND {name!r}. Valid: {sorted(_ALL_BACKENDS)}"
        )
    return name


_ACTIVE_BACKEND = _resolve_backend_name()
_backend: DawBackend | Any | None = None


def _get_backend() -> Any:
    global _backend
    if _backend is None:
        if _ACTIVE_BACKEND == "flstudio":
            from daw_mcp.backends.flstudio.backend import FLStudioBackend

            _backend = FLStudioBackend()
        else:
            from daw_mcp.backends.reaper.backend import ReaperBackend  # lazy: see note above

            _backend = ReaperBackend()
    return _backend


@_tool("core")
def ping() -> str:
    """Health check — confirms the daw-mcp server is reachable from this agent."""
    return "pong from daw-mcp"


@_tool("core")
def list_active_profiles() -> dict[str, Any]:
    """Which tool profiles this server instance registered (set via the
    DAW_MCP_PROFILE env var at startup — "core" is always active; "full"/
    unset activates every profile). Profiles: "compose" (chord/bassline/
    drum generation, MIDI export), "plugins" (installed-plugin inventory),
    "chains" (plugin/FX-chain state snapshots). Not in the active set?
    Those tools simply aren't registered on this server instance — restart
    it with a wider DAW_MCP_PROFILE to get them.
    """
    return {"active": sorted(_ACTIVE_PROFILES), "available": sorted(_ALL_PROFILES)}


@_tool("core")
def backend_status() -> dict[str, Any]:
    """Return the selected backend and only its verified capabilities."""
    result: dict[str, Any] = {"backend": _ACTIVE_BACKEND}
    backend = _get_backend()
    if hasattr(backend, "capabilities"):
        result["capabilities"] = sorted(capability.value for capability in backend.capabilities())
    else:
        result["capabilities"] = ["reaper"]
    return result


def _flstudio_piano_roll_command(
    operation_id: str,
    target_identity: str,
    notes: list[dict[str, Any]],
) -> PianoRollCommand:
    """Build the bounded create-note command shared by preview and install."""
    return PianoRollCommand.from_dict(
        {
            "operation_id": operation_id,
            "target": {"kind": "piano_roll", "identity": target_identity},
            "operations": [
                {
                    "kind": "create",
                    "pitch": note["pitch"],
                    "time": note["time"],
                    "length": note["length"],
                    "velocity": note.get("velocity", 0.8),
                }
                for note in notes
            ],
        }
    )


@_tool("compose")
def prepare_flstudio_piano_roll_script(
    operation_id: str,
    target_identity: str,
    notes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Preview a fixed create-note Piano Roll script for FL Studio.

    Notes use Piano Roll ticks: ``pitch`` 0..127, non-negative ``time``,
    positive ``length``, and optional velocity 0..1. This tool never writes
    files or touches FL Studio.
    """
    command = _flstudio_piano_roll_command(operation_id, target_identity, notes)
    return {"command": command.to_dict(), "script": render_piano_roll_script(command)}


@_tool("core")
def install_flstudio_piano_roll_script(
    operation_id: str,
    target_identity: str,
    notes: list[dict[str, Any]],
    destination_dir: str,
    approved: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Install a generated FL Studio Piano Roll script after explicit approval."""
    command = _flstudio_piano_roll_command(operation_id, target_identity, notes)
    script = render_piano_roll_script(command)
    target = install_piano_roll_script(
        script,
        destination_dir,
        approved=approved,
        overwrite=overwrite,
    )
    return {"path": str(target), "operation_id": operation_id, "target": target_identity}


@_tool("core")
def prepare_flstudio_controller_script() -> dict[str, Any]:
    """Preview the fixed read-only FL Studio MIDI controller health script."""
    return {"script": render_controller_health_script(), "read_only": True}


@_tool("core")
def install_flstudio_controller_script(
    destination_dir: str,
    approved: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Install the fixed read-only controller health script after approval."""
    target = install_controller_script(
        render_controller_health_script(destination_dir),
        destination_dir,
        approved=approved,
        overwrite=overwrite,
    )
    return {"path": str(target), "read_only": True}


@_tool("core")
def create_project(
    name: str = "", bpm: float = 120.0, time_sig_num: int = 4, time_sig_den: int = 4
) -> dict[str, Any]:
    """Configure the currently open REAPER project: name, tempo, time signature.

    Operates on whatever project is already open in REAPER (REAPER has no
    scriptable "spawn a brand new empty project" call this server relies on)
    — start REAPER with the project you want configured before calling this.
    """
    command = cmd.CreateProject(name=name, bpm=bpm, time_signature=(time_sig_num, time_sig_den))
    return _get_backend().create_project(command)


@_tool("core")
def add_track(name: str, kind: str = "audio") -> dict[str, Any]:
    """Add a track to the project. kind: "audio" | "midi" | "bus"."""
    command = cmd.AddTrack(name=name, kind=kind)
    return _get_backend().add_track(command)


@_tool("core")
def load_plugin(track: str, plugin_name: str, as_instrument: bool = False) -> dict[str, Any]:
    """Load a VST/AU plugin by name onto a track (track = name or index).

    Returns the plugin's fx_ident — the stable handle later tools use to
    target this exact instance (see set_plugin_param).
    """
    command = cmd.LoadPlugin(track=track, plugin_name=plugin_name, as_instrument=as_instrument)
    return _get_backend().load_plugin(command)


@_tool("core")
def set_plugin_param(
    track: str, fx_ident: str, param: str, value: float, value_kind: str = "semantic"
) -> dict[str, Any]:
    """Set a plugin parameter to a raw normalized/native value.

    value_kind: "semantic" (best-effort exact/substring name match),
    "normalized" (0..1), or "native" (the plugin's own raw range). For
    setting a param to an actual target UNIT value (e.g. "cutoff to
    1000 Hz") regardless of the plugin's taper, use
    set_plugin_param_target instead — it's more robust and caches the
    semantic mapping for next time.
    """
    command = cmd.SetPluginParam(
        track=track, fx_ident=fx_ident, param=param, value=value, value_kind=value_kind
    )
    return _get_backend().set_plugin_param(command)


@_tool("core")
def set_plugin_param_target(
    track: str, fx_ident: str, semantic_name: str, target_value: float
) -> dict[str, Any]:
    """Set a plugin param by SEMANTIC NAME to an actual target unit value
    (e.g. semantic_name="cutoff", target_value=1000.0 meaning 1000 Hz),
    robust to unknown/nonlinear tapers via binary search against the
    plugin's own formatted-value readout (Ядро B). The discovered mapping
    is cached, so later calls for the same plugin instance resolve faster.

    semantic_name: "cutoff" | "resonance" | "reverb_size" | "decay" |
    "predelay" | "amp_gain" | "mix" | "attack" | "release" | "threshold" |
    "ratio" (see daw_mcp.plugins.registry.SEMANTIC_SYNONYMS).
    """
    return _get_backend().set_plugin_param_semantic(
        track=track,
        fx_ident=fx_ident,
        semantic_name=semantic_name,
        target_value=target_value,
        profile_cache_path=_PROFILE_CACHE_PATH,
    )


@_tool("core")
def write_notes(track: str, notes: list[dict[str, Any]]) -> dict[str, Any]:
    """Write MIDI notes to a track's first item (creating one if needed).

    Each note: {"pitch": 0-127, "start_beat": float, "dur_beats": float,
    "velocity": 1-127 (default 100)}.
    """
    command = cmd.WriteNotes(track=track, notes=_note_events_from_dicts(notes))
    return _get_backend().write_notes(command)


@_tool("core")
def read_notes(
    track: str, start_beat: float | None = None, end_beat: float | None = None
) -> dict[str, Any]:
    """Read MIDI notes from a track, optionally filtered to a beat range."""
    command = cmd.ReadNotes(track=track, start_beat=start_beat, end_beat=end_beat)
    return _get_backend().read_notes(command)


@_tool("core")
def set_eq(track: str, bands: list[dict[str, Any]]) -> dict[str, Any]:
    """Set a basic parametric EQ (ReaEQ) on a track.

    Each band: {"freq_hz": float, "gain_db": float, "q": float (default 1.0)}.
    Only bell-curve bands are supported for now.
    """
    eq_bands = [
        cmd.EqBand(
            freq_hz=b["freq_hz"],
            gain_db=b["gain_db"],
            q=b.get("q", 1.0),
            kind=b.get("kind", "bell"),
        )
        for b in bands
    ]
    command = cmd.SetEq(track=track, bands=eq_bands)
    return _get_backend().set_eq(command)


@_tool("core")
def render(
    output_path: str, start_beat: float | None = None, end_beat: float | None = None
) -> dict[str, Any]:
    """Render the project (or a beat range of it) to a .wav or .mp3 file."""
    command = cmd.Render(output_path=output_path, start_beat=start_beat, end_beat=end_beat)
    return _get_backend().render(command)


@_tool("compose")
def compose_progression(
    track: str,
    tonic: str,
    mode: str,
    numerals: list[str],
    chord_dur_beats: float = 4.0,
    octave: int = 4,
    velocity: int = 90,
    humanize: bool = True,
) -> dict[str, Any]:
    """Generate a chord progression and write it to a track.

    tonic: e.g. "F", "C#", "Bb". mode: "major" | "minor" (or another mode
    music21 accepts, e.g. "dorian"). numerals use pop/EDM convention — e.g.
    ["i", "bVI", "bVII", "v"] in a minor key gives the classic borrowed
    bVI/bVII chords, not a further chromatic flat.
    """
    from daw_mcp.compose import theory  # lazy: pulls in music21, slow to import

    chords = theory.voice_lead(theory.roman_numerals_to_chords(tonic, mode, numerals, octave))
    notes = theory.chords_to_notes(chords, chord_dur_beats=chord_dur_beats, velocity=velocity)
    if humanize:
        notes = theory.humanize_notes(notes)
    result = _get_backend().write_notes(cmd.WriteNotes(track=track, notes=notes))
    result["chords"] = [c.numeral for c in chords]
    return result


@_tool("compose")
def compose_bassline(
    track: str,
    tonic: str,
    mode: str,
    numerals: list[str],
    chord_dur_beats: float = 4.0,
    octave: int = 2,
    style: str = "root_quarter",
    velocity: int = 100,
    humanize: bool = True,
) -> dict[str, Any]:
    """Generate a bassline from the same progression's chord roots and
    write it to a track. style: "sustained" | "root_quarter" |
    "root_octave_eighth".
    """
    from daw_mcp.compose import theory  # lazy: pulls in music21, slow to import

    chords = theory.roman_numerals_to_chords(tonic, mode, numerals, octave=4)
    notes = bassline.generate_bassline(
        chords, chord_dur_beats=chord_dur_beats, style=style, octave=octave, velocity=velocity
    )
    if humanize:
        notes = theory.humanize_notes(notes)
    return _get_backend().write_notes(cmd.WriteNotes(track=track, notes=notes))


@_tool("compose")
def compose_drums(track: str, pattern_role: str, bars: int = 4) -> dict[str, Any]:
    """Generate a genre drum pattern (see list_drum_patterns) and write it
    to a track, using the General MIDI drum map.
    """
    notes = drums.generate_drum_pattern(pattern_role, bars=bars)
    return _get_backend().write_notes(cmd.WriteNotes(track=track, notes=notes))


@_tool("compose")
def list_drum_patterns() -> list[str]:
    """List available pattern_role values for compose_drums."""
    return drums.available_patterns()


@_tool("compose")
def export_midi(
    output_path: str,
    bpm: float,
    parts: list[dict[str, Any]],
    time_sig_num: int = 4,
    time_sig_den: int = 4,
) -> dict[str, Any]:
    """Export a standalone .mid file — no DAW connection needed (useful for
    FL Studio, or previewing without REAPER running).

    Each part: {"name": str, "notes": [{"pitch","start_beat","dur_beats",
    "velocity"}], "program": int (default 0), "is_drum": bool (default
    False)}.
    """
    score_parts = [
        ir.Part(
            name=p["name"],
            notes=_note_events_from_dicts(p["notes"]),
            program=p.get("program", 0),
            is_drum=p.get("is_drum", False),
        )
        for p in parts
    ]
    score = ir.Score(bpm=bpm, time_signature=(time_sig_num, time_sig_den), parts=score_parts)
    midi_export.score_to_midi_file(score, output_path)
    return {"output_path": output_path, "n_parts": len(score_parts)}


@_tool("plugins")
def refresh_plugin_catalog() -> dict[str, Any]:
    """Scan every plugin REAPER has installed/recognized and cache it
    locally (see Ядро D). Slow-ish — only needed once per machine, or after
    installing new plugins. Other plugin-inventory tools read the cache.
    """
    entries = plugin_catalog.refresh_catalog(_CATALOG_PATH)
    return {"n_plugins": len(entries)}


@_tool("plugins")
def list_installed_plugins() -> list[str]:
    """List installed plugin names from the cached inventory (see
    refresh_plugin_catalog). Empty until refresh_plugin_catalog has run at
    least once on this machine.
    """
    return [e.name for e in plugin_catalog.load_catalog(_CATALOG_PATH)]


@_tool("plugins")
def suggest_plugin_for_role(category: str) -> dict[str, Any]:
    """Suggest which installed plugin to use for a musical role — never
    proposes a plugin that isn't actually installed. Falls back to a
    REAPER stock plugin (ReaEQ, ReaComp, ...) if nothing installed matches.

    category: "eq" | "dynamics" | "reverb" | "delay" | "synth" | "sampler" |
    "drums" | "amp-sim".
    """
    installed = plugin_catalog.load_catalog(_CATALOG_PATH)
    result = plugin_knowledge.select_plugin_for_role(category, installed)
    return {
        "fx_name": result.fx_name,
        "reason": result.reason,
        "tier": result.tier,
        "is_fallback": result.is_fallback,
    }


@_tool("compose")
def write_notes_with_articulation(
    track: str,
    notes: list[dict[str, Any]],
    articulation_map: dict[str, dict[str, Any]],
    articulation_name: str,
) -> dict[str, Any]:
    """Write a phrase with an articulation switch (legato/staccato/pizz/...)
    prepended — REAPER has no built-in expression-map system, so this is
    Ядро B's replacement for one (see daw_mcp.plugins.articulations).

    "keyswitch" (a low MIDI note), "uacc" (a CC32 event), and
    "program_change" methods are all wired end-to-end. "channel" raises
    NotImplementedError — it needs a per-note MIDI channel this project's
    NoteEvent model doesn't represent yet.

    articulation_map: {articulation_name: {"method": "keyswitch"|"uacc"|
    "program_change"|"channel", "value": <note number|CC value|PC number|
    channel index>}, ...} — supply the library's own articulation map
    (this tool doesn't ship a built-in database of per-library layouts).
    """
    note_events = _note_events_from_dicts(notes)
    mapping = {
        name: articulations.ArticulationMapping(method=info["method"], value=info["value"])
        for name, info in articulation_map.items()
    }
    phrase = articulations.apply_articulation(note_events, mapping, articulation_name)
    return _get_backend().write_notes(
        cmd.WriteNotes(track=track, notes=phrase.notes, control_events=phrase.control_events)
    )


@_tool("chains")
def save_plugin_snapshot(track: str, fx_ident: str, name: str) -> dict[str, Any]:
    """Capture a plugin's full internal state (patch/library/preset — not
    just its host-visible params) under a reusable name (Ядро C). This is
    the only way to recall a loaded Kontakt library, a dialed-in Serum
    patch, or an Arturia preset selection — none of those are reachable
    through the plugin's VST preset list.
    """
    snapshot = _get_backend().snapshot_fx(track=track, fx_ident=fx_ident)
    chain = chain_store.ChainSnapshot(name=name, fx_snapshots=[snapshot])
    chain_store.save_chain(chain, _CHAIN_STORE_PATH)
    return {"name": name, "fx_name": snapshot.fx_name}


@_tool("chains")
def restore_plugin_snapshot(track: str, fx_ident: str, name: str) -> dict[str, Any]:
    """Restore a previously saved plugin snapshot onto a plugin instance —
    refuses if it's not the same plugin (see can_restore in the plan).
    """
    chain = chain_store.load_chain(name, _CHAIN_STORE_PATH)
    if chain is None or not chain.fx_snapshots:
        raise ValueError(f"No saved plugin snapshot named {name!r}")
    return _get_backend().restore_fx(track=track, fx_ident=fx_ident, snapshot=chain.fx_snapshots[0])


@_tool("chains")
def save_chain_snapshot(track: str, name: str) -> dict[str, Any]:
    """Capture EVERY plugin on a track as one named, reusable chain."""
    chain = _get_backend().snapshot_chain(track=track, name=name)
    chain_store.save_chain(chain, _CHAIN_STORE_PATH)
    return {"name": name, "n_plugins": len(chain.fx_snapshots)}


@_tool("chains")
def restore_chain_snapshot(track: str, name: str) -> dict[str, Any]:
    """Restore a named chain onto a track's EXISTING plugins, matched
    position-by-position — load the same plugins in the same order onto
    the track first (via load_plugin) if it's empty.
    """
    chain = chain_store.load_chain(name, _CHAIN_STORE_PATH)
    if chain is None:
        raise ValueError(f"No saved chain snapshot named {name!r}")
    return _get_backend().restore_chain(track=track, chain=chain)


@_tool("chains")
def list_snapshots() -> list[str]:
    """List names of all saved plugin/chain snapshots."""
    return sorted(chain_store.load_all_chains(_CHAIN_STORE_PATH))


@_tool("chains")
def delete_snapshot(name: str) -> dict[str, Any]:
    """Delete a saved plugin/chain snapshot by name."""
    deleted = chain_store.delete_chain(name, _CHAIN_STORE_PATH)
    return {"name": name, "deleted": deleted}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
