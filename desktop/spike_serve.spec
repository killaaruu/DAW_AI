# -*- mode: python ; coding: utf-8 -*-
a = Analysis(
    ["spike_serve_entry.py"],
    pathex=["/mnt/c/Users/k1lla/Desktop/DAW_AI"],
    binaries=[],
    datas=[("/mnt/c/Users/k1lla/Desktop/DAW_AI/chat_app/frontend", "chat_app/frontend")],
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
