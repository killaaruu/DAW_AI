from __future__ import annotations

import pytest

from daw_mcp.backends.flstudio.controller import ControllerCommand
from daw_mcp.backends.flstudio.controller_script import (
    DEFAULT_CONTROLLER_FILENAME,
    render_controller_health_script,
)
from daw_mcp.backends.flstudio.filedrop import read_ack_file, write_command_file
from daw_mcp.backends.flstudio.installer import install_controller_script


def test_controller_health_script_uses_only_documented_read_only_callbacks():
    script = render_controller_health_script()

    assert script.startswith("# name=DAW_AI FL Studio Controller")
    assert "def OnInit()" in script
    assert "def OnDeInit()" in script
    assert "def OnRefresh(flags)" in script
    assert "def OnIdle()" in script
    assert "ui.setHintMsg" in script
    assert "ui.getVersion(5)" in script
    assert "socket" not in script
    assert "subprocess" not in script
    assert "exec(" not in script
    assert "eval(" not in script


def test_controller_installer_requires_approval_and_uses_device_filename(tmp_path):
    script = render_controller_health_script()

    with pytest.raises(PermissionError, match="approved"):
        install_controller_script(script, tmp_path, approved=False)

    target = install_controller_script(script, tmp_path, approved=True)

    assert target == tmp_path / DEFAULT_CONTROLLER_FILENAME
    assert target.read_text(encoding="utf-8") == script


def test_controller_installer_does_not_overwrite_without_explicit_flag(tmp_path):
    script = render_controller_health_script()
    target = tmp_path / DEFAULT_CONTROLLER_FILENAME
    target.write_text("old", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        install_controller_script(script, tmp_path, approved=True)


def test_controller_script_can_embed_only_the_requested_command_directory(tmp_path):
    script = render_controller_health_script(tmp_path)

    assert str(tmp_path).replace("\\", "\\\\") in script
    assert "command-" in script
    assert "ack-" in script
    assert "os.replace" in script


def test_generated_controller_script_roundtrips_a_health_command_offline(monkeypatch, tmp_path):
    class FakeUi:
        hints: list[str] = []

        @classmethod
        def setHintMsg(cls, message):
            cls.hints.append(message)

        @staticmethod
        def getVersion(mode):
            assert mode == 5
            return "2026.1 Producer"

    monkeypatch.setitem(__import__("sys").modules, "ui", FakeUi)
    script = render_controller_health_script(tmp_path)
    namespace: dict[str, object] = {}
    exec(compile(script, "device_DAW_AI.py", "exec"), namespace)

    command = ControllerCommand(
        operation_id="health-1",
        command="health",
        payload={},
        nonce="nonce-1",
    )
    write_command_file(command, tmp_path, approved=True)
    namespace["OnInit"]()
    namespace["OnIdle"]()

    ack = read_ack_file("health-1", tmp_path)
    assert ack.status.value == "applied"
    assert ack.summary == "health acknowledged"
    assert FakeUi.hints == ["DAW_AI ready - FL Studio 2026.1 Producer"]
