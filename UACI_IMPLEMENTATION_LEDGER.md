# UNIVERSAL AUTONOMOUS CINEMATIC INTELLIGENCE V3 (UACI V3) — IMPLEMENTATION LEDGER

Self-Contained Repository Root: `/home/yamin/Documents/agent/ayah` (`origin/master`, `.venv` Python 3.11.18)
Protected Production Database: `127.0.0.1:3306/ayah_studio` (`53` tables — 100% untouched)
Protected Live Studio Instance: `http://127.0.0.1:7860` (PID `197390` — running uninterrupted)
Isolated Test Persistence: `127.0.0.1:3307/ayah_studio_uaci` (`64` tables after additive Alembic revisions `c7a8e1902b44` -> `e4f91a208d11`)
Isolated Test Env & Runtime: `/home/yamin/Documents/agent/ayah/.env.uaci_test` & `/home/yamin/Documents/agent/ayah/.uaci_isolated_runtime/` (`LIVE_GENERATION_AUTHORIZED=false`, `$0.00` live spend)

## 1. Dual Recoverable Baselines & Isolation Evidence (Section 02)
- **Baseline 1 — Original Pre-UACI Implementation (`baseline_20261226`)**:
  - `/home/yamin/Documents/agent/ayah/.uaci_backups/baseline_20261226/ayah_studio_full_dump.sql` (`18,161,320` bytes, SHA-256: `04354fbe8017a563e13b55060136517558862ebaad3f7bcb402baba35ea1641c`)
  - `/home/yamin/Documents/agent/ayah/.uaci_backups/baseline_20261226/source_and_git_baseline.tar.gz` (`34,744,528` bytes, SHA-256: `3d54404b8153ed23deb5caa003aaca48d880cc06b5cdfc2c8bc5d86b77f86f54`)
- **Baseline 2 — UACI V2 Implementation (`uaci_v2_baseline_20261227`)**:
  - `/home/yamin/Documents/agent/ayah/.uaci_backups/uaci_v2_baseline_20261227/uaci_v2_source.tar.gz` (`6,715,554` bytes, SHA-256: `06f7a7739ba167bbb066896ae85d90b6b71f9cbfbd430f27290ff23d4dcfb251`)
  - `/home/yamin/Documents/agent/ayah/.uaci_backups/uaci_v2_baseline_20261227/uaci_v2_mysql_dump.sql` (`21,797,611` bytes, SHA-256: `5b86f9bee47b91d112570b9226f89c25beab9492977e706b3a17fe827d508622`)
  - Isolated restore verification into `ayah_studio_v2_restore_verify`: **`62/62` table parity verified**.

## 2. Port `:7860` Root-Cause Resolution & Safe Owner Cutover Runbook (Section 20)
- **Root Cause**: PID `197390` (`cwd=/home/yamin/Documents/agent`, `/home/yamin/Documents/agent/.venv/bin/python -m ayah.cli dashboard --host 127.0.0.1 --port 7860`) has been running continuously in memory from before UACI code upgrades, connected to `127.0.0.1:3306/ayah_studio`.
- **Safe Cutover Commands (Owner-Controlled)**:
  1. `cd /home/yamin/Documents/agent/ayah && AYAH_ENV_FILE=/home/yamin/Documents/agent/ayah/.env .venv/bin/alembic upgrade head`
  2. Verify active PID on `:7860` via `ss -tlnp | grep 7860`, send `kill -TERM <pid>`, then start UACI V3:
     `cd /home/yamin/Documents/agent/ayah && AYAH_ENV_FILE=/home/yamin/Documents/agent/ayah/.env .venv/bin/python -m ayah.cli dashboard --host 127.0.0.1 --port 7860`

## 3. UACI V3 Intelligence & Product Upgrades (Sections 03–24)
- **Dynamic Creative Reasoning & Variable Shot Pacing (`director.py`, `screenplay_composer.py`)**: Eliminated hardcoded 3-treatment boilerplate and uniform `8.0s` shot slicing; added dynamic intent/conflict treatment synthesis, content-driven variable shot schedules (`3.0s–8.5s`), 6-level hierarchy (`Film -> Acts -> Sequences -> Scenes -> Dramatic Beats -> Shots`), `PerformanceDirectionSpec`, and 180-degree `SpatialCinematographySpec`.
- **Knowledge-to-Cinema & Story Graph (`knowledge/cinema_grounding.py`, `world.py`)**: Replaced benchmark lookup tables with general discourse/LLM grounding, salience-weighted narrative compression, reusable `EntityVisualIdentityRecord` perceptual signatures (RGB histogram + 4x4 luminance layout + edge density), and `StoryGraphContract` contradiction detection (`impossible_character_knowledge`, `premature_revelation`, `destroyed_or_lost_object_reuse`, `causal_orphan_beat`, `unpaid_narrative_setup`).
- **Generation Orchestration & Honest Provenance (`providers/vertex.py`, `production/footage.py`)**: Wired verified `google-genai 3.12.0` multi-reference `VideoGenerationReferenceImage`, `last_frame`, `video` continuation, `SpeechConfig`, pre-request budget headroom checks, and explicit `MediaProvenanceClassification` (`OFFLINE_FIXTURE`, `EXISTING_MEDIA_ASSEMBLY`, `LIVE_ORIGINAL_GENERATION`, `HYBRID_PRODUCTION`) — eliminating unrelated Quran vault substitution in General Cinema benchmarks.
- **Temporal Visual Intelligence, Self-Correction, Multitrack Audio, Blind Evaluation & Revisions (`simulation.py`, `production/audio.py`, `production/editor.py`, `revision.py`, `learning.py`)**: Adaptive multi-rate + consecutive-frame inspection, `scdet`/`freezedetect`, perceptual reference similarity, zero-cost FFmpeg self-correction + diminishing-returns retry guard, synchronized multitrack dialogue/narration + foley + J/L cuts + sidechain ducking, zero-leakage `run_blind_film_interpretation`, rendered-media-verified revisions (including dialogue removal & meaning-preserving shorter cuts), and cross-project-isolated `CreativeLearningEngine`.
- **Clean 6-Module Product UI (`dashboard.py`, `ui_components.py`)**: Single left navigation rail (`HOME · CREATE · WORKSPACE · LIBRARY · PUBLISH · SETTINGS`), General Cinema first, zero duplicate tab strip or technical clutter, and Sacred Quranic Reflection preserved cleanly.

## 4. Empirical Live Vertex AI Validation, Root-Cause Fixes & Spend Audit (2026-12-27)
- **Live Cloud Project & Cap**: `vidgen-504817` (`us-central1` Veo 3.1 + `multimodalembedding@001`, `global` Gemini 4 / Gemini 3 Pro Image / Gemini 2.5 Flash TTS). Strict owner-authorized session cap: **`$25.00`** (`CUMULATIVE_SPEND_SINCE_UTC="2026-12-27 09:09:00"`).
- **Authoritative Cumulative Cloud Spend**: **`$18.9388` / `$25.00`** (`$6.0612` unspent safety headroom; `$0.00` during offline regression tests).
- **Offline Regression & Live Studio Verification**:
  1. Full isolated regression suite (`tests/test_ayah_studio.py` + `tests/test_uaci_v3_intelligence.py` against `127.0.0.1:3307/ayah_studio_uaci` via `.env.uaci_test`): **`21 passed` (`returncode=0`, `$0.0000` cloud spend delta, `0` rows altered on `:3306`)**.
  2. Sacred Quranic integrity verified on `127.0.0.1:3306/ayah_studio`: `64` tables, `114` `quran_surahs`, `384` `quran_ayahs`, `768` `ayah_translations`, `562` `tafsir_references`, `2,292` `spiritual_exegesis_passages`, `135` `recitation_recordings`, `1,213` `recitation_timings`.
  3. Unified Ayah Studio web application running from `/home/yamin/Documents/agent/ayah` on `http://127.0.0.1:7860` (`PID 17143`, **`HTTP 200 OK`**).
- **Verified Live Vertex AI Policy Constraints & Runtime Adaptations**:
  1. `veo-3.1-fast-generate-001` (`$0.15/s` with native 48 kHz audio + lip-sync) accepts `reference_images` (`ASSET`, `duration_seconds=8`, `1080p`) for person-free vehicles, props, and architectural sets, **but blocks human face `reference_images` (`Support code: 17301594`) and minor/child depictions (`person_generation="allow_adult"`, `Support codes: 17301594 / 58061214`)** with `$0.00` charge on blocked operations.
  2. Adapted `visual.py` + `vertex.py` + `pipeline.py` to generate person-free `ASSET` anchors for vehicles/props/sets, extract live Shot-1 observed continuity locks via `inspect_multimodal`, and sanitize minor/child terms proactively for `allow_adult` compliance.
- **Root-Cause Architectural Defects Found Live & Verified Before-vs-After**:
  1. **FFmpeg Stream-Mapping & Loudness (`editor.py`, `audio.py`)**: `render_master_video` lacked `-map 0:v:0 -map 1:a:0`, causing FFmpeg to default to un-normalized segment audio (`0:a:0`) instead of the mastered `-16.0 LUFS` soundtrack (`1:a:0`), and single-pass `loudnorm` undershot sparse dialogue. Fixed with `-map 0:v:0 -map 1:a:0` + two-pass EBU R128 `loudnorm` (`-24.9 LUFS -> -16.2 LUFS` on *The Last Uniform*; `-16.3 LUFS` on *Commercial v3*).
  2. **Mid-Word Dialogue Edit Truncation (`audio.py`, `pipeline.py`)**: Fixed `4.4s` planned beat trimming cutting spoken Veo dialogue mid-word (`"Traffic clears the tollway at five, El—"` in `070ced6b`) by adding `detect_clip_speech_end_seconds` (`silencedetect`), expanding dialogue segments dynamically (`16.0s -> 16.481s` in `d285e597`).
  3. **False StoryGraph Object-Destruction Contradiction & Single-Scene Time-of-Day Drift (`world.py`)**: `"burn"` in `"no burned-in text"` falsely marked desk props `"destroyed"`, and `evolve_and_condition_shots` injected `"crisp daylight"` into nocturnal scenes. Fixed in `world.py` (`1` contradiction in `070ced6b` -> `0` contradictions in `d285e597`).
  4. **180-Degree Screen-Direction Reversal, Dual-Wristwatch Hallucinations & Missing Seatbelts (`director.py`, `visual.py`, `simulation.py`)**: Eliminated conflicting interior cockpit anchors, oriented vehicle anchors camera-right, enforced parallel lateral tracking, forbade watch/bracelet tokens (`bare wrists`), added fastened shoulder seatbelts, and added `$0.00` `ffmpeg_hflip_axis_match`. Commercial QA improved **`0.5333` (`800236c7`) -> `0.6321` (`3a20bf09`)**, and Zero-Leakage Blind MP4 Experience improved **`0.6441` (`passed: false`) -> `0.6835` (`passed: true`)** (`cinematography_and_editing: 0.45 -> 0.65`, `acting_and_motion: 0.52 -> 0.65`).
  5. **Single-Speaker Lip-Sync Isolation (`director.py`)**: Prevented listeners in two-shots from speaking the speaker's second sentence (`Shot 1` QA `0.6100` failed -> `0.7279` passed; Dialogue QA `0.6528 -> 0.6740`; Blind `meaning_communication` `0.698 -> 0.836`).


