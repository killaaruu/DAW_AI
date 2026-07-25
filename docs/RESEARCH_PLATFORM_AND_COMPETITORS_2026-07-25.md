# DAW_AI: competitor and platform research

Checked: 2026-07-25

This is product and engineering research, not legal advice. Before a public
release, confirm the final flows with counsel in the target jurisdictions.

## Executive decisions

1. DAW_AI should be a local-first control layer for REAPER, not a replacement
   for the DAW. The primary surface is a wide session workspace with an AI
   command layer, explicit previews, approvals, undo, and version history.
2. Spotify and YouTube can be supported as reference/metadata integrations.
   They must not be treated as sources from which DAW_AI downloads, extracts,
   caches, analyzes, mixes, or trains on protected audio.
3. No official public Yandex Music developer API for this use case was
   verified during this pass. Do not build against unofficial endpoints or
   scraping. Use deep links/manual user-owned files unless Yandex grants an
   official integration.
4. The first AI generation surface should operate on user-owned local audio,
   MIDI, project state, and explicit uploads. Sending project/audio data to a
   remote model must be an explicit, reversible user action.

## Competitor workflow findings

### Ableton Live

- Session View is non-linear: clips are launched in columns/scenes for
  improvisation, looping, and performance.
- Arrangement View is a linear timeline for structure and final song form.
- The Browser is a persistent discovery surface for devices, samples and
  content; Clip View and Device View expose detailed editing without leaving
  the set.
- Strong pattern for DAW_AI: separate idea exploration from commitment to
  timeline, while keeping a stable context bar and fast auditioning.

Sources:

- https://www.ableton.com/en/live-manual/12/session-view/
- https://www.ableton.com/en/live-manual/12/arrangement-view/
- https://www.ableton.com/en/live-manual/12/live-concepts/
- https://www.ableton.com/en/live/all-new-features/

### Bitwig Studio

- Projects are built from clips that can be refined, arranged, and triggered.
- Clip Launcher and Arranger support both non-linear sketching and linear
  production.
- Device/inspector context is unusually important: modulation and parameters
  are presented close to the selected device or track.
- Strong pattern for DAW_AI: contextual assistant actions should attach to a
  selected track, clip, device, or modulation source rather than float as a
  generic chatbot.

Sources:

- https://www.bitwig.com/userguide/latest/bitwig_studio_concepts/
- https://www.bitwig.com/userguide/latest/the_unified_modulation_system/
- https://www.bitwig.com/userguide/latest/modulator/

### Logic Pro

- Logic combines a traditional arrangement/mixer workflow with Live Loops,
  which organizes musical phrases in a grid for non-linear experimentation.
- Apple positions AI/session-player features as collaborators that suggest or
  perform parts while the user remains the producer.
- Strong pattern for DAW_AI: AI output should be an editable musical object
  (MIDI, stem, track, section, suggestion), not only a prose response.

Sources:

- https://www.apple.com/logic-pro/
- https://support.apple.com/en-ie/102113

### Soundverse

- Combines conversational generation, stems, mastering, remix/extend, and a
  browser arrangement studio.
- Its important product promise is not only generation; it is moving from a
  prompt to editable stems and an arrangement that can be exported to a DAW.
- Strong pattern for DAW_AI: every AI response should expose an artifact,
  provenance, editable parameters, and an export/apply action.

Sources:

- https://www.soundverse.ai/features
- https://open.soundverse.ai/text-to-music
- https://www.soundverse.ai/product

### AIVA and Suno

- AIVA emphasizes fast style-based composition and generated pieces.
- Suno's terms distinguish rights and restrictions by plan and submission;
  generated content and uploaded material remain subject to the service's
  terms and rights rules.
- Strong pattern for DAW_AI: display provenance and rights status on every
  generated/imported artifact; never imply that a generated result is safe to
  release without checking the provider plan and the user's inputs.

Sources:

- https://www.aiva.ai/blog/aiva-ai-composer-overview
- https://suno.com/terms/
- https://help.suno.com/en/articles/9601665

### Moises, iZotope Assistants, and sonible

- Moises keeps the user in a large timeline-oriented workspace while making
  stem separation, BPM/key detection, setlists, and a DAW plugin available as
  focused tools. Its strongest pattern is progressive disclosure: isolate a
  source first, then practice, arrange, or export it.
- iZotope's Neutron/Ozone Assistants analyze the incoming signal and propose a
  processing chain, but expose the suggested modules and controls for review.
  This is a better model for DAW_AI than a hidden autonomous edit: show what
  changed, let the user audition it, and allow per-module disable/revert.
- sonible's smart:EQ uses AI-assisted filtering while retaining manual
  controls. This reinforces a product rule for DAW_AI: AI should propose
  targets and parameter changes, not remove direct control from the producer.

Sources:

- https://moises.ai/features/
- https://moises.ai/products/moises-desktop-app/
- https://www.izotope.com/en/products/neutron/features/mix-assistant
- https://downloads.izotope.com/docs/ozone8/master-assistant/index.html
- https://www.sonible.com/smarteq4/

### Design implications from the research

- The first screen should show a real musical context (timeline, selected
  track, signal or arrangement), not a blank chatbot.
- Prompting is only the entry point. Every answer should become a reviewable
  object: MIDI, clip, stem, FX-chain proposal, automation, render, or note.
- AI actions need a three-step interaction: Preview → Apply → Undo/Version.
- The assistant should be able to follow selection context across the
  workspace, while remaining visually secondary to the audio/timeline.
- Browsers/libraries need fast audition, metadata, tags, local-vs-remote
  provenance, and rights status—not just a file list.
- Settings and diagnostics are product surfaces: provider, privacy, local vs
  remote processing, API key status, REAPER connection, and data deletion must
  be visible and testable.

Additional source:

- https://developer.apple.com/articles/moises/

## Proposed DAW_AI information architecture

### 1. Home / Launchpad

Recent sessions, templates, quick-start prompts, local REAPER status, model
privacy mode, and recovery of the last session.

### 2. Session Workspace

The primary wide desktop surface: conversation, current project context,
pending actions, generated artifacts, and an explicit Apply/Preview/Undo path.

### 3. Arrangement

Timeline, tracks, clips, markers, transport, loop/selection context, and
AI-applied change summaries.

### 4. Track / Device Inspector

Selected track, FX chain, semantic controls, parameter targets, plugin state,
articulation map, and snapshot/restore actions.

### 5. Library

Local samples, MIDI patterns, presets, plugin catalog, saved prompts,
snapshots, generated artifacts, and provenance/rights metadata.

### 6. Versions / Review

A/B versions, diff summary, confidence, changed tracks/parameters, preview,
revert, and restore.

### 7. Integrations

REAPER connection, model providers, Spotify reference mode, YouTube reference
mode, Yandex deep-link mode, permissions, data retention, and disconnect/delete
controls.

### 8. Settings / Diagnostics

Audio/MIDI devices, paths, hotkeys, theme, reduced motion/transparency,
logs, health checks, privacy mode, export diagnostics, and support bundle.

## REAPER integration boundary

The current repository already exposes a compact MCP DSL around REAPER:

- project/tempo/time signature;
- transport;
- tracks and plugins;
- MIDI notes and articulations;
- semantic plugin parameters;
- plugin catalog and role suggestions;
- plugin/chain snapshots;
- composition helpers and rendering.

Important limitations to surface in the product UI:

- REAPER's distant API must be enabled and REAPER must be running;
- the current project is the target of project-mutating calls;
- live smoke tests must use a disposable project;
- channel-per-note articulation is not implemented;
- plugin snapshot fidelity depends on the plugin exposing the required state
  chunk and matching the original plugin identity/platform;
- the live model endpoint has not yet been verified in this environment.

The installed machine state was checked without mutating REAPER:

- REAPER executable: `C:\Program Files\REAPER (x64)\REAPER.exe`;
- detected version: `7.41`;
- process is running;
- `daw-mcp` responds to `ping` and all four profiles (`core`, `compose`,
  `plugins`, `chains`) are registered.

The actual live smoke suite is intentionally not run yet because it writes
tracks, MIDI, tempo/time-signature state, FX, and a render into the currently
open REAPER project. It must run only after a disposable project is open and
the reapy distant API is enabled. This is a safety boundary, not a missing
installation.

Official REAPER/reapy references:

- https://www.reaper.fm/sdk/reascript/reascript.php
- https://www.reaper.fm/sdk/reascript/reascripthelp.html
- https://python-reapy.readthedocs.io/
- https://reapy.readthedocs.io/en/latest/reapy.config.html

## Platform integration research

### Spotify

Verified capabilities:

- OAuth Authorization Code flow with an exact registered redirect URI and
  explicit scopes.
- Web API metadata/resources such as artists, albums, tracks, playlists,
  current user data, and playlist metadata.
- Official playback surfaces exist, but streaming restrictions apply and
  Premium is required for music streaming through the platform.

Not verified as permitted for DAW_AI:

- downloading or extracting full audio;
- sending Spotify audio to an AI model for analysis;
- mixing Spotify content with local or generated audio;
- using Spotify content to train or feed an ML/AI model.

Material restrictions:

- no stream ripping/download facilitation;
- show attribution, relevant metadata/cover art, and a link back to Spotify;
- provide disconnect and deletion controls;
- do not build a substitute for Spotify or aggregate Spotify content into a
  competing catalog;
- do not analyze Spotify content or use it to train an AI model;
- do not mix or overlap Spotify content with other audio.

Recommendation: **ship later as reference metadata and deep-link support**.
For v1, allow a user to paste a Spotify URL, resolve permitted metadata, show
the Spotify attribution/link, and let the user separately provide a local,
rights-cleared reference file for DAW_AI analysis.

Primary sources:

- https://developer.spotify.com/policy
- https://developer.spotify.com/documentation/web-api/tutorials/code-flow
- https://developer.spotify.com/documentation/web-api/concepts/spotify-uris-ids
- https://developer.spotify.com/documentation/web-api/reference/get-audio-analysis

### YouTube

Verified capabilities:

- Data API search and metadata with API credentials.
- Official embedded playback and user-authorized actions where supported.
- OAuth scopes should be minimal, purpose-specific, and revocable.

Material restrictions:

- do not download, import, backup, cache, or store audiovisual copies without
  prior written approval;
- do not provide offline playback or background-player playback;
- do not separate, isolate, or modify the audio/video components;
- preserve the official player, links, metadata, and attribution/branding;
- obtain explicit user action for YouTube actions;
- provide a privacy policy, YouTube terms link, Google privacy link, and
  disconnect/revocation flow;
- do not scrape undocumented services.

Recommendation: **ship later as search + official embedded reference player**.
Do not use YouTube as an audio-reference ingestion pipeline. If a user wants
analysis, require a separate local file for which they have rights.

Primary sources:

- https://developers.google.com/youtube/terms/developer-policies
- https://developers.google.com/youtube/terms/developer-policies-guide
- https://developers.google.com/youtube/terms/api-services-terms-of-service

### Yandex Music

Verified:

- Official Yandex Music terms and software license govern use of the service.
- The terms cover service content, user content, the desktop/mobile software,
  and restrictions on use of the service and materials.
- The official Yandex developer materials found in this pass document other
  APIs (for example Yandex Disk), not a public Yandex Music playback/metadata
  API for DAW integration.

Not verified:

- an official public OAuth/API contract for Yandex Music catalog access;
- an official SDK for playback or audio analysis inside DAW_AI;
- rights to download, cache, extract, or transform catalog audio.

Recommendation: **reject unofficial API/scraping for v1**. Ship a safe
deep-link/manual reference mode only. Revisit if Yandex provides a written
partner API and explicit rights for the desired workflow.

Primary sources:

- https://yandex.ru/legal/music_termsofuse/ru
- https://yandex.ru/legal/music_mobile_agreement/en/
- https://yandex.ru/support/music/ru/
- https://yandex.ru/legal/disk_api/ru/ (example of an official Yandex API
  contract; not a Yandex Music API)

## Implementation order

1. Finish local REAPER health/connection states and run the disposable live
   smoke test.
2. Build the local-first Session Workspace and Review/Apply flow.
3. Add model-provider settings with local Ollama/LM Studio first, then a
   remote OpenAI-compatible endpoint with explicit data-egress disclosure.
4. Add local Library, plugin catalog, snapshots, and provenance metadata.
5. Add Spotify metadata/deep links and YouTube official search/embed only
   after privacy/terms screens exist.
6. Defer Yandex Music API integration until an official contract exists.
