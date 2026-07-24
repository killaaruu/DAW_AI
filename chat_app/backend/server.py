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
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from chat_app.backend.agent import DawProducerAgent
from daw_mcp.backends.base import BackendNotConnectedError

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


# --- Ф9: direct (non-MCP) REAPER control for deterministic UI actions ------
#
# Transport play/stop/record and the status panel are NOT agent decisions —
# they don't need an LLM round-trip or a single token of API cost. This
# talks to the SAME ReaperBackend class the MCP server (daw_mcp/server.py)
# uses, but as an independent consumer — deliberately not importing
# daw_mcp.server itself, so this direct UI path never pulls in FastMCP's
# tool-registration machinery. The agentic chat over /ws remains the path
# for actual musical decisions.

_reaper_backend = None


def _get_reaper_backend():
    global _reaper_backend
    if _reaper_backend is None:
        from daw_mcp.backends.reaper.backend import ReaperBackend  # lazy: see daw_mcp/server.py's note on reapy's import cost

        _reaper_backend = ReaperBackend()
    return _reaper_backend


def _transport_action(action) -> dict[str, Any]:
    try:
        return action()
    except BackendNotConnectedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    try:
        return _get_reaper_backend().get_status()
    except BackendNotConnectedError as exc:
        # Polled every ~1.5s by the frontend — a plain "not connected" flag
        # is easier for it to handle than distinguishing HTTP error codes.
        return {"connected": False, "reason": str(exc)}


@app.post("/api/transport/play")
def transport_play() -> dict[str, Any]:
    return _transport_action(_get_reaper_backend().transport_play)


@app.post("/api/transport/stop")
def transport_stop() -> dict[str, Any]:
    return _transport_action(_get_reaper_backend().transport_stop)


@app.post("/api/transport/record")
def transport_record() -> dict[str, Any]:
    return _transport_action(_get_reaper_backend().transport_record)


if _FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIR), html=True), name="frontend")
