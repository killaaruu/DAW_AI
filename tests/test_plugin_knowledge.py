"""Tests for Ядро D's knowledge/selection layer — fully offline, pure logic."""

from __future__ import annotations

import pytest

from daw_mcp.plugins.catalog import PluginCatalogEntry
from daw_mcp.plugins.knowledge import (
    STOCK_FALLBACKS,
    classify_by_param_names,
    lookup,
    select_plugin_for_role,
)


# --- classify_by_param_names -------------------------------------------------


def test_classify_eq_by_freq_gain_q_signature():
    names = ["Freq1", "Gain1", "Q1", "Freq2", "Gain2", "Q2"]
    assert classify_by_param_names(names) == "eq"


def test_classify_dynamics_by_threshold_ratio_attack():
    names = ["Threshold", "Ratio", "Attack", "Release", "Knee"]
    assert classify_by_param_names(names) == "dynamics"


def test_classify_reverb_by_decay_size_predelay():
    names = ["Decay", "Size", "PreDelay", "Mix"]
    assert classify_by_param_names(names) == "reverb"


def test_classify_unknown_when_signature_too_weak():
    # A single incidental "Mix" knob shouldn't be enough to call it a reverb.
    assert classify_by_param_names(["Mix", "Output", "Bypass"]) == "unknown"


def test_classify_does_not_confuse_freq_with_q_substring():
    # Regression-style guard: this exact "q inside freq" collision broke
    # set_eq's param matching in Phase 1 (backend.py's _find_band_param_indices)
    # — the classifier's base-name normalization must not repeat that bug.
    names = ["Freq1", "Freq2", "Freq3"]  # freq-only, no real "q" params
    # Not enough distinct EQ keywords (only "freq" hits, no "gain"/"q") to
    # confidently call it an EQ — should NOT spuriously score as eq via a
    # "q"-inside-"freq" false match inflating the count.
    assert classify_by_param_names(names) != "eq"


# --- lookup -------------------------------------------------------------------


def test_lookup_matches_substring_case_insensitively():
    info = lookup("FabFilter Pro-Q 3")
    assert info is not None
    assert info.category == "eq"
    assert info.tier == "easy"


def test_lookup_unknown_plugin_returns_none():
    assert lookup("Some Random Freeware Synth") is None


# --- select_plugin_for_role ----------------------------------------------------


def test_select_prefers_installed_curated_plugin_over_stock():
    installed = [
        PluginCatalogEntry(fx_ident="proq.dll<1", name="FabFilter Pro-Q 3"),
        PluginCatalogEntry(fx_ident="reaeq<2", name="ReaEQ"),
    ]
    result = select_plugin_for_role("eq", installed)
    assert result.fx_name == "FabFilter Pro-Q 3"
    assert result.is_fallback is False
    assert result.tier == "easy"


def test_select_prefers_easier_tier_among_multiple_matches():
    installed = [
        PluginCatalogEntry(fx_ident="kontakt<1", name="Kontakt 7"),  # hard, drums? no: sampler
        PluginCatalogEntry(fx_ident="ad2<2", name="Addictive Drums 2"),  # easy, drums
    ]
    result = select_plugin_for_role("drums", installed)
    assert result.fx_name == "Addictive Drums 2"
    assert result.tier == "easy"


def test_select_falls_back_to_stock_when_nothing_installed_matches():
    installed = [PluginCatalogEntry(fx_ident="kontakt<1", name="Kontakt 7")]
    result = select_plugin_for_role("eq", installed)
    assert result.is_fallback is True
    assert result.fx_name == STOCK_FALLBACKS["eq"][0]


def test_select_raises_when_no_installed_match_and_no_stock_fallback():
    with pytest.raises(ValueError):
        select_plugin_for_role("amp-sim", installed=[])


def test_select_never_proposes_an_uninstalled_plugin():
    # Even though Serum is in the curated DB, it must never be returned
    # unless it's actually present in `installed`.
    installed = [PluginCatalogEntry(fx_ident="reasynth<1", name="ReaSynth")]
    result = select_plugin_for_role("synth", installed)
    assert result.fx_name != "Serum"
    assert result.is_fallback is True
