"""Live REAPER smoke tests — the one thing this whole project has never
been able to check: every "VERIFY-ON-FIRST-LIVE-RUN" assumption flagged
across daw_mcp/backends/reaper/backend.py and the plan doc, exercised
against a REAL running REAPER instead of the FakeProject/FakeTrack mocks
used everywhere else in tests/.

SKIPPED BY DEFAULT (including in CI, which has no REAPER) — set
DAW_MCP_LIVE=1 to run:

    DAW_MCP_LIVE=1 ~/.venvs/daw-mcp/bin/python -m pytest tests/test_live_reaper.py -v -s

Requirements before running:
  1. REAPER open, with reapy's distant API enabled (README setup step 2).
  2. A SCRATCH/THROWAWAY project open — these tests add tracks, notes,
     and change tempo/time signature, and do not undo any of it
     afterward (this is a smoke test, not a production workflow; adding
     an "undo everything" step would itself be more untested live-REAPER
     code). Do not run against a project you care about.

Everything below uses only REAPER's own bundled ReaEQ — no purchased
plugin is required to exercise every check except the two explicitly
marked "needs a real VST" near the bottom, which read an installed
plugin's name from DAW_MCP_LIVE_PLUGIN (e.g. "Serum", "FabFilter Pro-Q 3")
and skip themselves if that's not set, since REAPER's own stock FX are a
different plugin format and don't necessarily expose a "vst_chunk" (see
backend.py's _CHUNK_KEY comment).

This file is NOT a replacement for tests/test_reaper_backend.py — that
one pins down OUR OWN branching logic against fakes and runs on every
commit. This file exists purely to close out the "not confirmed against
a real REAPER" comments once a REAPER is actually available, and to give
a single command that reports exactly which of those comments can be
deleted afterward.
"""

from __future__ import annotations

import os
import time

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("DAW_MCP_LIVE") != "1",
    reason="Live REAPER test — set DAW_MCP_LIVE=1 to run (needs REAPER open "
    "with reapy's distant API enabled; see README setup step 2). Uses a "
    "SCRATCH project only — see this file's module docstring.",
)

_LIVE_PLUGIN = os.environ.get("DAW_MCP_LIVE_PLUGIN")  # e.g. "Serum" — see module docstring
_TRACK_NAME = "daw-mcp live smoke test"


@pytest.fixture(scope="module")
def backend():
    from daw_mcp.backends.reaper.backend import ReaperBackend

    return ReaperBackend()


@pytest.fixture(scope="module")
def scratch_track(backend):
    """One MIDI track shared by every test in this module — created once
    (or reused if a previous run left one behind under the same name, so
    re-running this file doesn't pile up tracks).
    """
    import reapy

    from daw_mcp import commands as cmd

    project = reapy.Project()
    for track in project.tracks:
        if track.name == _TRACK_NAME:
            return _TRACK_NAME
    backend.add_track(cmd.AddTrack(name=_TRACK_NAME, kind="midi"))
    return _TRACK_NAME


# --- Ф1: create_project / tempo / non-standard time signature --------------


def test_create_project_sets_bpm(backend):
    from daw_mcp import commands as cmd

    result = backend.create_project(cmd.CreateProject(name="daw-mcp live test", bpm=124.0))
    assert result["bpm"] == 124.0

    import reapy

    bpm, _bpi = reapy.Project().time_signature
    assert bpm == pytest.approx(124.0, abs=0.01)


def test_create_project_odd_time_signature_sets_numerator(backend):
    """Confirms SetTempoTimeSigMarker's argument order didn't scramble the
    numerator. The DENOMINATOR isn't independently checkable through
    reapy's public time_signature property (GetProjectTimeSignature2 only
    reports effective bpm+numerator, not a fixed denominator) — glance at
    REAPER's transport bar to confirm it reads "7/8", not just "7/4".
    """
    from daw_mcp import commands as cmd

    result = backend.create_project(
        cmd.CreateProject(name="daw-mcp live test", bpm=124.0, time_signature=(7, 8))
    )
    assert result["time_signature"] == [7, 8]

    import reapy

    _bpm, bpi = reapy.Project().time_signature
    assert bpi == pytest.approx(7.0, abs=0.01)

    # Reset to a plain 4/4 so the rest of this module's tests (and a
    # human glancing at the transport bar afterward) aren't confused by a
    # leftover 7/8 signature.
    backend.create_project(cmd.CreateProject(name="daw-mcp live test", bpm=124.0, time_signature=(4, 4)))


# --- Ф9: get_status / transport_play / transport_stop / transport_record ---


def test_get_status_reports_bpm_and_tracks(backend, scratch_track):
    status = backend.get_status()
    assert status["connected"] is True
    assert status["bpm"] > 0
    assert any(t["name"] == scratch_track for t in status["tracks"])


def test_transport_play_then_stop(backend):
    play_result = backend.transport_play()
    assert play_result["is_playing"] is True
    assert backend.get_status()["is_playing"] is True

    stop_result = backend.transport_stop()
    assert stop_result["is_playing"] is False
    assert backend.get_status()["is_playing"] is False


def test_transport_record_then_stop(backend):
    record_result = backend.transport_record()
    assert record_result["is_recording"] is True
    assert backend.get_status()["is_recording"] is True

    # Always stop right after checking — don't leave the scratch project
    # actually recording once this test file exits.
    backend.transport_stop()
    assert backend.get_status()["is_recording"] is False


# --- Ф1: write_notes / read_notes roundtrip ---------------------------------


def test_write_and_read_notes_roundtrip(backend, scratch_track):
    from daw_mcp import commands as cmd

    notes = [
        cmd.NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100),
        cmd.NoteEvent(pitch=64, start_beat=1.0, dur_beats=0.5, velocity=90),
    ]
    write_result = backend.write_notes(cmd.WriteNotes(track=scratch_track, notes=notes))
    assert write_result["notes_written"] == 2

    read_result = backend.read_notes(cmd.ReadNotes(track=scratch_track))
    written_pitches = {n.pitch for n in notes}
    read_pitches = {n["pitch"] for n in read_result["notes"]}
    assert written_pitches <= read_pitches  # our notes are in there (earlier runs may add more)


# --- Ф4/новая фича: articulation CC event (MIDI_InsertCC + beat_to_ppq) -----


def test_articulation_uacc_writes_a_readable_cc_event(backend, scratch_track):
    from daw_mcp import commands as cmd
    from daw_mcp.plugins import articulations

    notes = [cmd.NoteEvent(pitch=67, start_beat=8.0, dur_beats=1.0, velocity=100)]
    mapping = {"sustain": articulations.ArticulationMapping(method="uacc", value=100)}
    phrase = articulations.apply_articulation(notes, mapping, "sustain")

    result = backend.write_notes(
        cmd.WriteNotes(track=scratch_track, notes=phrase.notes, control_events=phrase.control_events)
    )
    assert result["control_events_written"] == 1

    import reapy

    track = next(t for t in reapy.Project().tracks if t.name == scratch_track)
    take = track.items[0].active_take
    ccs = list(take.cc_events)
    matching = [cc for cc in ccs if cc.channel_message == 0xB0 and cc.messages == [32, 100]]
    assert matching, f"expected a CC32 value=100 event, got: {[cc.messages for cc in ccs]}"


def test_articulation_program_change_writes_a_readable_pc_event(backend, scratch_track):
    from daw_mcp import commands as cmd
    from daw_mcp.plugins import articulations

    notes = [cmd.NoteEvent(pitch=67, start_beat=12.0, dur_beats=1.0, velocity=100)]
    mapping = {"clean": articulations.ArticulationMapping(method="program_change", value=5)}
    phrase = articulations.apply_articulation(notes, mapping, "clean")

    backend.write_notes(
        cmd.WriteNotes(track=scratch_track, notes=phrase.notes, control_events=phrase.control_events)
    )

    import reapy

    track = next(t for t in reapy.Project().tracks if t.name == scratch_track)
    take = track.items[0].active_take
    ccs = list(take.cc_events)
    matching = [cc for cc in ccs if cc.channel_message == 0xC0 and cc.messages[0] == 5]
    assert matching, f"expected a Program Change #5 event, got: {[cc.messages for cc in ccs]}"


# --- Ф4: set_eq / set_plugin_param_target on REAPER's own stock ReaEQ ------


def test_set_eq_on_stock_reaeq(backend, scratch_track):
    from daw_mcp import commands as cmd

    result = backend.set_eq(
        cmd.SetEq(track=scratch_track, bands=[cmd.EqBand(freq_hz=250.0, gain_db=-4.0, q=1.0)])
    )
    assert result["bands_set"] == 1
    assert result["fx_name"]  # whatever REAPER calls it locally ("ReaEQ" in English builds)


def test_set_plugin_param_target_binary_search_on_stock_reaeq(backend, scratch_track):
    """Exercises the GetFormattedParamValue-based binary search
    (set_param_by_target_value) against a real, non-linear-tapered param —
    ReaEQ's band frequency knob is logarithmic, same shape as the fake
    param tests/test_plugin_registry.py uses.
    """
    from daw_mcp import commands as cmd

    backend.set_eq(cmd.SetEq(track=scratch_track, bands=[cmd.EqBand(freq_hz=250.0, gain_db=0.0)]))
    load_result = backend.load_plugin(
        cmd.LoadPlugin(track=scratch_track, plugin_name="ReaEQ", as_instrument=False)
    )
    fx_ident = load_result["fx_ident"]

    result = backend.set_plugin_param_semantic(
        track=scratch_track, fx_ident=fx_ident, semantic_name="cutoff", target_value=1000.0
    )
    assert result["actual_value"] == pytest.approx(1000.0, rel=0.05)


# --- Ф3: EnumInstalledFX plugin catalog scan --------------------------------


def test_refresh_plugin_catalog_finds_stock_reaeq(backend, tmp_path):
    from daw_mcp.plugins import catalog

    catalog_path = str(tmp_path / "catalog.json")
    entries = catalog.refresh_catalog(catalog_path)
    assert entries, "EnumInstalledFX returned nothing — check its return-shape assumption in catalog.py"
    names = [e.name for e in entries]
    assert any("ReaEQ" in n for n in names), f"stock ReaEQ not found in catalog: {names[:20]}..."


# --- Ф1: render (action ID + reversed-fourCC RENDER_FORMAT trick) ----------


def test_render_produces_a_nonempty_wav(backend, scratch_track, tmp_path):
    from daw_mcp import commands as cmd

    output_path = str(tmp_path / "daw_mcp_live_render_test.wav")
    result = backend.render(cmd.Render(output_path=output_path, start_beat=0.0, end_beat=4.0))
    assert result["output_path"] == output_path

    for _ in range(50):  # rendering happens async in REAPER; poll briefly for the file to land
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            break
        time.sleep(0.2)
    assert os.path.exists(output_path), "render() returned but no file appeared — check action ID 41824"
    assert os.path.getsize(output_path) > 0


# --- Ядро C: state-chunk snapshot — needs a real VST, not a stock FX -------

pytestmark_needs_plugin = pytest.mark.skipif(
    not _LIVE_PLUGIN,
    reason="Set DAW_MCP_LIVE_PLUGIN to an installed VST/VST3 plugin name to run "
    "(e.g. DAW_MCP_LIVE_PLUGIN=Serum) — REAPER's own stock FX aren't VST/CLAP "
    "and may not expose a vst_chunk, so this needs a real one.",
)


@pytestmark_needs_plugin
def test_plugin_snapshot_roundtrip_on_a_real_vst(backend, scratch_track):
    from daw_mcp import commands as cmd

    load_result = backend.load_plugin(
        cmd.LoadPlugin(track=scratch_track, plugin_name=_LIVE_PLUGIN, as_instrument=True)
    )
    fx_ident = load_result["fx_ident"]

    snapshot = backend.snapshot_fx(track=scratch_track, fx_ident=fx_ident)
    assert snapshot.chunk_b64, "snapshot came back empty — check the vst_chunk NamedConfigParm key/buf_sz"

    restore_result = backend.restore_fx(track=scratch_track, fx_ident=fx_ident, snapshot=snapshot)
    assert restore_result["restored"] is True


@pytestmark_needs_plugin
def test_semantic_param_resolution_on_a_real_plugin(backend, scratch_track):
    from daw_mcp import commands as cmd

    load_result = backend.load_plugin(
        cmd.LoadPlugin(track=scratch_track, plugin_name=_LIVE_PLUGIN, as_instrument=True)
    )
    fx_ident = load_result["fx_ident"]

    result = backend.set_plugin_param_semantic(
        track=scratch_track, fx_ident=fx_ident, semantic_name="cutoff", target_value=1000.0
    )
    print(f"\n{_LIVE_PLUGIN}: 'cutoff' resolved to param {result['param']!r} -> {result['formatted']!r}")
