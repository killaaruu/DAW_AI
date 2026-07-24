"""Music theory layer: key/roman-numeral progressions -> concrete chords
(as MIDI pitch lists), voice leading, and humanization.

Grounded against the installed music21 (tested live — no DAW needed for this
layer). One gotcha worth documenting: `Chord.inversion(n)` mutates the chord
IN PLACE and returns None — `chord.Chord(pitches).inversion(1).pitches`
raises AttributeError. Always call `.inversion(n)` as its own statement,
then read `.pitches` off the same object afterward.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass

from music21 import key as m21key
from music21 import roman as m21roman

from daw_mcp.commands import NoteEvent
from daw_mcp.compose.pitch import midi_for_octave


@dataclass
class ChordSpec:
    """A single realized chord: MIDI pitches plus a bit of theory metadata."""

    numeral: str
    root_midi: int
    quality: str  # "major" | "minor" | "diminished" | "augmented" | ...
    pitches: list[int]  # MIDI note numbers, in the voicing/inversion used


def build_key(tonic: str, mode: str) -> "m21key.Key":
    """tonic: e.g. "F", "C#", "Bb". mode: "major" | "minor" (or any mode
    music21.key.Key accepts, e.g. "dorian")."""
    return m21key.Key(tonic, mode)


# Pop/EDM chord-progression convention treats "bVI"/"bVII"/"bIII" as
# ALWAYS meaning "major triad on the flat 6th/7th/3rd degree relative to
# the PARALLEL MAJOR scale" (e.g. the classic minor-key "i-bVI-bVII-v").
# music21's roman-numeral grammar is stricter about what's "diatonic":
# in a minor key the natural (unflatted) 6th/7th/3rd degree of the NATURAL
# MINOR scale already IS that pop-convention chord (III/VI/VII, no "b"),
# because those three degrees are the ones that differ between a major
# scale and its parallel natural minor. Passing "bVI" to music21 in a
# minor key over-flattens it by another semitone (confirmed live:
# Key('f','minor'), "VI" -> Db major as expected, "bVI" -> Dbb major).
# In a major key, music21's own "bVI"/"bVII"/"bIII" already matches pop
# convention directly (no translation needed). II/IV/V are identical
# between major and natural minor, so they're unaffected either way.
_MINOR_FLAT_ALIASES = {"bIII": "III", "bVI": "VI", "bVII": "VII"}


def _normalize_numeral(numeral: str, mode: str) -> str:
    if mode.lower() in ("minor", "aeolian") and numeral in _MINOR_FLAT_ALIASES:
        return _MINOR_FLAT_ALIASES[numeral]
    return numeral


def roman_numerals_to_chords(
    tonic: str, mode: str, numerals: list[str], octave: int = 4
) -> list[ChordSpec]:
    """Realize a roman-numeral progression (key-relative, so transposable by
    just changing `tonic`) into concrete chords in a given octave register.

    Example: roman_numerals_to_chords("F", "minor", ["i", "bVI", "bVII", "v"])
    """
    key_obj = build_key(tonic, mode)
    chords: list[ChordSpec] = []
    for numeral in numerals:
        rn = m21roman.RomanNumeral(_normalize_numeral(numeral, mode), key_obj)
        # Re-anchor to the requested octave register (music21 places roman
        # numerals in whatever octave the tonic scale degree naturally
        # falls in, which can end up far from where a chart/synth wants it).
        # This is an ABSOLUTE target (root_target_midi), not a "minimal
        # movement" nudge — every chord's root lands in exactly `octave`,
        # by design, even if that means shifting several octaves.
        target_root_pc = rn.root().pitchClass
        root_target_midi = midi_for_octave(target_root_pc, octave)
        root_current_midi = next(
            p.midi for p in rn.pitches if p.pitchClass == target_root_pc
        )
        shift = root_target_midi - root_current_midi
        pitches = sorted(p.midi + shift for p in rn.pitches)
        chords.append(
            ChordSpec(
                numeral=numeral,
                root_midi=root_target_midi,
                quality=rn.quality,
                pitches=pitches,
            )
        )
    return chords


def _nearest_pitch(voice: int, pitch_class: int) -> int:
    """Nearest MIDI pitch to `voice` whose pitch class is `pitch_class`."""
    candidates = [voice + delta for delta in range(-11, 12) if (voice + delta) % 12 == pitch_class]
    return min(candidates, key=lambda p: abs(p - voice))


# Beyond this chord size, an exhaustive permutation search over assignments
# is wasteful (factorial); fall back to a plain per-voice nearest match.
_MAX_PERMUTATION_VOICES = 7


def voice_lead(chords: list[ChordSpec]) -> list[ChordSpec]:
    """Nearest-tone realizer: re-voice each chord (after the first) so the
    whole voicing moves as little as possible, holding common tones where
    possible — a bijective assignment (each previous voice -> a distinct
    target pitch class) chosen by minimum total movement, not each voice
    independently (which would let multiple voices collapse onto the same
    note). Root/quality/numeral are untouched — this only re-voices.
    """
    if not chords:
        return chords

    led = [
        ChordSpec(chords[0].numeral, chords[0].root_midi, chords[0].quality, list(chords[0].pitches))
    ]
    prev_voicing = led[0].pitches

    for chord_spec in chords[1:]:
        target_pcs = [p % 12 for p in chord_spec.pitches]
        n_prev, n_target = len(prev_voicing), len(target_pcs)

        if n_prev == n_target and n_prev <= _MAX_PERMUTATION_VOICES:
            best_voicing, best_cost = None, None
            # Dedupe permutations up front: a chord with a doubled pitch
            # class (e.g. a doubled root) would otherwise have several
            # `itertools.permutations` entries that are literally identical
            # tuples, scored redundantly.
            for perm in set(itertools.permutations(target_pcs)):
                candidate = [_nearest_pitch(v, pc) for v, pc in zip(prev_voicing, perm)]
                cost = sum(abs(a - v) for a, v in zip(candidate, prev_voicing))
                if best_cost is None or cost < best_cost:
                    best_cost, best_voicing = cost, candidate
            new_voicing = best_voicing
        else:
            # Chord size changed (e.g. triad -> seventh chord), or too many
            # voices to permute exhaustively: nearest-match voice-by-voice
            # for the overlapping count, then reconcile any leftover target
            # tones (added) or drop leftover previous voices (removed).
            count = min(n_prev, n_target)
            new_voicing = [_nearest_pitch(prev_voicing[i], target_pcs[i]) for i in range(count)]
            if n_target > n_prev:
                used_pcs = {v % 12 for v in new_voicing}
                extra = [p for p in chord_spec.pitches if p % 12 not in used_pcs]
                new_voicing += extra[: n_target - n_prev]

        led.append(
            ChordSpec(chord_spec.numeral, chord_spec.root_midi, chord_spec.quality, sorted(new_voicing))
        )
        prev_voicing = new_voicing

    return led


def humanize_notes(
    notes: list, velocity_jitter: int = 8, timing_jitter_beats: float = 0.02, seed: int | None = None
) -> list:
    """Apply velocity + micro-timing jitter to a list of daw_mcp.commands.NoteEvent.
    Returns NEW NoteEvent instances (does not mutate the input list).
    """
    rng = random.Random(seed)
    humanized = []
    for note in notes:
        velocity = note.velocity + round(rng.gauss(0, velocity_jitter / 3))
        velocity = max(1, min(127, velocity))
        start_beat = max(0.0, note.start_beat + rng.gauss(0, timing_jitter_beats / 3))
        humanized.append(
            NoteEvent(
                pitch=note.pitch,
                start_beat=start_beat,
                dur_beats=note.dur_beats,
                velocity=velocity,
                role=note.role,
            )
        )
    return humanized


def chords_to_notes(
    chords: list[ChordSpec], chord_dur_beats: float = 4.0, velocity: int = 90
) -> list:
    """Lay out a chord progression in time: chord i occupies
    [i * chord_dur_beats, (i+1) * chord_dur_beats).
    """
    notes = []
    for i, chord_spec in enumerate(chords):
        start = i * chord_dur_beats
        for pitch in chord_spec.pitches:
            notes.append(
                NoteEvent(pitch=pitch, start_beat=start, dur_beats=chord_dur_beats, velocity=velocity)
            )
    return notes
