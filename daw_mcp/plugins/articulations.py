"""Ядро B: articulation switching. REAPER has no built-in expression-map
system (unlike Cubase/Logic/Studio One) — this module recreates that layer
for sampled-instrument articulation switching (legato/staccato/pizzicato/...).

Honest limitation: only "keyswitch" is wired all the way to a concrete
NoteEvent (mechanically, a keyswitch just IS a low MIDI note — it fits the
existing note-only model). UACC (a CC32 value), Program Change, and
per-channel methods are represented here as data, but actually emitting them
needs a MIDI event kind (CC/PC) that daw_mcp.commands.NoteEvent doesn't
represent yet. That gap is real and left open rather than silently faked —
see the plan's open questions.
"""

from __future__ import annotations

from dataclasses import dataclass

from daw_mcp.commands import NoteEvent

# How far before the phrase's first note the keyswitch fires, in beats —
# needs to land clearly before the note it's meant to affect.
_KEYSWITCH_LEAD_BEATS = 0.05


@dataclass
class ArticulationMapping:
    method: str  # "keyswitch" | "uacc" | "program_change" | "channel"
    value: int  # note number (keyswitch) | CC32 value (uacc) | PC number | channel index


ArticulationMap = dict[str, ArticulationMapping]  # articulation name -> mapping, per instrument


def keyswitch_event_for(
    mapping: ArticulationMapping, phrase_start_beat: float, velocity: int = 100
) -> NoteEvent:
    """A keyswitch NoteEvent to prepend just before a phrase. Only valid
    for method == "keyswitch".
    """
    if mapping.method != "keyswitch":
        raise ValueError(f"keyswitch_event_for needs method='keyswitch', got {mapping.method!r}")
    start = max(0.0, phrase_start_beat - _KEYSWITCH_LEAD_BEATS)
    return NoteEvent(
        pitch=mapping.value,
        start_beat=start,
        dur_beats=_KEYSWITCH_LEAD_BEATS / 2,
        velocity=velocity,
        role="keyswitch",
    )


def apply_articulation(
    notes: list[NoteEvent], articulation_map: ArticulationMap, articulation_name: str
) -> list[NoteEvent]:
    """Prepend the right switching event before `notes` (assumed sorted,
    phrase starting at notes[0].start_beat) for the requested articulation.
    Only "keyswitch" is actually executable right now (see module
    docstring); other methods raise NotImplementedError with a clear
    reason rather than silently doing nothing.
    """
    mapping = articulation_map.get(articulation_name)
    if mapping is None:
        raise ValueError(f"No articulation mapping for {articulation_name!r}")
    if not notes:
        return notes
    if mapping.method == "keyswitch":
        return [keyswitch_event_for(mapping, notes[0].start_beat), *notes]
    raise NotImplementedError(
        f"Articulation method {mapping.method!r} needs a CC/PC MIDI event kind "
        f"that NoteEvent doesn't represent yet — only 'keyswitch' is wired "
        f"end-to-end so far (see Ядро B open questions in the plan)."
    )
