"""Unit tests for ReaperBackend against fake reapy objects.

No live REAPER is available yet (see plan: verification deferred). These
tests exercise the backend's own logic — branching, translation of
ValueError -> NotSupportedError, unit conversions, index matching — against
lightweight fakes that mimic the exact reapy call shapes confirmed by
reading the installed reapy source (see backend.py comments for the
"VERIFY-ON-FIRST-LIVE-RUN" spots these fakes can't validate: the render
action ID and SetTempoTimeSigMarker's argument order).
"""

from __future__ import annotations

import pytest

from daw_mcp import commands as cmd
from daw_mcp.backends.base import BackendNotConnectedError, NotSupportedError
from daw_mcp.backends.reaper import backend as backend_module
from daw_mcp.chains import store as chain_store


class FakeParam:
    def __init__(self, name: str, value: float = 0.5, formatted: str = "0.50"):
        self.name = name
        self.value = value
        self.formatted = formatted
        self.normalized_history: list[float] = []

    def __float__(self) -> float:
        return self.value


class FakeParamsList:
    def __init__(self, params: list[FakeParam]):
        self._params = params

    def __iter__(self):
        return iter(self._params)

    def __len__(self):
        return len(self._params)

    def _resolve(self, key):
        if isinstance(key, str):
            for p in self._params:
                if p.name == key:
                    return p
            raise IndexError(key)
        return self._params[key]

    def __getitem__(self, key):
        param = self._resolve(key)

        # Mimic reapy: fx.params[i].normalized = x must act on the SAME
        # underlying param, so return the real object (fine here — the real
        # FXParam is immutable-float-like but our fake need not be).
        return param

    def __setitem__(self, key, value):
        self._resolve(key).value = value


class FakeFX:
    def __init__(self, index: int, name: str, params: list[FakeParam], ident: str):
        self.index = index
        self.name = name
        self.params = FakeParamsList(params)
        self.n_params = len(params)
        self.ident = ident


class FakeTrack:
    def __init__(self, name: str, index: int = 0):
        self.id = f"track_{name}"
        self.name = name
        self.index = index
        self.fxs: list[FakeFX] = []
        self.items: list = []
        self._midi_items_added = 0

    def add_fx(self, name: str, input_fx: bool = False, even_if_exists: bool = True):
        for fx in self.fxs:
            if fx.name == name and not even_if_exists:
                return fx
        if name == "__missing__":
            raise ValueError(f"Can't find FX named {name}")
        fx = FakeFX(len(self.fxs), name, [], f"{name}<12345")
        self.fxs.append(fx)
        return fx

    def add_midi_item(self, start=0, end=4, quantize=False):
        self._midi_items_added += 1
        item = FakeItem()
        self.items.append(item)
        return item


class FakeNote:
    def __init__(self, pitch, start, end, velocity):
        self.pitch = pitch
        self.start = start
        self.end = end
        self.velocity = velocity


class FakeTake:
    def __init__(self):
        self.id = "take_1"
        self.added_notes: list[dict] = []
        self.notes: list[FakeNote] = []
        self.is_midi = True
        self.sort_called = False

    def add_note(self, start, end, pitch, velocity, unit, sort):
        self.added_notes.append(
            dict(start=start, end=end, pitch=pitch, velocity=velocity, unit=unit, sort=sort)
        )

    def sort_events(self):
        self.sort_called = True

    def beat_to_ppq(self, beat):
        return beat * 960.0  # arbitrary fake ticks-per-beat, just needs to be deterministic


class FakeItem:
    def __init__(self):
        self.active_take = FakeTake()


class FakeProject:
    def __init__(self, tracks: list[FakeTrack] | None = None):
        self.id = "project_1"
        self.tracks = tracks or []
        self.name = "test_project"
        self.bpm = None
        self.info_values: dict[str, float] = {}
        self.info_strings: dict[str, str] = {}
        self.actions_performed: list[int] = []
        self.time_signature = (120.0, 4.0)  # (bpm, numerator) — reapy's own order
        self.is_playing = False
        self.is_recording = False
        self.is_paused = False
        self.play_position = 0.0

    def add_track(self, index: int, name: str):
        track = FakeTrack(name=name, index=index)
        self.tracks.append(track)
        return track

    def set_info_value(self, key, value):
        self.info_values[key] = value

    def set_info_string(self, key, value):
        self.info_strings[key] = value

    def perform_action(self, action_id):
        self.actions_performed.append(action_id)

    def beats_to_time(self, beats):
        return beats * 0.5  # arbitrary fake conversion (120 bpm-ish)

    def time_to_beats(self, seconds):
        return seconds * 2.0  # inverse of the fake above

    def play(self):
        self.is_playing, self.is_recording, self.is_paused = True, False, False

    def stop(self):
        self.is_playing, self.is_recording, self.is_paused = False, False, False

    def record(self):
        self.is_playing, self.is_recording, self.is_paused = True, True, False


@pytest.fixture
def fake_project(monkeypatch):
    project = FakeProject()
    monkeypatch.setattr(backend_module.reapy, "Project", lambda: project)
    monkeypatch.setattr(backend_module.reapy, "dist_api_is_enabled", lambda: True)
    return project


@pytest.fixture
def backend():
    return backend_module.ReaperBackend()


# --- connectivity (found live: REAPER not running raised a raw, confusing
# AttributeError from reapy's empty distant-API proxy module — see backend.py
# and base.py's BackendNotConnectedError docstring) ------------------------


def test_project_raises_clear_error_when_reaper_not_connected(monkeypatch, backend):
    monkeypatch.setattr(backend_module.reapy, "dist_api_is_enabled", lambda: False)
    with pytest.raises(BackendNotConnectedError, match="REAPER isn't reachable"):
        backend.create_project(cmd.CreateProject(name="x", bpm=120.0))


def test_project_proceeds_when_reaper_connected(fake_project, backend):
    # No exception — confirms the connectivity check itself doesn't block
    # the (already-covered) happy path when dist_api_is_enabled() is True.
    backend.create_project(cmd.CreateProject(name="x", bpm=120.0))


# --- create_project ------------------------------------------------------


def test_create_project_standard_time_sig_sets_bpm_and_num(fake_project, backend):
    result = backend.create_project(
        cmd.CreateProject(name="Track1", bpm=124.0, time_signature=(4, 4))
    )
    assert fake_project.bpm == 124.0
    assert fake_project.info_values["PROJECT_TIMESIGNATURE_NUM"] == 4.0
    assert result["bpm"] == 124.0


def test_create_project_nonstandard_time_sig_uses_tempo_marker(fake_project, backend, monkeypatch):
    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "SetTempoTimeSigMarker",
        lambda *args: calls.append(args),
        raising=False,
    )
    backend.create_project(cmd.CreateProject(name="", bpm=90.0, time_signature=(7, 8)))
    assert len(calls) == 1
    # (project_id, ptidx, timepos, measurepos, beatpos, bpm, num, den, linear)
    _, _, _, _, _, bpm, num, den, _ = calls[0]
    assert (bpm, num, den) == (90.0, 7, 8)
    assert "PROJECT_TIMESIGNATURE_NUM" not in fake_project.info_values


# --- add_track -------------------------------------------------------------


def test_add_track_midi_creates_empty_midi_item(fake_project, backend):
    result = backend.add_track(cmd.AddTrack(name="Bass", kind="midi"))
    track = fake_project.tracks[0]
    assert track._midi_items_added == 1
    assert result == {"track": "Bass", "index": 0, "kind": "midi"}


def test_add_track_audio_does_not_create_midi_item(fake_project, backend):
    backend.add_track(cmd.AddTrack(name="Vox", kind="audio"))
    assert fake_project.tracks[0]._midi_items_added == 0


# --- _find_track / _find_fx (called by nearly every backend method) --------


def test_find_track_by_numeric_index(fake_project):
    fake_project.tracks.append(FakeTrack(name="Drums"))
    fake_project.tracks.append(FakeTrack(name="Bass"))
    track = backend_module._find_track(fake_project, "1")
    assert track.name == "Bass"


def test_find_track_by_index_out_of_range_raises(fake_project):
    fake_project.tracks.append(FakeTrack(name="Drums"))
    with pytest.raises(ValueError, match="No track at index"):
        backend_module._find_track(fake_project, "5")


def test_find_track_by_name_not_found_raises(fake_project):
    fake_project.tracks.append(FakeTrack(name="Drums"))
    with pytest.raises(ValueError, match="No track named"):
        backend_module._find_track(fake_project, "Nonexistent")


def test_find_fx_falls_back_to_name_substring_when_no_ident_matches(monkeypatch):
    track = FakeTrack(name="Mix")
    fx = FakeFX(0, "FabFilter Pro-Q 3", [], "proq<1")
    track.fxs.append(fx)
    # Real _fx_ident (not monkeypatched) resolves idents that don't match
    # what the caller asks for — forces the substring-on-name fallback path.
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_GetNamedConfigParm",
        lambda *a: (True, a[0], a[1], a[2], "some.other.ident<1", 256),
        raising=False,
    )
    found = backend_module._find_fx(track, "pro-q")
    assert found is fx


def test_find_fx_no_match_raises(monkeypatch):
    track = FakeTrack(name="Mix")
    track.fxs.append(FakeFX(0, "ReaEQ", [], "reaeq<1"))
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_GetNamedConfigParm",
        lambda *a: (True, a[0], a[1], a[2], "reaeq<1", 256),
        raising=False,
    )
    with pytest.raises(ValueError, match="No FX matching"):
        backend_module._find_fx(track, "serum")


# --- load_plugin -----------------------------------------------------------


def test_load_plugin_returns_fx_ident(fake_project, backend, monkeypatch):
    fake_project.tracks.append(FakeTrack(name="Lead"))
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_GetNamedConfigParm",
        lambda *a: (True, a[0], a[1], a[2], "Serum<999", 256),
        raising=False,
    )
    result = backend.load_plugin(cmd.LoadPlugin(track="Lead", plugin_name="Serum"))
    assert result["fx_name"] == "Serum"
    assert result["fx_ident"] == "Serum<999"


def test_load_plugin_missing_raises_not_supported(fake_project, backend):
    fake_project.tracks.append(FakeTrack(name="Lead"))
    with pytest.raises(NotSupportedError):
        backend.load_plugin(cmd.LoadPlugin(track="Lead", plugin_name="__missing__"))


# --- set_plugin_param -------------------------------------------------------


def _track_with_fx(fake_project, fx_name="Pro-Q 3", params=None, ident="proq<1"):
    track = FakeTrack(name="Mix")
    fx = FakeFX(0, fx_name, params or [], ident)
    track.fxs.append(fx)
    fake_project.tracks.append(track)
    return track, fx


def test_set_plugin_param_semantic_match(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(
        fake_project, params=[FakeParam("Band 1 Freq", 1000.0, "1.00 kHz")]
    )
    monkeypatch.setattr(
        backend_module,
        "_fx_ident",
        lambda t, i: "proq<1",
    )
    result = backend.set_plugin_param(
        cmd.SetPluginParam(
            track="Mix", fx_ident="proq<1", param="freq", value=2000.0, value_kind="semantic"
        )
    )
    assert fx.params[0].value == 2000.0
    assert result["param"] == "Band 1 Freq"


def test_set_plugin_param_unmatched_semantic_raises(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(fake_project, params=[FakeParam("Mix", 1.0)])
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "proq<1")
    with pytest.raises(ValueError):
        backend.set_plugin_param(
            cmd.SetPluginParam(
                track="Mix",
                fx_ident="proq<1",
                param="nonexistent_knob",
                value=1.0,
                value_kind="semantic",
            )
        )


def test_set_plugin_param_normalized_calls_normalized_setter(fake_project, backend, monkeypatch):
    class NormParam(FakeParam):
        def __init__(self, name):
            super().__init__(name)
            self._normalized = None

        @property
        def normalized(self):
            return self._normalized

        @normalized.setter
        def normalized(self, value):
            self._normalized = value

    track, fx = _track_with_fx(fake_project, params=[NormParam("Cutoff")])
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "proq<1")
    backend.set_plugin_param(
        cmd.SetPluginParam(
            track="Mix", fx_ident="proq<1", param="Cutoff", value=0.75, value_kind="normalized"
        )
    )
    assert fx.params[0]._normalized == 0.75


# --- write_notes / read_notes ------------------------------------------------


def test_write_notes_uses_beats_unit_and_sorts_once(fake_project, backend):
    track = FakeTrack(name="Bass")
    fake_project.tracks.append(track)
    notes = [
        {"pitch": 36, "start_beat": 0.0, "dur_beats": 1.0, "velocity": 110},
        {"pitch": 38, "start_beat": 1.0, "dur_beats": 0.5},
    ]
    result = backend.write_notes(cmd.WriteNotes(
        track="Bass",
        notes=[
            cmd.NoteEvent(
                pitch=n["pitch"],
                start_beat=n["start_beat"],
                dur_beats=n["dur_beats"],
                velocity=n.get("velocity", 100),
            )
            for n in notes
        ],
    ))
    take = track.items[0].active_take
    assert len(take.added_notes) == 2
    assert take.added_notes[0]["unit"] == "beats"
    assert take.added_notes[0]["end"] == 1.0
    assert take.sort_called is True
    assert result["notes_written"] == 2
    assert result["control_events_written"] == 0


def test_write_notes_inserts_cc_event_via_raw_midi_insert_cc(fake_project, backend, monkeypatch):
    track = FakeTrack(name="Strings")
    fake_project.tracks.append(track)
    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "MIDI_InsertCC",
        lambda *args: calls.append(args),
        raising=False,
    )

    result = backend.write_notes(cmd.WriteNotes(
        track="Strings",
        notes=[],
        control_events=[cmd.ControlEvent(kind="cc", start_beat=2.0, number=32, value=64, channel=1)],
    ))

    assert result["control_events_written"] == 1
    assert len(calls) == 1
    take_id, selected, muted, ppqpos, chanmsg, chan, msg2, msg3 = calls[0]
    assert take_id == "take_1"
    assert ppqpos == 2.0 * 960.0
    assert chanmsg == 0xB0
    assert chan == 1
    assert msg2 == 32
    assert msg3 == 64


def test_write_notes_inserts_program_change_with_zero_msg3(fake_project, backend, monkeypatch):
    track = FakeTrack(name="Strings")
    fake_project.tracks.append(track)
    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "MIDI_InsertCC",
        lambda *args: calls.append(args),
        raising=False,
    )

    backend.write_notes(cmd.WriteNotes(
        track="Strings",
        notes=[],
        control_events=[cmd.ControlEvent(kind="program_change", start_beat=0.0, number=5)],
    ))

    _, _, _, _, chanmsg, _, msg2, msg3 = calls[0]
    assert chanmsg == 0xC0
    assert msg2 == 5
    assert msg3 == 0  # value is meaningless for program_change, must not leak through


def test_read_notes_converts_seconds_to_beats_and_filters_range(fake_project, backend):
    track = FakeTrack(name="Bass")
    item = FakeItem()
    item.active_take.notes = [
        FakeNote(pitch=36, start=0.0, end=0.5, velocity=100),   # beat 0..1
        FakeNote(pitch=38, start=1.0, end=1.25, velocity=90),   # beat 2..2.5
    ]
    track.items.append(item)
    track.project = fake_project
    fake_project.tracks.append(track)

    result = backend.read_notes(cmd.ReadNotes(track="Bass", start_beat=1.5, end_beat=10.0))
    assert len(result["notes"]) == 1
    assert result["notes"][0]["pitch"] == 38
    assert result["notes"][0]["start_beat"] == 2.0


def test_read_notes_skips_non_midi_takes(fake_project, backend):
    track = FakeTrack(name="Vox")
    item = FakeItem()
    item.active_take.is_midi = False
    item.active_take.notes = [FakeNote(pitch=60, start=0.0, end=1.0, velocity=100)]
    track.items.append(item)
    track.project = fake_project
    fake_project.tracks.append(track)

    result = backend.read_notes(cmd.ReadNotes(track="Vox"))
    assert result["notes"] == []


def test_read_notes_excludes_note_starting_at_or_after_end_beat(fake_project, backend):
    track = FakeTrack(name="Bass")
    item = FakeItem()
    item.active_take.notes = [
        FakeNote(pitch=36, start=0.0, end=0.5, velocity=100),  # beat 0
        FakeNote(pitch=40, start=2.0, end=2.5, velocity=100),  # beat 4 (fake conversion: *2)
    ]
    track.items.append(item)
    track.project = fake_project
    fake_project.tracks.append(track)

    result = backend.read_notes(cmd.ReadNotes(track="Bass", end_beat=4.0))
    assert [n["pitch"] for n in result["notes"]] == [36]


# --- set_eq ------------------------------------------------------------------


def test_set_eq_maps_bands_to_freq_gain_q_params(fake_project, backend):
    track = FakeTrack(name="Bass")
    fx = FakeFX(
        0,
        "ReaEQ",
        [
            FakeParam("Freq1"), FakeParam("Gain1"), FakeParam("Q1"),
            FakeParam("Freq2"), FakeParam("Gain2"), FakeParam("Q2"),
        ],
        "reaeq<1",
    )
    track.fxs.append(fx)
    fake_project.tracks.append(track)

    result = backend.set_eq(cmd.SetEq(
        track="Bass",
        bands=[cmd.EqBand(freq_hz=100.0, gain_db=-3.0, q=0.7)],
    ))
    assert fx.params[0].value == 100.0   # Freq1
    assert fx.params[1].value == -3.0    # Gain1
    assert fx.params[2].value == 0.7     # Q1
    assert result["bands_set"] == 1


def test_set_eq_raises_when_not_enough_bands_available(fake_project, backend):
    track = FakeTrack(name="Bass")
    fx = FakeFX(0, "ReaEQ", [FakeParam("Freq1"), FakeParam("Gain1")], "reaeq<1")
    track.fxs.append(fx)
    fake_project.tracks.append(track)

    with pytest.raises(NotSupportedError):
        backend.set_eq(cmd.SetEq(
            track="Bass",
            bands=[
                cmd.EqBand(freq_hz=100.0, gain_db=-3.0),
                cmd.EqBand(freq_hz=5000.0, gain_db=2.0),  # no 2nd freq/gain param
            ],
        ))


def test_set_eq_rejects_nonbell_kind(fake_project, backend):
    track = FakeTrack(name="Bass")
    fx = FakeFX(0, "ReaEQ", [FakeParam("Freq1"), FakeParam("Gain1")], "reaeq<1")
    track.fxs.append(fx)
    fake_project.tracks.append(track)

    with pytest.raises(NotSupportedError):
        backend.set_eq(cmd.SetEq(
            track="Bass",
            bands=[cmd.EqBand(freq_hz=100.0, gain_db=-3.0, kind="high_shelf")],
        ))


# --- render ------------------------------------------------------------------


def test_render_wav_entire_project(fake_project, backend):
    result = backend.render(cmd.Render(output_path="/tmp/out/song.wav"))
    assert fake_project.info_strings["RENDER_FILE"] == "/tmp/out"
    assert fake_project.info_strings["RENDER_PATTERN"] == "song"
    assert fake_project.info_strings["RENDER_FORMAT"] == "evaw"
    assert fake_project.info_values["RENDER_BOUNDSFLAG"] == 1.0
    assert fake_project.actions_performed == [backend_module._RENDER_ACTION_ID]
    assert result["output_path"] == "/tmp/out/song.wav"


def test_render_with_beat_range_sets_custom_bounds(fake_project, backend):
    backend.render(cmd.Render(output_path="/tmp/out/clip.wav", start_beat=4.0, end_beat=8.0))
    assert fake_project.info_values["RENDER_BOUNDSFLAG"] == 0.0
    assert fake_project.info_values["RENDER_STARTPOS"] == 2.0  # fake beats_to_time: *0.5
    assert fake_project.info_values["RENDER_ENDPOS"] == 4.0


def test_render_unsupported_format_raises(fake_project, backend):
    with pytest.raises(NotSupportedError):
        backend.render(cmd.Render(output_path="/tmp/out/song.ogg"))


# --- Ф9: get_status / transport_play / transport_stop / transport_record ----


def test_get_status_reports_bpm_time_sig_and_tracks(fake_project, backend):
    fake_project.time_signature = (124.0, 7.0)
    fake_project.tracks.append(FakeTrack(name="Lead"))
    fake_project.tracks[0].fxs.append(FakeFX(0, "Serum", [], "serum<1"))

    status = backend.get_status()

    assert status == {
        "connected": True,
        "bpm": 124.0,
        "time_sig_num": 7.0,
        "is_playing": False,
        "is_recording": False,
        "is_paused": False,
        "play_position_beats": 0.0,
        "tracks": [{"name": "Lead", "index": 0, "n_fx": 1}],
    }


def test_get_status_raises_clear_error_when_reaper_not_connected(monkeypatch, backend):
    monkeypatch.setattr(backend_module.reapy, "dist_api_is_enabled", lambda: False)
    with pytest.raises(BackendNotConnectedError):
        backend.get_status()


def test_transport_play(fake_project, backend):
    result = backend.transport_play()
    assert fake_project.is_playing is True
    assert result == {"is_playing": True}


def test_transport_stop(fake_project, backend):
    fake_project.play()
    result = backend.transport_stop()
    assert fake_project.is_playing is False
    assert result == {"is_playing": False}


def test_transport_record(fake_project, backend):
    result = backend.transport_record()
    assert fake_project.is_recording is True
    assert result == {"is_recording": True}


# --- set_plugin_param_semantic (Ядро B) --------------------------------------


class LogFreqFakeParam(FakeParam):
    """Simulates a logarithmic frequency knob for the binary-search test:
    normalized 0..1 maps exponentially to 20 Hz..20 kHz — deliberately
    nonlinear, since that's exactly the case set_param_by_target_value
    exists to handle without needing to know the taper.
    """

    def __init__(self, name: str = "Cutoff"):
        super().__init__(name)
        self._normalized = 0.5

    @property
    def normalized(self):
        return self._normalized

    @normalized.setter
    def normalized(self, value):
        self._normalized = value

    @property
    def formatted(self):
        freq = 20.0 * (1000.0 ** self._normalized)
        return f"{freq:.1f} Hz"

    @formatted.setter
    def formatted(self, value):
        pass  # computed dynamically from _normalized — ignore FakeParam.__init__'s assignment


def test_set_plugin_param_semantic_converges_and_caches_profile(
    fake_project, backend, monkeypatch, tmp_path
):
    track, fx = _track_with_fx(fake_project, fx_name="Serum", params=[LogFreqFakeParam("Cutoff")])
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "serum<1")

    cache_path = str(tmp_path / "profiles.json")
    result = backend.set_plugin_param_semantic(
        track="Mix",
        fx_ident="serum<1",
        semantic_name="cutoff",
        target_value=1000.0,
        profile_cache_path=cache_path,
    )
    assert result["actual_value"] == pytest.approx(1000.0, abs=1.0)
    assert result["param"] == "Cutoff"

    from daw_mcp.plugins import registry as plugin_registry

    profiles = plugin_registry.load_profiles(cache_path)
    assert "serum<1" in profiles
    assert profiles["serum<1"].semantic_map["cutoff"].param_name == "Cutoff"


def test_set_plugin_param_semantic_unresolved_raises(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(fake_project, params=[FakeParam("Mystery Knob")])
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "x<1")
    with pytest.raises(ValueError):
        backend.set_plugin_param_semantic(
            track="Mix", fx_ident="x<1", semantic_name="cutoff", target_value=1000.0
        )


# --- snapshot_fx / restore_fx / snapshot_chain / restore_chain (Ядро C) -----


def test_snapshot_fx_captures_chunk(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(fake_project, fx_name="Serum", ident="serum.dll<111")
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "serum.dll<111")
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_GetNamedConfigParm",
        lambda track_id, fx_index, key, buf, buf_sz: (True, track_id, fx_index, key, "QUJDREVG", buf_sz),
        raising=False,
    )

    snapshot = backend.snapshot_fx(track="Mix", fx_ident="serum.dll<111")

    assert snapshot.fx_ident == "serum.dll<111"
    assert snapshot.fx_name == "Serum"
    assert snapshot.chunk_key == "vst_chunk"
    assert snapshot.chunk_b64 == "QUJDREVG"
    assert snapshot.platform == chain_store.current_platform()


def test_restore_fx_writes_chunk_when_plugin_matches(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(fake_project, fx_name="Serum", ident="serum.dll<999")
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "serum.dll<999")
    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_SetNamedConfigParm",
        lambda track_id, fx_index, key, value: calls.append((track_id, fx_index, key, value)),
        raising=False,
    )
    snapshot = chain_store.FxSnapshot(
        fx_ident="serum.dll<111",  # different instance suffix, same plugin
        fx_name="Serum",
        chunk_key="vst_chunk",
        chunk_b64="QUJDREVG",
        platform=chain_store.current_platform(),
    )

    result = backend.restore_fx(track="Mix", fx_ident="serum.dll<999", snapshot=snapshot)

    assert result == {"fx_name": "Serum", "restored": True}
    assert len(calls) == 1
    assert calls[0][2] == "vst_chunk"
    assert calls[0][3] == "QUJDREVG"


def test_restore_fx_refuses_mismatched_plugin(fake_project, backend, monkeypatch):
    track, fx = _track_with_fx(fake_project, fx_name="Kontakt", ident="kontakt.dll<1")
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: "kontakt.dll<1")
    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_SetNamedConfigParm",
        lambda *a: calls.append(a),
        raising=False,
    )
    snapshot = chain_store.FxSnapshot(
        fx_ident="serum.dll<111",
        fx_name="Serum",
        chunk_key="vst_chunk",
        chunk_b64="QUJD",
        platform=chain_store.current_platform(),
    )

    with pytest.raises(ValueError):
        backend.restore_fx(track="Mix", fx_ident="kontakt.dll<1", snapshot=snapshot)
    assert calls == []  # never attempted the write


def test_snapshot_chain_captures_every_fx_in_order(fake_project, backend, monkeypatch):
    track = FakeTrack(name="Mix")
    fx1 = FakeFX(0, "ReaEQ", [], "reaeq<1")
    fx2 = FakeFX(1, "Serum", [], "serum<2")
    track.fxs = [fx1, fx2]
    fake_project.tracks.append(track)

    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: f"fx_at_index_{i}")
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_GetNamedConfigParm",
        lambda track_id, fx_index, key, buf, buf_sz: (True, track_id, fx_index, key, f"chunk{fx_index}", buf_sz),
        raising=False,
    )

    chain = backend.snapshot_chain(track="Mix", name="my chain")

    assert chain.name == "my chain"
    assert [s.fx_ident for s in chain.fx_snapshots] == ["fx_at_index_0", "fx_at_index_1"]
    assert [s.chunk_b64 for s in chain.fx_snapshots] == ["chunk0", "chunk1"]


def test_restore_chain_matches_position_by_position(fake_project, backend, monkeypatch):
    track = FakeTrack(name="Mix")
    fx1 = FakeFX(0, "ReaEQ", [], "reaeq<1")
    fx2 = FakeFX(1, "Serum", [], "serum<2")
    track.fxs = [fx1, fx2]
    fake_project.tracks.append(track)
    monkeypatch.setattr(backend_module, "_fx_ident", lambda t, i: f"fx_at_index_{i}")

    calls = []
    monkeypatch.setattr(
        backend_module.RPR,
        "TrackFX_SetNamedConfigParm",
        lambda track_id, fx_index, key, value: calls.append(fx_index),
        raising=False,
    )
    plat = chain_store.current_platform()
    chain = chain_store.ChainSnapshot(
        name="my chain",
        fx_snapshots=[
            chain_store.FxSnapshot("fx_at_index_0", "ReaEQ", "vst_chunk", "c0", plat),
            chain_store.FxSnapshot("fx_at_index_1", "Serum", "vst_chunk", "c1", plat),
        ],
    )

    result = backend.restore_chain(track="Mix", chain=chain)

    assert result == {"track": "Mix", "chain": "my chain", "fx_restored": 2}
    assert calls == [0, 1]


def test_restore_chain_raises_when_track_has_fewer_fx(fake_project, backend, monkeypatch):
    track = FakeTrack(name="Mix")
    track.fxs = [FakeFX(0, "ReaEQ", [], "reaeq<1")]
    fake_project.tracks.append(track)

    plat = chain_store.current_platform()
    chain = chain_store.ChainSnapshot(
        name="my chain",
        fx_snapshots=[
            chain_store.FxSnapshot("a<1", "A", "vst_chunk", "c0", plat),
            chain_store.FxSnapshot("b<2", "B", "vst_chunk", "c1", plat),
        ],
    )
    with pytest.raises(ValueError):
        backend.restore_chain(track="Mix", chain=chain)
