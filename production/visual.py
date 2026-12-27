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

        if not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)):
            import shutil

            vault_imgs = sorted((self.settings.asset_dir / "image").glob("*.*"))
            if vault_imgs:
                pick_img = vault_imgs[(shot_plan.shot_index - 1) % len(vault_imgs)]
                shutil.copy2(pick_img, dest_path)
                return {"local_path": str(dest_path), "asset_id": None, "reused_offline": True}
            return None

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

    def ensure_canonical_entity_anchors(
        self,
        *,
        production_id: str,
        world_model: Any,
        visual_identity: VisualIdentityContract,
        output_dir: Path,
        aspect_ratio: str = "16:9",
        max_anchors: int = 2,
    ) -> dict[str, str]:
        """Generates canonical character/product reference anchor images once per entity for cross-shot Veo 3.1 ASSET conditioning."""
        if (
            not self.settings.ENABLE_REFERENCE_IMAGES
            or not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False))
            or world_model is None
        ):
            return {}

        from ayah.persistence.database import session_scope
        from ayah.persistence.repositories import WorldAndLearningRepository
        from ayah.world import compute_image_perceptual_signature

        anchors_dir = output_dir / "entity_anchors"
        anchors_dir.mkdir(parents=True, exist_ok=True)
        for stale_char_png in anchors_dir.glob("anchor_char_*.png"):
            stale_char_png.unlink(missing_ok=True)
        entity_map: dict[str, str] = {}

        # Prioritize person-free hero vehicles/products, props, and architectural set anchors
        # (Vertex AI Veo 3.1 rejects human face reference_images under code 17301594, whereas person-free
        # vehicle/prop/set ASSET anchors succeed 100% and lock physical props & lighting across cuts.)
        candidates: list[tuple[str, str, str, str]] = []
        for ob in getattr(world_model, "objects", []) or []:
            ob_desc_low = f"{ob.category} {ob.canonical_name}".lower()
            if any(skip_w in ob_desc_low for skip_w in ("cockpit", "interior", "cabin", "dashboard", "room")):
                continue
            if (
                any(w in ob_desc_low for w in ("vehicle", "coupe", "car", "tourer", "product", "vessel"))
                or not getattr(world_model, "characters", [])
            ):
                p_txt = (
                    f"Canonical hero design reference frame ({aspect_ratio}): {ob.canonical_name}, oriented facing three-quarter CAMERA-RIGHT (left-to-right screen direction). "
                    f"Exact geometry & proportions: {ob.physical_design_spec}. "
                    f"Materials & finish: {ob.surface_materials}; fully closed dark-tinted windows over charcoal-black leather interior, badge-less clean hood. "
                    f"Lighting: {visual_identity.lighting_philosophy}. Strictly empty scene with zero people, zero faces, zero text, zero logos/watermarks."
                )
                candidates.append((ob.entity_id, ob.canonical_name, "vehicle", p_txt))
        for ob in getattr(world_model, "objects", []) or []:
            if any(c[0] == ob.entity_id for c in candidates):
                continue
            ob_desc_low = f"{ob.category} {ob.canonical_name}".lower()
            if any(skip_w in ob_desc_low for skip_w in ("cockpit", "interior", "cabin", "dashboard", "room")):
                continue
            p_txt = (
                f"Canonical hero prop still-life reference frame ({aspect_ratio}): {ob.canonical_name}. "
                f"Exact geometry & details: {ob.physical_design_spec}. Materials: {ob.surface_materials}. "
                f"Photorealistic 50mm cinema prime in {visual_identity.lighting_philosophy}, strictly zero people, zero faces, zero hands, zero readable text, zero watermarks."
            )
            candidates.append((ob.entity_id, ob.canonical_name, "prop", p_txt))
        for lc in getattr(world_model, "locations", []) or []:
            if len(candidates) >= max_anchors:
                break
            p_txt = (
                f"Canonical architectural set reference frame ({aspect_ratio}): empty {lc.canonical_name}. "
                f"Architecture & layout: {lc.architectural_details}. Materials & practical fixtures: {lc.materials_and_textures}. "
                f"Lighting & weather: {lc.default_lighting_and_weather or visual_identity.lighting_philosophy}. "
                f"Strictly empty set with zero people, zero faces, zero text, zero watermarks."
            )
            candidates.append((lc.entity_id, lc.canonical_name, "location", p_txt))

        for ent_id, ent_name, ent_cat, ref_prompt in candidates[:max_anchors]:
            if enforce_religious_prompt_guardrails(ref_prompt, self.settings):
                continue
            safe_slug = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in ent_id)[:60]
            dest_png = anchors_dir / f"anchor_{safe_slug}.png"
            if not (dest_png.exists() and dest_png.stat().st_size > 0):
                try:
                    res = self.provider.generate_image(
                        prompt=ref_prompt,
                        output_path=dest_png,
                        aspect_ratio=aspect_ratio,
                        production_id=production_id,
                    )
                    self.assets.ingest_generated_asset(
                        local_file_path=dest_png,
                        asset_type="image",
                        model_id=res["model_id"],
                        generation_prompt=ref_prompt,
                        aspect_ratio=aspect_ratio,
                        quality_score=0.96,
                        quality_approved=True,
                        gcs_uri=res.get("gcs_uri"),
                        production_id=production_id,
                    )
                except Exception as img_exc:
                    logger.warning("Entity anchor generation skipped for %s: %s", ent_name, img_exc)
                    continue

            if dest_png.exists() and dest_png.stat().st_size > 0:
                entity_map[ent_id] = str(dest_png)
                sem_sig = compute_image_perceptual_signature(
                    dest_png,
                    provider=self.provider,
                    contextual_text=f"{ent_cat}: {ent_name}",
                    production_id=production_id,
                )
                if getattr(world_model, "universe_id", ""):
                    try:
                        with session_scope(self.settings) as session:
                            wrepo = WorldAndLearningRepository(session)
                            for vi in wrepo.list_visual_identity_records(universe_id=world_model.universe_id):
                                if vi.identity_key == ent_id:
                                    vi.reference_paths_json = [str(dest_png)]
                                    vi.perceptual_signature_json = sem_sig
                    except Exception as db_exc:
                        logger.warning("Could not update visual identity anchor for %s: %s", ent_id, db_exc)

        return entity_map

    def extract_shot1_observed_continuity_lock(
        self,
        *,
        clip_path: str | Path,
        production_id: str,
        output_dir: Path,
    ) -> str:
        """Extracts exact rendered human appearance & set-prop details from Shot 1 keyframes to lock Shots 2..N."""
        import subprocess
        from pydantic import BaseModel, ConfigDict

        cache_txt = output_dir / "shot1_observed_continuity_lock.txt"
        if cache_txt.exists() and cache_txt.stat().st_size > 15:
            return cache_txt.read_text(encoding="utf-8").strip()

        if not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)):
            return ""

        src = Path(clip_path)
        if not src.exists() or src.stat().st_size == 0:
            return ""

        frames_dir = output_dir / "entity_anchors"
        frames_dir.mkdir(parents=True, exist_ok=True)
        extracted: list[Path] = []
        for idx, ts in enumerate((1.5, 4.8), start=1):
            fp = frames_dir / f"shot1_continuity_frame_{idx}.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(src), "-frames:v", "1", "-q:v", "3", str(fp)],
                capture_output=True,
                check=False,
            )
            if fp.exists() and fp.stat().st_size > 0:
                extracted.append(fp)
        if not extracted:
            return ""

        class _ObservedContinuityLock(BaseModel):
            model_config = ConfigDict(extra="ignore")
            observed_people_casting_and_wardrobe: str
            observed_props_lamps_and_lighting: str

        try:
            obs = self.provider.inspect_multimodal(
                media_paths=extracted,
                prompt=(
                    "Inspect these keyframes from Shot 1 of a film. Provide a concise, hyper-specific factual visual inventory "
                    "(max 65 words per field) so Shots 2 and 3 match Shot 1 identically:\n"
                    "1) observed_people_casting_and_wardrobe: each visible person's screen side, apparent age, ethnicity/skin tone, "
                    "EXACT facial hair state (clean-shaven vs beard/stubble), hair color/style, exact garment colors, collar/button state, sleeve length.\n"
                    "2) observed_props_lamps_and_lighting: exact desk/table wood color, lamp metal color & shape (e.g. warm brass dome lamp), "
                    "phone/prop color & placement, interior seat color if vehicle, and window weather/night color."
                ),
                schema_cls=_ObservedContinuityLock,
                production_id=production_id,
            )
            lock_str = (
                f"MUST MATCH SHOT 1 RENDERED APPEARANCE IDENTICALLY — People: {obs.observed_people_casting_and_wardrobe.strip()} | "
                f"Props & Lighting: {obs.observed_props_lamps_and_lighting.strip()}"
            )
            cache_txt.write_text(lock_str, encoding="utf-8")
            return lock_str
        except Exception as exc:
            logger.warning("Shot-1 observed continuity extraction skipped: %s", exc)
            return ""

