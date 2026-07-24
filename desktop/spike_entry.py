"""PyInstaller de-risking spike (Ф9, Кусок 2, шаг 1): exercises the exact
music21/mido code paths daw_mcp.server actually uses at runtime, to confirm
they survive being frozen — this is the real risk (see music21#881,
confirmed-open-unresolved upstream) the Tauri sidecar packaging plan hinges
on. Not part of the shipped app — this file is deleted (or kept only as a
regression check) once the spike result is recorded in the plan doc.

Prints SPIKE OK/SPIKE FAIL lines rather than using assert, so the result is
visible even if stdout is all we get back from the frozen binary.
"""

import sys


def main() -> int:
    ok = True

    try:
        from daw_mcp.compose.ir import Part, Score
        from daw_mcp.compose.midi_export import score_to_midi_file
        from daw_mcp.compose.theory import chords_to_notes, roman_numerals_to_chords, voice_lead

        chords = voice_lead(roman_numerals_to_chords("F", "minor", ["i", "bVI", "bVII", "v"], octave=3))
        notes = chords_to_notes(chords, chord_dur_beats=4.0)
        score = Score(bpm=124.0, parts=[Part(name="Chords", notes=notes)])
        score_to_midi_file(score, "/tmp/spike_output.mid")
        print(f"SPIKE OK: music21 chords={[c.numeral for c in chords]} notes_written={len(notes)}")
    except Exception as exc:  # noqa: BLE001 - spike wants to see any failure, not just expected ones
        print(f"SPIKE FAIL (music21/theory): {exc!r}")
        ok = False

    try:
        import mido

        mf = mido.MidiFile("/tmp/spike_output.mid")
        print(f"SPIKE OK: mido read back {len(mf.tracks)} tracks from the frozen-written file")
    except Exception as exc:  # noqa: BLE001
        print(f"SPIKE FAIL (mido): {exc!r}")
        ok = False

    try:
        import reapy

        # No live REAPER needed — this only needs to prove the IMPORT and
        # this specific call don't crash under a frozen binary; a real
        # connection attempt is the live-REAPER smoke test's job, not this
        # spike's.
        print(f"SPIKE OK: reapy imported, dist_api_is_enabled={reapy.dist_api_is_enabled()}")
    except Exception as exc:  # noqa: BLE001
        print(f"SPIKE FAIL (reapy): {exc!r}")
        ok = False

    try:
        import fastapi
        import uvicorn

        from chat_app.backend.server import app  # noqa: F401 - import-only check

        print(f"SPIKE OK: fastapi={fastapi.__version__} uvicorn={uvicorn.__version__} chat_app.backend.server imported")
    except Exception as exc:  # noqa: BLE001
        print(f"SPIKE FAIL (fastapi/uvicorn/chat_app): {exc!r}")
        ok = False

    try:
        import anthropic

        print(f"SPIKE OK: anthropic={anthropic.__version__}")
    except Exception as exc:  # noqa: BLE001
        print(f"SPIKE FAIL (anthropic): {exc!r}")
        ok = False

    print("SPIKE RESULT:", "ALL OK" if ok else "SOME FAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
