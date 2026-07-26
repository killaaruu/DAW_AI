"""Bounded, local file-drop framing for a future FL Studio user script.

This module only defines an auditable command/ack envelope. It does not poll
FL Studio, start a process, or claim that ``LOCAL_IPC`` is live-supported.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from daw_mcp.backends.flstudio.controller import ControllerCommand, MAX_MESSAGE_BYTES
from daw_mcp.backends.flstudio.protocol import (
    Capability,
    OperationResult,
    OperationStatus,
    TargetRef,
)

MAX_ACK_BYTES = MAX_MESSAGE_BYTES


def command_filename(operation_id: str) -> str:
    """Return the deterministic command filename for a safe operation id."""
    command = ControllerCommand(
        operation_id=operation_id,
        command="health",
        payload={},
        nonce="filename-validation",
    )
    del command
    return f"command-{operation_id}.json"


def ack_filename(operation_id: str) -> str:
    command_filename(operation_id)
    return f"ack-{operation_id}.json"


def write_command_file(
    command: ControllerCommand,
    directory: str | Path,
    *,
    approved: bool,
) -> Path:
    """Write one command through a same-directory temp file and atomic rename."""
    if not approved:
        raise PermissionError("file-drop command must be approved")

    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / command_filename(command.operation_id)
    temporary = target.with_suffix(".json.tmp")
    if target.exists() or temporary.exists():
        raise FileExistsError(f"command already exists: {target}")

    payload = command.encode().encode("utf-8")
    with temporary.open("xb") as stream:
        stream.write(payload)
    try:
        if target.exists():
            raise FileExistsError(f"command already exists: {target}")
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return target


def read_ack_file(operation_id: str, directory: str | Path) -> OperationResult:
    """Read one bounded ack, returning ``unknown`` when it is not present."""
    path = Path(directory) / ack_filename(operation_id)
    if not path.exists():
        return OperationResult(
            operation_id=operation_id,
            status=OperationStatus.UNKNOWN,
            capability=Capability.LOCAL_IPC,
            reason="acknowledgement not present",
        )
    raw = path.read_bytes()
    if len(raw) > MAX_ACK_BYTES:
        raise ValueError(f"ack size exceeds {MAX_ACK_BYTES} bytes")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("ack must be valid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("ack must be a JSON object")
    if value.get("operation_id") != operation_id:
        raise ValueError("ack operation_id does not match requested operation")
    try:
        status = OperationStatus(value.get("status", ""))
        capability = Capability(value.get("capability", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("ack status and capability must be known values") from exc
    raw_target = value.get("target")
    target = None
    if raw_target is not None:
        if not isinstance(raw_target, dict):
            raise ValueError("ack target must be an object")
        target = TargetRef(kind=raw_target.get("kind", ""), identity=raw_target.get("identity", ""))
    return OperationResult(
        operation_id=operation_id,
        status=status,
        capability=capability,
        target=target,
        summary=value.get("summary", ""),
        reason=value.get("reason", ""),
    )
