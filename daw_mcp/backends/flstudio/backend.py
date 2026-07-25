"""Capability-bounded FL Studio backend foundation.

The first implementation deliberately exposes only offline MIDI and the
future official Piano Roll script seam. It does not pretend that a live FL
Studio connection exists until the script transport is verified.
"""

from __future__ import annotations

from daw_mcp import commands as cmd
from daw_mcp.backends.base import NotSupportedError
from daw_mcp.backends.flstudio.protocol import Capability


class FLStudioBackend:
    """Describe and guard the currently verified FL Studio surface."""

    _CAPABILITIES = frozenset({Capability.MIDI_EXPORT, Capability.PIANO_ROLL_SCRIPT})

    def capabilities(self) -> set[Capability]:
        return set(self._CAPABILITIES)

    def supports(self, capability: Capability | str) -> bool:
        if isinstance(capability, str):
            capability = Capability.parse(capability)
        return capability in self._CAPABILITIES

    def write_notes(self, command: cmd.WriteNotes) -> dict[str, object]:
        raise NotSupportedError(
            "FL Studio live note writes require the verified Piano Roll script "
            "adapter; export MIDI or install/enable the user script first."
        )
