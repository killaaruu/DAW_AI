"""Score (IR) -> standard MIDI file, via mido.

Used for: FL Studio's offline path (Phase 7, no live note-writing API),
and standalone preview/export when no DAW is connected at all. REAPER's own
path doesn't need this — reapy's Take.add_note already accepts beats
directly (see backends/reaper/backend.py::write_notes).
"""

from __future__ import annotations

import math

from mido import MetaMessage, MidiFile, MidiTrack, Message, bpm2tempo

from daw_mcp.compose.ir import Score

# GM channel 10 (1-indexed) == channel index 9 (0-indexed, what mido uses)
# is reserved for drums. Non-drum parts cycle through every other channel.
_DRUM_CHANNEL = 9
_MELODIC_CHANNELS = [c for c in range(16) if c != _DRUM_CHANNEL]


def _beats_to_ticks(beats: float, ppq: int) -> int:
    return round(beats * ppq)


def validate_score(score: Score) -> None:
    """Reject invalid MIDI-domain values before touching the output path."""
    if not math.isfinite(score.bpm) or score.bpm <= 0:
        raise ValueError("bpm must be a finite positive number")
    numerator, denominator = score.time_signature
    if numerator <= 0 or denominator <= 0 or denominator & (denominator - 1):
        raise ValueError("time signature must have positive numerator and power-of-two denominator")
    if score.ppq <= 0:
        raise ValueError("ppq must be positive")

    for part in score.parts:
        if not 0 <= part.program <= 127:
            raise ValueError("program must be between 0 and 127")
        for note in part.notes:
            if not 0 <= note.pitch <= 127:
                raise ValueError("pitch must be between 0 and 127")
            if not math.isfinite(note.start_beat) or note.start_beat < 0:
                raise ValueError("start_beat must be a finite non-negative number")
            if not math.isfinite(note.dur_beats) or note.dur_beats <= 0:
                raise ValueError("dur_beats must be a finite positive number")
            if not 1 <= note.velocity <= 127:
                raise ValueError("velocity must be between 1 and 127")


def score_to_midi_file(score: Score, path: str) -> None:
    validate_score(score)
    midi_file = MidiFile(ticks_per_beat=score.ppq)

    tempo_track = MidiTrack()
    midi_file.tracks.append(tempo_track)
    tempo_track.append(MetaMessage("set_tempo", tempo=bpm2tempo(score.bpm), time=0))
    num, den = score.time_signature
    tempo_track.append(MetaMessage("time_signature", numerator=num, denominator=den, time=0))

    melodic_channel_index = 0
    for part in score.parts:
        track = MidiTrack()
        midi_file.tracks.append(track)
        track.append(MetaMessage("track_name", name=part.name, time=0))

        if part.is_drum:
            channel = _DRUM_CHANNEL
        else:
            channel = _MELODIC_CHANNELS[melodic_channel_index % len(_MELODIC_CHANNELS)]
            melodic_channel_index += 1
            track.append(Message("program_change", program=part.program, channel=channel, time=0))

        # (abs_tick, priority, pitch, velocity, kind) — priority 0 (note_off)
        # sorts before priority 1 (note_on) at the same tick, so a note
        # ending exactly when another starts doesn't get dropped.
        events: list[tuple[int, int, int, int, str]] = []
        for note in part.notes:
            start_tick = _beats_to_ticks(note.start_beat, score.ppq)
            end_tick = _beats_to_ticks(note.start_beat + note.dur_beats, score.ppq)
            if end_tick <= start_tick:
                end_tick = start_tick + 1  # guard against a zero-length note
            events.append((start_tick, 1, note.pitch, note.velocity, "note_on"))
            events.append((end_tick, 0, note.pitch, 0, "note_off"))

        events.sort(key=lambda e: (e[0], e[1]))
        prev_tick = 0
        for abs_tick, _, pitch, velocity, kind in events:
            track.append(Message(kind, note=pitch, velocity=velocity, channel=channel, time=abs_tick - prev_tick))
            prev_tick = abs_tick

    midi_file.save(path)
