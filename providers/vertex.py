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
        img_cost = float(cat.get("pricing_config", {}).get("usd_per_image", 0.04))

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

    def generate_video(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        duration_seconds: int = 8,
        aspect_ratio: str = "16:9",
        reference_image_path: str | Path | None = None,
        idempotency_key: str | None = None,
        production_id: str | None = None,
        shot_id: str | None = None,
        poll_interval_seconds: float = 10.0,
    ) -> dict[str, Any]:
        """Generates a real cinematic video clip using Veo on Vertex AI with durable operation persistence."""
        model_id, location, _ = self._role_config("video")
        client = self._get_client(location)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        valid_dur = 8 if duration_seconds > 6 else (6 if duration_seconds > 4 else 4)
        cat = KNOWN_MODEL_CATALOG.get(model_id, {})
        sec_rate = float(cat.get("pricing_config", {}).get("usd_per_second", 0.15))
        clip_cost = round(valid_dur * sec_rate, 4)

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
                        "cost_usd": 0.0,
                        "reused_operation": True,
                    }
                if existing.status == "running":
                    existing_op_name = existing.operation_name

        t0 = time.monotonic()
        gcs_output_prefix = self.storage.build_gcs_uri(
            f"veo_outputs/{production_id or 'general'}/{dest.stem}"
        )

        if existing_op_name:
            logger.info("Resuming polling for existing Veo operation: %s", existing_op_name)
            operation = types.GenerateVideosOperation(name=existing_op_name)
        else:
            ref_image_obj = None
            if (
                reference_image_path
                and self.settings.ENABLE_IMAGE_TO_VIDEO
                and Path(reference_image_path).exists()
            ):
                img_path = Path(reference_image_path)
                try:
                    ref_image_obj = types.Image.from_file(location=str(img_path))
                except Exception:
                    mime, _ = mimetypes.guess_type(str(img_path))
                    ref_image_obj = types.Image(
                        image_bytes=img_path.read_bytes(),
                        mime_type=mime or "image/png",
                    )

            vid_cfg = types.GenerateVideosConfig(
                aspect_ratio=aspect_ratio if aspect_ratio in ("16:9", "9:16") else "16:9",
                number_of_videos=1,
                duration_seconds=valid_dur,
                output_gcs_uri=gcs_output_prefix,
                generate_audio=False,
            )
            try:
                operation = client.models.generate_videos(
                    model=model_id,
                    prompt=prompt,
                    image=ref_image_obj,
                    config=vid_cfg,
                )
            except Exception as img_vid_exc:
                if ref_image_obj is not None:
                    logger.warning(
                        "Image-to-video call rejected image input (%s); falling back to text-to-video.",
                        img_vid_exc,
                    )
                    operation = client.models.generate_videos(
                        model=model_id,
                        prompt=prompt,
                        config=vid_cfg,
                    )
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
            raise RuntimeError(f"Veo video generation failed ({op_name}): {err_msg}")

        result = getattr(operation, "response", None) or getattr(operation, "result", None)
        gen_videos = getattr(result, "generated_videos", None) or []
        if not gen_videos:
            raise RuntimeError(f"Veo operation {op_name} completed without generated_videos.")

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
            "cost_usd": clip_cost,
            "reused_operation": False,
        }

    def generate_embeddings(self, texts: list[str]) -> list[list[float]]:
        model_id, location, _ = self._role_config("embedding")
        client = self._get_client(location)
        resp = client.models.embed_content(model=model_id, contents=texts)
        return [list(e.values) for e in (getattr(resp, "embeddings", []) or [])]




