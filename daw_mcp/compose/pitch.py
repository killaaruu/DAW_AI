"""Tiny, dependency-free pitch-arithmetic helpers shared across compose/*.

Deliberately its own module (not folded into theory.py) so that modules
which need only this — e.g. bassline.py — don't have to import theory.py
and its music21 dependency (slow to import, see theory.py's module
docstring) just to anchor a pitch class into an octave.
"""

from __future__ import annotations


def midi_for_octave(pitch_class: int, octave: int) -> int:
    """The MIDI note number for `pitch_class` (0-11) in `octave`, using the
    standard convention where MIDI note 0 is C in octave -1 (so C4 == 60).
    """
    return 12 * (octave + 1) + pitch_class
