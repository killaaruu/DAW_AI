"""Tests for server.py's thin DSL tool-wrapper bodies — building the right
daw_mcp.commands dataclass / compose IR from flat args and handing it to the
backend. The backend itself is faked (FakeBackend records every call it
gets) so this never touches reapy/REAPER; compose_* tools go through the
real music21/mido stack (already exercised in test_compose.py) since that
part is fully offline and deterministic.
"""

from __future__ import annotations

import pytest

import daw_mcp.server as server_module
from daw_mcp import commands as cmd
from daw_mcp.chains import store as chain_store
from daw_mcp.plugins import catalog as plugin_catalog


class FakeBackend:
    def __init__(self):
        self.calls: list[tuple[str, object]] = []

    def create_project(self, command):
        self.calls.append(("create_project", command))
        return {"name": command.name, "bpm": command.bpm}

    def add_track(self, command):
        self.calls.append(("add_track", command))
        return {"track": command.name, "kind": command.kind}

    def load_plugin(self, command):
        self.calls.append(("load_plugin", command))
        return {"fx_ident": "fake.dll<1"}

    def set_plugin_param(self, command):
        self.calls.append(("set_plugin_param", command))
        return {"param": command.param, "value": command.value}

    def set_plugin_param_semantic(self, **kwargs):
        self.calls.append(("set_plugin_param_semantic", kwargs))
        return {"semantic_name": kwargs["semantic_name"], "actual_value": kwargs["target_value"]}

    def write_notes(self, command):
        self.calls.append(("write_notes", command))
        return {"track": command.track, "n_notes": len(command.notes)}

    def read_notes(self, command):
        self.calls.append(("read_notes", command))
        return {"notes": []}

    def set_eq(self, command):
        self.calls.append(("set_eq", command))
        return {"n_bands": len(command.bands)}

    def render(self, command):
        self.calls.append(("render", command))
        return {"output_path": command.output_path}

    def snapshot_fx(self, track, fx_ident):
        self.calls.append(("snapshot_fx", (track, fx_ident)))
        return chain_store.FxSnapshot(
            fx_ident=fx_ident, fx_name="FakeFX", chunk_key="vst_chunk",
            chunk_b64="Zm9v", platform="linux",
        )

    def restore_fx(self, track, fx_ident, snapshot):
        self.calls.append(("restore_fx", (track, fx_ident, snapshot)))
        return {"restored": True}

    def snapshot_chain(self, track, name):
        self.calls.append(("snapshot_chain", (track, name)))
        return chain_store.ChainSnapshot(name=name, fx_snapshots=[])

    def restore_chain(self, track, chain):
        self.calls.append(("restore_chain", (track, chain)))
        return {"restored_n": len(chain.fx_snapshots)}


@pytest.fixture
def fake_backend(monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr(server_module, "_get_backend", lambda: backend)
    return backend


# --- core: project / track / plugin --------------------------------------


def test_create_project_builds_command(fake_backend):
    result = server_module.create_project(name="My Track", bpm=124.0, time_sig_num=7, time_sig_den=8)
    assert result == {"name": "My Track", "bpm": 124.0}
    _, command = fake_backend.calls[0]
    assert command.time_signature == (7, 8)


def test_add_track(fake_backend):
    result = server_module.add_track(name="Bass", kind="midi")
    assert result == {"track": "Bass", "kind": "midi"}


def test_load_plugin(fake_backend):
    result = server_module.load_plugin(track="Lead", plugin_name="Serum", as_instrument=True)
    assert result == {"fx_ident": "fake.dll<1"}
    _, command = fake_backend.calls[0]
    assert command.as_instrument is True


def test_set_plugin_param(fake_backend):
    result = server_module.set_plugin_param(
        track="Lead", fx_ident="serum.dll<1", param="cutoff", value=0.5, value_kind="normalized"
    )
    assert result == {"param": "cutoff", "value": 0.5}


def test_set_plugin_param_target(fake_backend):
    result = server_module.set_plugin_param_target(
        track="Lead", fx_ident="proq.dll<1", semantic_name="cutoff", target_value=1000.0
    )
    assert result == {"semantic_name": "cutoff", "actual_value": 1000.0}
    _, kwargs = fake_backend.calls[0]
    assert kwargs["profile_cache_path"] == server_module._PROFILE_CACHE_PATH


# --- core: notes / eq / render -------------------------------------------


def test_write_notes_builds_note_events(fake_backend):
    notes = [
        {"pitch": 60, "start_beat": 0.0, "dur_beats": 1.0},
        {"pitch": 64, "start_beat": 1.0, "dur_beats": 1.0, "velocity": 80, "role": "lead"},
    ]
    result = server_module.write_notes(track="Lead", notes=notes)
    assert result == {"track": "Lead", "n_notes": 2}
    _, command = fake_backend.calls[0]
    assert command.notes[0].velocity == 100  # default applied
    assert command.notes[1].velocity == 80
    assert command.notes[1].role == "lead"


def test_read_notes_passes_beat_range(fake_backend):
    server_module.read_notes(track="Lead", start_beat=2.0, end_beat=6.0)
    _, command = fake_backend.calls[0]
    assert (command.start_beat, command.end_beat) == (2.0, 6.0)


def test_set_eq_builds_bands(fake_backend):
    bands = [{"freq_hz": 100.0, "gain_db": -3.0}, {"freq_hz": 5000.0, "gain_db": 2.0, "q": 0.7, "kind": "high_shelf"}]
    result = server_module.set_eq(track="Bass", bands=bands)
    assert result == {"n_bands": 2}
    _, command = fake_backend.calls[0]
    assert command.bands[0].q == 1.0  # default applied
    assert command.bands[1].kind == "high_shelf"


def test_render(fake_backend):
    result = server_module.render(output_path="/tmp/out.wav", start_beat=0.0, end_beat=8.0)
    assert result == {"output_path": "/tmp/out.wav"}
    _, command = fake_backend.calls[0]
    assert (command.start_beat, command.end_beat) == (0.0, 8.0)


# --- compose (real music21/mido, no REAPER involved except the final write) --


def test_compose_progression_writes_notes_and_returns_chord_names(fake_backend):
    result = server_module.compose_progression(
        track="Chords", tonic="F", mode="minor", numerals=["i", "bVI", "bVII", "v"]
    )
    assert result["chords"] == ["i", "bVI", "bVII", "v"]
    call_name, command = fake_backend.calls[0]
    assert call_name == "write_notes"
    assert len(command.notes) > 0


def test_compose_bassline_writes_notes(fake_backend):
    result = server_module.compose_bassline(
        track="Bass", tonic="C", mode="major", numerals=["I", "V"], style="root_quarter"
    )
    assert result["track"] == "Bass"
    assert result["n_notes"] > 0


def test_compose_drums_writes_notes(fake_backend):
    result = server_module.compose_drums(track="Drums", pattern_role="house_four_on_floor", bars=1)
    assert result["n_notes"] > 0


def test_list_drum_patterns_nonempty():
    assert "house_four_on_floor" in server_module.list_drum_patterns()


def test_export_midi_writes_file(tmp_path):
    output_path = str(tmp_path / "out.mid")
    result = server_module.export_midi(
        output_path=output_path,
        bpm=120.0,
        parts=[{"name": "Lead", "notes": [{"pitch": 60, "start_beat": 0.0, "dur_beats": 1.0}]}],
    )
    assert result == {"output_path": output_path, "n_parts": 1}
    import os
    assert os.path.exists(output_path)


# --- plugins (catalog + knowledge) ---------------------------------------


def test_refresh_plugin_catalog_scans_and_caches(monkeypatch, tmp_path):
    catalog_path = str(tmp_path / "catalog.json")
    monkeypatch.setattr(server_module, "_CATALOG_PATH", catalog_path)
    fake_entries = [plugin_catalog.PluginCatalogEntry(fx_ident="proq.dll<1", name="Pro-Q 3")]
    monkeypatch.setattr(plugin_catalog, "scan_installed_plugins", lambda: fake_entries)

    result = server_module.refresh_plugin_catalog()

    assert result == {"n_plugins": 1}
    assert plugin_catalog.load_catalog(catalog_path) == fake_entries


def test_list_installed_plugins_reads_cache(monkeypatch, tmp_path):
    catalog_path = str(tmp_path / "catalog.json")
    monkeypatch.setattr(server_module, "_CATALOG_PATH", catalog_path)
    plugin_catalog.save_catalog(
        [plugin_catalog.PluginCatalogEntry(fx_ident="proq.dll<1", name="Pro-Q 3")], catalog_path
    )

    assert server_module.list_installed_plugins() == ["Pro-Q 3"]


def test_list_installed_plugins_empty_before_refresh(monkeypatch, tmp_path):
    monkeypatch.setattr(server_module, "_CATALOG_PATH", str(tmp_path / "missing.json"))
    assert server_module.list_installed_plugins() == []


def test_suggest_plugin_for_role_uses_installed_catalog(monkeypatch, tmp_path):
    catalog_path = str(tmp_path / "catalog.json")
    monkeypatch.setattr(server_module, "_CATALOG_PATH", catalog_path)
    plugin_catalog.save_catalog(
        [plugin_catalog.PluginCatalogEntry(fx_ident="proq.dll<1", name="FabFilter Pro-Q 3")], catalog_path
    )

    result = server_module.suggest_plugin_for_role(category="eq")

    assert result["fx_name"] == "FabFilter Pro-Q 3"
    assert result["is_fallback"] is False


def test_suggest_plugin_for_role_falls_back_when_nothing_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(server_module, "_CATALOG_PATH", str(tmp_path / "missing.json"))
    result = server_module.suggest_plugin_for_role(category="eq")
    assert result["is_fallback"] is True


# --- write_notes_with_articulation ----------------------------------------


def test_write_notes_with_articulation_prepends_keyswitch(fake_backend):
    notes = [{"pitch": 60, "start_beat": 4.0, "dur_beats": 1.0}]
    articulation_map = {"legato": {"method": "keyswitch", "value": 24}}

    result = server_module.write_notes_with_articulation(
        track="Strings", notes=notes, articulation_map=articulation_map, articulation_name="legato"
    )

    assert result["n_notes"] == 2  # keyswitch note + the original note
    _, command = fake_backend.calls[0]
    assert command.notes[0].pitch == 24
    assert command.notes[0].role == "keyswitch"
    assert command.control_events == []


def test_write_notes_with_articulation_uacc_passes_through_control_event(fake_backend):
    notes = [{"pitch": 60, "start_beat": 4.0, "dur_beats": 1.0}]
    articulation_map = {"sustain": {"method": "uacc", "value": 32}}

    server_module.write_notes_with_articulation(
        track="Strings", notes=notes, articulation_map=articulation_map, articulation_name="sustain"
    )

    _, command = fake_backend.calls[0]
    assert len(command.notes) == 1  # uacc doesn't add a note, only a control event
    assert command.control_events[0].kind == "cc"
    assert command.control_events[0].value == 32


# --- chains (Ядро C) -------------------------------------------------------


def test_save_plugin_snapshot(fake_backend, tmp_path):
    store_path = str(tmp_path / "chains.json")
    server_module._CHAIN_STORE_PATH  # sanity: attribute exists
    import daw_mcp.server as sm
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = store_path
    try:
        result = server_module.save_plugin_snapshot(track="Lead", fx_ident="serum.dll<1", name="my_patch")
        assert result == {"name": "my_patch", "fx_name": "FakeFX"}
        saved = chain_store.load_chain("my_patch", store_path)
        assert saved.fx_snapshots[0].fx_ident == "serum.dll<1"
    finally:
        sm._CHAIN_STORE_PATH = original


def test_flstudio_piano_roll_preview_and_explicit_install(tmp_path):
    preview = server_module.prepare_flstudio_piano_roll_script(
        operation_id="op-1",
        target_identity="pattern:1/channel:2",
        notes=[{"pitch": 60, "time": 0, "length": 480}],
    )

    assert preview["command"]["operations"][0]["kind"] == "create"
    assert "flpianoroll" in preview["script"]

    with pytest.raises(PermissionError, match="approved"):
        server_module.install_flstudio_piano_roll_script(
            operation_id="op-1",
            target_identity="pattern:1/channel:2",
            notes=[{"pitch": 60, "time": 0, "length": 480}],
            destination_dir=str(tmp_path),
        )

    result = server_module.install_flstudio_piano_roll_script(
        operation_id="op-1",
        target_identity="pattern:1/channel:2",
        notes=[{"pitch": 60, "time": 0, "length": 480}],
        destination_dir=str(tmp_path),
        approved=True,
    )
    assert result["operation_id"] == "op-1"
    assert "DAW_AI Apply Notes.pyscript" in result["path"]


def test_flstudio_controller_health_preview_and_explicit_install(tmp_path):
    preview = server_module.prepare_flstudio_controller_script()
    assert preview["read_only"] is True
    assert "def OnInit()" in preview["script"]

    with pytest.raises(PermissionError, match="approved"):
        server_module.install_flstudio_controller_script(str(tmp_path))

    result = server_module.install_flstudio_controller_script(
        str(tmp_path), approved=True
    )
    assert result["read_only"] is True
    assert result["path"].endswith("device_DAW_AI.py")


def test_restore_plugin_snapshot(fake_backend, tmp_path):
    import daw_mcp.server as sm
    store_path = str(tmp_path / "chains.json")
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = store_path
    try:
        chain_store.save_chain(
            chain_store.ChainSnapshot(
                name="my_patch",
                fx_snapshots=[
                    chain_store.FxSnapshot(
                        fx_ident="serum.dll<1", fx_name="Serum", chunk_key="vst_chunk",
                        chunk_b64="Zm9v", platform="linux",
                    )
                ],
            ),
            store_path,
        )
        result = server_module.restore_plugin_snapshot(track="Lead", fx_ident="serum.dll<1", name="my_patch")
        assert result == {"restored": True}
    finally:
        sm._CHAIN_STORE_PATH = original


def test_restore_plugin_snapshot_missing_raises(fake_backend, tmp_path):
    import daw_mcp.server as sm
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = str(tmp_path / "chains.json")
    try:
        with pytest.raises(ValueError, match="No saved plugin snapshot"):
            server_module.restore_plugin_snapshot(track="Lead", fx_ident="serum.dll<1", name="nope")
    finally:
        sm._CHAIN_STORE_PATH = original


def test_save_and_list_and_delete_chain_snapshot(fake_backend, tmp_path):
    import daw_mcp.server as sm
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = str(tmp_path / "chains.json")
    try:
        result = server_module.save_chain_snapshot(track="Lead", name="my_chain")
        assert result == {"name": "my_chain", "n_plugins": 0}
        assert server_module.list_snapshots() == ["my_chain"]

        deleted = server_module.delete_snapshot(name="my_chain")
        assert deleted == {"name": "my_chain", "deleted": True}
        assert server_module.list_snapshots() == []
    finally:
        sm._CHAIN_STORE_PATH = original


def test_restore_chain_snapshot(fake_backend, tmp_path):
    import daw_mcp.server as sm
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = str(tmp_path / "chains.json")
    try:
        chain_store.save_chain(chain_store.ChainSnapshot(name="my_chain", fx_snapshots=[]), sm._CHAIN_STORE_PATH)
        result = server_module.restore_chain_snapshot(track="Lead", name="my_chain")
        assert result == {"restored_n": 0}
    finally:
        sm._CHAIN_STORE_PATH = original


def test_restore_chain_snapshot_missing_raises(fake_backend, tmp_path):
    import daw_mcp.server as sm
    original = sm._CHAIN_STORE_PATH
    sm._CHAIN_STORE_PATH = str(tmp_path / "chains.json")
    try:
        with pytest.raises(ValueError, match="No saved chain snapshot"):
            server_module.restore_chain_snapshot(track="Lead", name="nope")
    finally:
        sm._CHAIN_STORE_PATH = original
