"""Cinematic visual development and reference frame generation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import ShotPlanContract, VisualIdentityContract
from ayah.director import enforce_religious_prompt_guardrails
from ayah.production.assets import AssetManager
from ayah.providers.vertex import VertexAIProvider

logger = logging.getLogger("ayah.production.visual")


class VisualDevelopmentManager:
    """Generates reference images when justified by the creative direction to condition video shots."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VertexAIProvider | None = None,
        assets: AssetManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider or VertexAIProvider(self.settings)
        self.assets = assets or AssetManager(self.settings, self.provider.storage)

    def maybe_generate_reference_frame(
        self,
        *,
        production_id: str,
        shot_id: str,
        shot_plan: ShotPlanContract,
        visual_identity: VisualIdentityContract,
        output_dir: Path,
        aspect_ratio: str = "16:9",
    ) -> dict[str, Any] | None:
        """Generates a reference image only if enabled and requested by the shot plan."""
        if not self.settings.ENABLE_REFERENCE_IMAGES or not shot_plan.use_reference_image:
            return None

        ref_prompt = (
            shot_plan.reference_image_prompt.strip()
            or f"{shot_plan.video_generation_prompt} | Palette: {', '.join(visual_identity.color_palette)} | Lighting: {visual_identity.lighting_philosophy}"
        )
        violations = enforce_religious_prompt_guardrails(ref_prompt, self.settings)
        if violations:
            logger.warning("Skipping reference image due to guardrail: %s", violations)
            return None

        dest_path = output_dir / f"shot_{shot_plan.shot_index:03d}_ref.png"
        if dest_path.exists() and dest_path.stat().st_size > 0:
            return {"local_path": str(dest_path), "asset_id": None}

        res = self.provider.generate_image(
            prompt=ref_prompt,
            output_path=dest_path,
            aspect_ratio=aspect_ratio,
            production_id=production_id,
            shot_id=shot_id,
        )
        ingested = self.assets.ingest_generated_asset(
            local_file_path=dest_path,
            asset_type="image",
            model_id=res["model_id"],
            generation_prompt=ref_prompt,
            aspect_ratio=aspect_ratio,
            quality_score=0.95,
            quality_approved=True,
            gcs_uri=res.get("gcs_uri"),
            production_id=production_id,
            shot_id=shot_id,
        )
        return {
            "local_path": str(dest_path),
            "gcs_uri": ingested.get("gcs_uri"),
            "asset_id": ingested["asset_id"],
        }
