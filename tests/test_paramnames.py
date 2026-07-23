"""Direct tests for the shared param-name matching module — this exact
logic caused the same bug twice before being consolidated here (see the
module docstring), so it gets its own focused coverage.
"""

from __future__ import annotations

from daw_mcp.plugins.paramnames import find_matching_indices, keyword_matches, normalize_param_name


def test_normalize_strips_trailing_band_number():
    assert normalize_param_name("Freq1") == "freq"
    assert normalize_param_name("Q 2") == "q"
    assert normalize_param_name("Gain") == "gain"


def test_short_keyword_requires_exact_match_not_substring():
    assert keyword_matches("freq", "q") is False  # "q" is a substring of "freq" but not a match
    assert keyword_matches("q", "q") is True


def test_long_keyword_matches_as_substring():
    assert keyword_matches("delay time", "delay") is True
    assert keyword_matches("predelay", "delay") is True


def test_find_matching_indices_does_not_confuse_q_with_freq():
    names = ["Freq1", "Gain1", "Q1", "Freq2", "Gain2", "Q2"]
    assert find_matching_indices(names, "q") == [2, 5]
    assert find_matching_indices(names, "freq") == [0, 3]
    assert find_matching_indices(names, "gain") == [1, 4]
