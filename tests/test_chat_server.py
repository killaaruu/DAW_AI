"""Tests for the chat app's FastAPI WebSocket endpoint — fully offline,
with `DawProducerAgent` replaced by a fake so no real MCP subprocess or
Anthropic API call happens. Verifies OUR glue (accept -> construct agent
with the right kwargs -> receive -> forward agent.send() events -> repeat),
not the agent's own internals (covered separately in test_chat_agent.py).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from chat_app.backend import server as server_module
from daw_mcp.backends.base import BackendNotConnectedError


class FakeReaperBackend:
    """Stands in for ReaperBackend on the direct (non-MCP) UI path — records
    calls and can be told to raise BackendNotConnectedError like the real
    thing does when REAPER isn't reachable.
    """

    def __init__(self, connected: bool = True):
        self.connected = connected
        self.calls: list[str] = []

    def _record(self, name: str):
        self.calls.append(name)
        if not self.connected:
            raise BackendNotConnectedError("REAPER isn't reachable.")

    def get_status(self):
        self._record("get_status")
        return {"connected": True, "bpm": 124.0, "tracks": []}

    def transport_play(self):
        self._record("transport_play")
        return {"is_playing": True}

    def transport_stop(self):
        self._record("transport_stop")
        return {"is_playing": False}

    def transport_record(self):
        self._record("transport_record")
        return {"is_recording": True}


class FakeAgent:
    """Records construction kwargs and every message sent to it; replies
    with a scripted event list per call (default: a single echo event).
    """

    instances: list["FakeAgent"] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.received: list[str] = []
        self.reply_events = [{"type": "text", "text": "ok"}]
        FakeAgent.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def send(self, text: str):
        self.received.append(text)
        for event in self.reply_events:
            yield event


@pytest.fixture(autouse=True)
def _reset_fake_agent(monkeypatch):
    FakeAgent.instances = []
    monkeypatch.setattr(server_module, "DawProducerAgent", FakeAgent)
    yield


def test_ws_forwards_agent_events_back_to_client():
    client = TestClient(server_module.app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"text": "make a house track"}))
        data = json.loads(ws.receive_text())
    assert data == {"type": "text", "text": "ok"}
    assert FakeAgent.instances[0].received == ["make a house track"]


def test_ws_constructs_agent_with_configured_python_and_profile(monkeypatch):
    monkeypatch.setattr(server_module, "DAW_MCP_PYTHON", "/custom/python")
    monkeypatch.setattr(server_module, "DAW_MCP_PROFILE", "core,compose")

    client = TestClient(server_module.app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"text": "hi"}))
        ws.receive_text()

    assert FakeAgent.instances[0].kwargs == {
        "daw_mcp_python": "/custom/python",
        "profile": "core,compose",
    }


def test_ws_forwards_multiple_events_from_a_single_send():
    FakeAgent_reply = [
        {"type": "tool_call", "name": "create_project", "input": {}},
        {"type": "text", "text": "done"},
    ]

    class MultiEventAgent(FakeAgent):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.reply_events = FakeAgent_reply

    server_module.DawProducerAgent = MultiEventAgent

    client = TestClient(server_module.app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"text": "go"}))
        first = json.loads(ws.receive_text())
        second = json.loads(ws.receive_text())

    assert first == FakeAgent_reply[0]
    assert second == FakeAgent_reply[1]


def test_ws_same_agent_persists_across_multiple_messages_in_one_connection():
    client = TestClient(server_module.app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"text": "first"}))
        ws.receive_text()
        ws.send_text(json.dumps({"text": "second"}))
        ws.receive_text()

    # Exactly one agent constructed for the whole connection (one
    # conversation), and it saw both messages in order.
    assert len(FakeAgent.instances) == 1
    assert FakeAgent.instances[0].received == ["first", "second"]


def test_ws_client_disconnect_does_not_raise():
    client = TestClient(server_module.app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"text": "hi"}))
        ws.receive_text()
    # Exiting the `with` block closes the socket from the client side;
    # the server's `except WebSocketDisconnect: pass` must swallow that
    # cleanly — if it didn't, TestClient would surface the server exception.


# --- Ф9: direct (non-MCP) /api/status and /api/transport/* ----------------


@pytest.fixture
def fake_reaper_backend(monkeypatch):
    backend = FakeReaperBackend(connected=True)
    monkeypatch.setattr(server_module, "_get_reaper_backend", lambda: backend)
    return backend


def test_get_status_returns_backend_result(fake_reaper_backend):
    client = TestClient(server_module.app)
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json() == {"connected": True, "bpm": 124.0, "tracks": []}


def test_get_status_reports_disconnected_as_200_not_error(monkeypatch):
    monkeypatch.setattr(server_module, "_get_reaper_backend", lambda: FakeReaperBackend(connected=False))
    client = TestClient(server_module.app)
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["connected"] is False
    assert "reason" in response.json()


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/api/transport/play", {"is_playing": True}),
        ("/api/transport/stop", {"is_playing": False}),
        ("/api/transport/record", {"is_recording": True}),
    ],
)
def test_transport_endpoints_call_through_to_backend(fake_reaper_backend, path, expected):
    client = TestClient(server_module.app)
    response = client.post(path)
    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.parametrize("path", ["/api/transport/play", "/api/transport/stop", "/api/transport/record"])
def test_transport_endpoints_return_503_when_disconnected(monkeypatch, path):
    monkeypatch.setattr(server_module, "_get_reaper_backend", lambda: FakeReaperBackend(connected=False))
    client = TestClient(server_module.app)
    response = client.post(path)
    assert response.status_code == 503


def test_get_reaper_backend_constructs_and_caches_real_backend(monkeypatch):
    # Constructing ReaperBackend() itself has no side effects (see
    # daw_mcp/server.py's identical test) — safe to exercise the real path.
    from daw_mcp.backends.reaper.backend import ReaperBackend

    monkeypatch.setattr(server_module, "_reaper_backend", None)
    backend = server_module._get_reaper_backend()
    assert isinstance(backend, ReaperBackend)
    assert server_module._get_reaper_backend() is backend  # cached, not reconstructed
