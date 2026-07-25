"""Tests for Ядро A (composition engine). Runs fully offline against the
real music21/mido installs — no DAW needed for this layer.

Several of these pin down regressions found while building this against
live music21: the pop/EDM "bVI/bVII" convention needing a translation layer
for minor keys, an octave-anchoring bug that silently no-op'd whenever the
natural register was an exact number of octaves from the target, and a
voice-leading bug that let multiple voices collapse onto the same pitch.
"""

from __future__ import annotations

import pytest
from mido import MidiFile

from daw_mcp.commands import NoteEvent
from daw_mcp.compose.bassline import generate_bassline
from daw_mcp.compose.drums import GM_DRUM_MAP, available_patterns, generate_drum_pattern
from daw_mcp.compose.ir import Part, Score
from daw_mcp.compose.midi_export import score_to_midi_file
from daw_mcp.compose.theory import (
    chords_to_notes,
    humanize_notes,
    roman_numerals_to_chords,
    voice_lead,
)


# --- theory: roman numerals / pop-convention minor-key flats ----------------


def test_minor_key_bVI_bVII_match_pop_convention_not_double_flat():
    # Regression: music21's OWN "bVI"/"bVII" in a minor key over-flattens by
    # an extra semitone (VI already IS the pop bVI in natural minor). F
    # minor: pop bVI = Db (pitch class 1), pop bVII = Eb (pitch class 3).
    chords = roman_numerals_to_chords("F", "minor", ["i", "bVI", "bVII", "v"], octave=3)
    pitch_classes = {c.numeral: sorted(p % 12 for p in c.pitches) for c in chords}
    assert 1 in pitch_classes["bVI"]  # Db
    assert 3 in pitch_classes["bVII"]  # Eb
    assert 2 not in pitch_classes["bVI"]  # NOT the double-flattened Dbb/C


def test_major_key_bVI_unaffected_by_minor_translation():
    chords = roman_numerals_to_chords("C", "major", ["I", "bVI"], octave=4)
    bvi_pcs = sorted(p % 12 for p in chords[1].pitches)
    assert 8 in bvi_pcs  # Ab, standard borrowed bVI in C major


def test_octave_targeting_lands_root_in_requested_octave():
    # Regression: a naive "minimal movement" shift silently canceled out
    # whenever the natural register was an exact multiple of 12 semitones
    # from the target, leaving the root wherever music21 happened to place
    # it (often octave 4-5) regardless of the requested `octave`.
    for octave in (2, 3, 4, 5):
        chords = roman_numerals_to_chords("F", "minor", ["i"], octave=octave)
        root = chords[0].root_midi
        assert 12 * (octave + 1) <= root < 12 * (octave + 2)
        assert min(chords[0].pitches) >= 12 * (octave + 1) - 1  # root is (near) the lowest tone


# --- theory: voice leading ---------------------------------------------------


def test_voice_lead_keeps_distinct_pitches_per_voice():
    # Regression: an earlier version let every voice independently seek its
    # own nearest chord tone, so multiple voices collapsed onto the exact
    # same MIDI pitch instead of covering the chord's distinct tones.
    chords = roman_numerals_to_chords("F", "minor", ["i", "bVI", "bVII", "v"], octave=3)
    led = voice_lead(chords)
    for chord_spec in led:
        assert len(chord_spec.pitches) == len(set(chord_spec.pitches)), (
            f"{chord_spec.numeral} voicing has duplicate pitches: {chord_spec.pitches}"
        )


def test_voice_lead_moves_less_than_naive_reposition():
    # Sanity: voice leading should keep total movement between adjacent
    # chords small relative to just re-realizing each chord independently
    # (which can jump a full third or more per voice when roots move by
    # a third/fourth, as i -> bVI does here).
    chords = roman_numerals_to_chords("F", "minor", ["i", "bVI"], octave=3)
    led = voice_lead(chords)
    naive_movement = sum(
        abs(a - b) for a, b in zip(sorted(chords[0].pitches), sorted(chords[1].pitches))
    )
    led_movement = sum(abs(a - b) for a, b in zip(led[0].pitches, led[1].pitches))
    assert led_movement <= naive_movement


def test_voice_lead_preserves_common_tone():
    # F minor i (F,Ab,C) -> iv (Bb,Db,F): F is a common tone and should stay
    # put (0 semitones of movement) under voice leading.
    chords = roman_numerals_to_chords("F", "minor", ["i", "iv"], octave=3)
    led = voice_lead(chords)
    movements = sorted(abs(a - b) for a, b in zip(led[0].pitches, led[1].pitches))
    assert movements[0] == 0


def test_voice_lead_empty_list_returns_empty():
    assert voice_lead([]) == []


def test_voice_lead_handles_chord_size_change():
    # i (triad) -> V7 (four-note chord): voice count grows by one. The
    # non-permutation fallback path must still produce a valid voicing —
    # every original voice re-matched plus one extra tone for the new note.
    chords = roman_numerals_to_chords("C", "major", ["i", "V7"], octave=4)
    assert len(chords[0].pitches) == 3
    assert len(chords[1].pitches) == 4  # dominant 7th has 4 tones

    led = voice_lead(chords)
    assert len(led[1].pitches) == 4
    # The added tone must actually belong to the V7 chord (same pitch classes).
    target_pcs = {p % 12 for p in chords[1].pitches}
    assert all(p % 12 in target_pcs for p in led[1].pitches)


# --- theory: chords_to_notes / humanize -------------------------------------


def test_chords_to_notes_lays_out_sequentially():
    chords = roman_numerals_to_chords("C", "major", ["I", "V"], octave=4)
    notes = chords_to_notes(chords, chord_dur_beats=2.0)
    assert len(notes) == 6  # 2 triads * 3 notes
    first_chord_starts = {n.start_beat for n in notes[:3]}
    second_chord_starts = {n.start_beat for n in notes[3:]}
    assert first_chord_starts == {0.0}
    assert second_chord_starts == {2.0}


def test_humanize_notes_stays_in_valid_ranges_and_is_deterministic_with_seed():
    notes = [NoteEvent(pitch=60, start_beat=4.0, dur_beats=1.0, velocity=100)] * 20
    h1 = humanize_notes(notes, seed=7)
    h2 = humanize_notes(notes, seed=7)
    assert [ (n.velocity, n.start_beat) for n in h1 ] == [ (n.velocity, n.start_beat) for n in h2 ]
    for n in h1:
        assert 1 <= n.velocity <= 127
        assert n.start_beat >= 0.0


# --- drums -------------------------------------------------------------------


def test_generate_drum_pattern_uses_gm_map_and_repeats_across_bars():
    notes = generate_drum_pattern("house_four_on_floor", bars=2)
    kick_pitch = GM_DRUM_MAP["kick"]
    kick_hits = [n for n in notes if n.pitch == kick_pitch]
    assert len(kick_hits) == 8  # 4 per bar * 2 bars
    assert {n.start_beat for n in kick_hits} == {0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0}


def test_generate_drum_pattern_unknown_role_raises():
    with pytest.raises(ValueError):
        generate_drum_pattern("dubstep_wobble_thing", bars=1)


def test_available_patterns_nonempty():
    assert set(available_patterns()) >= {"house_four_on_floor", "trap_halftime"}


# --- bassline -----------------------------------------------------------------


def test_bassline_sustained_one_note_per_chord():
    chords = roman_numerals_to_chords("F", "minor", ["i", "iv"], octave=3)
    notes = generate_bassline(chords, chord_dur_beats=4.0, style="sustained", octave=2)
    assert len(notes) == 2
    assert notes[0].dur_beats == 4.0
    assert notes[1].start_beat == 4.0


def test_bassline_root_quarter_fills_every_beat():
    chords = roman_numerals_to_chords("C", "major", ["I"], octave=4)
    notes = generate_bassline(chords, chord_dur_beats=4.0, style="root_quarter", octave=2)
    assert len(notes) == 4
    assert [n.start_beat for n in notes] == [0.0, 1.0, 2.0, 3.0]


def test_bassline_root_in_requested_octave():
    chords = roman_numerals_to_chords("C", "major", ["I"], octave=5)  # progression in a high register
    notes = generate_bassline(chords, chord_dur_beats=4.0, style="sustained", octave=1)
    assert 12 * 2 <= notes[0].pitch < 12 * 3  # anchored to bass octave 1, not the chord's octave 5


def test_bassline_unknown_style_raises():
    chords = roman_numerals_to_chords("C", "major", ["I"], octave=4)
    with pytest.raises(ValueError):
        generate_bassline(chords, style="funky_slap_thing")


def test_bassline_root_octave_eighth_alternates_root_and_octave_up():
    chords = roman_numerals_to_chords("C", "major", ["I"], octave=4)
    notes = generate_bassline(chords, chord_dur_beats=2.0, style="root_octave_eighth", octave=2)
    root = notes[0].pitch
    assert [n.pitch for n in notes] == [root, root + 12, root, root + 12]
    assert [n.start_beat for n in notes] == [0.0, 0.5, 1.0, 1.5]
    assert all(n.dur_beats == 0.5 for n in notes)


# --- midi export ---------------------------------------------------------------


def test_score_to_midi_file_roundtrip(tmp_path):
    score = Score(
        bpm=124.0,
        time_signature=(7, 8),
        parts=[
            Part(name="Chords", notes=[NoteEvent(pitch=60, start_beat=0.0, dur_beats=2.0, velocity=90)]),
            Part(name="Drums", notes=[NoteEvent(pitch=36, start_beat=0.0, dur_beats=0.1, velocity=110)], is_drum=True),
        ],
    )
    path = tmp_path / "out.mid"
    score_to_midi_file(score, str(path))

    midi_file = MidiFile(str(path))
    assert len(midi_file.tracks) == 3  # tempo track + 2 parts

    tempo_meta = [m for m in midi_file.tracks[0] if m.type == "set_tempo"][0]
    time_sig_meta = [m for m in midi_file.tracks[0] if m.type == "time_signature"][0]
    assert time_sig_meta.numerator == 7
    assert time_sig_meta.denominator == 8
    assert abs(60_000_000 / tempo_meta.tempo - 124.0) < 0.01

    drum_track = midi_file.tracks[2]
    drum_note_on = [m for m in drum_track if m.type == "note_on"][0]
    assert drum_note_on.channel == 9  # GM drum channel


def test_score_to_midi_file_zero_length_note_gets_nonzero_duration(tmp_path):
    # A note shorter than one tick (extremely short, or ppq too coarse)
    # must not produce a note_on/note_off pair at the identical tick.
    score = Score(ppq=1, parts=[Part(name="X", notes=[NoteEvent(pitch=60, start_beat=0.0, dur_beats=0.0001, velocity=100)])])
    path = tmp_path / "short.mid"
    score_to_midi_file(score, str(path))
    midi_file = MidiFile(str(path))
    part_track = midi_file.tracks[1]
    ticks = []
    t = 0
    for msg in part_track:
        t += msg.time
        if msg.type in ("note_on", "note_off"):
            ticks.append(t)
    assert ticks[1] > ticks[0]


@pytest.mark.parametrize(
    ("score", "message"),
    [
        (Score(bpm=0), "bpm"),
        (Score(time_signature=(0, 4)), "time signature"),
        (
            Score(parts=[Part(name="Bad", notes=[NoteEvent(pitch=128, start_beat=0, dur_beats=1)])]),
            "pitch",
        ),
        (
            Score(parts=[Part(name="Bad", notes=[NoteEvent(pitch=60, start_beat=-1, dur_beats=1)])]),
            "start_beat",
        ),
        (
            Score(parts=[Part(name="Bad", notes=[NoteEvent(pitch=60, start_beat=0, dur_beats=0)])]),
            "dur_beats",
        ),
        (
            Score(parts=[Part(name="Bad", notes=[NoteEvent(pitch=60, start_beat=0, dur_beats=1, velocity=0)])]),
            "velocity",
        ),
        (Score(parts=[Part(name="Bad", program=128)]), "program"),
    ],
)
def test_score_to_midi_file_rejects_invalid_input(tmp_path, score, message):
    with pytest.raises(ValueError, match=message):
        score_to_midi_file(score, str(tmp_path / "invalid.mid"))
