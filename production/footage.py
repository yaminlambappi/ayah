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
        reference_image_paths: list[str | Path] | None = None,
        last_frame_path: str | Path | None = None,
        continuation_video_path: str | Path | None = None,
        production_mode: str = "general",
        used_asset_ids: set[str] | None = None,
        force_regenerate: bool = False,
    ) -> dict[str, Any]:
        dest_clip = output_dir / f"shot_{shot_plan.shot_index:03d}_v{attempt_number}.mp4"
        dest_clip.parent.mkdir(parents=True, exist_ok=True)

        live_auth = bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False))
        # Requirement 12: Never substitute pre-existing vault clips for live General Cinema generation
        allow_vault_reuse = (
            not force_regenerate
            and attempt_number == 1
            and self.settings.ENABLE_ASSET_REUSE
            and not (live_auth and production_mode == "general")
        )
        if allow_vault_reuse:
            reusable = self.assets.find_reusable_video_clip(
                prompt=shot_plan.video_generation_prompt,
                aspect_ratio=aspect_ratio,
                min_quality_score=self.settings.QUALITY_THRESHOLD,
                exclude_asset_ids=used_asset_ids,
            )
            if reusable is not None:
                shutil.copy2(reusable["local_cache_path"], dest_clip)
                logger.info("Reused approved library asset %s for shot %d", reusable["asset_id"], shot_plan.shot_index)
                return {
                    "local_path": str(dest_clip),
                    "gcs_uri": reusable.get("gcs_uri"),
                    "asset_id": reusable["asset_id"],
                    "reused_asset": True,
                    "provenance_kind": "existing_media",
                    "semantic_similarity": reusable.get("similarity", 0.7),
                    "cost_usd": 0.0,
                }

        prompt = shot_plan.video_generation_prompt
        violations = enforce_religious_prompt_guardrails(prompt, self.settings)
        if violations:
            raise ValueError(f"Shot {shot_plan.shot_index} prompt failed religious guardrails: {violations}")

        if not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)):
            return self._acquire_authorized_offline_clip(
                production_id=production_id,
                shot_id=shot_id,
                shot_plan=shot_plan,
                attempt_number=attempt_number,
                dest_clip=dest_clip,
                production_mode=production_mode,
                used_asset_ids=used_asset_ids,
            )

        gen_mode = shot_plan.generation_strategy or (
            "reference_conditioned"
            if reference_image_paths
            else ("image_to_video" if (reference_image_path and self.settings.ENABLE_IMAGE_TO_VIDEO) else "text_to_video")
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
        gen_native_aud = bool(self.settings.ENABLE_NATIVE_VIDEO_AUDIO and production_mode != "quran")
        try:
            res = self.provider.generate_video(
                prompt=prompt,
                output_path=dest_clip,
                duration_seconds=int(math.ceil(shot_plan.expected_duration_seconds)),
                aspect_ratio=aspect_ratio,
                reference_image_path=reference_image_path,
                reference_image_paths=reference_image_paths,
                last_frame_path=last_frame_path,
                continuation_video_path=continuation_video_path,
                generate_audio=gen_native_aud,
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
                    if res.get("conditioning_applied"):
                        rec.generation_mode = (
                            "reference_conditioned"
                            if res["conditioning_applied"] == "reference_images_asset"
                            else ("image_to_video" if res["conditioning_applied"] == "image_to_video_first_frame" else "text_to_video")
                        )
                    rec.cost_usd = float(res.get("cost_usd", 0.0))
                    rec.completed_at = utcnow()
            return {
                "local_path": res["local_path"],
                "gcs_uri": res.get("gcs_uri"),
                "operation_name": res.get("operation_name"),
                "conditioning_applied": res.get("conditioning_applied", gen_mode),
                "asset_id": None,
                "reused_asset": False,
                "provenance_kind": "live_generated",
                "cost_usd": float(res.get("cost_usd", 0.0)),
            }
        except Exception:
            with session_scope(self.settings) as session:
                rec = session.get(GenerationAttemptRecord, attempt_id)
                if rec is not None:
                    rec.status = "failed"
                    rec.completed_at = utcnow()
            raise

    def _acquire_authorized_offline_clip(
        self,
        *,
        production_id: str,
        shot_id: str,
        shot_plan: ShotPlanContract,
        attempt_number: int,
        dest_clip: Path,
        production_mode: str = "general",
        used_asset_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        """Acquires semantically matched vault media (EXISTING_MEDIA_ASSEMBLY) or renders an honest pre-vis fixture (OFFLINE_FIXTURE)."""
        from ayah.persistence.models import MediaAssetRecord
        from ayah.persistence.repositories import AssetRepository
        from ayah.production.assets import extract_semantic_tags

        q_tags = set(extract_semantic_tags(shot_plan.video_generation_prompt))
        excluded = used_asset_ids or set()
        chosen_path: Path | None = None
        chosen_asset_id: str | None = None
        chosen_gcs: str | None = None
        best_overlap = 0.0

        with session_scope(self.settings) as session:
            cands = AssetRepository(session).list_assets(asset_type="video_clip", approved_only=False, limit=120)
            valid_cands: list[tuple[float, float, MediaAssetRecord]] = []
            for c in cands:
                if not c.local_cache_path or not Path(c.local_cache_path).exists():
                    continue
                if c.model_id == "offline_storyboard_previs_fixture":
                    continue
                c_tags = {t.strip() for t in (c.semantic_tags_text or "").split(",") if t.strip()}
                overlap = len(q_tags & c_tags) / max(1, len(q_tags | c_tags)) if (q_tags and c_tags) else 0.0
                fresh_bonus = 0.15 if c.id not in excluded else 0.0
                valid_cands.append((overlap + fresh_bonus, overlap, c))

            if valid_cands:
                valid_cands.sort(key=lambda x: x[0], reverse=True)
                for _, raw_ov, cand_rec in valid_cands:
                    if cand_rec.id not in excluded:
                        best_overlap = raw_ov
                        chosen_path = Path(cand_rec.local_cache_path)
                        chosen_asset_id = cand_rec.id
                        chosen_gcs = cand_rec.gcs_uri
                        break
                if chosen_path is None:
                    best_overlap = valid_cands[0][1]
                    chosen_path = Path(valid_cands[0][2].local_cache_path)
                    chosen_asset_id = valid_cands[0][2].id
                    chosen_gcs = valid_cands[0][2].gcs_uri

        use_existing_vault = (
            chosen_path is not None
            and chosen_path.exists()
            and (production_mode == "quran" or best_overlap >= 0.55)
        )
        if use_existing_vault and chosen_path is not None:
            shutil.copy2(chosen_path, dest_clip)
            prov_kind, gen_mode, mod_id = "existing_media", "existing_media_assembly", "existing_vault_veo_clip"
        else:
            self._synthesize_storyboarded_offline_fixture(shot_plan, attempt_number, dest_clip)
            chosen_asset_id, chosen_gcs = None, None
            prov_kind, gen_mode, mod_id = "offline_fixture", "offline_fixture", "offline_storyboard_previs_fixture"

        with session_scope(self.settings) as session:
            session.add(
                GenerationAttemptRecord(
                    production_id=production_id, shot_id=shot_id, attempt_number=attempt_number,
                    model_id=mod_id, prompt_text=shot_plan.video_generation_prompt,
                    generation_mode=gen_mode, status="succeeded", output_path=str(dest_clip),
                    gcs_uri=chosen_gcs, cost_usd=0.0, completed_at=utcnow(),
                )
            )
        return {
            "local_path": str(dest_clip), "gcs_uri": chosen_gcs, "asset_id": chosen_asset_id,
            "reused_asset": (prov_kind == "existing_media"), "provenance_kind": prov_kind,
            "semantic_similarity": round(best_overlap, 3), "cost_usd": 0.0,
        }

    @staticmethod
    def _synthesize_storyboarded_offline_fixture(
        shot_plan: ShotPlanContract, attempt_number: int, dest_clip: Path
    ) -> None:
        """Renders a spatially & chromatically faithful 1080p 24fps Storyboard Pre-Vis Fixture (OFFLINE_FIXTURE)."""
        import hashlib
        import re
        import subprocess
        from PIL import Image, ImageDraw

        hex_cols = re.findall(r"#([0-9A-Fa-f]{6})", shot_plan.color_palette or "")
        p_low = f"{shot_plan.subject} {shot_plan.video_generation_prompt}".lower()
        if "silver" in p_low or "titanium" in p_low:
            c_top, c_mid, c_acc = (18, 26, 38), (165, 178, 194), (226, 234, 244)
        elif hex_cols and len(hex_cols) >= 3:
            rgb_list = [tuple(int(h[i : i + 2], 16) for i in (0, 2, 4)) for h in hex_cols[:3]]
            c_top, c_mid, c_acc = rgb_list[0], rgb_list[1], rgb_list[2]
        else:
            c_top, c_mid, c_acc = (14, 22, 34), (56, 118, 168), (218, 165, 82)

        cw, ch = 2240, 1260
        canvas = Image.new("RGB", (cw, ch), c_top)
        draw = ImageDraw.Draw(canvas)
        horizon_y = int(ch * (0.58 if "low" in shot_plan.camera_angle.lower() else 0.50))

        for y in range(0, horizon_y, 4):
            t = y / max(1, horizon_y)
            col = tuple(int(c_top[k] * (1 - t * 0.65) + c_mid[k] * (t * 0.65)) for k in range(3))
            draw.rectangle([0, y, cw, y + 4], fill=col)
        for y in range(horizon_y, ch, 4):
            t = (y - horizon_y) / max(1, ch - horizon_y)
            col = tuple(max(8, int(c_mid[k] * (0.45 - 0.25 * t) + c_top[k] * 0.55)) for k in range(3))
            draw.rectangle([0, y, cw, y + 4], fill=col)

        seed = int(hashlib.md5(f"{shot_plan.shot_index}:{attempt_number}:{shot_plan.subject}".encode()).hexdigest()[:6], 16)
        vx = int(cw * (0.36 if "left" in shot_plan.spatial_camera_spec.subject_placement else (0.64 if "right" in shot_plan.spatial_camera_spec.subject_placement else 0.50)))
        for k in range(-5, 6):
            draw.line([(vx, horizon_y), (vx + k * 260, ch)], fill=tuple(min(255, x + 22) for x in c_top), width=2)

        sx = vx + ((seed % 60) - 30)
        if any(w in p_low for w in ("vehicle", "coupe", "bmw", "car", "tourer", "sedan")):
            draw.polygon([(sx - 280, horizon_y + 110), (sx - 150, horizon_y + 35), (sx + 110, horizon_y + 30), (sx + 290, horizon_y + 95), (sx + 275, horizon_y + 165), (sx - 270, horizon_y + 165)], fill=c_mid, outline=c_acc)
            draw.ellipse([sx - 210, horizon_y + 120, sx - 110, horizon_y + 220], fill=(22, 26, 32), outline=c_acc, width=4)
            draw.ellipse([sx + 115, horizon_y + 120, sx + 215, horizon_y + 220], fill=(22, 26, 32), outline=c_acc, width=4)
            draw.rectangle([sx + 235, horizon_y + 98, sx + 282, horizon_y + 114], fill=(245, 250, 255))
        else:
            draw.ellipse([sx - 52, horizon_y - 145, sx + 52, horizon_y - 30], fill=c_acc)
            draw.polygon([(sx - 115, horizon_y + 210), (sx - 78, horizon_y - 22), (sx + 78, horizon_y - 22), (sx + 115, horizon_y + 210)], fill=c_mid)
            if len(shot_plan.character_ids) >= 2:
                sx2 = cw - sx
                draw.ellipse([sx2 - 46, horizon_y - 130, sx2 + 46, horizon_y - 26], fill=c_mid, outline=c_acc, width=2)
                draw.polygon([(sx2 - 100, horizon_y + 210), (sx2 - 68, horizon_y - 18), (sx2 + 68, horizon_y - 18), (sx2 + 100, horizon_y + 210)], fill=tuple(max(20, x - 25) for x in c_acc))

        frame_png = dest_clip.parent / f"{dest_clip.stem}_previs_plate.png"
        canvas.save(frame_png)
        dur = max(2.0, float(shot_plan.expected_duration_seconds or 6.0))
        mv_low = shot_plan.camera_movement.lower()
        if "lateral" in mv_low or "tracking" in mv_low:
            crop_vf = f"crop=1920:1080:'min(320,320*t/{dur:.2f})':90"
        elif "crane" in mv_low or "tilt" in mv_low:
            crop_vf = f"crop=1920:1080:160:'max(0,180-180*t/{dur:.2f})'"
        else:
            crop_vf = f"crop=1920:1080:'160+40*sin(t/{dur:.2f})':'90-30*(t/{dur:.2f})'"

        subprocess.run(
            [
                "ffmpeg", "-y", "-threads", "2", "-loop", "1", "-framerate", "24",
                "-i", str(frame_png), "-t", f"{dur:.2f}",
                "-vf", f"{crop_vf},format=yuv420p",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", str(dest_clip),
            ],
            check=True, capture_output=True,
        )
        try:
            frame_png.unlink(missing_ok=True)
        except Exception:
            pass


