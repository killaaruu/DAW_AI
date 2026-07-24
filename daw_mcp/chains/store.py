"""Ядро C: the plugin/FX-chain state-chunk snapshot store — the universal
"preset" primitive for plugins whose real content (a loaded Kontakt
library, a dialed-in Serum patch, an Arturia preset selection) lives in an
opaque state blob that the VST preset API can't reach at all (see the
plan's vendor research: preset APIs only cover plugins that model content
as VST "programs" — Kontakt/Serum/Arturia don't).

A snapshot is captured/restored via REAPER's `vst_chunk`/`clap_chunk`
NamedConfigParm — exactly what REAPER itself writes into a project's
`<FXCHAIN>` block on save. Restoring is only ever attempted into a matching
plugin identity + platform (see can_restore) — never blindly.

Composability note: once a snapshot is restored, Ядро B's semantic param
tools (set_plugin_param_target, ...) work on it exactly as they would on
any freshly-loaded instance — no separate "overlay" mechanism is needed,
restoring a chunk and semantically tweaking a param are already orthogonal.
"""

from __future__ import annotations

import json
import os
import platform as _platform_module
from dataclasses import asdict, dataclass, field


def current_platform() -> str:
    return {"windows": "win", "linux": "linux", "darwin": "darwin"}.get(
        _platform_module.system().lower(), _platform_module.system().lower()
    )


def _plugin_identity(fx_ident: str) -> str:
    """The stable, instance-independent portion of an fx_ident — everything
    before the '<' numeric-suffix separator (see the plan's vendor research
    on REAPER's fx_ident format: e.g. "reacomp.dll<1919247213"). The suffix
    is per-instance/session and won't match a freshly inserted plugin, so
    identity comparisons must ignore it.
    """
    return fx_ident.split("<")[0]


@dataclass
class FxSnapshot:
    fx_ident: str  # the exact instance this was captured from (for provenance)
    fx_name: str
    chunk_key: str  # "vst_chunk" | "clap_chunk" — which NamedConfigParm key this came from
    chunk_b64: str  # the opaque state blob, exactly as REAPER reports it
    platform: str  # "win" | "linux" | "darwin" — restoring cross-platform isn't guaranteed


@dataclass
class ChainSnapshot:
    name: str
    fx_snapshots: list[FxSnapshot] = field(default_factory=list)


def can_restore(snapshot: FxSnapshot, target_fx_ident: str, target_platform: str) -> tuple[bool, str]:
    """Whether it's safe to restore `snapshot` onto a plugin instance
    identified by `target_fx_ident`, on `target_platform`. Per the plan:
    always pair chunk + plugin identity + platform — never restore blindly.
    Returns (ok, reason) — reason is empty when ok.
    """
    if snapshot.platform != target_platform:
        return False, f"snapshot was captured on {snapshot.platform!r}, target is {target_platform!r}"
    if _plugin_identity(snapshot.fx_ident) != _plugin_identity(target_fx_ident):
        return False, (
            f"snapshot was captured from {_plugin_identity(snapshot.fx_ident)!r}, "
            f"target FX is {_plugin_identity(target_fx_ident)!r} — different plugin"
        )
    return True, ""


def load_all_chains(store_path: str) -> dict[str, ChainSnapshot]:
    if not os.path.exists(store_path):
        return {}
    with open(store_path) as f:
        data = json.load(f)
    return {
        name: ChainSnapshot(
            name=entry["name"],
            fx_snapshots=[FxSnapshot(**fx) for fx in entry["fx_snapshots"]],
        )
        for name, entry in data.items()
    }


def load_chain(name: str, store_path: str) -> ChainSnapshot | None:
    return load_all_chains(store_path).get(name)


def _write_all_chains(chains: dict[str, ChainSnapshot], store_path: str) -> None:
    # asdict() already recurses into dataclasses nested inside lists
    # (fx_snapshots: list[FxSnapshot]), so this needs no manual rebuild.
    serializable = {chain_name: asdict(c) for chain_name, c in chains.items()}
    os.makedirs(os.path.dirname(store_path) or ".", exist_ok=True)
    with open(store_path, "w") as f:
        json.dump(serializable, f, indent=2)


def save_chain(chain: ChainSnapshot, store_path: str) -> None:
    chains = load_all_chains(store_path)
    chains[chain.name] = chain
    _write_all_chains(chains, store_path)


def delete_chain(name: str, store_path: str) -> bool:
    chains = load_all_chains(store_path)
    if name not in chains:
        return False
    del chains[name]
    _write_all_chains(chains, store_path)
    return True
