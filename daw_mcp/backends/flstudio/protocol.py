"""Small, DAW-facing result and capability protocol for FL Studio.

This module intentionally has no FL Studio dependency. It is the seam between
the agent-facing command layer and a future user-installed Image-Line script.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class Capability(str, Enum):
    MIDI_EXPORT = "midi_export"
    PIANO_ROLL_SCRIPT = "piano_roll_script"
    CONTROLLER_SCRIPT = "controller_script"
    LOCAL_IPC = "local_ipc"

    @classmethod
    def parse(cls, value: str) -> "Capability":
        try:
            return cls(value)
        except ValueError as exc:
            raise ValueError(f"Unknown FL Studio capability: {value!r}") from exc


class OperationStatus(str, Enum):
    PREVIEW = "preview"
    APPLIED = "applied"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TargetRef:
    kind: str
    identity: str

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "identity": self.identity}


@dataclass(frozen=True)
class OperationResult:
    operation_id: str
    status: OperationStatus
    capability: Capability
    target: TargetRef | None = None
    summary: str = ""
    reason: str = ""

    @classmethod
    def applied(
        cls,
        *,
        operation_id: str,
        capability: Capability,
        target: TargetRef | None,
        summary: str,
    ) -> "OperationResult":
        return cls(
            operation_id=operation_id,
            status=OperationStatus.APPLIED,
            capability=capability,
            target=target,
            summary=summary,
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "operation_id": self.operation_id,
            "status": self.status.value,
            "capability": self.capability.value,
        }
        if self.target is not None:
            result["target"] = self.target.to_dict()
        if self.summary:
            result["summary"] = self.summary
        if self.reason:
            result["reason"] = self.reason
        return result
