"""Tests for Ядро B's articulation layer — fully offline, pure logic.

"keyswitch", "uacc", and "program_change" are wired end-to-end (keyswitch
is mechanically just a low MIDI note; uacc/program_change produce a
ControlEvent — see daw_mcp.commands.ControlEvent). "channel" is the one
remaining honest limitation — see the module docstring for why.
"""

from __future__ import annotations

import pytest

from daw_mcp.commands import NoteEvent
from daw_mcp.plugins.articulations import (
    ArticulationMapping,
    apply_articulation,
    control_event_for,
    keyswitch_event_for,
)


# --- keyswitch_event_for ------------------------------------------------


def test_keyswitch_event_for_creates_note_before_phrase():
    mapping = ArticulationMapping(method="keyswitch", value=24)
    event = keyswitch_event_for(mapping, phrase_start_beat=4.0)
    assert event.pitch == 24
    assert event.start_beat < 4.0
    assert event.role == "keyswitch"


def test_keyswitch_event_for_clamps_start_to_zero():
    mapping = ArticulationMapping(method="keyswitch", value=24)
    event = keyswitch_event_for(mapping, phrase_start_beat=0.0)
    assert event.start_beat == 0.0


def test_keyswitch_event_for_rejects_non_keyswitch_method():
    mapping = ArticulationMapping(method="uacc", value=32)
    with pytest.raises(ValueError, match="keyswitch"):
        keyswitch_event_for(mapping, phrase_start_beat=4.0)


def test_keyswitch_event_for_uses_given_velocity():
    mapping = ArticulationMapping(method="keyswitch", value=24)
    event = keyswitch_event_for(mapping, phrase_start_beat=4.0, velocity=77)
    assert event.velocity == 77


# --- control_event_for ----------------------------------------------------


def test_control_event_for_uacc_is_a_cc32_event_before_phrase():
    mapping = ArticulationMapping(method="uacc", value=64)
    event = control_event_for(mapping, phrase_start_beat=4.0)
    assert event.kind == "cc"
    assert event.number == 32
    assert event.value == 64
    assert event.start_beat < 4.0


def test_control_event_for_program_change():
    mapping = ArticulationMapping(method="program_change", value=5)
    event = control_event_for(mapping, phrase_start_beat=4.0)
    assert event.kind == "program_change"
    assert event.number == 5


def test_control_event_for_clamps_start_to_zero():
    mapping = ArticulationMapping(method="uacc", value=64)
    event = control_event_for(mapping, phrase_start_beat=0.0)
    assert event.start_beat == 0.0


def test_control_event_for_rejects_keyswitch_method():
    mapping = ArticulationMapping(method="keyswitch", value=24)
    with pytest.raises(ValueError, match="uacc"):
        control_event_for(mapping, phrase_start_beat=4.0)


# --- apply_articulation --------------------------------------------------


def test_apply_articulation_prepends_keyswitch_before_notes():
    notes = [NoteEvent(pitch=60, start_beat=4.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"legato": ArticulationMapping(method="keyswitch", value=24)}

    result = apply_articulation(notes, articulation_map, "legato")

    assert len(result.notes) == 2
    assert result.notes[0].role == "keyswitch"
    assert result.notes[0].pitch == 24
    assert result.notes[1] is notes[0]
    assert result.control_events == []


def test_apply_articulation_raises_for_unknown_articulation_name():
    with pytest.raises(ValueError, match="No articulation mapping"):
        apply_articulation([NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)], {}, "staccato")


def test_apply_articulation_returns_empty_phrase_unchanged():
    articulation_map = {"legato": ArticulationMapping(method="keyswitch", value=24)}
    result = apply_articulation([], articulation_map, "legato")
    assert result.notes == []
    assert result.control_events == []


def test_apply_articulation_uacc_adds_control_event_notes_unchanged():
    notes = [NoteEvent(pitch=60, start_beat=4.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"sustain": ArticulationMapping(method="uacc", value=32)}

    result = apply_articulation(notes, articulation_map, "sustain")

    assert result.notes == notes  # untouched — no note added, unlike keyswitch
    assert len(result.control_events) == 1
    assert result.control_events[0].kind == "cc"
    assert result.control_events[0].value == 32


def test_apply_articulation_program_change_adds_control_event():
    notes = [NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"clean": ArticulationMapping(method="program_change", value=5)}

    result = apply_articulation(notes, articulation_map, "clean")

    assert result.notes == notes
    assert result.control_events[0].kind == "program_change"
    assert result.control_events[0].number == 5


def test_apply_articulation_raises_not_implemented_for_channel():
    notes = [NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"muted": ArticulationMapping(method="channel", value=2)}
    with pytest.raises(NotImplementedError, match="channel"):
        apply_articulation(notes, articulation_map, "muted")
