---
name: flstudio-dev
description: Develop and validate DAW_AI's FL Studio backend using official local scripting surfaces, MIDI fallback, bounded protocols, offline tests, and opt-in disposable-project QA. Use for FL Studio integration, Piano Roll scripts, MIDI/controller adapters, .flp inspection, support matrices, or related CI/documentation work.
---

# FL Studio development

Treat FL Studio as a secondary, local-first backend. Keep REAPER behavior
unchanged and expose only capabilities verified for the target FL Studio
version. Prefer standard MIDI and official Piano Roll scripting; never use raw
FLP byte hacking or UI automation as the primary protocol.

## Workflow

1. Read `docs/FL_STUDIO_IMPLEMENTATION_PLAN.md` and the relevant GitHub issue.
2. Check the working tree; preserve unrelated changes and use one focused slice.
3. Write a public-seam test first. Keep default tests offline and independent
   from a real FL Studio installation.
4. Implement the smallest capability-bounded change. Use `NotSupportedError`
   with an actionable fallback for unverified operations.
5. Run focused tests, then the full suite with coverage and `git diff --check`.
6. For live tests, use a disposable project, explicit opt-in flags, and record
   FL Studio version/edition/platform. Never claim live success without logs.
7. Update README/internal docs and the support matrix when capability claims
   change.
8. PR body must include checks, limitations, and `Refs #N` or `Closes #N`.

## Capability boundaries

- Verified baseline: standard `.mid` export/import and official Piano Roll
  scripting as a user-selected operation.
- Controller scripting may address transport, channels, playlist, mixer and
  plugin parameters, but each operation needs versioned live evidence.
- Local IPC is unverified until embedded Python transport is tested; compare
  loopback IPC, MIDI/SysEx and file-drop framing before choosing one.
- Do not promise headless render, full project creation, or opaque plugin-state
  snapshots for FL Studio.

## Safety and legal rules

- Never collect Image-Line credentials or distribute FL Studio binaries,
  factory content, demo songs, FL Cloud content, plugins, or sample libraries.
- Never execute arbitrary Python supplied by an agent. Use an allowlisted,
  bounded command schema with operation ids and acknowledgements.
- Keep project/audio/plugin data local by default; external processing requires
  explicit consent and rights-aware handling.
- Use save-copy guidance for mutations and report timeout outcomes as `unknown`,
  never as success.

## Test commands

- Focused: `uv run --project . --extra dev --extra chat pytest tests/test_flstudio.py -q`
- Full: `uv run --project . --extra dev --extra chat pytest tests/ -q --cov=daw_mcp --cov=chat_app --cov-fail-under=90`
- Live tests must be separately gated and must never run in ordinary CI.

## References

- [Official API and licensing references](references/official-api.md)
- [Implementation roadmap](../../../docs/FL_STUDIO_IMPLEMENTATION_PLAN.md)
- [Integration research](../../../docs/RESEARCH_FL_STUDIO_INTEGRATION_2026-07-25.md)
