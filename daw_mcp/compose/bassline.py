"""Bassline generation: derive a simple bass part from a chord progression's
roots. Genre-specific groove templates can be added later — kept to two
honest, simple styles for now rather than guessing at genre nuance.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from daw_mcp.commands import NoteEvent
from daw_mcp.compose.pitch import midi_for_octave

if TYPE_CHECKING:
    # Only needed for the type hint below — importing daw_mcp.compose.theory
    # for real pulls in music21, which is slow to import (confirmed: ~35s+
    # on this machine's filesystem, building its corpus metadata cache) and
    # would otherwise make every daw-mcp server startup pay that cost even
    # for tool calls that have nothing to do with composition. Guarding
    # behind TYPE_CHECKING means this import never actually runs.
    from daw_mcp.compose.theory import ChordSpec

_STYLES = ("sustained", "root_quarter", "root_octave_eighth")


def generate_bassline(
    chords: list[ChordSpec],
    chord_dur_beats: float = 4.0,
    style: str = "root_quarter",
    octave: int = 2,
    velocity: int = 100,
) -> list[NoteEvent]:
    """style:
      - "sustained": one long note per chord, spanning chord_dur_beats.
      - "root_quarter": the root repeated every beat.
      - "root_octave_eighth": root/root+octave alternating every 8th note.
    """
    if style not in _STYLES:
        raise ValueError(f"Unknown bassline style {style!r}. Available: {_STYLES}")

    notes: list[NoteEvent] = []
    for i, chord_spec in enumerate(chords):
        start = i * chord_dur_beats
        # Re-anchor the root to the requested bass octave (ChordSpec.root_midi
        # was already anchored to the progression's own octave register).
        root = midi_for_octave(chord_spec.root_midi % 12, octave)

        if style == "sustained":
            notes.append(NoteEvent(pitch=root, start_beat=start, dur_beats=chord_dur_beats, velocity=velocity))
        elif style == "root_quarter":
            beat = 0.0
            while beat < chord_dur_beats:
                notes.append(NoteEvent(pitch=root, start_beat=start + beat, dur_beats=1.0, velocity=velocity))
                beat += 1.0
        elif style == "root_octave_eighth":
            beat = 0.0
            toggle = False
            while beat < chord_dur_beats:
                pitch = root + (12 if toggle else 0)
                notes.append(NoteEvent(pitch=pitch, start_beat=start + beat, dur_beats=0.5, velocity=velocity))
                beat += 0.5
                toggle = not toggle

    return notes
