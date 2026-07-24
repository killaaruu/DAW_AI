"""Tests for Ядро B's adapter registry — fully offline, pure logic (the
binary-search value setter is exercised against fake get/set/format
callables, no live REAPER needed)."""

from __future__ import annotations

import math

import pytest

from daw_mcp.plugins.registry import (
    AdapterProfile,
    ParamMapping,
    discover_profile,
    load_profiles,
    parse_formatted_value,
    resolve_semantic_param,
    save_profiles,
    set_param_by_target_value,
)


# --- semantic resolution -------------------------------------------------


def test_resolve_semantic_param_matches_synonym():
    names = ["Band 1 Freq", "Band 1 Gain", "Band 1 Q"]
    assert resolve_semantic_param(names, "cutoff") == 0
    assert resolve_semantic_param(names, "amp_gain") == 1
    assert resolve_semantic_param(names, "resonance") == 2


def test_resolve_semantic_param_does_not_confuse_q_with_freq():
    # Same collision class as Ф1/Ф3 — "resonance" (-> "q") must not match
    # "Freq1" just because "freq" contains the letter q.
    names = ["Freq1", "Gain1"]
    assert resolve_semantic_param(names, "resonance") is None


def test_resolve_semantic_param_returns_none_when_unmapped():
    assert resolve_semantic_param(["P1", "P2", "P3"], "cutoff") is None


def test_discover_profile_only_includes_resolved_semantics():
    profile = discover_profile("proq.dll<1", "Pro-Q 3", ["Band 1 Freq", "Band 1 Gain"])
    assert "cutoff" in profile.semantic_map
    assert profile.semantic_map["cutoff"].param_index == 0
    assert "resonance" not in profile.semantic_map  # no Q param present at all


# --- persistence ------------------------------------------------------------


def test_save_and_load_profiles_roundtrip(tmp_path):
    profiles = {
        "proq.dll<1": AdapterProfile(
            fx_ident="proq.dll<1",
            fx_name="Pro-Q 3",
            semantic_map={"cutoff": ParamMapping(param_name="Band 1 Freq", param_index=0)},
        )
    }
    path = tmp_path / "profiles.json"
    save_profiles(profiles, str(path))
    loaded = load_profiles(str(path))
    assert loaded == profiles


def test_load_profiles_missing_file_returns_empty(tmp_path):
    assert load_profiles(str(tmp_path / "missing.json")) == {}


# --- parse_formatted_value ---------------------------------------------------


@pytest.mark.parametrize(
    "formatted,expected",
    [
        ("1.20 kHz", 1200.0),
        ("-6.0 dB", -6.0),
        ("50 %", 50.0),
        ("250 ms", 250.0),
        ("2.5 s", 2.5),
        ("no numbers here", None),
    ],
)
def test_parse_formatted_value(formatted, expected):
    result = parse_formatted_value(formatted)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_parse_formatted_value_milli_prefix_without_ms_suffix():
    # "m..." that ISN'T "ms" (milliseconds) means a milli- multiplier, e.g.
    # a plugin reporting "500 mV" or similar small-unit reading.
    assert parse_formatted_value("500 mV") == pytest.approx(0.5)


# --- set_param_by_target_value (binary search over a fake nonlinear taper) --


class _FakeLogFreqParam:
    """Simulates a classic logarithmic frequency knob: normalized 0..1 maps
    to 20 Hz .. 20000 Hz exponentially — a stand-in for exactly the
    "unknown nonlinear taper" case this function exists to handle.
    """

    def __init__(self):
        self.normalized = 0.5

    def set_normalized(self, value):
        self.normalized = value

    def get_formatted(self):
        freq = 20.0 * (1000.0 ** self.normalized)  # 20 Hz at 0.0, 20 kHz at 1.0
        return f"{freq:.1f} Hz"


def test_set_param_by_target_value_converges_on_nonlinear_taper():
    param = _FakeLogFreqParam()
    result = set_param_by_target_value(
        param.set_normalized, param.get_formatted, target_value=1000.0, tolerance=1.0
    )
    assert result == pytest.approx(1000.0, abs=1.0)
    assert 0.0 <= param.normalized <= 1.0


def test_set_param_by_target_value_handles_inverted_taper():
    # A param where the formatted value DECREASES as normalized increases
    # (e.g. some "mix" controls run high-to-low) must still converge.
    class InvertedParam:
        def __init__(self):
            self.normalized = 0.5

        def set_normalized(self, v):
            self.normalized = v

        def get_formatted(self):
            return f"{100.0 * (1 - self.normalized):.2f} %"

    param = InvertedParam()
    result = set_param_by_target_value(
        param.set_normalized, param.get_formatted, target_value=25.0, tolerance=0.5
    )
    assert result == pytest.approx(25.0, abs=0.5)


def test_set_param_by_target_value_raises_when_unparsable():
    def get_formatted_unparsable():
        return "no numbers at all"

    with pytest.raises(ValueError):
        set_param_by_target_value(lambda v: None, get_formatted_unparsable, target_value=100.0)


def test_set_param_by_target_value_raises_when_becomes_unparsable_mid_search():
    # First two reads (at the initial 0.0/1.0 bounds) are valid so the
    # search starts; a later midpoint read returning garbage must still be
    # caught, not just the initial bounds check.
    calls = {"n": 0}

    def get_formatted():
        calls["n"] += 1
        if calls["n"] <= 2:
            return "0.0 Hz" if calls["n"] == 1 else "1000.0 Hz"
        return "garbage"

    with pytest.raises(ValueError):
        set_param_by_target_value(lambda v: None, get_formatted, target_value=500.0)


def test_set_param_by_target_value_returns_closest_after_max_iters_exhausted():
    # An impossible-to-hit tolerance forces the loop to run out of
    # iterations and return whatever the last midpoint value was, instead
    # of looping forever or raising.
    class Param:
        def __init__(self):
            self.normalized = 0.5

        def set_normalized(self, v):
            self.normalized = v

        def get_formatted(self):
            return f"{20.0 * (1000.0 ** self.normalized):.6f} Hz"

    param = Param()
    result = set_param_by_target_value(
        param.set_normalized, param.get_formatted, target_value=1000.0,
        tolerance=0.0, max_iters=3,
    )
    assert isinstance(result, float)
