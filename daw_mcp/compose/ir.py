"""The beats-based intermediate representation (IR) — DAW-agnostic, sits
between theory/pattern generation and MIDI serialization (or a direct
backend.write_notes call, which already accepts beats natively).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from daw_mcp.commands import NoteEvent


@dataclass
class Part:
    name: str
    notes: list[NoteEvent] = field(default_factory=list)
    program: int = 0  # General MIDI program number; ignored when is_drum
    is_drum: bool = False


@dataclass
class Score:
    bpm: float = 120.0
    time_signature: tuple[int, int] = (4, 4)
    ppq: int = 480
    parts: list[Part] = field(default_factory=list)
