"""Fixed read-only FL Studio MIDI controller health script template."""

from __future__ import annotations

from pathlib import Path

DEFAULT_CONTROLLER_NAME = "DAW_AI FL Studio Controller"
DEFAULT_CONTROLLER_FILENAME = "device_DAW_AI.py"


def render_controller_health_script(command_dir: str | Path | None = None) -> str:
    """Return a fixed official MIDI-script health/status template.

    The template intentionally has no network socket, subprocess, or
    arbitrary-code execution. Its only accepted command is a bounded health
    request in the fixed command directory; the response is an atomic JSON
    ack in that same directory. Lifecycle/version status is also shown in the
    FL Studio hint UI.
    """
    directory_literal = (
        repr(str(Path(command_dir)))
        if command_dir is not None
        else "os.path.dirname(os.path.abspath(__file__))"
    )
    return f'''# name={DEFAULT_CONTROLLER_NAME}
import json
import os
import ui

COMMAND_DIR = {directory_literal}
MAX_MESSAGE_BYTES = 64 * 1024


def _safe_id(value):
    return isinstance(value, str) and 1 <= len(value) <= 128 and all(
        char.isalnum() or char in "_.:-" for char in value
    )


def _ack_path(operation_id):
    return os.path.join(COMMAND_DIR, "ack-" + operation_id + ".json")


def _process_health_commands():
    try:
        names = sorted(name for name in os.listdir(COMMAND_DIR) if name.startswith("command-") and name.endswith(".json"))
    except OSError:
        return
    for name in names[:8]:
        operation_id = name[len("command-"):-len(".json")]
        if not _safe_id(operation_id) or os.path.exists(_ack_path(operation_id)):
            continue
        command_path = os.path.join(COMMAND_DIR, name)
        try:
            if os.path.getsize(command_path) > MAX_MESSAGE_BYTES:
                continue
            with open(command_path, "r", encoding="utf-8") as stream:
                value = json.load(stream)
            if not isinstance(value, dict) or value.get("protocol_version") != 1:
                continue
            if value.get("operation_id") != operation_id or value.get("command") != "health":
                continue
            if not _safe_id(value.get("nonce")) or not isinstance(value.get("payload"), dict):
                continue
            ack = {{
                "operation_id": operation_id,
                "status": "applied",
                "capability": "local_ipc",
                "summary": "health acknowledged",
                "fl_version": str(ui.getVersion(5)),
            }}
            temporary_path = _ack_path(operation_id) + ".tmp"
            with open(temporary_path, "w", encoding="utf-8") as stream:
                json.dump(ack, stream, separators=(",", ":"), sort_keys=True)
            if not os.path.exists(_ack_path(operation_id)):
                os.replace(temporary_path, _ack_path(operation_id))
            elif os.path.exists(temporary_path):
                os.remove(temporary_path)
        except (OSError, ValueError, TypeError):
            continue


def OnInit():
    ui.setHintMsg("DAW_AI ready - FL Studio " + str(ui.getVersion(5)))


def OnDeInit():
    ui.setHintMsg("DAW_AI stopped")


def OnRefresh(flags):
    pass


def OnIdle():
    _process_health_commands()
'''
