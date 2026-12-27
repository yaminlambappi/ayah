"""Centralized environment configuration and secret-redacted logging for Ayah Studio."""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = PACKAGE_DIR if (PACKAGE_DIR / "pyproject.toml").exists() else PACKAGE_DIR.parent
DEFAULT_ENV_PATH = (PACKAGE_DIR / ".env") if (PACKAGE_DIR / ".env").exists() else (WORKSPACE_ROOT / ".env")

SECRET_FIELD_PATTERNS = (
    "password",
    "secret",
    "token",
    "private_key",
    "client_key",
    "credentials",
)


class SecretRedactingFilter(logging.Filter):
    """Redacts known secrets and credentials from all structured log messages."""

    def __init__(self, secrets: list[str] | None = None) -> None:
        super().__init__()
        self._secrets = [s for s in (secrets or []) if s and len(s) >= 4]
        self._kv_pattern = re.compile(
            r"(?i)(password|secret|token|api_key|client_key)\s*([=:])\s*([^\s,;\"']+)"
        )

    def redact_text(self, text: str) -> str:
        out = text
        for secret in self._secrets:
            if secret in out:
                out = out.replace(secret, "***REDACTED***")
        out = self._kv_pattern.sub(r"\1\2***REDACTED***", out)
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redact_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.redact_text(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (self.redact_text(v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
        return True


class Settings(BaseSettings):
    """Strongly typed operational settings loaded from .env."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: Any,
        env_settings: Any,
        dotenv_settings: Any,
        file_secret_settings: Any,
    ) -> tuple[Any, ...]:
        return (init_settings, dotenv_settings, env_settings, file_secret_settings)

    APP_NAME: str = "AyahStudio"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    APP_TIMEZONE: str = "Asia/Dhaka"

    AI_PROVIDER: str = "vertex_ai"
    GOOGLE_GENAI_USE_VERTEXAI: bool = True
    GOOGLE_CLOUD_PROJECT: str = Field(default="")
    GOOGLE_CLOUD_LOCATION: str = Field(default="asia-southeast1")
    GOOGLE_APPLICATION_CREDENTIALS: str = Field(default="")

    GCS_BUCKET: str = Field(default="")
    GCS_PREFIX: str = "ayah-studio"
    GCS_STORAGE_CLASS: str = "STANDARD"
    GCS_AUTO_CREATE_BUCKET: bool = False

    DIRECTOR_MODEL: str = Field(default="")
    REASONING_MODEL: str = Field(default="")
    IMAGE_MODEL: str = Field(default="")
    VIDEO_MODEL: str = Field(default="")
    VIDEO_PREVIEW_MODEL: str = Field(default="veo-3.1-fast-generate-001")
    VISION_MODEL: str = Field(default="")
    EMBEDDING_MODEL: str = Field(default="")

    DIRECTOR_LOCATION: str = "global"
    REASONING_LOCATION: str = "global"
    IMAGE_LOCATION: str = "global"
    VIDEO_LOCATION: str = "us-central1"
    VIDEO_PREVIEW_LOCATION: str = "us-central1"
    VISION_LOCATION: str = "global"
    EMBEDDING_LOCATION: str = "asia-southeast1"

    DIRECTOR_TEMPERATURE: float = 0.7
    REASONING_TEMPERATURE: float = 0.3
    VISION_TEMPERATURE: float = 0.1

    MODEL_AUTO_DISCOVERY: bool = True
    MODEL_AUTO_UPGRADE: bool = False
    ALLOW_MODEL_FALLBACK: bool = False
    MODEL_REQUEST_TIMEOUT_SECONDS: int = 300
    MODEL_MAX_RETRIES: int = 3

    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_DATABASE: str = "ayah_studio"
    DB_USERNAME: str = "ayah"
    DB_PASSWORD: str = Field(default="")
    DB_CHARSET: str = "utf8mb4"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE_SECONDS: int = 1800

    PRODUCTION_MODE: str = "quran"
    QUALITY_MODE: str = "maximum"
    MAX_VIDEO_DURATION_SECONDS: int = 0
    TARGET_WIDTH: int = 1920
    TARGET_HEIGHT: int = 1080
    TARGET_FPS: int = 24
    TARGET_ASPECT_RATIO: str = "16:9"
    MAX_PARALLEL_GENERATIONS: int = 3
    MAX_PARALLEL_DOWNLOADS: int = 4
    TARGET_SHOT_DURATION_SECONDS: int = 8

    ENABLE_REFERENCE_IMAGES: bool = True
    ENABLE_IMAGE_TO_VIDEO: bool = True
    ENABLE_ASSET_REUSE: bool = True
    ENABLE_CONTINUITY_CHECK: bool = True
    ENABLE_CHECKPOINTS: bool = True
    AUTO_RESUME: bool = True
    LIVE_GENERATION_AUTHORIZED: bool = False
    ENABLE_BACKGROUND_AUTONOMOUS_WORKER: bool = True
    MAX_RENDER_MEMORY_CHUNK_SEGMENTS: int = 16
    VOICE_SYNTHESIS_MODEL: str = ""
    SPEECH_MODEL: str = "gemini-2.5-flash-tts"
    SPEECH_LOCATION: str = "global"
    ENABLE_NATIVE_VIDEO_AUDIO: bool = True
    SEMANTIC_VISUAL_EMBEDDING_MODEL: str = "multimodalembedding@001"
    SEMANTIC_VISUAL_EMBEDDING_LOCATION: str = "us-central1"
    DEFAULT_VOICE_PROFILES: str = "Charon,Aoede,Fenrir,Kore"

    QUALITY_THRESHOLD: float = 0.82
    MAX_SHOT_RETRIES: int = 2
    ENABLE_VISUAL_REVIEW: bool = True
    ENABLE_TECHNICAL_REVIEW: bool = True
    ENABLE_RELIGIOUS_REVIEW: bool = True
    ENABLE_HUMAN_REVIEW: bool = True
    REJECT_VISIBLE_ARTIFACTS: bool = True
    REJECT_UNINTENDED_TEXT: bool = True
    REJECT_INACCURATE_RELIGIOUS_CONTENT: bool = True

    BUDGET_MODE: str = "adaptive"
    MAX_PRODUCTION_COST_USD: float = 25.0
    MAX_DAILY_COST_USD: float = 50.0
    MAX_CUMULATIVE_SESSION_COST_USD: float = 25.0
    CUMULATIVE_SPEND_SINCE_UTC: str = ""
    STOP_ON_BUDGET_LIMIT: bool = True
    GENERATION_RETRY_RESERVE_PERCENT: float = 20.0
    REQUIRE_COST_ESTIMATE: bool = True

    QURAN_TEXT_SOURCE: str = "tanzil_uthmani_alquran_cloud_v1"
    QURAN_TRANSLATION_SOURCE: str = "en.sahih,bn.bengali"
    TAFSIR_SOURCE: str = "ibn_kathir_en_169,ar_muyassar_16"
    RECITATION_SOURCE: str = "islamic_network_everyayah_v1"
    DEFAULT_RECITER: str = "ar.alafasy"
    SUBTITLE_LANGUAGES: str = "ar,en,bn"

    VERIFY_QURAN_TEXT: bool = True
    ENABLE_BACKGROUND_MUSIC: bool = False
    ENABLE_ENVIRONMENTAL_AUDIO: bool = True
    ENABLE_SYNTHETIC_RECITATION: bool = False
    ALLOW_PROPHET_DEPICTION: bool = False
    ALLOW_ANGEL_DEPICTION: bool = False
    ALLOW_DIVINE_DEPICTION: bool = False

    AUDIO_SAMPLE_RATE: int = 48000
    AUDIO_CHANNELS: int = 2
    AUDIO_TARGET_LUFS: float = -16.0
    PRESERVE_RECITATION_INTEGRITY: bool = True
    ENABLE_AUDIO_DUCKING: bool = True

    DATA_DIRECTORY: str = "data"
    ASSET_DIRECTORY: str = "assets"
    OUTPUT_DIRECTORY: str = "productions"
    TEMP_DIRECTORY: str = "tmp"
    LOG_DIRECTORY: str = "logs"

    ENABLE_ASSET_HASHING: bool = True
    ENABLE_ASSET_DEDUPLICATION: bool = True
    ENABLE_CLOUD_BACKUP: bool = True

    AUTO_PUBLISH: bool = False
    REQUIRE_PUBLISH_APPROVAL: bool = True
    YOUTUBE_ENABLED: bool = False
    YOUTUBE_CLIENT_ID: str = ""
    YOUTUBE_CLIENT_SECRET: str = ""
    YOUTUBE_REFRESH_TOKEN: str = ""
    FACEBOOK_ENABLED: bool = False
    FACEBOOK_PAGE_ID: str = ""
    FACEBOOK_ACCESS_TOKEN: str = ""
    INSTAGRAM_ENABLED: bool = False
    INSTAGRAM_ACCOUNT_ID: str = ""
    INSTAGRAM_ACCESS_TOKEN: str = ""
    TIKTOK_ENABLED: bool = False
    TIKTOK_CLIENT_KEY: str = ""
    TIKTOK_CLIENT_SECRET: str = ""
    TIKTOK_ACCESS_TOKEN: str = ""

    HOST: str = "127.0.0.1"
    PORT: int = 7860
    ENABLE_PUBLIC_ACCESS: bool = False

    @field_validator("AI_PROVIDER")
    @classmethod
    def validate_ai_provider(cls, v: str) -> str:
        if v != "vertex_ai":
            raise ValueError("AI_PROVIDER must be 'vertex_ai' per architectural constitution.")
        return v

    @field_validator("DB_USERNAME")
    @classmethod
    def validate_db_username(cls, v: str) -> str:
        if v.strip().lower() == "root":
            raise ValueError(
                "DB_USERNAME cannot be 'root'. Use a dedicated least-privilege database user ('ayah')."
            )
        return v

    @model_validator(mode="after")
    def validate_religious_and_operational_invariants(self) -> "Settings":
        if self.ALLOW_DIVINE_DEPICTION:
            raise ValueError("ALLOW_DIVINE_DEPICTION must always be False.")
        if self.ALLOW_PROPHET_DEPICTION:
            raise ValueError("ALLOW_PROPHET_DEPICTION must be False.")
        if self.ALLOW_ANGEL_DEPICTION:
            raise ValueError("ALLOW_ANGEL_DEPICTION must be False.")
        if self.ENABLE_SYNTHETIC_RECITATION:
            raise ValueError(
                "ENABLE_SYNTHETIC_RECITATION must be False; authentic recitation is mandatory."
            )
        if not self.VERIFY_QURAN_TEXT:
            raise ValueError("VERIFY_QURAN_TEXT must be True.")
        if not self.PRESERVE_RECITATION_INTEGRITY:
            raise ValueError("PRESERVE_RECITATION_INTEGRITY must be True.")
        if self.MAX_VIDEO_DURATION_SECONDS < 0:
            raise ValueError("MAX_VIDEO_DURATION_SECONDS cannot be negative (0 = unlimited).")
        if self.MAX_PRODUCTION_COST_USD <= 0 or self.MAX_DAILY_COST_USD <= 0:
            raise ValueError("Budget limits must be positive USD amounts.")
        return self

    @property
    def effective_max_duration_seconds(self) -> int | None:
        return None if self.MAX_VIDEO_DURATION_SECONDS == 0 else self.MAX_VIDEO_DURATION_SECONDS

    @property
    def subtitle_language_list(self) -> list[str]:
        return [lang.strip() for lang in self.SUBTITLE_LANGUAGES.split(",") if lang.strip()]

    @property
    def translation_editions_list(self) -> list[str]:
        return [ed.strip() for ed in self.QURAN_TRANSLATION_SOURCE.split(",") if ed.strip()]

    @property
    def tafsir_sources_list(self) -> list[str]:
        return [src.strip() for src in self.TAFSIR_SOURCE.split(",") if src.strip()]

    @property
    def sqlalchemy_database_uri(self) -> str:
        encoded_pass = quote_plus(self.DB_PASSWORD)
        return (
            f"mysql+pymysql://{self.DB_USERNAME}:{encoded_pass}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"
            f"?charset={self.DB_CHARSET}"
        )

    @property
    def redacted_database_uri(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USERNAME}:***REDACTED***"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"
            f"?charset={self.DB_CHARSET}"
        )

    def resolve_dir(self, rel_or_abs: str) -> Path:
        p = Path(rel_or_abs)
        target = p if p.is_absolute() else (WORKSPACE_ROOT / p)
        target.mkdir(parents=True, exist_ok=True)
        return target

    @property
    def data_dir(self) -> Path:
        return self.resolve_dir(self.DATA_DIRECTORY)

    @property
    def asset_dir(self) -> Path:
        return self.resolve_dir(self.ASSET_DIRECTORY)

    @property
    def output_dir(self) -> Path:
        return self.resolve_dir(self.OUTPUT_DIRECTORY)

    @property
    def temp_dir(self) -> Path:
        return self.resolve_dir(self.TEMP_DIRECTORY)

    @property
    def log_dir(self) -> Path:
        return self.resolve_dir(self.LOG_DIRECTORY)

    def configured_models_by_role(self) -> dict[str, tuple[str, str, float | None]]:
        return {
            "director": (self.DIRECTOR_MODEL, self.DIRECTOR_LOCATION, self.DIRECTOR_TEMPERATURE),
            "reasoning": (
                self.REASONING_MODEL,
                self.REASONING_LOCATION,
                self.REASONING_TEMPERATURE,
            ),
            "image": (self.IMAGE_MODEL, self.IMAGE_LOCATION, None),
            "video": (self.VIDEO_MODEL, self.VIDEO_LOCATION, None),
            "vision": (self.VISION_MODEL, self.VISION_LOCATION, self.VISION_TEMPERATURE),
            "embedding": (self.EMBEDDING_MODEL, self.EMBEDDING_LOCATION, None),
        }

    def validate_operational_readiness(self) -> list[str]:
        errors: list[str] = []
        if not self.GOOGLE_CLOUD_PROJECT:
            errors.append("GOOGLE_CLOUD_PROJECT is not set in .env.")
        if not self.GCS_BUCKET:
            errors.append("GCS_BUCKET is not set in .env.")
        for role, (model_id, location, _) in self.configured_models_by_role().items():
            if not model_id:
                errors.append(f"{role.upper()}_MODEL is empty in .env.")
            if not location:
                errors.append(f"{role.upper()}_LOCATION is empty in .env.")
        if self.GOOGLE_APPLICATION_CREDENTIALS:
            cred_path = Path(self.GOOGLE_APPLICATION_CREDENTIALS)
            if not cred_path.exists():
                errors.append(
                    f"GOOGLE_APPLICATION_CREDENTIALS points to non-existent file: {cred_path}"
                )
        return errors

    def secret_values(self) -> list[str]:
        secrets: list[str] = []
        for k, v in self.model_dump().items():
            if isinstance(v, str) and v and any(p in k.lower() for p in SECRET_FIELD_PATTERNS):
                secrets.append(v)
        return secrets

    def redacted_dict(self) -> dict[str, Any]:
        raw = self.model_dump()
        redacted: dict[str, Any] = {}
        for k, v in raw.items():
            if any(p in k.lower() for p in SECRET_FIELD_PATTERNS):
                redacted[k] = "***REDACTED***" if v else ""
            else:
                redacted[k] = v
        return redacted


@lru_cache(maxsize=1)
def get_settings(env_file: str | Path | None = None) -> Settings:
    target_env = env_file or os.environ.get("AYAH_ENV_FILE") or DEFAULT_ENV_PATH
    settings = Settings(_env_file=str(target_env))
    configure_logging(settings)
    return settings


def reload_settings(env_file: str | Path | None = None) -> Settings:
    get_settings.cache_clear()
    return get_settings(env_file=env_file)


def configure_logging(settings: Settings) -> logging.Logger:
    logger = logging.getLogger("ayah")
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    logger.setLevel(level)

    redact_filter = SecretRedactingFilter(settings.secret_values())
    if not logger.handlers:
        fmt = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        stream_handler.addFilter(redact_filter)
        logger.addHandler(stream_handler)

        try:
            log_file = settings.log_dir / "ayah.log"
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(fmt)
            file_handler.addFilter(redact_filter)
            logger.addHandler(file_handler)
        except Exception:
            pass
    else:
        for h in logger.handlers:
            h.filters.clear()
            h.addFilter(redact_filter)

    return logger

