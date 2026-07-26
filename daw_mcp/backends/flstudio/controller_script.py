"""Fixed read-only FL Studio MIDI controller health script template."""

from __future__ import annotations

DEFAULT_CONTROLLER_NAME = "DAW_AI FL Studio Controller"
DEFAULT_CONTROLLER_FILENAME = "device_DAW_AI.py"


def render_controller_health_script() -> str:
    """Return a fixed official MIDI-script health/status template.

    The template intentionally has no transport, filesystem, socket,
    subprocess, or arbitrary-code execution. Its only live behavior is to
    announce lifecycle/version status in FL Studio's hint UI.
    """
    return f'''# name={DEFAULT_CONTROLLER_NAME}
import ui


def OnInit():
    ui.setHintMsg("DAW_AI ready - FL Studio " + str(ui.getVersion(5)))


def OnDeInit():
    ui.setHintMsg("DAW_AI stopped")


def OnRefresh(flags):
    pass
'''
