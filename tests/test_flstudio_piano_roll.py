from __future__ import annotations

import json

import pytest

from daw_mcp.backends.flstudio.piano_roll import (
    MAX_OPERATIONS,
    NoteOperationKind,
    PianoRollCommand,
    render_piano_roll_script,
)


def test_piano_roll_command_roundtrips_a_create_operation():
    command = PianoRollCommand.from_dict(
        {
            "schema_version": 1,
            "operation_id": "op-1",
            "target": {"kind": "piano_roll", "identity": "pattern:4/channel:2"},
            "operations": [
                {
                    "kind": "create",
                    "pitch": 60,
                    "time": 0,
                    "length": 480,
                    "velocity": 0.8,
                }
            ],
        }
    )

    payload = json.loads(command.to_json())
    assert payload["operations"][0]["kind"] == "create"
    assert command.operations[0].pitch == 60


def test_modify_and_delete_require_a_stable_note_id():
    for kind in ("modify", "delete"):
        with pytest.raises(ValueError, match="note_id"):
            PianoRollCommand.from_dict(
                {
                    "operation_id": "op-1",
                    "target": {"kind": "piano_roll", "identity": "p"},
                    "operations": [{"kind": kind, "pitch": 60, "time": 0, "length": 1}],
                }
            )


@pytest.mark.parametrize(
    ("field", "value"),
    [("pitch", 128), ("time", -1), ("length", 0), ("velocity", 1.1)],
)
def test_piano_roll_command_rejects_out_of_range_note_values(field, value):
    note = {"kind": "create", "pitch": 60, "time": 0, "length": 480, "velocity": 0.8}
    note[field] = value
    with pytest.raises(ValueError, match=field):
        PianoRollCommand.from_dict(
            {
                "operation_id": "op-1",
                "target": {"kind": "piano_roll", "identity": "p"},
                "operations": [note],
            }
        )


def test_piano_roll_command_rejects_unknown_schema_and_excessive_batch():
    base = {
        "operation_id": "op-1",
        "target": {"kind": "piano_roll", "identity": "p"},
        "operations": [],
    }
    with pytest.raises(ValueError, match="schema_version"):
        PianoRollCommand.from_dict({**base, "schema_version": 2})

    note = {"kind": "create", "pitch": 60, "time": 0, "length": 480}
    with pytest.raises(ValueError, match="operations"):
        PianoRollCommand.from_dict({**base, "operations": [note] * (MAX_OPERATIONS + 1)})


def test_operation_kind_is_explicit_and_not_free_form():
    assert NoteOperationKind.parse("create") is NoteOperationKind.CREATE
    with pytest.raises(ValueError, match="operation kind"):
        NoteOperationKind.parse("execute_python")


def test_script_renderer_emits_fixed_api_calls_and_only_data_payload():
    command = PianoRollCommand.from_dict(
        {
            "operation_id": "op-1",
            "target": {"kind": "piano_roll", "identity": "p"},
            "operations": [{"kind": "create", "pitch": 60, "time": 0, "length": 480}],
        }
    )

    script = render_piano_roll_script(command)

    assert "import flpianoroll as flp" in script
    assert "flp.score.addNote(note)" in script
    assert '"operation_id": "op-1"' in script
    assert "TARGET_IDENTITY" in script
    assert "OPERATION_ID" in script
    assert "exec(" not in script
    assert "eval(" not in script


def test_script_renderer_rejects_unverified_modify_delete_operations():
    command = PianoRollCommand.from_dict(
        {
            "operation_id": "op-1",
            "target": {"kind": "piano_roll", "identity": "p"},
            "operations": [
                {"kind": "modify", "note_id": "3", "pitch": 61},
            ],
        }
    )

    with pytest.raises(ValueError, match="create operations"):
        render_piano_roll_script(command)
