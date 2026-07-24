---
name: daw-mcp-dev
description: Use when developing daw-mcp itself — running its test suite, starting the chat app, registering/re-registering the MCP server with an agent, or diagnosing a slow/failed server connection under WSL. Not for using the DAW tools (mcp__daw__*) to make music — only for working ON this repo's code.
---

# daw-mcp development

Repo: `/mnt/c/Users/k1lla/Desktop/DAW_AI`. Full architecture/plan:
`/home/k1lla/.claude/plans/logical-crunching-minsky.md` (read this first for
any non-trivial change — it has the "found during implementation" bug notes
and VERIFY-ON-FIRST-LIVE-RUN list of assumptions not yet checked against a
live REAPER).

## Where the venv lives — always use this Python, never `python3` directly

This project's venv lives at `~/.venvs/daw-mcp` (native Linux filesystem),
**not** inside the repo, even though the repo itself sits on `/mnt/c` (WSL's
9p/drvfs-mounted Windows drive). Confirmed directly: importing `daw_mcp` with
the venv on `/mnt/c` takes 74-83s; on native storage, ~4.5s — an 18x gap that
was large enough to make `claude mcp list` mark the server "Failed to
connect" even when it wasn't broken, just still importing. See README.md's
"Performance" section for the full writeup if this ever needs re-diagnosing
(e.g. after a fresh clone with no venv yet, or on a different machine).

Always invoke via the full venv path:

```bash
~/.venvs/daw-mcp/bin/python -m pytest ...
~/.venvs/daw-mcp/bin/python -m daw_mcp.server
~/.venvs/daw-mcp/bin/uvicorn chat_app.backend.server:app --reload
```

If `~/.venvs/daw-mcp` doesn't exist yet, create it and install per README.md
step 1 (`virtualenv ~/.venvs/daw-mcp && ~/.venvs/daw-mcp/bin/pip install -e
".[dev,chat]"` from inside the repo — editable install keeps source on
`/mnt/c`, only the installed *dependencies* need to be on fast storage).

## Running tests

```bash
~/.venvs/daw-mcp/bin/python -m pytest tests/ -q
# with coverage (CI enforces --cov-fail-under=90):
~/.venvs/daw-mcp/bin/python -m pytest tests/ -q --cov=daw_mcp --cov=chat_app --cov-report=term-missing
```

Everything runs fully offline — no REAPER, no `ANTHROPIC_API_KEY` needed.
The whole suite is built on the same principle throughout: fake the
boundary (a `FakeProject`/`FakeTrack` for reapy, a `FakeRunner` for the
Anthropic Tool Runner, a `FakeAgent` for the chat WebSocket, a `FakeBackend`
for server.py's DSL wrappers) and test our own glue against it — never spin
up the real external system in a test. Follow that pattern for new tests;
don't add a real REAPER/API dependency to the test suite.

Known-acceptable coverage gaps (don't chase these): `daw_mcp/server.py`'s
`main()`/`__main__` guard, and `chat_app/backend/agent.py`'s
`__aenter__`/`__aexit__` (the real MCP subprocess spawn) — both require a
live external process to exercise meaningfully.

## Registering the server with an agent

```bash
claude mcp add daw -- ~/.venvs/daw-mcp/bin/python -m daw_mcp.server
```

After any change to `daw_mcp/server.py`'s tool signatures/docstrings, the
agent needs to reconnect to see them — `claude mcp list` should show `daw`
as connected; if it hangs or shows "Failed to connect", check the venv
location above before assuming the server code itself is broken. If
`claude mcp remove daw` ever hangs, edit `~/.claude.json` directly to drop
the `daw` entry rather than waiting it out (seen before on this machine).

To test a specific tool profile: `DAW_MCP_PROFILE=core,compose claude mcp
add daw --env DAW_MCP_PROFILE=core,compose -- ~/.venvs/daw-mcp/bin/python -m
daw_mcp.server` (see `tests/test_server_profiles.py` for what each profile
includes).

## Checking live REAPER connectivity

`mcp__daw__ping` confirms the server itself is reachable, but not REAPER.
Any track-touching tool (e.g. `mcp__daw__create_project`) will now raise a
clear `BackendNotConnectedError` telling you to start REAPER and run
`reapy.configure_reaper()` once inside it, if REAPER isn't running or the
distant API isn't enabled — this replaced an earlier confusing raw
`AttributeError` (see the plan doc's Ф1 section for the full story). If you
hit that error while developing, that's REAPER not being open — not
necessarily a code bug.

## The first time REAPER is actually available: run the live smoke test

Every test in `tests/` (other than this one) runs against mocked reapy
objects — no REAPER involved — which is exactly why several raw ReaScript
calls in `backend.py` are commented `VERIFY-ON-FIRST-LIVE-RUN`: real
assumptions about REAPER's own API that only a live instance can confirm.
`tests/test_live_reaper.py` exercises every one of them in a single run —
tempo/odd time signatures, note read/write, articulation CC/Program-Change
events, EQ + semantic param binary search, the plugin catalog scan
(`EnumInstalledFX`), and rendering (action ID + `RENDER_FORMAT` fourCC
trick) — using only REAPER's bundled ReaEQ, no purchased plugin required:

```bash
DAW_MCP_LIVE=1 ~/.venvs/daw-mcp/bin/python -m pytest tests/test_live_reaper.py -v -s
```

Run it against a **scratch/throwaway REAPER project** — it adds tracks and
notes and changes tempo/time signature, and does not undo any of it
afterward (see the file's module docstring for why). Set
`DAW_MCP_LIVE_PLUGIN=<a plugin you own>` (e.g. `Serum`) to also check
state-chunk snapshot/restore and semantic param resolution against a real
VST — REAPER's own stock FX aren't VST/CLAP and may not expose the
`vst_chunk` those two specific checks need.

This file is skipped by default (including in CI) via a module-level
`pytest.mark.skipif` gated on `DAW_MCP_LIVE` — normal `pytest tests/` runs
never import reapy because of it, so it doesn't slow down the everyday
dev loop. Once it passes, delete the `VERIFY-ON-FIRST-LIVE-RUN` comments
it covers, in both `backend.py` and the plan doc — they're confirmed.

## Starting the chat app

```bash
~/.venvs/daw-mcp/bin/pip install -e ".[chat]"   # once
export ANTHROPIC_API_KEY=...   # or `ant auth login`
~/.venvs/daw-mcp/bin/uvicorn chat_app.backend.server:app --reload
```

Open `http://localhost:8000`. `chat_app/backend/agent.py`'s `DawProducerAgent`
spawns `daw_mcp.server` as its own MCP subprocess (via `DAW_MCP_PYTHON` env
var, defaulting to `~/.venvs/daw-mcp/bin/python`) — same venv rule applies.

## UI/design work on the chat app frontend

Load the `frontend-design` skill and use Apple-design sensibilities
(reference: `emilkowalski/skills` apple-design SKILL.md) — this was an
explicit, standing user preference for this project, not a one-off. Verify
visually with a real Playwright screenshot pass (light *and* dark theme)
before calling a design change done — don't just read the HTML/CSS and
assume it looks right.

## Before committing

Run the full test suite + coverage gate locally (see above) — CI
(`.github/workflows/tests.yml`) will fail the build below 90% coverage.
Update the plan doc (`logical-crunching-minsky.md`) with any new
"found during implementation" bug or VERIFY-ON-FIRST-LIVE-RUN item before
considering a phase done.
