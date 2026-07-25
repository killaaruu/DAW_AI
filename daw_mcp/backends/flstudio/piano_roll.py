"""Validated data-only commands for the official FL Studio Piano Roll API."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from daw_mcp.backends.flstudio.protocol import TargetRef

MAX_OPERATIONS = 2048
MAX_JSON_BYTES = 256 * 1024
_IDENTITY_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


class NoteOperationKind(str, Enum):
    CREATE = "create"
    MODIFY = "modify"
    DELETE = "delete"

    @classmethod
    def parse(cls, value: str) -> "NoteOperationKind":
        try:
            return cls(value)
        except ValueError as exc:
            raise ValueError(f"Unknown operation kind: {value!r}") from exc


@dataclass(frozen=True)
class NoteOperation:
    kind: NoteOperationKind
    pitch: int | None = None
    time: int | None = None
    length: int | None = None
    velocity: float | None = None
    note_id: str | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "NoteOperation":
        kind = NoteOperationKind.parse(value.get("kind", ""))
        note_id = value.get("note_id")
        if kind is not NoteOperationKind.CREATE and not isinstance(note_id, str):
            raise ValueError("note_id is required for modify/delete operations")
        if note_id is not None and (not isinstance(note_id, str) or not note_id):
            raise ValueError("note_id must be a non-empty string")

        operation = cls(
            kind=kind,
            pitch=value.get("pitch"),
            time=value.get("time"),
            length=value.get("length"),
            velocity=value.get("velocity"),
            note_id=note_id,
        )
        operation._validate()
        if kind is NoteOperationKind.CREATE and any(
            field is None for field in (operation.pitch, operation.time, operation.length)
        ):
            raise ValueError("create operations require pitch, time and length")
        if kind is NoteOperationKind.MODIFY and all(
            field is None
            for field in (operation.pitch, operation.time, operation.length, operation.velocity)
        ):
            raise ValueError("modify operations require at least one note field")
        return operation

    def _validate(self) -> None:
        if self.pitch is not None and not isinstance(self.pitch, int) or (
            self.pitch is not None and not 0 <= self.pitch <= 127
        ):
            raise ValueError("pitch must be an integer between 0 and 127")
        if self.time is not None and (not isinstance(self.time, int) or self.time < 0):
            raise ValueError("time must be a non-negative integer")
        if self.length is not None and (not isinstance(self.length, int) or self.length <= 0):
            raise ValueError("length must be a positive integer")
        if self.velocity is not None and (
            not isinstance(self.velocity, (int, float))
            or not math.isfinite(self.velocity)
            or not 0 <= self.velocity <= 1
        ):
            raise ValueError("velocity must be a finite number between 0 and 1")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"kind": self.kind.value}
        for name in ("pitch", "time", "length", "velocity", "note_id"):
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        return result


@dataclass(frozen=True)
class PianoRollCommand:
    operation_id: str
    target: TargetRef
    operations: tuple[NoteOperation, ...]
    schema_version: int = 1

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "PianoRollCommand":
        if value.get("schema_version", 1) != 1:
            raise ValueError("schema_version must be 1")
        operation_id = value.get("operation_id")
        if not isinstance(operation_id, str) or not _IDENTITY_RE.fullmatch(operation_id):
            raise ValueError("operation_id must be a non-empty safe identifier")
        raw_target = value.get("target")
        if not isinstance(raw_target, dict) or raw_target.get("kind") != "piano_roll":
            raise ValueError("target.kind must be piano_roll")
        identity = raw_target.get("identity")
        if not isinstance(identity, str) or not _IDENTITY_RE.fullmatch(identity):
            raise ValueError("target.identity must be a non-empty safe identifier")
        raw_operations = value.get("operations")
        if not isinstance(raw_operations, list) or len(raw_operations) > MAX_OPERATIONS:
            raise ValueError(f"operations must be a list of at most {MAX_OPERATIONS} items")
        operations = tuple(NoteOperation.from_dict(item) for item in raw_operations)
        command = cls(
            operation_id=operation_id,
            target=TargetRef(kind="piano_roll", identity=identity),
            operations=operations,
        )
        if len(command.to_json().encode("utf-8")) > MAX_JSON_BYTES:
            raise ValueError(f"serialized operations exceed {MAX_JSON_BYTES} bytes")
        return command

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "operation_id": self.operation_id,
            "target": self.target.to_dict(),
            "operations": [operation.to_dict() for operation in self.operations],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), sort_keys=True)


def render_piano_roll_script(command: PianoRollCommand) -> str:
    """Render a fixed `.pyscript` program for verified create-note actions.

    Modify/delete are intentionally rejected until DAW_AI has a verified,
    stale-target-safe mapping from logical note ids to FL Studio note indices.
    The command is embedded as data; no model-supplied Python is accepted.
    """
    if any(operation.kind is not NoteOperationKind.CREATE for operation in command.operations):
        raise ValueError("renderer currently accepts create operations only")
    payload = repr(json.dumps(command.to_dict(), sort_keys=True))
    return f'''import json
import flpianoroll as flp

COMMAND = json.loads({payload})
TARGET_IDENTITY = COMMAND["target"]["identity"]
OPERATION_ID = COMMAND["operation_id"]


def apply(form=None):
    for operation in COMMAND["operations"]:
        note = flp.Note()
        note.number = operation["pitch"]
        note.time = operation["time"]
        note.length = operation["length"]
        note.velocity = operation.get("velocity", 0.8)
        flp.score.addNote(note)
    flp.Utils.ShowMessage(
        "DAW_AI applied {{}} note(s) to {{}} ({{}})".format(
            len(COMMAND["operations"]), TARGET_IDENTITY, OPERATION_ID
        )
    )
'''
