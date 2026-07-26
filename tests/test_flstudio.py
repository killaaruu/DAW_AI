from __future__ import annotations

import pytest

from daw_mcp.backends.base import NotSupportedError
from daw_mcp.backends.flstudio.backend import FLStudioBackend
from daw_mcp.backends.flstudio.protocol import (
    Capability,
    OperationResult,
    OperationStatus,
    TargetRef,
)
from daw_mcp.commands import NoteEvent, WriteNotes


def test_flstudio_backend_exposes_only_verified_offline_capabilities():
    backend = FLStudioBackend()

    assert backend.capabilities() == {
        Capability.MIDI_EXPORT,
        Capability.PIANO_ROLL_SCRIPT,
    }
    assert backend.supports(Capability.MIDI_EXPORT)
    assert not backend.supports(Capability.LOCAL_IPC)


def test_operation_result_is_compact_and_json_serializable():
    result = OperationResult.applied(
        operation_id="op-1",
        capability=Capability.MIDI_EXPORT,
        target=TargetRef(kind="project", identity="scratch"),
        summary="exported 4 notes",
    )

    assert result.status is OperationStatus.APPLIED
    assert result.to_dict() == {
        "operation_id": "op-1",
        "status": "applied",
        "capability": "midi_export",
        "target": {"kind": "project", "identity": "scratch"},
        "summary": "exported 4 notes",
    }


def test_live_note_write_fails_loudly_with_actionable_reason():
    backend = FLStudioBackend()

    with pytest.raises(NotSupportedError, match="Piano Roll script"):
        backend.write_notes(
            WriteNotes(
                track="lead",
                notes=[NoteEvent(pitch=60, start_beat=0, dur_beats=1)],
            )
        )


def test_capability_parser_rejects_unknown_values():
    with pytest.raises(ValueError, match="Unknown FL Studio capability"):
        Capability.parse("render_headless")
