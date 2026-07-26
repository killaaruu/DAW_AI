"""Opt-in FL Studio health smoke test.

Run only with a real FL Studio instance and the generated controller script:

    DAW_MCP_FL_LIVE=1 DAW_MCP_FL_COMMAND_DIR=... \\
      python -m pytest tests/test_live_flstudio.py -v -s

The default suite skips this module and never starts or controls FL Studio.
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

import pytest

from daw_mcp.backends.flstudio.controller import ControllerCommand
from daw_mcp.backends.flstudio.filedrop import (
    ack_filename,
    command_filename,
    read_ack_file,
    write_command_file,
)
from daw_mcp.backends.flstudio.protocol import OperationStatus

pytestmark = pytest.mark.skipif(
    os.environ.get("DAW_MCP_FL_LIVE") != "1",
    reason="Live FL Studio test - set DAW_MCP_FL_LIVE=1 to run",
)


def test_live_flstudio_controller_ack(tmp_path):
    del tmp_path  # The command directory must be the user-selected FL folder.
    raw_directory = os.environ.get("DAW_MCP_FL_COMMAND_DIR")
    if not raw_directory:
        pytest.fail("DAW_MCP_FL_COMMAND_DIR must point to the installed controller folder")
    directory = Path(raw_directory)
    if not directory.is_dir():
        pytest.fail(f"FL command directory does not exist: {directory}")

    timeout = float(os.environ.get("DAW_MCP_FL_TIMEOUT", "10"))
    operation_id = f"live-health-{uuid.uuid4().hex}"
    command = ControllerCommand(
        operation_id=operation_id,
        command="health",
        payload={},
        nonce=uuid.uuid4().hex,
    )
    command_path = directory / command_filename(operation_id)
    ack_path = directory / ack_filename(operation_id)
    try:
        write_command_file(command, directory, approved=True)
        deadline = time.monotonic() + timeout
        result = read_ack_file(operation_id, directory)
        while result.status is OperationStatus.UNKNOWN and time.monotonic() < deadline:
            time.sleep(0.1)
            result = read_ack_file(operation_id, directory)

        assert result.status is OperationStatus.APPLIED, result.reason
        assert result.capability.value == "local_ipc"
        assert result.summary == "health acknowledged"
    finally:
        command_path.unlink(missing_ok=True)
        ack_path.unlink(missing_ok=True)
