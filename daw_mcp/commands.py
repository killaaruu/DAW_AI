"""The unified, DAW-agnostic command model.

Every DSL tool exposed by the MCP server (see server.py, added starting
Phase 1) is a thin wrapper that builds one of these dataclasses and hands it
to whichever backend is active (daw_mcp.backends.reaper / .flstudio). This is
the "deep module" seam from the plan: the agent-facing interface stays
stable and small while backends differ wildly underneath.

Design rules (token economy, see plan's "Стратегия экономии токенов"):
  - Every command has a small, explicit set of required fields — no dumping
    full DAW state into a request.
  - Every result is a compact summary (ids + what changed), never a full
    dump of track/FX state. Backends are responsible for keeping their
    return values small; if an agent needs more detail it asks for it
    explicitly via a dedicated read command.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- Identity -----------------------------------------------------------
# `fx_ident` is the stable cross-cutting key used by Ядро B (plugin adapter
# registry), Ядро C (chain snapshot store), and Ядро D (plugin catalog).
# See REAPER's TrackFX_GetParamIdent / EnumInstalledFX for where it comes
# from on the REAPER backend.
FxIdent = str
TrackId = str


@dataclass
class CreateProject:
    name: str
    bpm: float = 120.0
    time_signature: tuple[int, int] = (4, 4)


@dataclass
class AddTrack:
    name: str
    kind: str = "audio"  # "audio" | "midi" | "bus"


@dataclass
class LoadPlugin:
    track: TrackId
    plugin_name: str  # e.g. "Serum", "FabFilter Pro-Q 3"
    as_instrument: bool = False


@dataclass
class SetPluginParam:
    track: TrackId
    fx_ident: FxIdent
    # Prefer a semantic name resolved via the Ядро B adapter registry
    # (e.g. "cutoff"); falls back to a raw param ident/index if unmapped.
    param: str
    value: float
    value_kind: str = "semantic"  # "semantic" | "normalized" | "native"


@dataclass
class WriteNotes:
    track: TrackId
    notes: list["NoteEvent"]
    control_events: list["ControlEvent"] = field(default_factory=list)


@dataclass
class NoteEvent:
    pitch: int  # 0-127
    start_beat: float
    dur_beats: float
    velocity: int = 100
    role: str | None = None  # e.g. "kick", "lead" — used by drum-map resolution


@dataclass
class ControlEvent:
    """A non-note MIDI event — CC (control change) or Program Change.
    Used by the articulation layer (see daw_mcp.plugins.articulations) for
    the "uacc"/"program_change" switching methods, which are mechanically
    NOT a note the way a keyswitch is.
    """

    kind: str  # "cc" | "program_change"
    start_beat: float
    number: int  # CC number 0-127 for "cc"; program number 0-127 for "program_change"
    value: int = 0  # CC value 0-127 — ignored for "program_change"
    channel: int = 0  # MIDI channel 0-15


@dataclass
class ReadNotes:
    track: TrackId
    start_beat: float | None = None
    end_beat: float | None = None


@dataclass
class SetEq:
    track: TrackId
    bands: list["EqBand"] = field(default_factory=list)


@dataclass
class EqBand:
    freq_hz: float
    gain_db: float
    q: float = 1.0
    kind: str = "bell"  # "bell" | "high_shelf" | "low_shelf" | "high_pass" | "low_pass"


@dataclass
class Render:
    output_path: str
    start_beat: float | None = None
    end_beat: float | None = None
