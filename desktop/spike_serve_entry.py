"""Stage 2 of the Ф9 de-risking spike: actually START the frozen FastAPI
server (not just import it) and confirm it serves a request — closes the
loop the import-only spike_entry.py check left open (uvicorn's own
internal loop/protocol selection only fully exercises at serve time, not
import time).
"""

import threading
import time
import urllib.request

import uvicorn

from chat_app.backend.server import app


def main() -> int:
    config = uvicorn.Config(app, host="127.0.0.1", port=8931, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen("http://127.0.0.1:8931/", timeout=0.5) as resp:
                    print(f"SPIKE OK: server responded, status={resp.status}")
                    break
            except Exception:
                time.sleep(0.2)
        else:
            print("SPIKE FAIL: server never became reachable")
            return 1

        ok = True
        try:
            with urllib.request.urlopen("http://127.0.0.1:8931/api/status", timeout=2) as resp:
                import json

                body = json.loads(resp.read())
                assert body["connected"] is False  # no REAPER here — confirms
                # BackendNotConnectedError's exception-class import/handling
                # survives freezing, not just the happy path.
                print(f"SPIKE OK: /api/status handled BackendNotConnectedError correctly: {body}")
        except Exception as exc:  # noqa: BLE001
            print(f"SPIKE FAIL (/api/status): {exc!r}")
            ok = False

        # Not testing /ws here: connecting immediately spawns a real
        # DawProducerAgent (an MCP subprocess + Anthropic client) — that's
        # chat_app's agent-loop logic, already covered by mocked tests
        # (test_chat_agent.py), not a PyInstaller-freezing concern this
        # spike needs to answer.
        return 0 if ok else 1
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
