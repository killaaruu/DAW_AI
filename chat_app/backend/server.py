"""FastAPI server for the daw-mcp chat app: one WebSocket connection = one
conversation = one daw-mcp subprocess (this app is a local, single-user
producer tool, not a multi-tenant service — REAPER itself is singular per
machine, so there's no reason to support concurrent independent DAW
sessions here).

Run with: uvicorn chat_app.backend.server:app --reload
Requires ANTHROPIC_API_KEY (or an `ant auth login` profile) in the
environment — see the claude-api skill's Authentication section; this
module does not prompt for or validate a key itself, it just lets the
Anthropic SDK resolve credentials the normal way.

VERIFY-ON-FIRST-LIVE-RUN: this server has not been exercised against a
real Anthropic API call or a live daw-mcp/REAPER instance (no credentials
were available in this dev environment — see agent.py's module docstring).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from chat_app.backend.agent import DawProducerAgent

# Defaults point at this project's own native venv (see README's
# "Performance" section on why the venv lives off /mnt/c under WSL) —
# override via env vars for a different setup.
_DEFAULT_DAW_MCP_PYTHON = os.path.expanduser("~/.venvs/daw-mcp/bin/python")
DAW_MCP_PYTHON = os.environ.get("DAW_MCP_PYTHON", _DEFAULT_DAW_MCP_PYTHON)
DAW_MCP_PROFILE = os.environ.get("DAW_MCP_PROFILE")  # None -> daw-mcp's own default (full)

_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="daw-mcp chat")


@app.websocket("/ws")
async def chat_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        async with DawProducerAgent(
            daw_mcp_python=DAW_MCP_PYTHON, profile=DAW_MCP_PROFILE
        ) as agent:
            while True:
                raw = await websocket.receive_text()
                user_text = json.loads(raw)["text"]
                async for event in agent.send(user_text):
                    await websocket.send_text(json.dumps(event))
    except WebSocketDisconnect:
        pass


if _FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIR), html=True), name="frontend")
