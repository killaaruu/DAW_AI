# -*- mode: python ; coding: utf-8 -*-
# Production PyInstaller spec for the desktop app's backend sidecar.
# Hidden-imports and the pathex workaround are grounded by the Ф9
# de-risking spike (spike.spec/spike_serve.spec) — see the plan doc for why
# each one is needed. Naming (with the target-triple suffix) matches what
# Tauri's `externalBin` sidecar convention expects — see
# desktop/src-tauri/tauri.conf.json's `bundle.externalBin` and
# https://v2.tauri.app/develop/sidecar/.

import os
import platform

# SPECPATH is injected by PyInstaller into the spec file's exec namespace —
# the absolute path to the directory containing THIS spec file (desktop/).
# Must be computed, not hardcoded: a hardcoded dev-machine path (e.g.
# /mnt/c/Users/.../DAW_AI) breaks on every other machine, including every
# CI runner (found live: all 4 GitHub Actions matrix legs failed identically
# with "Unable to find ... when adding binary and data files" on the first
# real release run, since the CI checkout lives at /home/runner/work/... or
# D:\a\... — nothing like this dev environment's path).
_REPO_ROOT = os.path.dirname(SPECPATH)

# platform.machine() reports "AMD64" on Windows, not "x86_64" — without this
# mapping the Windows leg would produce a sidecar named
# daw-mcp-backend-AMD64-pc-windows-msvc, which doesn't match any real Rust
# target triple and so Tauri's sidecar resolution would never find it.
_ARCH = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(
    platform.machine().lower(), platform.machine()
)
_OS_TRIPLE = {
    "Linux": f"{_ARCH}-unknown-linux-gnu",
    "Darwin": f"{_ARCH}-apple-darwin",
    "Windows": f"{_ARCH}-pc-windows-msvc",
}[platform.system()]

a = Analysis(
    ["backend_entry.py"],
    # daw_mcp/chat_app are a PEP 660 editable install (dynamic import
    # finder, not a plain .pth path) — PyInstaller's static analysis can't
    # follow that finder, so point it at the real source tree directly.
    pathex=[_REPO_ROOT],
    binaries=[],
    datas=[(os.path.join(_REPO_ROOT, "chat_app", "frontend"), "chat_app/frontend")],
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
    name=f"daw-mcp-backend-{_OS_TRIPLE}",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
