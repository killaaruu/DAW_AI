"""General MIDI drum map + genre pattern templates.

Drum roles are kept abstract ("kick", "snare", ...); GM_DRUM_MAP resolves a
role to a MIDI note number for GM-compatible samplers (channel 10 / index 9
by convention — see the plan's Ядро A design). A non-GM sampler (Ableton
Drum Rack, most Kontakt kits) needs its own role->note map — that's Ядро D/B
territory (per-plugin adapters), not this module's job.
"""

from __future__ import annotations

from daw_mcp.commands import NoteEvent

GM_DRUM_MAP: dict[str, int] = {
    "kick": 36,
    "kick_alt": 35,
    "snare": 38,
    "snare_alt": 40,
    "rim": 37,
    "clap": 39,
    "chh": 42,  # closed hi-hat
    "phh": 44,  # pedal hi-hat
    "ohh": 46,  # open hi-hat
    "crash": 49,
    "crash2": 57,
    "ride": 51,
    "ride_bell": 53,
    "tom_low": 41,
    "tom_mid": 45,
    "tom_high": 48,
    "tambourine": 54,
    "cowbell": 56,
    "shaker": 82,
    "claves": 75,
}

# Each template is one 4/4 bar: role -> list of (beat_position, velocity).
# Beat position 0.0 = downbeat; 4 beats/bar assumed (see bars * 4.0 below).
_PATTERN_TEMPLATES: dict[str, dict[str, list[tuple[float, int]]]] = {
    "house_four_on_floor": {
        "kick": [(0.0, 115), (1.0, 110), (2.0, 115), (3.0, 110)],
        "clap": [(1.0, 105), (3.0, 105)],
        "chh": [(0.5, 80), (1.5, 80), (2.5, 80), (3.5, 80)],
        "ohh": [(0.75, 70), (1.75, 70), (2.75, 70), (3.75, 70)],
    },
    "trap_halftime": {
        "kick": [(0.0, 120), (2.75, 100)],
        "snare": [(2.0, 110)],
        "chh": [
            (0.0, 90), (0.5, 75), (0.75, 70), (1.0, 90), (1.5, 75),
            (2.0, 90), (2.5, 75), (2.75, 70), (3.0, 90), (3.5, 75), (3.75, 70),
        ],
    },
}

# Note-off length, in beats, given to every drum hit (short — drum samplers
# are one-shots; the duration mostly just needs to be non-zero for MIDI
# note-off bookkeeping).
_HIT_DUR_BEATS = 0.1


def available_patterns() -> list[str]:
    return sorted(_PATTERN_TEMPLATES)


def generate_drum_pattern(pattern_role: str, bars: int = 1) -> list[NoteEvent]:
    """Resolve a genre pattern_role (see available_patterns()) into concrete
    GM-mapped NoteEvents, repeated across `bars` 4/4 bars.
    """
    template = _PATTERN_TEMPLATES.get(pattern_role)
    if template is None:
        raise ValueError(
            f"Unknown drum pattern {pattern_role!r}. Available: {available_patterns()}"
        )

    notes: list[NoteEvent] = []
    for bar in range(bars):
        bar_start = bar * 4.0
        for role, hits in template.items():
            pitch = GM_DRUM_MAP[role]
            for beat_offset, velocity in hits:
                notes.append(
                    NoteEvent(
                        pitch=pitch,
                        start_beat=bar_start + beat_offset,
                        dur_beats=_HIT_DUR_BEATS,
                        velocity=velocity,
                        role=role,
                    )
                )
    notes.sort(key=lambda n: n.start_beat)
    return notes
