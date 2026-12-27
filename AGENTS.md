# AYAH STUDIO — ARCHITECTURAL CONSTITUTION & AGENT DIRECTIVE

## 1. Mission & Identity
**Ayah Studio** (`ayah`) is an autonomous, spiritually respectful cinematic video production system powered by Google Vertex AI, MySQL 8+, Google Cloud Storage, and FFmpeg.

- **Primary Use Case**: Producing exceptionally beautiful, spiritually meaningful cinematic visual experiences for all 114 Surahs of the Quran (inspiring Tadabbur, awe, humility, gratitude, hope, and reflection on Allah's creation).
- **Secondary Use Case**: Generating general-purpose cinematic videos (documentaries, educational films, nature films, commercials, conceptual narratives) from arbitrary user instructions using the same core engine.
- **Workspace**: `/home/yamin/Documents/agent`
- **Python Package & CLI**: `ayah`

## 2. Architectural Constitution
Ayah Studio follows a disciplined **modular monolith** architecture:
1. **One Central AI Director** (`ayah/director.py`) — semantic understanding, creative concept development, visual identity, emotional progression, shot-level camera/lighting/motion direction, quality evaluation, and selective regeneration decisions.
2. **One Deterministic Production Orchestrator** (`ayah/pipeline.py`) — state transitions, hierarchical planning (`Production -> Chapter -> Sequence -> Scene -> Shot`), checkpointing, crash recovery, budget reservations, and asset coordination.
3. **One Unified Vertex AI Provider & Model Registry** (`ayah/providers/vertex.py`, `ayah/providers/registry.py`) — text generation, structured JSON generation, multimodal vision/video review, image generation (Imagen), text-to-video & image-to-video generation (Veo), async operation persistence/polling, usage accounting, and GCS retrieval.
4. **One Persistent MySQL Database** (`ayah/persistence/`) — authoritative state in `ayah_studio` using SQLAlchemy 2.x + Alembic migrations + least-privilege `ayah` user (`utf8mb4`).
5. **One Asset Management System** (`ayah/production/assets.py`, `ayah/providers/storage.py`) — content hashing, deduplication, semantic tagging, local caching, and durable Google Cloud Storage backup.
6. **One Timeline, Subtitle & Rendering Engine** (`ayah/production/timeline.py`, `ayah/production/subtitles.py`, `ayah/production/editor.py`) — audio-first master timeline for Quran recitations, deterministic Arabic/English/Bengali `libass` subtitle rendering, loudness normalization (`-16 LUFS`), audio ducking, and multi-aspect-ratio FFmpeg encoding.
7. **One Centralized Configuration System** (`ayah/config.py`) — strongly typed Pydantic Settings backed by `.env` with secret redaction and model/location validation.
8. **One Unified Ayah Studio Web Application** (`ayah/dashboard.py`, `ayah/ui_components.py`, `ayah/publishing/`) — a single unified, futuristic Agentic AI creative studio accessible through **ONE URL on port `7860` (`http://127.0.0.1:7860`)**, directly upgrading the original Ayah Studio dashboard across its six core functional modules (`1. Studio Dashboard`, `2. New Production`, `3. Production Workspace`, `4. Asset Library`, `5. Publishing & Exports`, `6. Studio Settings & Health`).


### Prohibited Anti-Patterns
- **Single-Application Mandate**: Never create a separate Next.js/React marketing website, secondary frontend project (`web/`), parallel backend API server (`ayah/api/`), public landing page, or additional user-facing port (`3000`, `8090`, etc.). Always maintain **one application, one dashboard, one URL (`:7860`), and one production engine**.
- Never introduce multi-agent frameworks (CrewAI, LangChain, AutoGen), microservices, Kubernetes, Redis, Celery, or vector databases.
- Never hardcode model IDs, GCP project IDs, or credentials inside production modules.
- Never silently downgrade models or substitute slideshows for real cinematic video footage.
- Never use SQLite as the production database.
- Never fabricate test results, generated files, model availability, religious source material, or production costs.
- Never modify or import the legacy `vidgen-agent` or `paperclip` directories.

## 3. Religious Integrity Constitution (Quran Mode)
- **Immutable Sacred Text**: Use only verified Uthmani Arabic Quranic text with exact Surah and Ayah ordering and numbering. Generative AI may interpret meaning for visual planning but must never generate, rewrite, or alter Quranic text, Hadith, or historical facts.
- **Strict Visual Prohibitions**:
  - Never attempt to depict Allah or imply any generated physical phenomenon is Allah's literal presence.
  - Never depict prophets (`ALLOW_PROPHET_DEPICTION=false`) or angels (`ALLOW_ANGEL_DEPICTION=false`).
  - Never depict invented representations of the unseen (Al-Ghayb) or claim imagery is literal Jannah or Jahannam.
- **Authentic Audio Master**:
  - Authentic human Quranic recitation is the master timeline (`ENABLE_SYNTHETIC_RECITATION=false`, `PRESERVE_RECITATION_INTEGRITY=true`).
  - Never cut verses mid-ayah to fit platform duration limits, and never distort or time-stretch recitation speed.
  - Background music is disabled by default (`ENABLE_BACKGROUND_MUSIC=false`); optional environmental audio must remain subordinate and ducked under recitation.
- **Deterministic Subtitle Rendering**:
  - Never use image/video models to render Quranic text. Render verified Arabic, English, and Bengali text deterministically via `libass` / FFmpeg.
- **Human Review Gate**:
  - Require religious and human review (`ENABLE_RELIGIOUS_REVIEW=true`, `ENABLE_HUMAN_REVIEW=true`) before external publication.

## 4. Quality, Budget & Reliability Mandates
- **Dual Quality Assurance**: Every generated clip undergoes deterministic technical inspection (`ffprobe`/`ffmpeg` black/freeze/audio/resolution checks) and multimodal AI cinematic inspection (spiritual relevance, semantic alignment, emotional depth, visual storytelling, photorealism, continuity, artifact/text rejection, religious compliance).
- **Adaptive Budget Control**: Every live production requires a pre-execution cost estimate and atomic budget reservation (`MAX_PRODUCTION_COST_USD`, `MAX_DAILY_COST_USD`, `GENERATION_RETRY_RESERVE_PERCENT`).
- **Durable Recovery**: Persist provider operation IDs before polling; check existing operations before submitting paid requests; support pause, resume, and selective shot regeneration from checkpoints.

## 5. Spiritual Intelligence & Exegesis Constitution (`Haqa'iq al-Tafsir`)
- **Permanent Supplementary Spiritual Knowledge Source**:
  - `ayah/knowledge/sufi-exegesis-bangla.pdf` (*Haqa'iq al-Tafsir* by Abu Abd al-Rahman al-Sulami, d. 412 AH / 1021 CE) is permanently ingested, normalized, validated, and indexed in MySQL (`spiritual_exegesis_passages`) by Surah, Ayah, scholar, spiritual concept, and source page (`ayah/knowledge/spiritual.py`).
- **3-Tier Hybrid RAG Retrieval**:
  - Every Quran production retrieves relevant spiritual commentary using (1) exact `(surah_number, ayah_number)` lookup, (2) spiritual-concept and Bengali/English keyword matching, and (3) dense vector similarity via the configured Vertex AI `EMBEDDING_MODEL` (`text-embedding-005`).
- **Data Integrity & Non-Fabrication Mandate**:
  - Validate extraction quality, Bengali Unicode normalization, Arabic verse anchors, and RTL-to-LTR digit-reversal corrections.
  - Flag uncertain translations (`〔অনিশ্চিত পাঠ〕`), Shamela export markup artifacts, anonymous attributions, and missing verse entries.
  - **Never fabricate missing interpretations**: When an Ayah or Surah has no direct standalone passage in al-Sulami's *Haqa'iq al-Tafsir*, explicitly record that status and ground the shot in classical Tafsir (*Ibn Kathir*, *Al-Muyassar*) and thematic spiritual parallels without inventing quotes.
- **Tri-Layered Semantic & Spiritual Direction (`Zahir`, `Batin`, `Isharah`)**:
  - The Central AI Director (`ayah/director.py`) synthesizes:
    1. **Zahir** — Outward established meaning from verified translations and classical Tafsir.
    2. **Batin** — Inward spiritual interpretation transmitted by classical masters in *Haqa'iq al-Tafsir*.
    3. **Isharah** — Subtle spiritual indications awakening the human heart toward Allah.
  - Maintain a strict epistemic distinction between **Quranic Revelation**, **Established Classical Tafsir**, **Attributed Sufi Interpretations**, and **AI-Generated Symbolic Cinematography**. Spiritual commentary must never override established Quranic meaning or be presented as revelation.
- **Spiritual Concepts & Meaning-Driven Visual Storytelling (No Generic Scenery)**:
  - Eliminate generic, unmotivated nature B-roll as the default creative approach. Every shot must carry an explicit `visual_storytelling_justification` synchronized with its exact recitation passage.
  - Develop visual narratives around core spiritual concepts: `Tawhid`, `Taqwa`, `Sabr`, `Tawakkul`, `Ikhlas`, `Dhikr`, `Shukr`, `Tawbah`, `Mahabbah`, `Ma'rifah`, `Tazkiyat_al_Qalb` (purification of the heart), and `Mujahadat_al_Nafs` (struggle against the ego/nafs).
  - Never depict Allah, assign Him physical form or location, or imply that light, energy, nature, or any created object embodies Him.

## 6. Agentic Cinematic Intelligence Design System & Dashboard Constitution
- **Design Language**: *Agentic Cinematic Intelligence* — deep obsidian (`#050608`) and carbon graphite (`#0A0D14`) foundations, brushed metallic hairlines, optical glass surfaces, custom inline SVG iconography, and reduced-motion accessibility support implemented directly in `ayah/ui_components.py` and `ayah/dashboard.py`.
- **Mode-Adaptive Visual Identity**:
  - **Quranic Tadabbur Mode**: Reverent warm muted gold (`#D4A853` / `#F3D078`) paired with sacred emerald (`#10B981`), Uthmani Arabic (`Amiri`) and Bengali (`Noto Sans Bengali`) typography.
  - **General Cinema Mode**: Optical sky cyan (`#38BDF8`) and tungsten amber (`#F59E0B`) for expressive documentary, nature, and conceptual cinema.
- **Signature 10-Stage Agentic Intelligence Visualization**:
  - Every production surfaces real-time verifiable telemetry across:
    `01. Understanding → 02. Researching → 03. Interpreting → 04. Directing → 05. Storyboarding → 06. Generating → 07. Inspecting → 08. Refining → 09. Editing → 10. Delivering`.
  - Never expose hidden model chain-of-thought; display concise user-facing decision summaries and verifiable MySQL/artifact evidence. Never simulate activity when the backend is idle.
- **Unified 6-Module Studio Shell on Port 7860**:
  - Collapsible left navigation rail (`#studio_sidebar_col`) synchronized with the six functional modules (`1. Studio Dashboard`, `2. New Production`, `3. Production Workspace`, `4. Asset Library`, `5. Publishing & Exports`, `6. Studio Settings & Health`), featuring one-click Quick-Start presets, synchronized multi-track production timeline (`Audio Master`, `Veo 3.1 Shots`, `Subtitles & Mix`), and an interactive `Zahir · Batin · Isharah` shot inspector.

## 7. Commercial Production Readiness & Security Constitution
- **Authentication, RBAC & Multi-Tenant Isolation**:
  - PBKDF2-SHA256 user accounts (`user_accounts`), revocable sessions (`user_sessions`), role-based access control (`owner`, `admin`, `director`, `reviewer`, `viewer`), and strict `tenant_id` isolation across productions (`production_runs`, `projects`) via `CommercialRepository` (`ayah/persistence/repositories.py`).
  - Anonymous visitors must never be allowed to consume paid Vertex AI credits (`PermissionError` on unauthenticated paid launches).
- **Usage Accounting, Auditability & Recovery**:
  - Enforce pre-launch cost estimation, explicit budget confirmation gates, immutable security audit logging (`audit_logs`), and one-click JSON studio recovery backup snapshots (`data/backups/ayah_studio_backup_*.json`).


