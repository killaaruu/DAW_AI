"""Tests for Ядро B's articulation layer — fully offline, pure logic.

Only "keyswitch" is wired end-to-end (a keyswitch is mechanically just a
low MIDI note); uacc/program_change/channel are represented as data but
raise NotImplementedError rather than silently doing nothing — see the
module docstring for why.
"""

from __future__ import annotations

import pytest

from daw_mcp.commands import NoteEvent
from daw_mcp.plugins.articulations import (
    ArticulationMapping,
    apply_articulation,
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


# --- apply_articulation --------------------------------------------------


def test_apply_articulation_prepends_keyswitch_before_notes():
    notes = [NoteEvent(pitch=60, start_beat=4.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"legato": ArticulationMapping(method="keyswitch", value=24)}

    result = apply_articulation(notes, articulation_map, "legato")

    assert len(result) == 2
    assert result[0].role == "keyswitch"
    assert result[0].pitch == 24
    assert result[1] is notes[0]


def test_apply_articulation_raises_for_unknown_articulation_name():
    with pytest.raises(ValueError, match="No articulation mapping"):
        apply_articulation([NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)], {}, "staccato")


def test_apply_articulation_returns_empty_list_unchanged():
    articulation_map = {"legato": ArticulationMapping(method="keyswitch", value=24)}
    assert apply_articulation([], articulation_map, "legato") == []


def test_apply_articulation_raises_not_implemented_for_uacc():
    notes = [NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"sustain": ArticulationMapping(method="uacc", value=32)}
    with pytest.raises(NotImplementedError, match="uacc"):
        apply_articulation(notes, articulation_map, "sustain")


def test_apply_articulation_raises_not_implemented_for_program_change():
    notes = [NoteEvent(pitch=60, start_beat=0.0, dur_beats=1.0, velocity=100)]
    articulation_map = {"clean": ArticulationMapping(method="program_change", value=5)}
    with pytest.raises(NotImplementedError):
        apply_articulation(notes, articulation_map, "clean")
