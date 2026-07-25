from __future__ import annotations

import json

import pytest

from daw_mcp.backends.flstudio.controller import ControllerCommand
from daw_mcp.backends.flstudio.filedrop import (
    ack_filename,
    command_filename,
    read_ack_file,
    write_command_file,
)
from daw_mcp.backends.flstudio.protocol import Capability, OperationStatus


def _command() -> ControllerCommand:
    return ControllerCommand(
        operation_id="op-1",
        command="health",
        payload={},
        nonce="nonce-1",
    )


def test_file_drop_requires_approval_and_writes_bounded_json_atomically(tmp_path):
    with pytest.raises(PermissionError, match="approved"):
        write_command_file(_command(), tmp_path, approved=False)

    target = write_command_file(_command(), tmp_path, approved=True)

    assert target == tmp_path / command_filename("op-1")
    assert json.loads(target.read_text(encoding="utf-8"))["command"] == "health"
    assert not list(tmp_path.glob("*.tmp"))


def test_file_drop_never_overwrites_a_command(tmp_path):
    write_command_file(_command(), tmp_path, approved=True)

    with pytest.raises(FileExistsError, match="already exists"):
        write_command_file(_command(), tmp_path, approved=True)


def test_missing_ack_is_unknown_and_valid_ack_roundtrips(tmp_path):
    missing = read_ack_file("op-1", tmp_path)
    assert missing.status is OperationStatus.UNKNOWN
    assert missing.capability is Capability.LOCAL_IPC

    (tmp_path / ack_filename("op-1")).write_text(
        json.dumps(
            {
                "operation_id": "op-1",
                "status": "applied",
                "capability": "piano_roll_script",
                "summary": "health acknowledged",
            }
        ),
        encoding="utf-8",
    )

    result = read_ack_file("op-1", tmp_path)
    assert result.status is OperationStatus.APPLIED
    assert result.capability is Capability.PIANO_ROLL_SCRIPT


def test_file_drop_rejects_malformed_or_mismatched_ack(tmp_path):
    ack = tmp_path / ack_filename("op-1")
    ack.write_text('{"operation_id":"other","status":"applied"}', encoding="utf-8")

    with pytest.raises(ValueError, match="operation_id"):
        read_ack_file("op-1", tmp_path)
