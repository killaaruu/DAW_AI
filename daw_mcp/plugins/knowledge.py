"""Ядро D (знание/выбор): what an installed plugin is good for, and which
installed instance to use for a given musical role — so the agent never
proposes a plugin that isn't actually installed, and explains its choice.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from daw_mcp.plugins.catalog import PluginCatalogEntry
from daw_mcp.plugins.paramnames import keyword_matches, normalize_param_name

Tier = str  # "easy" | "medium" | "hard" — see plan's automatability table
Category = str  # "eq" | "dynamics" | "reverb" | "delay" | "synth" | "sampler" | "drums" | "amp-sim"


@dataclass
class PluginKnowledge:
    category: Category
    kind: str  # "instrument" | "effect"
    role_notes: str = ""
    strengths: list[str] = field(default_factory=list)
    use_when: list[str] = field(default_factory=list)
    avoid_when: list[str] = field(default_factory=list)
    tier: Tier = "medium"
    control: str = "params"  # "params" | "program_change" | "template" | "state_chunk"
    verified: bool = True  # False for heuristically-guessed (unlisted) plugins


# Curated, keyed by a case-insensitive SUBSTRING of the plugin's display
# name (fx_ident encodes a machine-specific path + numeric suffix, so name
# is the stable cross-machine key here — see the plan's vendor research).
_CURATED_DB: dict[str, PluginKnowledge] = {
    "pro-q": PluginKnowledge(
        category="eq", kind="effect", role_notes="surgical, transparent EQ",
        strengths=["clean named bands", "dynamic EQ", "linear phase"],
        use_when=["precise corrective EQ", "mix-bus EQ"],
        avoid_when=["vintage color is the goal"],
        tier="easy", control="params",
    ),
    "pro-c": PluginKnowledge(
        category="dynamics", kind="effect", role_notes="transparent compressor",
        strengths=["clean gain reduction", "sidechain"], tier="easy", control="params",
    ),
    "pro-l": PluginKnowledge(category="dynamics", kind="effect", role_notes="limiter", tier="easy", control="params"),
    "pro-mb": PluginKnowledge(category="dynamics", kind="effect", role_notes="multiband compressor", tier="easy", control="params"),
    "vintageverb": PluginKnowledge(
        category="reverb", kind="effect", role_notes="lush, vintage-character algorithmic reverb",
        strengths=["long lush tails", "simple mix control"],
        use_when=["pads", "vocals", "ambient textures"], tier="easy", control="params",
    ),
    "valhalla room": PluginKnowledge(category="reverb", kind="effect", role_notes="natural room/hall reverb", tier="easy", control="params"),
    "valhalla delay": PluginKnowledge(category="delay", kind="effect", tier="easy", control="params"),
    "supermassive": PluginKnowledge(category="reverb", kind="effect", role_notes="huge ambient/granular reverb-delay", tier="easy", control="params"),
    "serum": PluginKnowledge(
        category="synth", kind="instrument", role_notes="wavetable synth",
        strengths=["wavetables", "deep mod matrix"],
        use_when=["EDM leads/basses", "sound design"],
        tier="medium", control="state_chunk",
    ),
    "pigments": PluginKnowledge(category="synth", kind="instrument", role_notes="hybrid wavetable/sample/analog synth", tier="medium", control="params"),
    "analog lab": PluginKnowledge(category="synth", kind="instrument", role_notes="Arturia analog-emulation preset browser", tier="medium", control="program_change"),
    "kontakt": PluginKnowledge(
        category="sampler", kind="instrument", role_notes="sampled instruments/libraries via keyswitches",
        avoid_when=["need to pick a library/patch live from outside REAPER"],
        tier="hard", control="template",
    ),
    "addictive drums": PluginKnowledge(
        category="drums", kind="instrument", role_notes="deterministic GM-style note map, easy to play",
        strengths=["fixed, documented note map"], tier="easy", control="params",
    ),
    "archetype": PluginKnowledge(category="amp-sim", kind="effect", role_notes="Neural DSP guitar amp sim", tier="medium", control="program_change"),
}

# REAPER stock plugins, always available — candidates tried in order since
# exact naming across REAPER versions isn't fully grounded without a live
# instance (VERIFY-ON-FIRST-LIVE-RUN); load_plugin already handles a name
# not being found (NotSupportedError), so trying candidates in sequence is
# a safe, honest hedge rather than asserting one name confidently.
STOCK_FALLBACKS: dict[Category, list[str]] = {
    "eq": ["ReaEQ"],
    "dynamics": ["ReaComp"],
    "reverb": ["ReaVerbate", "ReaVerb"],
    "delay": ["ReaDelay"],
    "synth": ["ReaSynth"],
}

# (category, required keyword substrings). A plugin's param names are
# base-name-normalized (trailing band numbers stripped, e.g. "Freq1"->"freq")
# before matching; a category needs >=2 keyword hits to avoid false
# positives on a single generically-named param.
_SIGNATURES: list[tuple[Category, tuple[str, ...]]] = [
    ("dynamics", ("threshold", "ratio", "attack", "release")),
    ("eq", ("freq", "gain", "q")),
    ("reverb", ("decay", "size", "predelay", "mix")),
    ("delay", ("delay", "feedback")),
]


def classify_by_param_names(param_names: list[str]) -> str:
    """Best-effort category guess for a plugin NOT in the curated DB, from
    its param name signature alone. Returns "unknown" if nothing scores
    highly enough to be trustworthy.
    """
    normalized = [normalize_param_name(n) for n in param_names]
    best_category, best_score = "unknown", 1  # require > 1, i.e. >= 2 hits
    for category, keywords in _SIGNATURES:
        score = sum(1 for kw in keywords if any(keyword_matches(n, kw) for n in normalized))
        if score > best_score:
            best_category, best_score = category, score
    return best_category


def lookup(name: str) -> PluginKnowledge | None:
    """Curated-DB lookup by substring match against a plugin's display name."""
    lowered = name.lower()
    for key, info in _CURATED_DB.items():
        if key in lowered:
            return info
    return None


_TIER_RANK = {"easy": 0, "medium": 1, "hard": 2}


@dataclass
class SelectionResult:
    fx_name: str
    reason: str
    tier: Tier
    is_fallback: bool = False


def select_plugin_for_role(category: Category, installed: list[PluginCatalogEntry]) -> SelectionResult:
    """Pick an installed plugin for a musical role — honestly limited to
    what's actually in `installed` (never proposes an uninstalled plugin).
    Prefers the easiest-tier match; falls back to a REAPER stock plugin
    for the category if nothing installed matches.
    """
    candidates: list[tuple[PluginCatalogEntry, PluginKnowledge]] = []
    for entry in installed:
        info = lookup(entry.name)
        if info is not None and info.category == category:
            candidates.append((entry, info))

    if candidates:
        candidates.sort(key=lambda pair: _TIER_RANK.get(pair[1].tier, 99))
        entry, info = candidates[0]
        return SelectionResult(
            fx_name=entry.name,
            reason=f"installed, tier={info.tier}" + (f": {info.role_notes}" if info.role_notes else ""),
            tier=info.tier,
        )

    stock_candidates = STOCK_FALLBACKS.get(category)
    if not stock_candidates:
        raise ValueError(f"No installed plugin or stock fallback known for category {category!r}")
    return SelectionResult(
        fx_name=stock_candidates[0],
        reason="no matching installed plugin found — falling back to REAPER's stock plugin",
        tier="easy",
        is_fallback=True,
    )
