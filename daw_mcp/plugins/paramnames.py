"""Shared param-name matching utilities.

Consolidated here after the same bug shape hit this codebase twice
independently: a short, ambiguous keyword like "q" matched as a bare
substring collides with unrelated names that happen to contain that letter
sequence ("freq" contains "q") — first in the REAPER backend's ReaEQ band
lookup (Ф1), then again in Ядро D's param-signature classifier (Ф3). Rather
than let a third copy of this logic drift and reintroduce it a third time,
every place that matches keywords against plugin param names imports from
here.
"""

from __future__ import annotations

import re

# Keywords this short or shorter require an exact (post-normalization)
# match rather than "contains" — long enough keywords ("freq", "predelay",
# "delay time") are safe with substring matching and benefit from it (it's
# what lets compound names like "Delay Time" or "Room Size" match at all).
_SHORT_KEYWORD_MAX_LEN = 2


def normalize_param_name(name: str) -> str:
    """Strip a trailing band/slot number and normalize case/whitespace,
    e.g. "Freq1" -> "freq", "Q 2" -> "q".
    """
    return re.sub(r"\d+$", "", name).strip().lower()


def keyword_matches(normalized_param_name: str, keyword: str) -> bool:
    """Whether `keyword` matches an ALREADY-NORMALIZED param name.

    Short keywords match a whole whitespace-separated TOKEN, not the full
    string — "band 1 q" (from "Band 1 Q") must match "q", which a full-
    string-equality check would miss (only bare "Q1" would match that).
    Long keywords keep substring matching (needed for compound names like
    "Delay Time" or "PreDelay").
    """
    keyword = keyword.lower()
    if len(keyword) <= _SHORT_KEYWORD_MAX_LEN:
        return keyword in normalized_param_name.split()
    return keyword in normalized_param_name


def find_matching_indices(param_names: list[str], keyword: str) -> list[int]:
    """Indices of params (in the given name list) whose normalized name
    matches `keyword`, in original order.
    """
    normalized = [normalize_param_name(n) for n in param_names]
    return [i for i, n in enumerate(normalized) if keyword_matches(n, keyword)]
