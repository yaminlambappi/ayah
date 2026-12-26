"""Persistent cinematic asset library with SHA-256 hashing, deduplication, and contextual reuse."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope
from ayah.persistence.models import MediaAssetRecord
from ayah.persistence.repositories import AssetRepository
from ayah.providers.storage import CloudStorageManager

logger = logging.getLogger("ayah.production.assets")

_STOPWORDS = {
    "the", "and", "with", "over", "under", "from", "into", "shot", "camera", "lens",
    "cinematic", "photorealistic", "light", "lighting", "slow", "movement", "scene",
    "people", "text", "symbols", "watermarks", "4k", "35mm", "50mm", "anamorphic",
}


def compute_file_sha256(file_path: str | Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_semantic_tags(prompt: str, extra_tags: list[str] | None = None) -> list[str]:
    words = re.findall(r"[a-zA-Z]{4,}", prompt.lower())
    tags = [w for w in words if w not in _STOPWORDS][:15]
    if extra_tags:
        tags.extend(t.strip().lower() for t in extra_tags if t.strip())
    return sorted(set(tags))


class AssetManager:
    """Manages local & GCS media caching, SHA-256 deduplication, and intelligent asset reuse."""

    def __init__(
        self,
        settings: Settings | None = None,
        storage: CloudStorageManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or CloudStorageManager(self.settings)

    def ingest_generated_asset(
        self,
        *,
        local_file_path: str | Path,
        asset_type: str,
        model_id: str,
        generation_prompt: str,
        duration_seconds: float = 0.0,
        width: int = 1920,
        height: int = 1080,
        aspect_ratio: str = "16:9",
        quality_score: float = 0.95,
        quality_approved: bool = True,
        gcs_uri: str | None = None,
        production_id: str | None = None,
        shot_id: str | None = None,
        extra_tags: list[str] | None = None,
    ) -> dict[str, Any]:
        src = Path(local_file_path)
        if not src.exists():
            raise FileNotFoundError(f"Asset file does not exist: {src}")

        sha256 = compute_file_sha256(src)
        lib_dir = self.settings.asset_dir / asset_type
        lib_dir.mkdir(parents=True, exist_ok=True)
        cached_path = lib_dir / f"{sha256[:24]}{src.suffix}"
        if not cached_path.exists():
            shutil.copy2(src, cached_path)

        if not gcs_uri and self.settings.ENABLE_CLOUD_BACKUP and self.settings.GCS_BUCKET:
            try:
                gcs_uri = self.storage.upload_file(
                    cached_path, f"library/{asset_type}/{cached_path.name}"
                )
            except Exception as exc:
                logger.warning("GCS asset backup note: %s", exc)

        tags = extract_semantic_tags(generation_prompt, extra_tags)
        with session_scope(self.settings) as session:
            repo = AssetRepository(session)
            rec = repo.register_asset(
                asset_type=asset_type,
                content_hash_sha256=sha256,
                local_cache_path=str(cached_path),
                gcs_uri=gcs_uri,
                source="vertex_ai",
                model_id=model_id,
                generation_prompt=generation_prompt,
                duration_seconds=duration_seconds,
                width=width,
                height=height,
                aspect_ratio=aspect_ratio,
                tags=tags,
                quality_score=quality_score,
                quality_approved=quality_approved,
                production_id=production_id,
                shot_id=shot_id,
                deduplicate=self.settings.ENABLE_ASSET_DEDUPLICATION,
            )
            return {
                "asset_id": rec.id,
                "sha256": rec.content_hash_sha256,
                "local_cache_path": rec.local_cache_path,
                "gcs_uri": rec.gcs_uri,
                "usage_count": rec.usage_count,
                "tags": tags,
            }

    def find_reusable_video_clip(
        self,
        *,
        prompt: str,
        aspect_ratio: str = "16:9",
        min_quality_score: float = 0.90,
        exclude_asset_ids: set[str] | None = None,
    ) -> dict[str, Any] | None:
        """Finds a contextually matching approved clip not yet used in the current production."""
        if not self.settings.ENABLE_ASSET_REUSE:
            return None
        excluded = exclude_asset_ids or set()
        query_tags = set(extract_semantic_tags(prompt))
        if not query_tags:
            return None

        with session_scope(self.settings) as session:
            candidates = AssetRepository(session).list_assets(
                asset_type="video_clip", approved_only=True, limit=200
            )
            best_match: MediaAssetRecord | None = None
            best_overlap = 0.0
            for cand in candidates:
                if cand.id in excluded:
                    continue
                if cand.aspect_ratio != aspect_ratio:
                    continue
                if cand.quality_score < min_quality_score:
                    continue
                if not Path(cand.local_cache_path).exists():
                    continue
                cand_tags = {
                    t.strip() for t in cand.semantic_tags_text.split(",") if t.strip()
                }
                if not cand_tags:
                    continue
                overlap = len(query_tags & cand_tags) / max(1, len(query_tags | cand_tags))
                if overlap >= 0.65 and overlap > best_overlap:
                    best_overlap = overlap
                    best_match = cand

            if best_match is not None:
                return {
                    "asset_id": best_match.id,
                    "local_cache_path": best_match.local_cache_path,
                    "gcs_uri": best_match.gcs_uri,
                    "quality_score": best_match.quality_score,
                    "similarity": round(best_overlap, 3),
                }
        return None

