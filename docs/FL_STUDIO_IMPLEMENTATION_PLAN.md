# DAW_AI development roadmap: FL Studio backend

Status: implementation in progress
Target branch: dev
Parent epic: #5
Checked: 2026-07-25

## Product decision

FL Studio is a secondary, local-first backend. The first shippable path is standard MIDI export/import plus an official Piano Roll script adapter. Controller scripting and local IPC follow only after capability and live-safety tests. REAPER remains the primary backend and keeps features that FL Studio cannot safely provide.

## Delivery order

1. Contract: #11
   - Capability discovery, target identity, preview/apply result protocol, unsupported and unknown outcomes.
2. Offline composition: #12, #13
   - Deterministic MIDI fallback and bounded versioned Piano Roll command schema.
3. User-facing Piano Roll adapter: #14
   - Preview and explicit-consent script installation are implemented; live target confirmation and backup/new-copy QA remain.
4. Read-only live surface: #15
   - Controller script health, project-load/refresh status and current-target diagnostics.
5. Transport decision and bridge: #16, then #17
   - Compare IPC/MIDI/SysEx/file-drop, implement one bounded protocol, then add allowlisted mutations.
6. Plugin controls: #18
   - Only verified parameter access with per-plugin adapters; no opaque state parity.
7. QA and support matrix: #19
   - Offline fakes first; opt-in Windows live tests against a disposable project (see `docs/FL_STUDIO_LIVE_QA.md`).
8. CI and repository workflow: #20, #21
   - CI on main/dev, coverage gate, diff/docs checks, issue/PR templates, least privilege.
9. Documentation and release gate: #22, #24
   - README/internal docs, legal boundaries, consent/privacy, trial/academic and third-party content constraints.
10. Cross-cutting test coverage: #23
   - Keep the default suite offline and add failure-mode coverage for all adapters.

## Dependency graph

```text
#11 contract
  -> #12 MIDI fallback
  -> #13 Piano Roll schema -> #14 Piano Roll adapter
  -> #15 controller health -> #16 transport decision -> #17 bounded mutations -> #18 plugin adapters
#11 + #12 + #13 + #14 + #15 + #16 + #17
  -> #19 live QA/support matrix
#12/#13/#14/#15/#16/#17 + #19
  -> #23 coverage completion
#20/#21/#22/#24 run alongside implementation and gate release
```

## CI target

- Pull requests to `main` and `dev`.
- Pushes to `main` and `dev`.
- Python 3.10, 3.11, 3.12 matrix unless dependency compatibility requires a narrower supported set.
- Install the editable project with `[dev,chat]`.
- Run the full offline pytest suite with coverage for `daw_mcp` and `chat_app`; enforce the existing 90% threshold.
- Run `git diff --check`.
- Run documentation/link/required-file checks that do not need network access.
- Do not start REAPER, FL Studio, a model endpoint, or any private service in normal CI.
- Live REAPER/FL Studio tests remain explicit opt-in jobs, never required for ordinary PRs.
- Use read-only permissions by default; release signing remains isolated in the existing release workflow.

## GitHub PR convention

Every implementation PR must contain:

- Summary, scope and risk.
- Issue links and dependency notes.
- Exact checks run and their results.
- Live-test evidence or an explicit statement that live tests were not run.
- `Refs #N` for partial work.
- `Closes #N` only for issues actually completed by that PR.

GitHub's native closing keywords close linked issues when the PR is merged into the default branch. We do not need a bot that mutates issue state. The final integration PR should use `Closes #5` after all child work is complete.

## Safety and legal gate

- Never bundle, patch, crack, rehost or provide FL Studio as a service.
- Never collect Image-Line credentials or distribute factory/demo/FL Cloud content.
- Keep project/audio/plugin data local by default and require explicit consent for external model processing.
- Keep arbitrary Python out of the model command surface; use a small allowlist and bounded payloads.
- Use copies/disposable projects for destructive tests.
- Recheck Image-Line Terms of Use and obtain written clarification before commercial distribution of a companion adapter.

## References

- Research: docs/RESEARCH_FL_STUDIO_INTEGRATION_2026-07-25.md
- Transport ADR: docs/FL_STUDIO_TRANSPORT_ADR.md
- Product spec: docs/REAPER_FIRST_PRODUCT_SPEC.md
- Release audit: docs/RELEASE_AND_DESIGN_AUDIT.md
- Image-Line MIDI scripting: https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/midi_scripting.htm
- Image-Line Piano Roll scripting: https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm
- Image-Line Terms of Use: https://www.image-line.com/image-line-software-eula/
