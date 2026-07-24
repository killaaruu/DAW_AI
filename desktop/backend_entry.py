"""Production entry point for the daw-mcp desktop app's backend — frozen by
PyInstaller (see backend.spec) and bundled as a Tauri sidecar
(desktop/src-tauri). Runs the exact same chat_app FastAPI app the browser-
based dev setup uses (`uvicorn chat_app.backend.server:app`); the only
difference is running via `uvicorn.run(app_object, ...)` directly rather
than uvicorn's string-import CLI form, which doesn't survive freezing (see
the Ф9 plan section on the PyInstaller spike).
"""

import os

import uvicorn

from chat_app.backend.server import app

if __name__ == "__main__":
    port = int(os.environ.get("DAW_MCP_DESKTOP_PORT", "8743"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
