"""Explicit-consent installation of DAW_AI's user Piano Roll script."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_SCRIPT_NAME = "DAW_AI Apply Notes.pyscript"
DEFAULT_CONTROLLER_FILENAME = "device_DAW_AI.py"
MAX_SCRIPT_BYTES = 256 * 1024


def default_piano_roll_script_dir() -> Path:
    """Return FL Studio's conventional per-user Piano Roll script folder.

    This is path discovery only: it never creates the directory or writes a
    script. ``FL_STUDIO_USER_DATA`` is an explicit override for portable or
    test installations.
    """
    user_data = os.environ.get("FL_STUDIO_USER_DATA")
    if user_data:
        return Path(user_data) / "Piano roll scripts"
    return (
        Path.home()
        / "Documents"
        / "Image-Line"
        / "FL Studio"
        / "Settings"
        / "Piano roll scripts"
    )


def install_piano_roll_script(
    content: str,
    destination_dir: str | Path,
    *,
    approved: bool,
    overwrite: bool = False,
) -> Path:
    """Write one generated script after an explicit user approval.

    The caller must obtain consent in its UI. Existing scripts are never
    overwritten unless the caller explicitly opts into that separate action.
    """
    if not approved:
        raise PermissionError("Piano Roll script installation must be approved")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("script content must be a non-empty string")
    if len(content.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise ValueError(f"script size exceeds {MAX_SCRIPT_BYTES} bytes")

    directory = Path(destination_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / DEFAULT_SCRIPT_NAME
    if target.exists() and not overwrite:
        raise FileExistsError(f"script already exists: {target}")
    target.write_text(content, encoding="utf-8", newline="\n")
    return target


def install_controller_script(
    content: str,
    destination_dir: str | Path,
    *,
    approved: bool,
    overwrite: bool = False,
) -> Path:
    """Install the fixed health controller script after explicit approval."""
    if not approved:
        raise PermissionError("controller script installation must be approved")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("script content must be a non-empty string")
    if len(content.encode("utf-8")) > MAX_SCRIPT_BYTES:
        raise ValueError(f"script size exceeds {MAX_SCRIPT_BYTES} bytes")

    directory = Path(destination_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / DEFAULT_CONTROLLER_FILENAME
    if target.exists() and not overwrite:
        raise FileExistsError(f"script already exists: {target}")
    target.write_text(content, encoding="utf-8", newline="\n")
    return target
