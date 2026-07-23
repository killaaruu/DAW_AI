"""Tests for Ядро C's snapshot store — fully offline, pure logic + JSON I/O."""

from __future__ import annotations

from daw_mcp.chains.store import (
    ChainSnapshot,
    FxSnapshot,
    can_restore,
    current_platform,
    delete_chain,
    load_all_chains,
    load_chain,
    save_chain,
)


def _snapshot(fx_ident="serum.dll<111", platform="linux"):
    return FxSnapshot(
        fx_ident=fx_ident, fx_name="Serum", chunk_key="vst_chunk", chunk_b64="QUJD", platform=platform
    )


# --- can_restore --------------------------------------------------------


def test_can_restore_same_plugin_same_platform():
    snap = _snapshot(fx_ident="serum.dll<111", platform="linux")
    ok, reason = can_restore(snap, target_fx_ident="serum.dll<999", target_platform="linux")
    assert ok is True
    assert reason == ""


def test_can_restore_rejects_different_plugin():
    snap = _snapshot(fx_ident="serum.dll<111", platform="linux")
    ok, reason = can_restore(snap, target_fx_ident="kontakt.dll<222", target_platform="linux")
    assert ok is False
    assert "different plugin" in reason


def test_can_restore_rejects_different_platform():
    snap = _snapshot(fx_ident="serum.dll<111", platform="win")
    ok, reason = can_restore(snap, target_fx_ident="serum.dll<999", target_platform="linux")
    assert ok is False
    assert "win" in reason and "linux" in reason


def test_can_restore_ignores_instance_suffix():
    # Same plugin, wildly different instance suffix — must still match on
    # the stable identity portion (everything before "<").
    snap = _snapshot(fx_ident="C:/VST/Serum.dll<123456789", platform="linux")
    ok, _ = can_restore(snap, target_fx_ident="C:/VST/Serum.dll<987654321", target_platform="linux")
    assert ok is True


def test_current_platform_returns_known_value():
    assert current_platform() in ("win", "linux", "darwin")


# --- persistence ---------------------------------------------------------


def test_save_and_load_chain_roundtrip(tmp_path):
    chain = ChainSnapshot(name="my lead patch", fx_snapshots=[_snapshot()])
    path = tmp_path / "chains.json"
    save_chain(chain, str(path))
    assert load_chain("my lead patch", str(path)) == chain


def test_load_chain_missing_returns_none(tmp_path):
    assert load_chain("nope", str(tmp_path / "missing.json")) is None


def test_load_all_chains_missing_file_returns_empty(tmp_path):
    assert load_all_chains(str(tmp_path / "missing.json")) == {}


def test_save_chain_preserves_other_chains(tmp_path):
    path = tmp_path / "chains.json"
    save_chain(ChainSnapshot(name="a", fx_snapshots=[_snapshot("a.dll<1")]), str(path))
    save_chain(ChainSnapshot(name="b", fx_snapshots=[_snapshot("b.dll<2")]), str(path))
    all_chains = load_all_chains(str(path))
    assert set(all_chains) == {"a", "b"}


def test_delete_chain_removes_only_target(tmp_path):
    path = tmp_path / "chains.json"
    save_chain(ChainSnapshot(name="a", fx_snapshots=[_snapshot("a.dll<1")]), str(path))
    save_chain(ChainSnapshot(name="b", fx_snapshots=[_snapshot("b.dll<2")]), str(path))

    assert delete_chain("a", str(path)) is True
    remaining = load_all_chains(str(path))
    assert set(remaining) == {"b"}


def test_delete_chain_missing_returns_false(tmp_path):
    path = tmp_path / "chains.json"
    save_chain(ChainSnapshot(name="a", fx_snapshots=[_snapshot()]), str(path))
    assert delete_chain("nonexistent", str(path)) is False
    assert set(load_all_chains(str(path))) == {"a"}


def test_delete_last_chain_leaves_valid_empty_store(tmp_path):
    path = tmp_path / "chains.json"
    save_chain(ChainSnapshot(name="only", fx_snapshots=[_snapshot()]), str(path))
    assert delete_chain("only", str(path)) is True
    assert load_all_chains(str(path)) == {}
