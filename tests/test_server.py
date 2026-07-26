"""Phase 0 smoke test: the MCP server module imports and the ping tool works."""

import pytest


def test_ping_tool_registered():
    from daw_mcp.server import mcp

    # FastMCP stores registered tools; confirm `ping` is one of them.
    import asyncio

    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert "ping" in names


def test_ping_returns_pong():
    from daw_mcp.server import ping

    assert ping() == "pong from daw-mcp"


def test_list_active_profiles_reports_active_and_available():
    from daw_mcp.server import _ALL_PROFILES, list_active_profiles

    result = list_active_profiles()
    assert set(result["active"]) <= set(_ALL_PROFILES)
    assert result["available"] == sorted(_ALL_PROFILES)


def test_backend_status_reports_the_default_reaper_backend():
    from daw_mcp.server import backend_status

    result = backend_status()

    assert result == {"backend": "reaper", "capabilities": ["reaper"]}


def test_get_backend_constructs_and_caches_reaper_backend(monkeypatch):
    # Constructing ReaperBackend() itself has no side effects (it doesn't
    # touch reapy until a method that needs a live project is actually
    # called — see backend.py's lazy `_project()`), so the real path is
    # safe to exercise directly, without a live REAPER.
    import daw_mcp.server as server_module
    from daw_mcp.backends.reaper.backend import ReaperBackend

    monkeypatch.setattr(server_module, "_backend", None)
    backend = server_module._get_backend()
    assert isinstance(backend, ReaperBackend)
    assert server_module._get_backend() is backend  # cached, not reconstructed


def test_flstudio_backend_can_be_selected_without_importing_reaper(monkeypatch):
    import importlib
    import daw_mcp.server as server_module
    from daw_mcp.backends.flstudio.backend import FLStudioBackend

    monkeypatch.setenv("DAW_MCP_BACKEND", "flstudio")
    reloaded = importlib.reload(server_module)
    backend = reloaded._get_backend()

    assert isinstance(backend, FLStudioBackend)
    assert reloaded.backend_status() == {
        "backend": "flstudio",
        "capabilities": ["midi_export", "piano_roll_script"],
    }

    monkeypatch.delenv("DAW_MCP_BACKEND", raising=False)
    importlib.reload(server_module)


def test_unknown_backend_is_rejected_at_startup(monkeypatch):
    import importlib
    import daw_mcp.server as server_module

    monkeypatch.setenv("DAW_MCP_BACKEND", "ableton")
    with pytest.raises(ValueError, match="DAW_MCP_BACKEND"):
        importlib.reload(server_module)

    monkeypatch.delenv("DAW_MCP_BACKEND", raising=False)
    importlib.reload(server_module)
