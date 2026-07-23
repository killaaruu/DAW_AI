"""Tests for Ядро D's inventory layer (daw_mcp/plugins/catalog.py).

scan_installed_plugins talks to a raw ReaScript function (EnumInstalledFX)
never exercised by reapy's own source, so — like Phase 1 — it's tested
against a mock with a documented, best-effort assumption about the return
shape (see the module docstring's VERIFY-ON-FIRST-LIVE-RUN note). Everything
else here (JSON persistence) is fully real, no mocking needed.
"""

from __future__ import annotations

from reapy import reascript_api as real_reapy_reascript_api

from daw_mcp.plugins import catalog as catalog_module


def test_scan_installed_plugins_stops_at_first_false_retval(monkeypatch):
    fixture = {
        0: (True, 0, "ReaEQ", "reaeq.dll<111"),
        1: (True, 1, "Serum", "serum.dll<222"),
    }

    def fake_enum(index, name, ident):
        return fixture.get(index, (False, index, "", ""))

    monkeypatch.setattr(real_reapy_reascript_api, "EnumInstalledFX", fake_enum, raising=False)
    entries = catalog_module.scan_installed_plugins()

    assert [e.name for e in entries] == ["ReaEQ", "Serum"]
    assert entries[1].fx_ident == "serum.dll<222"


def test_scan_installed_plugins_respects_max_index_backstop(monkeypatch):
    # Always returns retval=True — without the backstop this would spin
    # forever; confirms the defensive cap actually bounds the loop.
    monkeypatch.setattr(
        real_reapy_reascript_api,
        "EnumInstalledFX",
        lambda index, name, ident: (True, index, f"Plugin{index}", f"id{index}"),
        raising=False,
    )
    entries = catalog_module.scan_installed_plugins(max_index=5)
    assert len(entries) == 5


def test_save_and_load_catalog_roundtrip(tmp_path):
    entries = [
        catalog_module.PluginCatalogEntry(fx_ident="a.dll<1", name="A"),
        catalog_module.PluginCatalogEntry(fx_ident="b.dll<2", name="B"),
    ]
    path = tmp_path / "catalog.json"
    catalog_module.save_catalog(entries, str(path))
    assert catalog_module.load_catalog(str(path)) == entries


def test_load_catalog_missing_file_returns_empty(tmp_path):
    assert catalog_module.load_catalog(str(tmp_path / "missing.json")) == []


def test_refresh_catalog_scans_and_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(
        real_reapy_reascript_api,
        "EnumInstalledFX",
        lambda index, name, ident: (True, index, "X", "x.dll<1") if index == 0 else (False, index, "", ""),
        raising=False,
    )
    path = tmp_path / "catalog.json"
    entries = catalog_module.refresh_catalog(str(path))
    assert len(entries) == 1
    assert catalog_module.load_catalog(str(path)) == entries
