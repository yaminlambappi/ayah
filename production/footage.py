"""Cinematic video clip generation and library asset reuse."""

from __future__ import annotations

import logging
import math
import shutil
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import ShotPlanContract
from ayah.director import enforce_religious_prompt_guardrails
from ayah.persistence.database import session_scope, utcnow
from ayah.persistence.models import GenerationAttemptRecord
from ayah.production.assets import AssetManager
from ayah.providers.vertex import VertexAIProvider

logger = logging.getLogger("ayah.production.footage")


class FootageGenerator:
    """Executes text-to-video and image-to-video generation or reuses approved library footage."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VertexAIProvider | None = None,
        assets: AssetManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider or VertexAIProvider(self.settings)
        self.assets = assets or AssetManager(self.settings, self.provider.storage)

    def acquire_or_generate_shot_clip(
        self,
        *,
        production_id: str,
        shot_id: str,
        shot_plan: ShotPlanContract,
        attempt_number: int,
        output_dir: Path,
        aspect_ratio: str = "16:9",
        reference_image_path: str | Path | None = None,
        used_asset_ids: set[str] | None = None,
        force_regenerate: bool = False,
    ) -> dict[str, Any]:
        dest_clip = output_dir / f"shot_{shot_plan.shot_index:03d}_v{attempt_number}.mp4"
        dest_clip.parent.mkdir(parents=True, exist_ok=True)

        if not force_regenerate and attempt_number == 1 and self.settings.ENABLE_ASSET_REUSE:
            reusable = self.assets.find_reusable_video_clip(
                prompt=shot_plan.video_generation_prompt,
                aspect_ratio=aspect_ratio,
                min_quality_score=self.settings.QUALITY_THRESHOLD,
                exclude_asset_ids=used_asset_ids,
            )
            if reusable is not None:
                shutil.copy2(reusable["local_cache_path"], dest_clip)
                logger.info(
                    "Reused approved library asset %s for shot %d",
                    reusable["asset_id"],
                    shot_plan.shot_index,
                )
                return {
                    "local_path": str(dest_clip),
                    "gcs_uri": reusable.get("gcs_uri"),
                    "asset_id": reusable["asset_id"],
                    "reused_asset": True,
                    "cost_usd": 0.0,
                }

        prompt = shot_plan.video_generation_prompt
        violations = enforce_religious_prompt_guardrails(prompt, self.settings)
        if violations:
            raise ValueError(f"Shot {shot_plan.shot_index} prompt failed religious guardrails: {violations}")

        gen_mode = (
            "image_to_video"
            if (reference_image_path and self.settings.ENABLE_IMAGE_TO_VIDEO)
            else "text_to_video"
        )
        with session_scope(self.settings) as session:
            attempt_rec = GenerationAttemptRecord(
                production_id=production_id,
                shot_id=shot_id,
                attempt_number=attempt_number,
                model_id=self.settings.VIDEO_MODEL,
                prompt_text=prompt,
                generation_mode=gen_mode,
                status="running",
            )
            session.add(attempt_rec)
            session.flush()
            attempt_id = attempt_rec.id

        idem_key = f"{production_id}:shot_{shot_plan.shot_index}:attempt_{attempt_number}"
        try:
            res = self.provider.generate_video(
                prompt=prompt,
                output_path=dest_clip,
                duration_seconds=int(math.ceil(shot_plan.expected_duration_seconds)),
                aspect_ratio=aspect_ratio,
                reference_image_path=reference_image_path,
                idempotency_key=idem_key,
                production_id=production_id,
                shot_id=shot_id,
            )
            with session_scope(self.settings) as session:
                rec = session.get(GenerationAttemptRecord, attempt_id)
                if rec is not None:
                    rec.operation_name = res.get("operation_name")
                    rec.status = "succeeded"
                    rec.output_path = res["local_path"]
                    rec.gcs_uri = res.get("gcs_uri")
                    rec.cost_usd = float(res.get("cost_usd", 0.0))
                    rec.completed_at = utcnow()
            return {
                "local_path": res["local_path"],
                "gcs_uri": res.get("gcs_uri"),
                "operation_name": res.get("operation_name"),
                "asset_id": None,
                "reused_asset": False,
                "cost_usd": float(res.get("cost_usd", 0.0)),
            }
        except Exception as exc:
            with session_scope(self.settings) as session:
                rec = session.get(GenerationAttemptRecord, attempt_id)
                if rec is not None:
                    rec.status = "failed"
                    rec.completed_at = utcnow()
            raise
