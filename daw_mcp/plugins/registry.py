"""Ядро B: the plugin adapter registry — this is the semantic layer REAPER
(and every host) is missing: params are a flat normalized list with
whatever names the vendor chose (clean for FabFilter, cryptic for Arturia,
generic for Kontakt). This module maps a semantic name ("cutoff",
"resonance", ...) to a concrete param on a specific plugin instance, once,
and persists the result so later calls don't re-discover it (token/time
economy — see the plan).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Callable

from daw_mcp.plugins.paramnames import find_matching_indices

# semantic_name -> candidate keywords tried in order against a plugin's own
# param names. Short/ambiguous entries (<=2 chars, e.g. "q") automatically
# get exact-match semantics via paramnames.keyword_matches — seeded by the
# vendor-control research in the plan (Ядро B section).
SEMANTIC_SYNONYMS: dict[str, list[str]] = {
    "cutoff": ["cutoff", "freq", "frequency", "fc"],
    "resonance": ["resonance", "res", "q"],
    "reverb_size": ["size", "roomsize"],
    "decay": ["decay", "time"],
    "predelay": ["predelay"],
    "amp_gain": ["gain", "drive", "level"],
    "mix": ["mix", "wet"],
    "attack": ["attack"],
    "release": ["release"],
    "threshold": ["threshold", "thresh"],
    "ratio": ["ratio"],
}


@dataclass
class ParamMapping:
    param_name: str  # the plugin's own reported name — the durable fallback
    param_index: int  # positional index at discovery time (index order can
    # drift across plugin versions; re-resolve by name if a lookup by a
    # stale index ever looks wrong, rather than trusting it blindly)


@dataclass
class AdapterProfile:
    fx_ident: str
    fx_name: str
    semantic_map: dict[str, ParamMapping] = field(default_factory=dict)


def resolve_semantic_param(param_names: list[str], semantic_name: str) -> int | None:
    """First param index matching any synonym of `semantic_name` (or the
    literal name itself, if it has no synonym-table entry). None if no
    synonym matches anything — callers should treat that as "unmapped",
    not guess.
    """
    for synonym in SEMANTIC_SYNONYMS.get(semantic_name, [semantic_name]):
        matches = find_matching_indices(param_names, synonym)
        if matches:
            return matches[0]
    return None


def discover_profile(fx_ident: str, fx_name: str, param_names: list[str]) -> AdapterProfile:
    """Resolve every known semantic name against this plugin's param names.
    Unresolved semantic names are simply absent from semantic_map — not an
    error, since most plugins won't have every semantic concept.
    """
    semantic_map: dict[str, ParamMapping] = {}
    for semantic_name in SEMANTIC_SYNONYMS:
        index = resolve_semantic_param(param_names, semantic_name)
        if index is not None:
            semantic_map[semantic_name] = ParamMapping(param_name=param_names[index], param_index=index)
    return AdapterProfile(fx_ident=fx_ident, fx_name=fx_name, semantic_map=semantic_map)


def save_profiles(profiles: dict[str, AdapterProfile], path: str) -> None:
    # asdict() already recurses into dataclass values nested inside dicts
    # (semantic_map: dict[str, ParamMapping]), so this needs no manual
    # per-field reconstruction.
    serializable = {fx_ident: asdict(profile) for fx_ident, profile in profiles.items()}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump(serializable, f, indent=2)


def load_profiles(path: str) -> dict[str, AdapterProfile]:
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        data = json.load(f)
    return {
        fx_ident: AdapterProfile(
            fx_ident=entry["fx_ident"],
            fx_name=entry["fx_name"],
            semantic_map={
                name: ParamMapping(**mapping) for name, mapping in entry["semantic_map"].items()
            },
        )
        for fx_ident, entry in data.items()
    }


_NUMERIC_RE = re.compile(r"-?\d+\.?\d*")


def parse_formatted_value(formatted: str) -> float | None:
    """Best-effort numeric extraction from a plugin's own formatted-value
    string: "1.20 kHz" -> 1200.0, "-6.0 dB" -> -6.0, "50 %" -> 50.0. Not
    exhaustive (plugins format values however they like) — returns None if
    no number could be found at all.
    """
    match = _NUMERIC_RE.search(formatted)
    if match is None:
        return None
    value = float(match.group())
    tail = formatted[match.end():].strip().lower()
    if tail.startswith("k"):
        value *= 1000.0
    elif tail.startswith("m") and not tail.startswith("ms"):
        # "ms" means the value is already expressed in milliseconds — don't
        # ALSO apply a milli- multiplier on top of that.
        value *= 0.001
    return value


def set_param_by_target_value(
    set_normalized: Callable[[float], None],
    get_formatted: Callable[[], str],
    target_value: float,
    tolerance: float = 0.01,
    max_iters: int = 40,
) -> float:
    """Binary-search the normalized [0,1] param range until the plugin's
    OWN formatted value reads ~= target_value — robust against unknown or
    nonlinear tapers (log frequency, exponential time, ...) without needing
    to know the curve. Assumes the normalized->formatted-value mapping is
    MONOTONIC, which holds for essentially every continuous audio param;
    don't use this for discrete selectors (filter type, etc).

    set_normalized/get_formatted are injected so this is testable against a
    fake param without a live REAPER — see backend.py for how the real
    reapy-backed versions plug in. The search always starts from the
    param's own [0,1] bounds, so it doesn't need to read the current value
    first.
    """
    low, high = 0.0, 1.0
    set_normalized(low)
    low_value = parse_formatted_value(get_formatted())
    set_normalized(high)
    high_value = parse_formatted_value(get_formatted())
    if low_value is None or high_value is None:
        raise ValueError("Could not parse a numeric value from this plugin's formatted output")

    increasing = high_value >= low_value
    mid_value = low_value

    for _ in range(max_iters):
        mid = (low + high) / 2
        set_normalized(mid)
        mid_value = parse_formatted_value(get_formatted())
        if mid_value is None:
            raise ValueError("Could not parse a numeric value from this plugin's formatted output")
        if abs(mid_value - target_value) <= tolerance:
            return mid_value
        goes_up = mid_value < target_value
        if goes_up == increasing:
            low = mid
        else:
            high = mid

    return mid_value
