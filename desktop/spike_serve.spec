# -*- mode: python ; coding: utf-8 -*-
import os

# SPECPATH is injected by PyInstaller into the spec file's exec namespace —
# the absolute path to the directory containing THIS spec file (desktop/).
_REPO_ROOT = os.path.dirname(SPECPATH)

a = Analysis(
    ["spike_serve_entry.py"],
    pathex=[_REPO_ROOT],
    binaries=[],
    datas=[(os.path.join(_REPO_ROOT, "chat_app", "frontend"), "chat_app/frontend")],
    hiddenimports=[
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
    name="daw-mcp-spike-serve",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
