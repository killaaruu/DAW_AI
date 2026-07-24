"""Ядро D (инвентарь): what plugins REAPER actually has installed/scanned.

Cached to a local JSON file so the agent doesn't re-scan every session
(scanning touches every installed plugin — slow, and wasteful of tokens if
re-triggered per conversation).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass

# `reapy` is imported LAZILY, inside scan_installed_plugins (the only
# function that actually touches it) — importing it eagerly turned out to
# be expensive: reapy's own import attempts a network connection to a
# running REAPER and waits out a real timeout if none is running (confirmed
# ~17s on this machine), and every other function here (save/load/refresh
# the JSON cache) has nothing to do with reapy at all. This mirrors the
# music21 fix in daw_mcp.compose.theory/bassline for the same reason: an
# unrelated tool call (e.g. list_installed_plugins reading the cache)
# shouldn't have to pay a REAPER-connection cost it doesn't need.

# Defensive backstop: EnumInstalledFX's exact "no more entries" signal isn't
# grounded against a live REAPER yet (see scan_installed_plugins docstring),
# so cap the loop rather than risk hanging forever on a wrong assumption.
_MAX_SCAN_INDEX = 20_000


@dataclass
class PluginCatalogEntry:
    fx_ident: str
    name: str


def scan_installed_plugins(max_index: int = _MAX_SCAN_INDEX) -> list[PluginCatalogEntry]:
    """Enumerate every plugin REAPER has scanned, via EnumInstalledFX.

    VERIFY-ON-FIRST-LIVE-RUN: EnumInstalledFX isn't exercised anywhere in
    reapy's own source (unlike the calls used in Phase 1's backend, which
    were grounded against reapy's actual implementation), so both its
    "done" signal and exact return-tuple shape are inferred from the same
    SWIG-binding convention confirmed there (retval, then input args with
    output buffers filled) rather than confirmed live. Hence the hard
    max_index backstop above, regardless of what `retval` turns out to mean.
    """
    from reapy import reascript_api as RPR

    entries: list[PluginCatalogEntry] = []
    for index in range(max_index):
        retval, _index, name, ident = RPR.EnumInstalledFX(index, "", "")
        if not retval:
            break
        entries.append(PluginCatalogEntry(fx_ident=ident, name=name))
    return entries


def save_catalog(entries: list[PluginCatalogEntry], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump([asdict(e) for e in entries], f, indent=2)


def load_catalog(path: str) -> list[PluginCatalogEntry]:
    if not os.path.exists(path):
        return []
    with open(path) as f:
        data = json.load(f)
    return [PluginCatalogEntry(**d) for d in data]


def refresh_catalog(path: str) -> list[PluginCatalogEntry]:
    """Scan REAPER's installed plugins and persist the result to `path`."""
    entries = scan_installed_plugins()
    save_catalog(entries, path)
    return entries
