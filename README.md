# Ayah Studio (`ayah`)

Ayah Studio is an autonomous, spiritually respectful cinematic video production engine powered by Google Vertex AI, MySQL 8+, Google Cloud Storage, and FFmpeg.

## Primary Purpose
- **Quran-First Cinematic Reflection**: Produces spiritually meaningful cinematic visual experiences for all 114 Surahs of the Quran with authentic recitation as the master timeline, verified Uthmani Arabic text, English and Bengali translations, recognized Tafsir context, deterministic `libass` subtitle rendering, and strict religious guardrails.
- **General-Purpose Cinematic Production**: Supports documentaries, nature films, educational videos, historical narratives, and conceptual short films using the same deterministic production engine.

## Quick Start

```bash
# Activate virtual environment
source .venv/bin/activate

# System & configuration diagnostics
ayah doctor

# Model registry & live verification
ayah models list
ayah models verify

# Database migrations & status
ayah db migrate
ayah db status

# Sync and verify authoritative Quran knowledge
ayah quran sync
ayah quran verify

# Estimate and generate productions
ayah estimate --surah 55
ayah generate --surah 112
ayah generate --surah 2 --ayah-start 255 --ayah-end 257
ayah generate --prompt "A cinematic nature documentary" --duration 16

# Launch personal production dashboard
ayah dashboard
```
