from __future__ import annotations

import pytest

from daw_mcp.backends.flstudio.installer import (
    DEFAULT_SCRIPT_NAME,
    default_piano_roll_script_dir,
    install_piano_roll_script,
)


def test_installer_requires_explicit_approval(tmp_path):
    with pytest.raises(PermissionError, match="approved"):
        install_piano_roll_script("script", tmp_path, approved=False)
    assert not (tmp_path / DEFAULT_SCRIPT_NAME).exists()


def test_installer_writes_script_only_to_requested_directory(tmp_path):
    target = install_piano_roll_script("script", tmp_path, approved=True)

    assert target == tmp_path / DEFAULT_SCRIPT_NAME
    assert target.read_text(encoding="utf-8") == "script"


def test_installer_does_not_silently_overwrite_existing_script(tmp_path):
    target = tmp_path / DEFAULT_SCRIPT_NAME
    target.write_text("old", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        install_piano_roll_script("new", tmp_path, approved=True)
    assert target.read_text(encoding="utf-8") == "old"


def test_installer_can_overwrite_only_when_explicitly_requested(tmp_path):
    target = tmp_path / DEFAULT_SCRIPT_NAME
    target.write_text("old", encoding="utf-8")

    install_piano_roll_script("new", tmp_path, approved=True, overwrite=True)

    assert target.read_text(encoding="utf-8") == "new"


def test_default_script_dir_uses_explicit_user_data_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FL_STUDIO_USER_DATA", str(tmp_path))

    assert default_piano_roll_script_dir() == tmp_path / "Piano roll scripts"


def test_default_script_dir_does_not_create_anything(monkeypatch, tmp_path):
    monkeypatch.delenv("FL_STUDIO_USER_DATA", raising=False)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)

    path = default_piano_roll_script_dir()

    assert path == (
        tmp_path
        / "Documents"
        / "Image-Line"
        / "FL Studio"
        / "Settings"
        / "Piano roll scripts"
    )
    assert not path.exists()
