"""The backend interface every DAW backend must implement.

Kept intentionally small and stable — this is the seam between the MCP DSL
(server.py) and DAW-specific reality (reaper/, flstudio/). A backend method
that a given DAW genuinely cannot support at all (see the plan's FL Studio
reality check) should raise NotSupportedError with a clear reason, rather
than silently no-op — the agent needs to know when it hits the ceiling.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from daw_mcp import commands as cmd


class NotSupportedError(NotImplementedError):
    """Raised when a command is fundamentally unsupported by a backend
    (e.g. live note-writing into FL Studio instruments), as opposed to
    merely not-yet-implemented.
    """


class DawBackend(ABC):
    """Unified DAW-agnostic control surface. All methods return small,
    JSON-serializable summaries — never full DAW-state dumps (token economy).
    """

    @abstractmethod
    def create_project(self, command: cmd.CreateProject) -> dict[str, Any]: ...

    @abstractmethod
    def add_track(self, command: cmd.AddTrack) -> dict[str, Any]: ...

    @abstractmethod
    def load_plugin(self, command: cmd.LoadPlugin) -> dict[str, Any]: ...

    @abstractmethod
    def set_plugin_param(self, command: cmd.SetPluginParam) -> dict[str, Any]: ...

    @abstractmethod
    def write_notes(self, command: cmd.WriteNotes) -> dict[str, Any]: ...

    @abstractmethod
    def read_notes(self, command: cmd.ReadNotes) -> dict[str, Any]: ...

    # Note: drum-pattern placement (commands.PlaceDrums) is NOT a backend
    # primitive — it's Ядро A's job (Phase 2) to resolve a pattern_role into
    # concrete NoteEvents via the drum-map + genre templates, then call
    # write_notes like any other part. No DAW actually has a native concept
    # of "place a house four-on-the-floor pattern".

    @abstractmethod
    def set_eq(self, command: cmd.SetEq) -> dict[str, Any]: ...

    @abstractmethod
    def render(self, command: cmd.Render) -> dict[str, Any]: ...
