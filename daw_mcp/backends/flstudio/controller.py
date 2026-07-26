"""Data-only protocol primitives for a future FL Studio controller script."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from daw_mcp.backends.flstudio.protocol import TargetRef

MAX_MESSAGE_BYTES = 64 * 1024
ALLOWED_COMMANDS = ("health",)
_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


@dataclass(frozen=True)
class ControllerCommand:
    operation_id: str
    command: str
    payload: dict[str, Any]
    nonce: str
    protocol_version: int = 1

    def __post_init__(self) -> None:
        if self.protocol_version != 1:
            raise ValueError("protocol_version must be 1")
        if not _ID_RE.fullmatch(self.operation_id):
            raise ValueError("operation_id must be a non-empty safe identifier")
        if not _ID_RE.fullmatch(self.nonce):
            raise ValueError("nonce must be a non-empty safe identifier")
        if self.command not in ALLOWED_COMMANDS:
            raise ValueError(f"Unknown controller command: {self.command!r}")

    def encode(self) -> str:
        try:
            message = json.dumps(
                {
                    "protocol_version": self.protocol_version,
                    "operation_id": self.operation_id,
                    "command": self.command,
                    "payload": self.payload,
                    "nonce": self.nonce,
                },
                separators=(",", ":"),
                sort_keys=True,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("controller payload must be JSON serializable") from exc
        if len(message.encode("utf-8")) > MAX_MESSAGE_BYTES:
            raise ValueError(f"controller message size exceeds {MAX_MESSAGE_BYTES} bytes")
        return message

    @classmethod
    def decode(cls, message: str) -> "ControllerCommand":
        if "\n" in message or "\r" in message:
            raise ValueError("controller input must contain one JSON message")
        try:
            value = json.loads(message)
        except json.JSONDecodeError as exc:
            raise ValueError("controller input must be valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("controller input must be a JSON object")
        return cls(
            operation_id=value.get("operation_id", ""),
            command=value.get("command", ""),
            payload=value.get("payload", {}),
            nonce=value.get("nonce", ""),
            protocol_version=value.get("protocol_version", 0),
        )


@dataclass(frozen=True)
class ControllerStatus:
    status: str
    fl_version: str
    target: TargetRef | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ControllerStatus":
        status = value.get("status")
        fl_version = value.get("fl_version")
        if not isinstance(status, str) or status not in {"ready", "disconnected", "error"}:
            raise ValueError("status must be ready, disconnected, or error")
        if not isinstance(fl_version, str) or not fl_version:
            raise ValueError("fl_version must be a non-empty string")
        raw_target = value.get("target")
        target = None
        if raw_target is not None:
            if not isinstance(raw_target, dict):
                raise ValueError("target must be an object")
            target = TargetRef(kind=raw_target.get("kind", ""), identity=raw_target.get("identity", ""))
        return cls(status=status, fl_version=fl_version, target=target)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"status": self.status, "fl_version": self.fl_version}
        if self.target is not None:
            result["target"] = self.target.to_dict()
        return result
