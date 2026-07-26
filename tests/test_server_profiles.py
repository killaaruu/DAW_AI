"""Tests for the DAW_MCP_PROFILE tool-profile mechanism (Ф6 token economy).

`_ACTIVE_PROFILES` is resolved once at module import time (by design — see
server.py's comment on why runtime dynamic add/remove was rejected), so
exercising different configurations means reloading the module with a
different env var each time.
"""

from __future__ import annotations

import asyncio
import importlib

import pytest

import daw_mcp.server as server_module


async def _tool_names(mcp) -> set[str]:
    tools = await mcp.list_tools()
    return {t.name for t in tools}


def _reload_with_profile(monkeypatch, value: str | None):
    if value is None:
        monkeypatch.delenv("DAW_MCP_PROFILE", raising=False)
    else:
        monkeypatch.setenv("DAW_MCP_PROFILE", value)
    return importlib.reload(server_module)


def test_default_profile_registers_every_tool(monkeypatch):
    reloaded = _reload_with_profile(monkeypatch, None)
    names = asyncio.run(_tool_names(reloaded.mcp))
    # One tool per profile group, spot-checked, plus the meta-tool itself.
    for expected in (
        "ping", "list_active_profiles", "backend_status", "install_flstudio_piano_roll_script",
        "prepare_flstudio_controller_script", "install_flstudio_controller_script",
        "create_project", "set_plugin_param_target",
        "compose_progression", "write_notes_with_articulation",
        "refresh_plugin_catalog", "suggest_plugin_for_role",
        "save_plugin_snapshot", "restore_chain_snapshot",
    ):
        assert expected in names
    assert len(names) == 31  # DSL tools plus profile/backend/FL helper tools


def test_full_and_all_are_synonyms_for_default(monkeypatch):
    default_names = asyncio.run(_tool_names(_reload_with_profile(monkeypatch, None).mcp))
    full_names = asyncio.run(_tool_names(_reload_with_profile(monkeypatch, "full").mcp))
    all_names = asyncio.run(_tool_names(_reload_with_profile(monkeypatch, "all").mcp))
    assert default_names == full_names == all_names


def test_core_only_profile_excludes_other_groups(monkeypatch):
    reloaded = _reload_with_profile(monkeypatch, "core")
    names = asyncio.run(_tool_names(reloaded.mcp))

    assert "create_project" in names
    assert "list_active_profiles" in names
    assert "install_flstudio_piano_roll_script" in names
    assert "install_flstudio_controller_script" in names
    assert "compose_progression" not in names
    assert "refresh_plugin_catalog" not in names
    assert "save_plugin_snapshot" not in names


def test_core_plus_compose_profile(monkeypatch):
    reloaded = _reload_with_profile(monkeypatch, "core,compose")
    names = asyncio.run(_tool_names(reloaded.mcp))

    assert "compose_progression" in names
    assert "write_notes_with_articulation" in names
    assert "refresh_plugin_catalog" not in names
    assert "save_plugin_snapshot" not in names


def test_core_is_always_included_even_if_not_named(monkeypatch):
    # Requesting only "chains" should still include core tools — an agent
    # restoring a snapshot still needs create_project/load_plugin etc.
    reloaded = _reload_with_profile(monkeypatch, "chains")
    names = asyncio.run(_tool_names(reloaded.mcp))
    assert "create_project" in names
    assert "save_plugin_snapshot" in names
    assert "compose_progression" not in names


def test_unknown_profile_raises_at_import_time(monkeypatch):
    monkeypatch.setenv("DAW_MCP_PROFILE", "not_a_real_profile")
    with pytest.raises(ValueError):
        importlib.reload(server_module)


@pytest.fixture(autouse=True)
def _restore_default_profile_after_test(monkeypatch):
    """Every test in this module reloads the shared server_module object in
    place; make sure later test files see the default (full) profile
    regardless of what ran last here.
    """
    yield
    monkeypatch.delenv("DAW_MCP_PROFILE", raising=False)
    importlib.reload(server_module)
