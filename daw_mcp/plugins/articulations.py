"""Ядро B: articulation switching. REAPER has no built-in expression-map
system (unlike Cubase/Logic/Studio One) — this module recreates that layer
for sampled-instrument articulation switching (legato/staccato/pizzicato/...).

Three of the four methods are wired all the way to concrete MIDI events:
"keyswitch" (mechanically just a low MIDI note — fits the existing
note-only model) and "uacc"/"program_change" (a CC or Program Change event
— see daw_mcp.commands.ControlEvent). "channel" is the one honest
limitation left: switching by MIDI channel would mean tagging the phrase's
own notes with a channel, which needs a NoteEvent.channel field that
doesn't exist yet — real, left open rather than silently faked.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from daw_mcp.commands import ControlEvent, NoteEvent

# How far before the phrase's first note the keyswitch/CC/PC event fires,
# in beats — needs to land clearly before the note it's meant to affect.
_SWITCH_LEAD_BEATS = 0.05


@dataclass
class ArticulationMapping:
    method: str  # "keyswitch" | "uacc" | "program_change" | "channel"
    value: int  # note number (keyswitch) | CC32 value (uacc) | PC number | channel index


ArticulationMap = dict[str, ArticulationMapping]  # articulation name -> mapping, per instrument


@dataclass
class ArticulatedPhrase:
    """A phrase plus whatever switching event(s) precede it — the two
    event kinds are separate because a MIDI note and a CC/Program Change
    are different REAPER API calls (see ReaperBackend.write_notes).
    """

    notes: list[NoteEvent]
    control_events: list[ControlEvent] = field(default_factory=list)


def keyswitch_event_for(
    mapping: ArticulationMapping, phrase_start_beat: float, velocity: int = 100
) -> NoteEvent:
    """A keyswitch NoteEvent to prepend just before a phrase. Only valid
    for method == "keyswitch".
    """
    if mapping.method != "keyswitch":
        raise ValueError(f"keyswitch_event_for needs method='keyswitch', got {mapping.method!r}")
    start = max(0.0, phrase_start_beat - _SWITCH_LEAD_BEATS)
    return NoteEvent(
        pitch=mapping.value,
        start_beat=start,
        dur_beats=_SWITCH_LEAD_BEATS / 2,
        velocity=velocity,
        role="keyswitch",
    )


def control_event_for(mapping: ArticulationMapping, phrase_start_beat: float) -> ControlEvent:
    """A CC or Program Change ControlEvent to fire just before a phrase.
    Only valid for method in ("uacc", "program_change").
    """
    if mapping.method not in ("uacc", "program_change"):
        raise ValueError(
            f"control_event_for needs method='uacc' or 'program_change', got {mapping.method!r}"
        )
    start = max(0.0, phrase_start_beat - _SWITCH_LEAD_BEATS)
    if mapping.method == "uacc":
        return ControlEvent(kind="cc", start_beat=start, number=32, value=mapping.value)
    return ControlEvent(kind="program_change", start_beat=start, number=mapping.value)


def apply_articulation(
    notes: list[NoteEvent], articulation_map: ArticulationMap, articulation_name: str
) -> ArticulatedPhrase:
    """Prepend the right switching event before `notes` (assumed sorted,
    phrase starting at notes[0].start_beat) for the requested articulation.
    "channel" is the one method not actually executable yet (see module
    docstring) and raises NotImplementedError with a clear reason rather
    than silently doing nothing.
    """
    mapping = articulation_map.get(articulation_name)
    if mapping is None:
        raise ValueError(f"No articulation mapping for {articulation_name!r}")
    if not notes:
        return ArticulatedPhrase(notes=notes)
    if mapping.method == "keyswitch":
        return ArticulatedPhrase(notes=[keyswitch_event_for(mapping, notes[0].start_beat), *notes])
    if mapping.method in ("uacc", "program_change"):
        return ArticulatedPhrase(
            notes=notes, control_events=[control_event_for(mapping, notes[0].start_beat)]
        )
    raise NotImplementedError(
        f"Articulation method 'channel' needs a NoteEvent.channel field that "
        f"doesn't exist yet — every other method (keyswitch/uacc/program_change) "
        f"is wired end-to-end."
    )
