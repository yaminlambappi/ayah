"""Vertex AI Model Registry with capabilities, pricing catalog, and live endpoint verification."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from google import genai
from pydantic import BaseModel, Field

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope, utcnow
from ayah.persistence.repositories import AIExecutionRepository

logger = logging.getLogger("ayah.providers.registry")


class ModelCapabilitySpec(BaseModel):
    role: str
    model_id: str
    provider: str = "vertex_ai"
    configured_location: str
    supported_locations: list[str] = Field(default_factory=list)
    modalities: list[str] = Field(default_factory=list)
    max_clip_duration_seconds: int | None = None
    supported_resolutions: list[str] = Field(default_factory=list)
    supported_aspect_ratios: list[str] = Field(default_factory=list)
    supports_reference_images: bool = False
    supports_audio_generation: bool = False
    supports_structured_output: bool = False
    pricing_config: dict[str, Any] = Field(default_factory=dict)
    availability_status: str = "unverified"
    verified_at: datetime | None = None
    notes: str = ""


KNOWN_MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "gemini-4-carbon": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["text", "image_understanding", "video_understanding", "audio_understanding", "structured_json"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": True,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00150,
            "output_usd_per_1k": 0.01200,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
    "gemini-4-argon": {
        "supported_locations": ["global", "asia-southeast1", "us-central1"],
        "modalities": ["text", "image_understanding", "video_understanding", "structured_json"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": True,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00040,
            "output_usd_per_1k": 0.00300,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
    "gemini-2.5-pro": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["text", "image_understanding", "video_understanding", "audio_understanding", "structured_json"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": True,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00125,
            "output_usd_per_1k": 0.01000,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
    "gemini-2.5-flash": {
        "supported_locations": ["global", "asia-southeast1", "us-central1"],
        "modalities": ["text", "image_understanding", "video_understanding", "structured_json"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": True,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00030,
            "output_usd_per_1k": 0.00250,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
    "gemini-3.5-flash": {
        "supported_locations": ["global", "asia-southeast1", "us-central1"],
        "modalities": ["text", "image_understanding", "video_understanding", "structured_json"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": True,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00035,
            "output_usd_per_1k": 0.00280,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
    "gemini-2.5-flash-image": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["image_generation", "text_to_image"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": ["1920x1080", "1080x1920", "1024x1024"],
        "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_image",
            "usd_per_image": 0.039,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "gemini-3.1-flash-image": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["image_generation", "text_to_image"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": ["1920x1080", "1080x1920", "1024x1024"],
        "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_image",
            "usd_per_image": 0.039,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "gemini-3-pro-image": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["image_generation", "text_to_image"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": ["1920x1080", "1080x1920", "1024x1024"],
        "supported_aspect_ratios": ["16:9", "9:16", "1:1"],
        "supports_reference_images": True,
        "supports_audio_generation": False,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_image",
            "usd_per_image": 0.060,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "veo-3.1-fast-generate-001": {
        "supported_locations": ["us-central1"],
        "modalities": ["text_to_video", "image_to_video", "reference_conditioned", "native_audio"],
        "max_clip_duration_seconds": 8,
        "supported_resolutions": ["1920x1080", "1280x720", "1080x1920", "720x1280"],
        "supported_aspect_ratios": ["16:9", "9:16"],
        "supports_reference_images": True,
        "supports_audio_generation": True,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_second",
            "usd_per_second": 0.10,
            "usd_per_second_with_audio": 0.15,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "veo-3.1-generate-001": {
        "supported_locations": ["us-central1"],
        "modalities": ["text_to_video", "image_to_video", "reference_conditioned", "native_audio"],
        "max_clip_duration_seconds": 8,
        "supported_resolutions": ["1920x1080", "1280x720", "1080x1920", "720x1280"],
        "supported_aspect_ratios": ["16:9", "9:16"],
        "supports_reference_images": True,
        "supports_audio_generation": True,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_second",
            "usd_per_second": 0.20,
            "usd_per_second_with_audio": 0.40,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "veo-3.1-lite-generate-001": {
        "supported_locations": ["us-central1"],
        "modalities": ["text_to_video", "image_to_video"],
        "max_clip_duration_seconds": 8,
        "supported_resolutions": ["1920x1080", "1280x720"],
        "supported_aspect_ratios": ["16:9", "9:16"],
        "supports_reference_images": True,
        "supports_audio_generation": True,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_second",
            "usd_per_second": 0.05,
            "usd_per_second_with_audio": 0.08,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "gemini-2.5-flash-tts": {
        "supported_locations": ["global", "us-central1"],
        "modalities": ["speech_synthesis"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": False,
        "supports_audio_generation": True,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.00050,
            "output_usd_per_1k": 0.01000,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "multimodalembedding@001": {
        "supported_locations": ["us-central1"],
        "modalities": ["image_embedding", "video_embedding", "text_embedding"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": False,
        "supports_audio_generation": False,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_image",
            "usd_per_image": 0.00010,
            "pricing_verified_at": "2026-12-27T00:00:00Z",
        },
    },
    "text-embedding-005": {
        "supported_locations": ["asia-southeast1", "us-central1"],
        "modalities": ["text_embedding"],
        "max_clip_duration_seconds": None,
        "supported_resolutions": [],
        "supported_aspect_ratios": [],
        "supports_reference_images": False,
        "supports_audio_generation": False,
        "supports_structured_output": False,
        "pricing_config": {
            "unit": "per_1k_tokens",
            "input_usd_per_1k": 0.000025,
            "output_usd_per_1k": 0.0,
            "pricing_verified_at": "2026-12-25T00:00:00Z",
        },
    },
}

class ModelRegistry:
    """Centralized registry for configured Vertex AI models, capabilities, pricing, and verification."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def list_configured_specs(self) -> list[ModelCapabilitySpec]:
        specs: list[ModelCapabilitySpec] = []
        for role, (model_id, location, _) in self.settings.configured_models_by_role().items():
            cat = KNOWN_MODEL_CATALOG.get(model_id, {})
            specs.append(
                ModelCapabilitySpec(
                    role=role,
                    model_id=model_id,
                    configured_location=location,
                    supported_locations=cat.get("supported_locations", [location]),
                    modalities=cat.get("modalities", [role]),
                    max_clip_duration_seconds=cat.get("max_clip_duration_seconds"),
                    supported_resolutions=cat.get("supported_resolutions", []),
                    supported_aspect_ratios=cat.get("supported_aspect_ratios", []),
                    supports_reference_images=bool(cat.get("supports_reference_images", False)),
                    supports_audio_generation=bool(cat.get("supports_audio_generation", False)),
                    supports_structured_output=bool(cat.get("supports_structured_output", False)),
                    pricing_config=cat.get("pricing_config", {}),
                )
            )
        return specs

    def get_spec_for_role(self, role: str) -> ModelCapabilitySpec:
        for spec in self.list_configured_specs():
            if spec.role == role:
                return spec
        raise ValueError(f"Unknown model role: {role}")

    def verify_all_configured_models(self, persist: bool = True) -> list[ModelCapabilitySpec]:
        import json
        import subprocess

        specs = self.list_configured_specs()
        clients: dict[str, genai.Client] = {}
        now = utcnow()

        # Check effective vertexai.allowedModels policy on the configured project
        allowed_values: set[str] = set()
        gcloud_bin = "/home/yamin/google-cloud-sdk/bin/gcloud"
        try:
            proc = subprocess.run(
                [
                    gcloud_bin,
                    "org-policies",
                    "describe",
                    "vertexai.allowedModels",
                    f"--project={self.settings.GOOGLE_CLOUD_PROJECT}",
                    "--effective",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and (proc.stdout or "").strip().startswith("{"):
                eff = json.loads(proc.stdout)
                for rule in eff.get("spec", {}).get("rules", []):
                    for val in rule.get("values", {}).get("allowedValues", []):
                        allowed_values.add(str(val).removeprefix("is:"))
        except Exception:
            pass

        for spec in specs:
            if not spec.model_id:
                spec.availability_status = "missing_model_id"
                continue
            try:
                if spec.configured_location not in clients:
                    clients[spec.configured_location] = genai.Client(
                        vertexai=True,
                        project=self.settings.GOOGLE_CLOUD_PROJECT,
                        location=spec.configured_location,
                    )
                client = clients[spec.configured_location]
                client.models.get(model=spec.model_id)
                expected_token = f"publishers/google/models/{spec.model_id}:predict"
                if allowed_values and expected_token not in allowed_values:
                    spec.availability_status = "restricted_by_org_policy"
                    spec.notes = (
                        f"Endpoint exists in '{spec.configured_location}', but '{expected_token}' is blocked by "
                        f"constraints/vertexai.allowedModels on project '{self.settings.GOOGLE_CLOUD_PROJECT}'."
                    )
                else:
                    spec.availability_status = "verified"
                    spec.verified_at = now
            except Exception as exc:
                spec.availability_status = "unavailable"
                spec.notes = str(exc)

        if persist:
            try:
                with session_scope(self.settings) as session:
                    repo = AIExecutionRepository(session)
                    for spec in specs:
                        repo.upsert_model_registry_entry(
                            role=spec.role,
                            model_id=spec.model_id,
                            location=spec.configured_location,
                            modalities=spec.modalities,
                            max_clip_duration_seconds=spec.max_clip_duration_seconds,
                            supported_resolutions=spec.supported_resolutions,
                            supported_aspect_ratios=spec.supported_aspect_ratios,
                            supports_reference_images=spec.supports_reference_images,
                            supports_audio_generation=spec.supports_audio_generation,
                            supports_structured_output=spec.supports_structured_output,
                            pricing_config=spec.pricing_config,
                            availability_status=spec.availability_status,
                            verified_at=spec.verified_at,
                        )
            except Exception as db_exc:
                logger.warning("Could not persist model registry verification: %s", db_exc)

        return specs


