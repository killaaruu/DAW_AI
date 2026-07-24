# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Ф9 de-risking spike (see spike_entry.py).
# Hidden imports below are the KNOWN gotchas confirmed by research before
# writing this (mido's backend selection, uvicorn's loop/protocol dynamic
# imports) — everything else is left alone deliberately so a failure here
# tells us exactly which additional hidden-import music21 itself needs, if
# any.

import os

# SPECPATH is injected by PyInstaller into the spec file's exec namespace —
# the absolute path to the directory containing THIS spec file (desktop/).
_REPO_ROOT = os.path.dirname(SPECPATH)

a = Analysis(
    ["spike_entry.py"],
    # daw_mcp/chat_app are installed as a PEP 660 editable install (a
    # dynamic import-finder .pth, not a plain path entry) — PyInstaller's
    # static analysis can't follow that finder, so point it at the real
    # source tree directly instead.
    pathex=[_REPO_ROOT],
    binaries=[],
    datas=[],
    hiddenimports=[
        "mido.backends.rtmidi",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "reapy.reascript_api",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="daw-mcp-spike",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
