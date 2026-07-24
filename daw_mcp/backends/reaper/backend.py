"""REAPER backend: implements the unified DawBackend interface on top of
`reapy`.

Architecture note (discovered while building this): reapy's *distant API* —
the socket bridge used when this process runs outside REAPER (our case: this
runs in WSL/Linux, REAPER runs as a native Windows app; WSL2's localhost
forwarding makes the socket connection work transparently) — doesn't just
expose reapy's pythonic object wrappers (Project/Track/FX/...). It also
transparently proxies *every* raw ReaScript function via
`reapy.reascript_api` (see reapy/reascript_api.py: it builds `__all__` from
whatever `RPR_*` functions REAPER's embedded Python API reports, then wraps
each one to run over the same RPC channel). That means the low-level calls
Ядро B/C/D need later (TrackFX_GetNamedConfigParm for state chunks,
EnumInstalledFX for the plugin catalog, TrackFX_GetParamIdent for stable
handles, ...) are already reachable through reapy — no separate Lua/JSON-IPC
bridge (à la total-reaper-mcp) needs to be forked or maintained. reapy alone
is a sufficient and simpler REAPER access layer.

Two spots below are flagged VERIFY-ON-FIRST-LIVE-RUN: the render action ID
and the SetTempoTimeSigMarker argument order. Both are stable, widely-relied-
upon parts of the ReaScript API, but neither reapy's object model nor this
codebase has exercised them against a live REAPER instance yet (project
policy per the plan: verification deferred until REAPER is installed).
"""

from __future__ import annotations

import os
from typing import Any

import reapy
from reapy import reascript_api as RPR

from daw_mcp import commands as cmd
from daw_mcp.backends.base import BackendNotConnectedError, DawBackend, NotSupportedError
from daw_mcp.chains import store as chain_store
from daw_mcp.plugins import paramnames
from daw_mcp.plugins import registry as plugin_registry

# Which NamedConfigParm key snapshot_fx/restore_fx read/write. VST2/VST3 use
# "vst_chunk"; CLAP plugins would need "clap_chunk" instead — format
# detection isn't wired up yet (Ф3's catalog only tracks name/fx_ident, not
# format), so this defaults to the common VST2/VST3 case.
# VERIFY-ON-FIRST-LIVE-RUN.
_CHUNK_KEY = "vst_chunk"

# RENDER_FORMAT accepts a raw (non-base64) 4-byte sink code for default
# settings, but REAPER wants it byte-reversed relative to the fourCC names
# documented for RENDER_FORMAT2 (e.g. "wave" -> "evaw", "mp3l" -> "l3pm").
# Only the two most common targets are mapped; anything else is rejected
# rather than guessed. VERIFY-ON-FIRST-LIVE-RUN.
_RENDER_FORMAT_BY_EXT = {
    ".wav": "evaw",
    ".mp3": "l3pm",
}

# Action ID for "File: Render project, using the most recent render
# settings" — one of the most commonly cited action IDs in REAPER headless-
# rendering scripts. VERIFY-ON-FIRST-LIVE-RUN.
_RENDER_ACTION_ID = 41824

# ReaScript status-byte codes for MIDI_InsertCC's chanmsg param — 0xB0
# selects the CC message type, 0xC0 selects Program Change. The actual
# MIDI channel (0-15) is a separate argument (`chan`), not folded into
# chanmsg. VERIFY-ON-FIRST-LIVE-RUN: reapy has no add_note-equivalent
# wrapper for CC/PC (only .notes/.add_note), so this goes through the raw
# ReaScript call directly.
_CHANMSG_BY_KIND = {"cc": 0xB0, "program_change": 0xC0}


def _project() -> "reapy.Project":
    # Cheap, local, no-network check (just reads a cached selected-client
    # reference — see reapy/tools/_inside_reaper.py) — do this BEFORE
    # touching anything that would otherwise surface as a confusing
    # AttributeError on reapy's empty distant-API proxy module. Found live:
    # calling a REAPER-backed tool with no REAPER running raised
    # "module 'reapy.reascript_api' has no attribute 'EnumProjects'".
    if not reapy.dist_api_is_enabled():
        raise BackendNotConnectedError(
            "REAPER isn't reachable. Start REAPER, and make sure reapy's "
            "distant API is enabled — run once inside REAPER: "
            "python -c \"import reapy; reapy.configure_reaper()\" "
            "then restart REAPER (see README setup step 2)."
        )
    return reapy.Project()


def _find_track(project: "reapy.Project", track_ref: cmd.TrackId) -> "reapy.Track":
    """Resolve a TrackId (index-as-string or track name) to a reapy Track."""
    if track_ref.isdigit():
        index = int(track_ref)
        if index >= len(project.tracks):
            raise ValueError(f"No track at index {index} (project has {len(project.tracks)})")
        return project.tracks[index]
    for track in project.tracks:
        if track.name == track_ref:
            return track
    raise ValueError(f"No track named {track_ref!r}")


def _fx_ident(track: "reapy.Track", fx_index: int) -> str:
    # TrackFX_GetNamedConfigParm(track, fx, parmname, buf, buf_sz) takes 5
    # input args; the SWIG-style binding returns (retval, *args_with_buf),
    # i.e. a 6-tuple with the filled buffer at index 4 (mirrors the exact
    # pattern reapy itself uses for GetFormattedParamValue — see fx_param.py
    # FXParam.formatted, a 5-input-arg call returning a 6-tuple, buf @ [4]).
    _, _, _, _, ident, _ = RPR.TrackFX_GetNamedConfigParm(
        track.id, fx_index, "fx_ident", "", 256
    )
    return ident


def _find_fx(track: "reapy.Track", fx_ref: cmd.FxIdent) -> "reapy.FX":
    """Resolve an fx_ident (or, before the Ядро B/D catalog exists, a plain
    substring of the FX name) to a reapy FX instance on this track.
    """
    for fx in track.fxs:
        if _fx_ident(track, fx.index) == fx_ref:
            return fx
    for fx in track.fxs:
        if fx_ref.lower() in fx.name.lower():
            return fx
    raise ValueError(f"No FX matching {fx_ref!r} on track {track.name!r}")


def _find_param_indices(fx: "reapy.FX", keyword: str) -> list[int]:
    """Resolve a keyword against this FX's param names — see
    daw_mcp.plugins.paramnames for the matching rules (short keywords like
    "q" need an exact match; longer ones match as a substring).
    """
    return paramnames.find_matching_indices([p.name for p in fx.params], keyword)


class ReaperBackend(DawBackend):
    """DawBackend implementation for REAPER. Assumes reapy's distant API is
    already enabled (see README: `reapy.configure_reaper()` run once inside
    REAPER) and REAPER is running with a project open.
    """

    def create_project(self, command: cmd.CreateProject) -> dict[str, Any]:
        # There's no scriptable "spawn a brand-new empty project" call we can
        # verify safely without a live REAPER to test against (risk: a wrong
        # guessed action ID could do something unintended). Instead we
        # configure the CURRENTLY OPEN project's tempo/time-signature/name —
        # the agent is expected to operate within the user's running REAPER
        # session, same as every other command here.
        project = _project()
        project.bpm = command.bpm

        num, den = command.time_signature
        if den == 4:
            # project.time_signature is read-only in reapy (no setter found
            # in the installed version); the numerator-only, denominator=4
            # case is set via the BPI info value instead.
            project.set_info_value("PROJECT_TIMESIGNATURE_NUM", float(num))
        else:
            # Non-standard denominator (7/8, 5/4, ...) needs a full tempo/
            # time-sig marker at time 0. VERIFY-ON-FIRST-LIVE-RUN.
            RPR.SetTempoTimeSigMarker(
                project.id, -1, 0.0, -1, -1, command.bpm, num, den, False
            )

        if command.name:
            project.set_info_string("RENDER_PATTERN", command.name)

        return {
            "project": project.name or "(unsaved)",
            "bpm": command.bpm,
            "time_signature": list(command.time_signature),
        }

    def add_track(self, command: cmd.AddTrack) -> dict[str, Any]:
        project = _project()
        track = project.add_track(index=len(project.tracks), name=command.name)
        if command.kind == "midi":
            track.add_midi_item(start=0, end=4, quantize=False)
        return {
            "track": track.name,
            "index": track.index,
            "kind": command.kind,
        }

    def load_plugin(self, command: cmd.LoadPlugin) -> dict[str, Any]:
        track = _find_track(_project(), command.track)
        try:
            fx = track.add_fx(command.plugin_name)
        except ValueError as exc:
            raise NotSupportedError(
                f"Plugin {command.plugin_name!r} is not installed/scannable "
                f"in this REAPER — see Ядро D (plugin inventory, Phase 3)."
            ) from exc
        return {
            "track": track.name,
            "fx_ident": _fx_ident(track, fx.index),
            "fx_name": fx.name,
            "n_params": fx.n_params,
        }

    def set_plugin_param(self, command: cmd.SetPluginParam) -> dict[str, Any]:
        track = _find_track(_project(), command.track)
        fx = _find_fx(track, command.fx_ident)

        # Resolve through Ядро B's adapter registry — same synonym table
        # set_plugin_param_target uses, so e.g. a plugin whose resonance
        # knob is literally named "Q" still resolves when param="resonance"
        # (a plain substring match against the literal string wouldn't).
        if command.value_kind == "semantic":
            param_names = [p.name for p in fx.params]
            index = plugin_registry.resolve_semantic_param(param_names, command.param)
            if index is None:
                raise ValueError(
                    f"No param on {fx.name!r} resolves to {command.param!r}. "
                    f"For robust unit-based control use set_plugin_param_target instead."
                )
            param_ref: int | str = index
        else:
            param_ref = command.param

        if command.value_kind == "normalized":
            fx.params[param_ref].normalized = command.value
        else:
            fx.params[param_ref] = command.value

        param = fx.params[param_ref]
        return {
            "fx_name": fx.name,
            "param": param.name,
            "value": float(param),
            "formatted": param.formatted,
        }

    def write_notes(self, command: cmd.WriteNotes) -> dict[str, Any]:
        track = _find_track(_project(), command.track)
        if not track.items:
            track.add_midi_item(start=0, end=4, quantize=False)
        take = track.items[0].active_take

        for note in command.notes:
            take.add_note(
                start=note.start_beat,
                end=note.start_beat + note.dur_beats,
                pitch=note.pitch,
                velocity=note.velocity,
                unit="beats",
                sort=False,
            )
        for event in command.control_events:
            # take.beat_to_ppq() expects a beat position measured from the
            # take's own start; every item this backend creates or reuses
            # starts at beat 0 (see add_midi_item(start=0, ...) above), so
            # event.start_beat passes straight through — same take-starts-
            # at-0 assumption note-writing above already relies on via
            # add_note's unit="beats".
            chanmsg = _CHANMSG_BY_KIND[event.kind]
            msg3 = 0 if event.kind == "program_change" else event.value
            RPR.MIDI_InsertCC(
                take.id, False, False, take.beat_to_ppq(event.start_beat),
                chanmsg, event.channel, event.number, msg3,
            )
        take.sort_events()

        return {
            "track": track.name,
            "notes_written": len(command.notes),
            "control_events_written": len(command.control_events),
        }

    def read_notes(self, command: cmd.ReadNotes) -> dict[str, Any]:
        track = _find_track(_project(), command.track)
        project = track.project
        notes: list[dict[str, Any]] = []
        for item in track.items:
            take = item.active_take
            if not take.is_midi:
                continue
            for note in take.notes:
                start_beat = project.time_to_beats(note.start)
                if command.start_beat is not None and start_beat < command.start_beat:
                    continue
                if command.end_beat is not None and start_beat >= command.end_beat:
                    continue
                notes.append(
                    {
                        "pitch": note.pitch,
                        "start_beat": start_beat,
                        "dur_beats": project.time_to_beats(note.end) - start_beat,
                        "velocity": note.velocity,
                    }
                )
        return {"track": track.name, "notes": notes}

    def set_eq(self, command: cmd.SetEq) -> dict[str, Any]:
        track = _find_track(_project(), command.track)
        fx = track.add_fx("ReaEQ", even_if_exists=False)

        freq_idx = _find_param_indices(fx, "freq")
        gain_idx = _find_param_indices(fx, "gain")
        q_idx = _find_param_indices(fx, "q")

        bands_set = 0
        for i, band in enumerate(command.bands):
            if i >= len(freq_idx) or i >= len(gain_idx):
                raise NotSupportedError(
                    f"ReaEQ on this REAPER build doesn't expose a "
                    f"freq/gain param pair for band {i} — got "
                    f"{len(freq_idx)} freq and {len(gain_idx)} gain params. "
                    f"VERIFY-ON-FIRST-LIVE-RUN."
                )
            fx.params[freq_idx[i]] = band.freq_hz
            fx.params[gain_idx[i]] = band.gain_db
            if i < len(q_idx):
                fx.params[q_idx[i]] = band.q
            if band.kind != "bell":
                # Filter-type (shelf/high-pass/...) enum values are plugin-
                # version-specific and unverified without a live instance —
                # deferred rather than guessed.
                raise NotSupportedError(
                    f"set_eq band kind {band.kind!r} is not yet supported — "
                    f"only 'bell' is implemented until this is verified "
                    f"live (Ядро B, Phase 4)."
                )
            bands_set += 1

        return {"track": track.name, "fx_name": fx.name, "bands_set": bands_set}

    def render(self, command: cmd.Render) -> dict[str, Any]:
        project = _project()
        ext = os.path.splitext(command.output_path)[1].lower()
        render_format = _RENDER_FORMAT_BY_EXT.get(ext)
        if render_format is None:
            raise NotSupportedError(
                f"Render format {ext!r} isn't mapped yet — supported: "
                f"{sorted(_RENDER_FORMAT_BY_EXT)}."
            )

        directory, filename = os.path.split(command.output_path)
        pattern, _ = os.path.splitext(filename)
        project.set_info_string("RENDER_FILE", directory or ".")
        project.set_info_string("RENDER_PATTERN", pattern)
        project.set_info_string("RENDER_FORMAT", render_format)

        if command.start_beat is not None and command.end_beat is not None:
            project.set_info_value("RENDER_BOUNDSFLAG", 0.0)
            project.set_info_value(
                "RENDER_STARTPOS", project.beats_to_time(command.start_beat)
            )
            project.set_info_value(
                "RENDER_ENDPOS", project.beats_to_time(command.end_beat)
            )
        else:
            project.set_info_value("RENDER_BOUNDSFLAG", 1.0)  # entire project

        project.perform_action(_RENDER_ACTION_ID)

        return {"output_path": command.output_path}

    # --- Ф9: transport/status — deliberately NOT MCP tools (see server.py's
    # comment on chat_app/backend/server.py's direct, non-MCP endpoints).
    # These back deterministic UI actions (play/stop/record, a status panel)
    # that shouldn't cost an LLM round-trip; the agent-facing MCP surface
    # doesn't need them. All read through reapy's own public Project API —
    # no raw RPR.* calls here, unlike the CC/PC and fx_ident code above. ---

    def get_status(self) -> dict[str, Any]:
        project = _project()
        bpm, time_sig_num = project.time_signature
        tracks = [{"name": t.name, "index": t.index, "n_fx": len(t.fxs)} for t in project.tracks]
        return {
            "connected": True,
            "bpm": bpm,
            "time_sig_num": time_sig_num,
            "is_playing": project.is_playing,
            "is_recording": project.is_recording,
            "is_paused": project.is_paused,
            "play_position_beats": project.time_to_beats(project.play_position),
            "tracks": tracks,
        }

    def transport_play(self) -> dict[str, Any]:
        _project().play()
        return {"is_playing": True}

    def transport_stop(self) -> dict[str, Any]:
        _project().stop()
        return {"is_playing": False}

    def transport_record(self) -> dict[str, Any]:
        _project().record()
        return {"is_recording": True}

    # --- Ядро B: semantic param control (not part of the DAW-agnostic
    # DawBackend contract — this is a REAPER/reapy-specific enhancement on
    # top of the basic set_plugin_param, not something every backend needs
    # to support the same way, e.g. FL Studio's offline backend has no live
    # params to binary-search at all). ---

    def set_plugin_param_semantic(
        self,
        track: cmd.TrackId,
        fx_ident: cmd.FxIdent,
        semantic_name: str,
        target_value: float,
        profile_cache_path: str | None = None,
    ) -> dict[str, Any]:
        """Set a plugin param by SEMANTIC NAME to an actual target unit
        value (e.g. semantic_name="cutoff", target_value=1000.0 meaning
        1000 Hz) — robust to unknown/nonlinear tapers via binary search
        against the plugin's own formatted-value readout (see
        daw_mcp.plugins.registry). If profile_cache_path is given, the
        discovered semantic->param mapping is cached there so later calls
        for the same plugin instance don't need to re-resolve it.
        """
        track_obj = _find_track(_project(), track)
        fx = _find_fx(track_obj, fx_ident)
        param_names = [p.name for p in fx.params]

        index = plugin_registry.resolve_semantic_param(param_names, semantic_name)
        if index is None:
            known = plugin_registry.SEMANTIC_SYNONYMS.get(semantic_name, [semantic_name])
            raise ValueError(
                f"No param on {fx.name!r} resolves to semantic name "
                f"{semantic_name!r} (tried: {known})."
            )

        def set_normalized(value: float) -> None:
            fx.params[index].normalized = value

        def get_formatted() -> str:
            return fx.params[index].formatted

        actual_value = plugin_registry.set_param_by_target_value(
            set_normalized, get_formatted, target_value
        )

        if profile_cache_path:
            resolved_ident = _fx_ident(track_obj, fx.index)
            profiles = plugin_registry.load_profiles(profile_cache_path)
            profile = profiles.get(resolved_ident) or plugin_registry.AdapterProfile(
                fx_ident=resolved_ident, fx_name=fx.name
            )
            profile.semantic_map[semantic_name] = plugin_registry.ParamMapping(
                param_name=param_names[index], param_index=index
            )
            profiles[resolved_ident] = profile
            plugin_registry.save_profiles(profiles, profile_cache_path)

        return {
            "fx_name": fx.name,
            "param": param_names[index],
            "target_value": target_value,
            "actual_value": actual_value,
            "formatted": fx.params[index].formatted,
        }

    # --- Ядро C: plugin/FX-chain state-chunk snapshots (also not part of
    # the DAW-agnostic DawBackend contract — see the Ядро B comment above
    # for why: this is REAPER/reapy-specific, on top of the basic contract).

    def _snapshot_fx_obj(self, track_obj: "reapy.Track", fx: "reapy.FX") -> chain_store.FxSnapshot:
        """Core of snapshot_fx, given an already-resolved track/fx pair —
        shared with snapshot_chain so it doesn't re-run _find_track/_find_fx
        (an O(n) rescan of the track's own FX list) once per plugin already
        in hand.
        """
        resolved_ident = _fx_ident(track_obj, fx.index)

        # VERIFY-ON-FIRST-LIVE-RUN: buf_sz here is a generously large fixed
        # size (4 MiB) rather than a confirmed auto-growing sentinel (REAPER
        # DOES have such a sentinel for some string-output calls — see
        # GetSetProjectInfo_String's 'valuestrNeedBig' in reapy's own
        # project.py — but that specific trick isn't confirmed to apply to
        # TrackFX_GetNamedConfigParm too). 4 MiB comfortably covers a
        # typical synth/effect chunk; a truly enormous Kontakt multi could
        # conceivably exceed it — untested without a live instance.
        _, _, _, _, chunk_b64, _ = RPR.TrackFX_GetNamedConfigParm(
            track_obj.id, fx.index, _CHUNK_KEY, "", 4 * 1024 * 1024
        )
        return chain_store.FxSnapshot(
            fx_ident=resolved_ident,
            fx_name=fx.name,
            chunk_key=_CHUNK_KEY,
            chunk_b64=chunk_b64,
            platform=chain_store.current_platform(),
        )

    def snapshot_fx(self, track: cmd.TrackId, fx_ident: cmd.FxIdent) -> chain_store.FxSnapshot:
        """Capture a plugin's full internal state as an opaque blob — the
        only way to recall a loaded Kontakt library, a dialed-in Serum
        patch, or an Arturia preset selection, none of which are reachable
        through the VST preset API (see Ядро C in the plan).
        """
        track_obj = _find_track(_project(), track)
        fx = _find_fx(track_obj, fx_ident)
        return self._snapshot_fx_obj(track_obj, fx)

    def _restore_fx_obj(
        self, track_obj: "reapy.Track", fx: "reapy.FX", snapshot: chain_store.FxSnapshot
    ) -> dict[str, Any]:
        """Core of restore_fx, given an already-resolved track/fx pair —
        shared with restore_chain, same reasoning as _snapshot_fx_obj.
        """
        resolved_ident = _fx_ident(track_obj, fx.index)

        ok, reason = chain_store.can_restore(snapshot, resolved_ident, chain_store.current_platform())
        if not ok:
            raise ValueError(f"Refusing to restore snapshot onto {fx.name!r}: {reason}")

        RPR.TrackFX_SetNamedConfigParm(track_obj.id, fx.index, snapshot.chunk_key, snapshot.chunk_b64)
        return {"fx_name": fx.name, "restored": True}

    def restore_fx(
        self, track: cmd.TrackId, fx_ident: cmd.FxIdent, snapshot: chain_store.FxSnapshot
    ) -> dict[str, Any]:
        """Restore a previously captured snapshot onto a plugin instance —
        only if it's (per can_restore) the same plugin identity and
        platform the snapshot was captured from. Never restores blindly.
        """
        track_obj = _find_track(_project(), track)
        fx = _find_fx(track_obj, fx_ident)
        return self._restore_fx_obj(track_obj, fx, snapshot)

    def snapshot_chain(self, track: cmd.TrackId, name: str) -> chain_store.ChainSnapshot:
        """Capture every FX on a track as one named, reusable chain."""
        track_obj = _find_track(_project(), track)
        snapshots = [self._snapshot_fx_obj(track_obj, fx) for fx in track_obj.fxs]
        return chain_store.ChainSnapshot(name=name, fx_snapshots=snapshots)

    def restore_chain(self, track: cmd.TrackId, chain: chain_store.ChainSnapshot) -> dict[str, Any]:
        """Restore a named chain onto a track's EXISTING FX chain, matched
        position-by-position (chain[i] -> track's FX at index i). The
        track must already have the same plugins loaded in the same order
        — this restores STATE, it doesn't insert plugins (use load_plugin
        first for an empty track).
        """
        track_obj = _find_track(_project(), track)
        if len(track_obj.fxs) < len(chain.fx_snapshots):
            raise ValueError(
                f"Track {track_obj.name!r} has {len(track_obj.fxs)} FX, but chain "
                f"{chain.name!r} has {len(chain.fx_snapshots)} — load matching "
                f"plugins onto the track first."
            )
        restored = [
            self._restore_fx_obj(track_obj, fx, snapshot)
            for fx, snapshot in zip(track_obj.fxs, chain.fx_snapshots)
        ]
        return {"track": track_obj.name, "chain": chain.name, "fx_restored": len(restored)}
