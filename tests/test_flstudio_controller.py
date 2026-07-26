from __future__ import annotations

import json

import pytest

from daw_mcp.backends.flstudio.controller import (
    ALLOWED_COMMANDS,
    ControllerCommand,
    ControllerStatus,
)


def test_controller_command_roundtrips_as_one_bounded_json_message():
    command = ControllerCommand(
        operation_id="op-1",
        command="health",
        payload={"detail": "summary"},
        nonce="nonce-1",
    )

    decoded = ControllerCommand.decode(command.encode())

    assert decoded == command
    assert json.loads(command.encode())["protocol_version"] == 1


def test_controller_command_rejects_unknown_commands_and_bad_ids():
    with pytest.raises(ValueError, match="command"):
        ControllerCommand(
            operation_id="op-1",
            command="execute_python",
            payload={},
            nonce="nonce-1",
        )
    with pytest.raises(ValueError, match="operation_id"):
        ControllerCommand(operation_id="", command="health", payload={}, nonce="nonce-1")


def test_controller_command_rejects_oversized_payload_and_trailing_data():
    command = ControllerCommand(
        operation_id="op-1",
        command="health",
        payload={"x": "x" * 70_000},
        nonce="nonce-1",
    )
    with pytest.raises(ValueError, match="size"):
        command.encode()

    with pytest.raises(ValueError, match="one JSON message"):
        ControllerCommand.decode('{"protocol_version":1}\n{"protocol_version":1}')


def test_controller_status_is_compact_and_explicit():
    status = ControllerStatus.from_dict(
        {
            "status": "ready",
            "fl_version": "2025.2",
            "target": {"kind": "project", "identity": "scratch"},
        }
    )

    assert status.to_dict() == {
        "status": "ready",
        "fl_version": "2025.2",
        "target": {"kind": "project", "identity": "scratch"},
    }
    assert set(ALLOWED_COMMANDS) == {"health"}
