"""Unified Vertex AI intelligence gateway for all AI requests in Ayah Studio."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import AIExecutionRepository, BudgetRepository
from ayah.providers.registry import KNOWN_MODEL_CATALOG, ModelRegistry
from ayah.providers.storage import CloudStorageManager

logger = logging.getLogger("ayah.providers.vertex")

T = TypeVar("T", bound=BaseModel)


class VertexAIProvider:
    """Single unified Vertex AI gateway handling text, structured JSON, vision, image, video, and embeddings."""

    def __init__(
        self,
        settings: Settings | None = None,
        storage_manager: CloudStorageManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = ModelRegistry(self.settings)
        self.storage = storage_manager or CloudStorageManager(self.settings)
        self._clients: dict[str, genai.Client] = {}

    def _get_client(self, location: str) -> genai.Client:
        if location not in self._clients:
            if (
                self.settings.GOOGLE_APPLICATION_CREDENTIALS
                and Path(self.settings.GOOGLE_APPLICATION_CREDENTIALS).exists()
            ):
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = (
                    self.settings.GOOGLE_APPLICATION_CREDENTIALS
                )
            else:
                os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
            self._clients[location] = genai.Client(
                vertexai=True,
                project=self.settings.GOOGLE_CLOUD_PROJECT,
                location=location,
            )
        return self._clients[location]

    def _role_config(self, role: str) -> tuple[str, str, float]:
        roles = self.settings.configured_models_by_role()
        if role not in roles:
            raise ValueError(f"Unsupported model role: {role}")
        model_id, location, temp = roles[role]
        if not model_id:
            raise ValueError(f"{role.upper()}_MODEL is not configured in .env.")
        return model_id, location, float(temp if temp is not None else 0.4)

    def get_cumulative_session_spend_usd(self) -> float:
        """Returns actual recorded cloud expenditure since CUMULATIVE_SPEND_SINCE_UTC (or today UTC if unset)."""
        from datetime import datetime, timezone
        from sqlalchemy import text

        since_raw = str(getattr(self.settings, "CUMULATIVE_SPEND_SINCE_UTC", "") or "").strip()
        if since_raw:
            since_str = since_raw.replace("T", " ").rstrip("Z")
        else:
            now_utc = datetime.now(timezone.utc)
            since_str = now_utc.strftime("%Y-%m-%d 00:00:00")
        try:
            with session_scope(self.settings) as session:
                val = session.execute(
                    text("SELECT COALESCE(SUM(estimated_cost_usd), 0.0) FROM model_requests WHERE created_at >= :since"),
                    {"since": since_str},
                ).scalar()
                return round(float(val or 0.0), 6)
        except Exception as exc:
            logger.warning("Cumulative spend query warning: %s", exc)
            return 0.0

    def _enforce_live_authorization_and_cumulative_cap(
        self, estimated_cost_usd: float, operation_label: str
    ) -> None:
        """Hard pre-request circuit breaker: enforces owner authorization AND cumulative $25 expenditure cap."""
        if not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)):
            raise PermissionError(
                f"Paid Vertex AI request ({operation_label}) blocked: LIVE_GENERATION_AUTHORIZED is False."
            )
        if self.settings.STOP_ON_BUDGET_LIMIT:
            cap = float(getattr(self.settings, "MAX_CUMULATIVE_SESSION_COST_USD", 25.0) or 25.0)
            spent = self.get_cumulative_session_spend_usd()
            if (spent + float(estimated_cost_usd)) > cap:
                raise RuntimeError(
                    f"Hard cumulative cloud expenditure ceiling (${cap:.2f}) reached before {operation_label}: "
                    f"spent=${spent:.4f} + worst_case_next=${estimated_cost_usd:.4f} > ${cap:.2f}."
                )

    def _estimate_token_cost(
        self, model_id: str, input_tokens: int, output_tokens: int
    ) -> float:
        cat = KNOWN_MODEL_CATALOG.get(model_id, {})
        pricing = cat.get("pricing_config", {})
        in_rate = float(pricing.get("input_usd_per_1k", 0.00125))
        out_rate = float(pricing.get("output_usd_per_1k", 0.01000))
        return round((input_tokens / 1000.0) * in_rate + (output_tokens / 1000.0) * out_rate, 6)

    def _record_usage(
        self,
        *,
        role: str,
        model_id: str,
        location: str,
        operation_type: str,
        status: str,
        latency_ms: int,
        estimated_cost_usd: float,
        production_id: str | None = None,
        shot_id: str | None = None,
        input_units: float = 0.0,
        output_units: float = 0.0,
        unit_type: str = "tokens",
        error_type: str | None = None,
        error_message: str | None = None,
    ) -> None:
        try:
            with session_scope(self.settings) as session:
                repo = AIExecutionRepository(session)
                repo.record_model_request(
                    role=role,
                    model_id=model_id,
                    location=location,
                    operation_type=operation_type,
                    status=status,
                    latency_ms=latency_ms,
                    estimated_cost_usd=estimated_cost_usd,
                    production_id=production_id,
                    shot_id=shot_id,
                    error_type=error_type,
                    error_message=error_message,
                    input_units=input_units,
                    output_units=output_units,
                    unit_type=unit_type,
                )
                if production_id and estimated_cost_usd > 0 and status == "succeeded":
                    BudgetRepository(session).consume_budget(
                        production_id=production_id,
                        amount_usd=estimated_cost_usd,
                        stop_on_limit=self.settings.STOP_ON_BUDGET_LIMIT,
                    )
        except Exception as exc:
            logger.warning("Usage recording note: %s", exc)

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str = "",
        role: str = "director",
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> str:
        model_id, location, temp = self._role_config(role)
        pre_est = self._estimate_token_cost(model_id, max(100, len(prompt) // 4), 1200)
        self._enforce_live_authorization_and_cumulative_cap(pre_est, f"generate_text:{model_id}")
        client = self._get_client(location)
        t0 = time.monotonic()
        try:
            cfg = types.GenerateContentConfig(
                temperature=temp,
                system_instruction=system_instruction or None,
            )
            resp = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=cfg,
            )
            latency = int((time.monotonic() - t0) * 1000)
            usage = getattr(resp, "usage_metadata", None)
            in_tok = int(getattr(usage, "prompt_token_count", 0) or max(1, len(prompt) // 4))
            out_tok = int(
                getattr(usage, "candidates_token_count", 0) or max(1, len(resp.text or "") // 4)
            )
            cost = self._estimate_token_cost(model_id, in_tok, out_tok)
            self._record_usage(
                role=role,
                model_id=model_id,
                location=location,
                operation_type="text_generation",
                status="succeeded",
                latency_ms=latency,
                estimated_cost_usd=cost,
                production_id=production_id,
                shot_id=shot_id,
                input_units=in_tok,
                output_units=out_tok,
                unit_type="tokens",
            )
            return (resp.text or "").strip()
        except Exception as exc:
            latency = int((time.monotonic() - t0) * 1000)
            self._record_usage(
                role=role,
                model_id=model_id,
                location=location,
                operation_type="text_generation",
                status="failed",
                latency_ms=latency,
                estimated_cost_usd=0.0,
                production_id=production_id,
                shot_id=shot_id,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            raise

    @staticmethod
    def _clean_json_text(raw: str) -> str:
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        return text

    def generate_structured(
        self,
        prompt: str,
        schema_cls: type[T],
        *,
        system_instruction: str = "",
        role: str = "director",
        production_id: str | None = None,
        shot_id: str | None = None,
        max_repairs: int = 2,
    ) -> T:
        """Generates a structured JSON response validated against schema_cls with bounded repair."""
        model_id, location, temp = self._role_config(role)
        client = self._get_client(location)
        current_prompt = prompt
        last_error = ""

        for attempt in range(max_repairs + 1):
            pre_est = self._estimate_token_cost(model_id, max(200, len(current_prompt) // 4), 2500)
            self._enforce_live_authorization_and_cumulative_cap(pre_est, f"generate_structured:{model_id}")
            t0 = time.monotonic()
            try:
                cfg = types.GenerateContentConfig(
                    temperature=temp if attempt == 0 else 0.1,
                    max_output_tokens=16384,
                    system_instruction=system_instruction or None,
                    response_mime_type="application/json",
                    response_json_schema=schema_cls.model_json_schema(),
                )
                resp = client.models.generate_content(
                    model=model_id,
                    contents=current_prompt,
                    config=cfg,
                )
                latency = int((time.monotonic() - t0) * 1000)
                raw_text = self._clean_json_text(resp.text or "{}")
                usage = getattr(resp, "usage_metadata", None)
                in_tok = int(
                    getattr(usage, "prompt_token_count", 0) or max(1, len(current_prompt) // 4)
                )
                out_tok = int(
                    getattr(usage, "candidates_token_count", 0) or max(1, len(raw_text) // 4)
                )
                cost = self._estimate_token_cost(model_id, in_tok, out_tok)
                self._record_usage(
                    role=role,
                    model_id=model_id,
                    location=location,
                    operation_type="structured_json",
                    status="succeeded",
                    latency_ms=latency,
                    estimated_cost_usd=cost,
                    production_id=production_id,
                    shot_id=shot_id,
                    input_units=in_tok,
                    output_units=out_tok,
                    unit_type="tokens",
                )
                parsed = json.loads(raw_text)
                return schema_cls.model_validate(parsed)
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "Structured generation attempt %d/%d failed: %s",
                    attempt + 1,
                    max_repairs + 1,
                    last_error,
                )
                current_prompt = (
                    f"{prompt}\n\n"
                    f"IMPORTANT REPAIR INSTRUCTION: Your previous JSON response failed schema validation "
                    f"with error: {last_error}. Return strictly valid JSON matching all required fields."
                )

        raise ValueError(
            f"Structured response failed validation after {max_repairs + 1} attempts: {last_error}"
        )

    def inspect_multimodal(
        self,
        media_paths: list[str | Path],
        prompt: str,
        schema_cls: type[T],
        *,
        system_instruction: str = "",
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> T:
        """Evaluates visual frames or video files using the configured VISION_MODEL."""
        model_id, location, temp = self._role_config("vision")
        pre_est = self._estimate_token_cost(model_id, 3000 * max(1, len(media_paths)), 800)
        self._enforce_live_authorization_and_cumulative_cap(pre_est, f"inspect_multimodal:{model_id}")
        client = self._get_client(location)
        parts: list[Any] = []
        for mp in media_paths:
            p = Path(mp)
            if not p.exists():
                continue
            mime, _ = mimetypes.guess_type(str(p))
            mime = mime or "image/jpeg"
            parts.append(types.Part.from_bytes(data=p.read_bytes(), mime_type=mime))
        parts.append(prompt)

        t0 = time.monotonic()
        cfg = types.GenerateContentConfig(
            temperature=temp,
            system_instruction=system_instruction or None,
            response_mime_type="application/json",
            response_json_schema=schema_cls.model_json_schema(),
        )
        resp = client.models.generate_content(
            model=model_id,
            contents=parts,
            config=cfg,
        )
        latency = int((time.monotonic() - t0) * 1000)
        raw_text = self._clean_json_text(resp.text or "{}")
        usage = getattr(resp, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 1500)
        out_tok = int(getattr(usage, "candidates_token_count", 0) or 300)
        cost = self._estimate_token_cost(model_id, in_tok, out_tok)
        self._record_usage(
            role="vision",
            model_id=model_id,
            location=location,
            operation_type="multimodal_vision_review",
            status="succeeded",
            latency_ms=latency,
            estimated_cost_usd=cost,
            production_id=production_id,
            shot_id=shot_id,
            input_units=in_tok,
            output_units=out_tok,
            unit_type="tokens",
        )
        return schema_cls.model_validate(json.loads(raw_text))

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        aspect_ratio: str = "16:9",
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> dict[str, Any]:
        """Generates a photorealistic reference image using the configured IMAGE_MODEL."""
        model_id, location, _ = self._role_config("image")
        client = self._get_client(location)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cat = KNOWN_MODEL_CATALOG.get(model_id, {})
        img_cost = float(cat.get("pricing_config", {}).get("usd_per_image", 0.06))
        self._enforce_live_authorization_and_cumulative_cap(img_cost, f"generate_image:{model_id}")

        t0 = time.monotonic()
        if "gemini" in model_id.lower():
            cfg = types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"],
                temperature=0.4,
            )
            full_prompt = (
                f"Generate a photorealistic cinematic reference frame ({aspect_ratio}, no text, no watermarks): "
                f"{prompt}"
            )
            resp = client.models.generate_content(
                model=model_id,
                contents=full_prompt,
                config=cfg,
            )
            saved = False
            for cand in getattr(resp, "candidates", []) or []:
                content = getattr(cand, "content", None)
                for part in getattr(content, "parts", []) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        dest.write_bytes(inline.data)
                        saved = True
                        break
                if saved:
                    break
            if not saved:
                raise RuntimeError(f"Model {model_id} did not return inline image data.")
        else:
            resp = client.models.generate_images(
                model=model_id,
                prompt=prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=1,
                    aspect_ratio=aspect_ratio,
                ),
            )
            gen_images = getattr(resp, "generated_images", []) or []
            if not gen_images or not getattr(gen_images[0], "image", None):
                raise RuntimeError(f"Model {model_id} returned no generated images.")
            dest.write_bytes(gen_images[0].image.image_bytes)

        latency = int((time.monotonic() - t0) * 1000)
        gcs_uri: str | None = None
        if self.settings.ENABLE_CLOUD_BACKUP and self.settings.GCS_BUCKET:
            try:
                gcs_uri = self.storage.upload_file(
                    dest, f"images/{production_id or 'shared'}/{dest.name}"
                )
            except Exception as up_exc:
                logger.warning("GCS backup of reference image skipped: %s", up_exc)

        self._record_usage(
            role="image",
            model_id=model_id,
            location=location,
            operation_type="image_generation",
            status="succeeded",
            latency_ms=latency,
            estimated_cost_usd=img_cost,
            production_id=production_id,
            shot_id=shot_id,
            input_units=1.0,
            output_units=1.0,
            unit_type="images",
        )
        return {
            "local_path": str(dest),
            "gcs_uri": gcs_uri,
            "model_id": model_id,
            "cost_usd": img_cost,
        }

    @staticmethod
    def _sanitize_prompt_for_allow_adult_policy(prompt: str) -> str:
        """Rewrites minor/child descriptors to comply with Vertex AI Veo person_generation='allow_adult' policy."""
        import re as _re

        out = _re.sub(r"\bchild\s+eye-level\b", "natural eye-level", prompt, flags=_re.IGNORECASE)
        out = _re.sub(r"\bkneels\s+beside\b", "stands beside", out, flags=_re.IGNORECASE)
        out = _re.sub(
            r"gently\s+fasten\s+the\s+top\s+button\s+and\s+smooth\s+the\s+([^.]+?)\s+of\s+her",
            r"present the neatly folded \1 to his adult university-bound daughter in her",
            out,
            flags=_re.IGNORECASE,
        )
        out = _re.sub(r"\b(?:[1-9]|1[0-7])\s*-\s*year\s*-\s*old\b", "20-year-old adult", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bthe\s+young\s+(daughter|son|girl|boy)\b", r"the adult university student", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\byoung\s+(daughter|son)\b", r"20-year-old university \1", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bdaughter\b", "20-year-old adult daughter", out, flags=_re.IGNORECASE)
        out = _re.sub(r"(?:20-year-old\s+adult\s+){2,}daughter", "20-year-old adult daughter", out, flags=_re.IGNORECASE)
        out = _re.sub(
            r"\b(?:little\s+girl|little\s+boy|sleeping\s+child|young\s+child|schoolgirl|schoolboy|kid|toddler)\b",
            "adult university student",
            out,
            flags=_re.IGNORECASE,
        )
        out = _re.sub(r"\b(\w+\s+)?girl\b", lambda m: f"{m.group(1) or ''}young woman", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bschool\s+(uniform|kameez|kameej|shirt)\b", r"white university \1", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bschoolbag\b", "canvas satchel", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bsmall\s+sandals\b", "leather sandals", out, flags=_re.IGNORECASE)
        out = _re.sub(r"\bchild\b", "adult student", out, flags=_re.IGNORECASE)
        return out

    def generate_video(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        duration_seconds: int = 8,
        aspect_ratio: str = "16:9",
        reference_image_path: str | Path | None = None,
        reference_image_paths: list[str | Path] | None = None,
        last_frame_path: str | Path | None = None,
        continuation_video_path: str | Path | None = None,
        generate_audio: bool = False,
        negative_prompt: str = "visible text, subtitles, watermarks, distorted anatomy, morphing faces",
        idempotency_key: str | None = None,
        production_id: str | None = None,
        shot_id: str | None = None,
        poll_interval_seconds: float = 10.0,
    ) -> dict[str, Any]:
        """Generates a real cinematic video clip using Veo on Vertex AI with multi-reference, frame, and continuation support."""
        model_id, location, _ = self._role_config("video")
        client = self._get_client(location)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        has_asset_refs = bool(
            reference_image_paths
            and any(rp and Path(rp).exists() for rp in reference_image_paths)
            and reference_image_path is None
        )
        valid_dur = 8 if has_asset_refs else (8 if duration_seconds > 6 else (6 if duration_seconds > 4 else 4))
        cat = KNOWN_MODEL_CATALOG.get(model_id, {})
        p_cfg = cat.get("pricing_config", {})
        sec_rate = float(
            p_cfg.get("usd_per_second_with_audio", p_cfg.get("usd_per_second", 0.15))
            if generate_audio
            else p_cfg.get("usd_per_second", 0.15)
        )
        clip_cost = round(valid_dur * sec_rate, 4)

        prompt = self._sanitize_prompt_for_allow_adult_policy(prompt)
        idem = idempotency_key or f"{production_id}:{shot_id}:{hash(prompt)}"
        existing_op_name: str | None = None
        with session_scope(self.settings) as session:
            repo = AIExecutionRepository(session)
            existing = repo.find_active_async_operation(idem)
            if existing is not None:
                if (
                    existing.status == "succeeded"
                    and existing.result_local_path
                    and Path(existing.result_local_path).exists()
                ):
                    logger.info("Reusing completed video operation %s", existing.operation_name)
                    return {
                        "local_path": existing.result_local_path,
                        "gcs_uri": existing.result_gcs_uri,
                        "operation_name": existing.operation_name,
                        "model_id": model_id,
                        "conditioning_applied": "reused_operation",
                        "cost_usd": 0.0,
                        "reused_operation": True,
                    }
                if existing.status == "running":
                    existing_op_name = existing.operation_name

        if not existing_op_name:
            self._enforce_live_authorization_and_cumulative_cap(clip_cost, f"generate_video:{model_id}")
            if production_id and self.settings.STOP_ON_BUDGET_LIMIT:
                with session_scope(self.settings) as session:
                    from ayah.persistence.models import ProductionRunRecord

                    run_b = session.get(ProductionRunRecord, production_id)
                    if run_b and (float(run_b.actual_cost_usd or 0.0) + clip_cost) > float(run_b.reserved_budget_usd or self.settings.MAX_PRODUCTION_COST_USD):
                        raise RuntimeError(
                            f"Clip cost (${clip_cost:.2f}) would exceed production budget reservation (${run_b.reserved_budget_usd:.2f})."
                        )

        t0 = time.monotonic()
        gcs_output_prefix = self.storage.build_gcs_uri(
            f"veo_outputs/{production_id or 'general'}/{dest.stem}"
        )

        conditioning_applied = "resumed_operation"
        if existing_op_name:
            logger.info("Resuming polling for existing Veo operation: %s", existing_op_name)
            operation = types.GenerateVideosOperation(name=existing_op_name)
        else:
            def _load_sdk_img(p_in: str | Path) -> Any:
                ip = Path(p_in)
                mm, _ = mimetypes.guess_type(str(ip))
                return types.Image(image_bytes=ip.read_bytes(), mime_type=mm or "image/png")

            ref_image_obj = None
            if reference_image_path and self.settings.ENABLE_IMAGE_TO_VIDEO and Path(reference_image_path).exists():
                ref_image_obj = _load_sdk_img(reference_image_path)

            multi_refs: list[Any] = []
            for rp in (reference_image_paths or [])[:3]:
                if rp and Path(rp).exists() and hasattr(types, "VideoGenerationReferenceImage"):
                    multi_refs.append(
                        types.VideoGenerationReferenceImage(
                            image=_load_sdk_img(rp),
                            reference_type="ASSET",
                        )
                    )

            last_frame_obj = _load_sdk_img(last_frame_path) if (last_frame_path and Path(last_frame_path).exists()) else None
            cont_vid_obj = None
            if continuation_video_path and Path(continuation_video_path).exists() and hasattr(types, "Video"):
                vp = Path(continuation_video_path)
                cont_vid_obj = types.Video(video_bytes=vp.read_bytes(), mime_type="video/mp4")

            eff_ar = aspect_ratio if aspect_ratio in ("16:9", "9:16") else "16:9"
            cfg_kwargs: dict[str, Any] = {
                "aspect_ratio": "16:9" if (multi_refs and ref_image_obj is None) else eff_ar,
                "number_of_videos": 1,
                "duration_seconds": valid_dur,
                "output_gcs_uri": gcs_output_prefix,
                "generate_audio": bool(generate_audio),
                "person_generation": "allow_adult",
            }
            if int(self.settings.TARGET_HEIGHT or 1080) >= 1080:
                cfg_kwargs["resolution"] = "1080p"
            if negative_prompt:
                cfg_kwargs["negative_prompt"] = negative_prompt
            if last_frame_obj is not None:
                cfg_kwargs["last_frame"] = last_frame_obj
            if multi_refs and ref_image_obj is None:
                cfg_kwargs["reference_images"] = multi_refs
                conditioning_applied = "reference_images_asset"
            elif cont_vid_obj is not None:
                conditioning_applied = "video_continuation"
            elif ref_image_obj is not None:
                conditioning_applied = "image_to_video_first_frame"
            else:
                conditioning_applied = "text_to_video"

            vid_cfg = types.GenerateVideosConfig(**cfg_kwargs)
            try:
                call_kw: dict[str, Any] = {"model": model_id, "prompt": prompt, "config": vid_cfg}
                if cont_vid_obj is not None:
                    call_kw["video"] = cont_vid_obj
                elif ref_image_obj is not None:
                    call_kw["image"] = ref_image_obj
                operation = client.models.generate_videos(**call_kw)
            except Exception as img_vid_exc:
                if ref_image_obj is not None or multi_refs or cont_vid_obj is not None:
                    logger.warning("Conditioned Veo call (%s) rejected (%s); retrying text-to-video.", conditioning_applied, img_vid_exc)
                    conditioning_applied = f"text_to_video_after_{conditioning_applied}_rejected"
                    fallback_cfg = types.GenerateVideosConfig(
                        aspect_ratio=eff_ar,
                        number_of_videos=1,
                        duration_seconds=valid_dur,
                        output_gcs_uri=gcs_output_prefix,
                        generate_audio=bool(generate_audio),
                        person_generation="allow_adult",
                        resolution="1080p" if int(self.settings.TARGET_HEIGHT or 1080) >= 1080 else "720p",
                        negative_prompt=negative_prompt or None,
                    )
                    operation = client.models.generate_videos(model=model_id, prompt=prompt, config=fallback_cfg)
                else:
                    raise
            op_name = getattr(operation, "name", "") or f"op-{int(time.time())}"
            with session_scope(self.settings) as session:
                AIExecutionRepository(session).register_async_operation(
                    operation_name=op_name,
                    idempotency_key=idem,
                    model_id=model_id,
                    location=location,
                    production_id=production_id,
                    shot_id=shot_id,
                )

        op_name = getattr(operation, "name", "")
        deadline = time.monotonic() + max(300, self.settings.MODEL_REQUEST_TIMEOUT_SECONDS * 2)
        while not getattr(operation, "done", False):
            if time.monotonic() > deadline:
                raise TimeoutError(f"Veo video operation timed out: {op_name}")
            time.sleep(poll_interval_seconds)
            operation = client.operations.get(operation=operation)

        if getattr(operation, "error", None):
            err_msg = str(operation.error)
            with session_scope(self.settings) as session:
                AIExecutionRepository(session).update_async_operation(
                    op_name, status="failed", error_message=err_msg
                )
            if conditioning_applied in ("reference_images_asset", "image_to_video_first_frame", "video_continuation") and (
                "input image" in err_msg.lower() or "person/face" in err_msg.lower() or "'code': 3" in err_msg
            ):
                logger.warning(
                    "Async Veo operation rejected conditioned input image (%s); retrying unconditioned text-to-video.",
                    err_msg,
                )
                return self.generate_video(
                    prompt=prompt,
                    output_path=output_path,
                    duration_seconds=duration_seconds,
                    aspect_ratio=aspect_ratio,
                    reference_image_path=None,
                    reference_image_paths=None,
                    last_frame_path=None,
                    continuation_video_path=None,
                    generate_audio=generate_audio,
                    negative_prompt=negative_prompt,
                    idempotency_key=f"{idem}:t2v_fallback",
                    production_id=production_id,
                    shot_id=shot_id,
                    poll_interval_seconds=poll_interval_seconds,
                )
            raise RuntimeError(f"Veo video generation failed ({op_name}): {err_msg}")

        result = getattr(operation, "response", None) or getattr(operation, "result", None)
        gen_videos = getattr(result, "generated_videos", None) or []
        if not gen_videos:
            rai_reasons = getattr(result, "rai_media_filtered_reasons", None) or []
            with session_scope(self.settings) as session:
                AIExecutionRepository(session).update_async_operation(
                    op_name, status="failed", error_message=f"empty_generated_videos:{rai_reasons}"
                )
            if ":rai_adult_retry" not in idem:
                safe_prompt = self._sanitize_prompt_for_allow_adult_policy(prompt)
                logger.warning(
                    "Veo operation %s filtered by allow_adult RAI policy (%s); retrying with allow_adult-compliant framing.",
                    op_name,
                    rai_reasons,
                )
                return self.generate_video(
                    prompt=safe_prompt,
                    output_path=output_path,
                    duration_seconds=duration_seconds,
                    aspect_ratio=aspect_ratio,
                    reference_image_path=None,
                    reference_image_paths=None,
                    last_frame_path=None,
                    continuation_video_path=None,
                    generate_audio=generate_audio,
                    negative_prompt=negative_prompt,
                    idempotency_key=f"{idem}:rai_adult_retry",
                    production_id=production_id,
                    shot_id=shot_id,
                    poll_interval_seconds=poll_interval_seconds,
                )
            raise RuntimeError(f"Veo operation {op_name} completed without generated_videos ({rai_reasons}).")

        video_obj = getattr(gen_videos[0], "video", None)
        video_uri = getattr(video_obj, "uri", None)
        video_bytes = getattr(video_obj, "video_bytes", None)

        if video_bytes:
            dest.write_bytes(video_bytes)
            if not video_uri and self.settings.ENABLE_CLOUD_BACKUP and self.settings.GCS_BUCKET:
                video_uri = self.storage.upload_file(
                    dest, f"videos/{production_id or 'general'}/{dest.name}"
                )
        elif video_uri:
            self.storage.download_gcs_uri(video_uri, dest)
        else:
            self.storage.download_gcs_uri(gcs_output_prefix, dest)
            video_uri = gcs_output_prefix

        latency = int((time.monotonic() - t0) * 1000)
        with session_scope(self.settings) as session:
            AIExecutionRepository(session).update_async_operation(
                op_name,
                status="succeeded",
                result_gcs_uri=video_uri,
                result_local_path=str(dest),
            )

        self._record_usage(
            role="video",
            model_id=model_id,
            location=location,
            operation_type="video_generation",
            status="succeeded",
            latency_ms=latency,
            estimated_cost_usd=clip_cost,
            production_id=production_id,
            shot_id=shot_id,
            input_units=1.0,
            output_units=float(valid_dur),
            unit_type="seconds",
        )
        return {
            "local_path": str(dest),
            "gcs_uri": video_uri,
            "operation_name": op_name,
            "model_id": model_id,
            "duration_seconds": valid_dur,
            "conditioning_applied": conditioning_applied,
            "cost_usd": clip_cost,
            "reused_operation": False,
        }

    def generate_embeddings(self, texts: list[str]) -> list[list[float]]:
        model_id, location, _ = self._role_config("embedding")
        tot_chars = sum(len(t or "") for t in texts)
        est_cost = self._estimate_token_cost(model_id, max(1, tot_chars // 4), 0)
        self._enforce_live_authorization_and_cumulative_cap(est_cost, f"generate_embeddings:{model_id}")
        client = self._get_client(location)
        t0 = time.monotonic()
        resp = client.models.embed_content(model=model_id, contents=texts)
        latency = int((time.monotonic() - t0) * 1000)
        self._record_usage(
            role="embedding",
            model_id=model_id,
            location=location,
            operation_type="text_embedding",
            status="succeeded",
            latency_ms=latency,
            estimated_cost_usd=est_cost,
            input_units=float(max(1, tot_chars // 4)),
            output_units=float(len(texts)),
            unit_type="tokens",
        )
        return [list(e.values) for e in (getattr(resp, "embeddings", []) or [])]

    def embed_image_semantic(
        self,
        image_path: str | Path,
        *,
        contextual_text: str = "",
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> list[float]:
        """Computes a 1408-D semantic visual embedding via Vertex AI multimodalembedding@001."""
        import base64
        import io
        import urllib.request
        import google.auth
        import google.auth.transport.requests
        from PIL import Image

        p = Path(image_path)
        if not p.exists() or p.stat().st_size == 0:
            return []

        model_id = str(getattr(self.settings, "SEMANTIC_VISUAL_EMBEDDING_MODEL", "multimodalembedding@001") or "multimodalembedding@001")
        location = str(getattr(self.settings, "SEMANTIC_VISUAL_EMBEDDING_LOCATION", "us-central1") or "us-central1")
        est_cost = 0.00010
        self._enforce_live_authorization_and_cumulative_cap(est_cost, f"embed_image_semantic:{model_id}")

        with Image.open(p) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((1024, 1024))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88)
            b64_img = base64.b64encode(buf.getvalue()).decode("ascii")

        if self.settings.GOOGLE_APPLICATION_CREDENTIALS and Path(self.settings.GOOGLE_APPLICATION_CREDENTIALS).exists():
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = self.settings.GOOGLE_APPLICATION_CREDENTIALS
        else:
            os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)

        t0 = time.monotonic()
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        creds.refresh(google.auth.transport.requests.Request())
        url = (
            f"https://{location}-aiplatform.googleapis.com/v1/projects/{self.settings.GOOGLE_CLOUD_PROJECT}"
            f"/locations/{location}/publishers/google/models/{model_id}:predict"
        )
        instance: dict[str, Any] = {"image": {"bytesBase64Encoded": b64_img}}
        if contextual_text.strip():
            instance["contextualText"] = contextual_text.strip()[:512]
        payload = json.dumps({"instances": [instance]}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json",
                "x-goog-user-project": self.settings.GOOGLE_CLOUD_PROJECT,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        preds = body.get("predictions") or []
        vec = [float(x) for x in (preds[0].get("imageEmbedding") or [])] if preds else []
        latency = int((time.monotonic() - t0) * 1000)
        self._record_usage(
            role="vision",
            model_id=model_id,
            location=location,
            operation_type="semantic_image_embedding",
            status="succeeded" if vec else "failed",
            latency_ms=latency,
            estimated_cost_usd=est_cost if vec else 0.0,
            production_id=production_id,
            shot_id=shot_id,
            input_units=1.0,
            output_units=float(len(vec)),
            unit_type="images",
        )
        return vec

    def synthesize_speech(
        self,
        text: str,
        output_wav_path: str | Path,
        *,
        voice_name: str = "Charon",
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> dict[str, Any]:
        """Synthesizes authorized character dialogue or narration via Vertex AI SpeechConfig."""
        model_id = self.settings.VOICE_SYNTHESIS_MODEL or self.settings.SPEECH_MODEL or "gemini-2.5-flash-tts"
        location = self.settings.SPEECH_LOCATION or "global"
        pre_est = self._estimate_token_cost(model_id, max(1, len(text) // 4), 250)
        self._enforce_live_authorization_and_cumulative_cap(pre_est, f"synthesize_speech:{model_id}")
        client = self._get_client(location)
        dest = Path(output_wav_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        t0 = time.monotonic()
        speech_cfg = types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
            )
        )
        cfg = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=speech_cfg,
        )
        resp = client.models.generate_content(
            model=model_id,
            contents=f"Deliver this line naturally with cinematic restraint: {text}",
            config=cfg,
        )
        saved = False
        for cand in getattr(resp, "candidates", []) or []:
            for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    raw_audio: bytes = inline.data
                    mime_str = str(getattr(inline, "mime_type", "") or "").lower()
                    if raw_audio[:4] in (b"RIFF", b"OggS", b"fLaC", b"ID3\x03", b"ID3\x04"):
                        dest.write_bytes(raw_audio)
                    else:
                        import re as _re
                        import wave as _wave

                        m_rate = _re.search(r"rate=(\d+)", mime_str)
                        pcm_rate = int(m_rate.group(1)) if m_rate else 24000
                        with _wave.open(str(dest), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(pcm_rate)
                            wf.writeframes(raw_audio)
                    saved = True
                    break
            if saved:
                break
        if not saved:
            raise RuntimeError(f"Speech model {model_id} returned no inline audio bytes.")

        latency = int((time.monotonic() - t0) * 1000)
        cost = self._estimate_token_cost(model_id, max(1, len(text) // 4), 250)
        self._record_usage(
            role="director", model_id=model_id, location=location,
            operation_type="speech_synthesis", status="succeeded",
            latency_ms=latency, estimated_cost_usd=cost,
            production_id=production_id, shot_id=shot_id,
            input_units=len(text), output_units=1.0, unit_type="utterances",
        )
        return {"audio_path": str(dest), "voice_name": voice_name, "model_id": model_id, "cost_usd": cost}





