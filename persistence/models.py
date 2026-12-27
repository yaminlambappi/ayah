"""SQLAlchemy 2.x ORM models for all Ayah Studio persistent domains."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ayah.persistence.database import Base, utcnow


def new_uuid() -> str:
    return str(uuid.uuid4())


class ProjectRecord(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    production_mode: Mapped[str] = mapped_column(String(32), default="quran")
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ProductionRequestRecord(Base):
    __tablename__ = "production_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    production_mode: Mapped[str] = mapped_column(String(32), default="quran")
    surah_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ayah_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ayah_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reciter_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    requested_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_mode: Mapped[str] = mapped_column(String(32), default="maximum")
    target_aspect_ratio: Mapped[str] = mapped_column(String(16), default="16:9")
    target_width: Mapped[int] = mapped_column(Integer, default=1920)
    target_height: Mapped[int] = mapped_column(Integer, default=1080)
    subtitle_languages: Mapped[str] = mapped_column(String(64), default="ar,en,bn")
    max_budget_usd: Mapped[float] = mapped_column(Float, default=25.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductionRunRecord(Base):
    __tablename__ = "production_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_requests.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255), default="Untitled Production")
    production_mode: Mapped[str] = mapped_column(String(32), default="quran", index=True)
    surah_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ayah_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ayah_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state: Mapped[str] = mapped_column(String(32), default="created", index=True)
    current_stage: Mapped[str] = mapped_column(String(64), default="created")
    total_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    reserved_budget_usd: Mapped[float] = mapped_column(Float, default=0.0)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    religious_review_status: Mapped[str] = mapped_column(
        String(32), default="pending_human_review"
    )
    human_review_status: Mapped[str] = mapped_column(String(32), default="pending")
    human_review_notes: Mapped[str] = mapped_column(Text, default="")
    master_audio_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    final_video_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    final_gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    subtitle_ass_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    subtitle_srt_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    universe_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    episode_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cycle_stage: Mapped[str] = mapped_column(String(32), default="understand", index=True)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    autonomous_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    background_worker_status: Mapped[str] = mapped_column(String(32), default="idle")
    source_document_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    media_provenance: Mapped[str] = mapped_column(String(48), default="OFFLINE_FIXTURE", index=True)
    provenance_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    owner_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)



class ProductionStageRecord(Base):
    __tablename__ = "production_stages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    stage_name: Mapped[str] = mapped_column(String(64), index=True)
    from_state: Mapped[str] = mapped_column(String(32))
    to_state: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="completed")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductionSettingsSnapshotRecord(Base):
    __tablename__ = "production_settings_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    redacted_settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreativeBriefRecord(Base):
    __tablename__ = "creative_briefs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    logline: Mapped[str] = mapped_column(Text)
    brief_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScreenplayRecord(Base):
    __tablename__ = "screenplays"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    narrative_summary: Mapped[str] = mapped_column(Text, default="")
    chapters_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StoryboardRecord(Base):
    __tablename__ = "storyboards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    total_planned_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    storyboard_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SceneRecord(Base):
    __tablename__ = "scenes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    chapter_index: Mapped[int] = mapped_column(Integer, default=1)
    sequence_index: Mapped[int] = mapped_column(Integer, default=1)
    scene_index: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    narrative_purpose: Mapped[str] = mapped_column(Text, default="")
    duration_seconds: Mapped[float] = mapped_column(Float, default=8.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



class ShotRecord(Base):
    __tablename__ = "shots"
    __table_args__ = (
        UniqueConstraint("production_id", "shot_index", name="uq_production_shot_index"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    scene_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shot_index: Mapped[int] = mapped_column(Integer, index=True)
    act_index: Mapped[int] = mapped_column(Integer, default=1)
    chapter_index: Mapped[int] = mapped_column(Integer, default=1)
    sequence_index: Mapped[int] = mapped_column(Integer, default=1)
    scene_index: Mapped[int] = mapped_column(Integer, default=1)
    state: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    importance_tier: Mapped[str] = mapped_column(String(32), default="standard")
    character_ids_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    location_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    defect_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    ayah_number_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ayah_number_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_duration_seconds: Mapped[float] = mapped_column(Float, default=8.0)
    actual_duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    use_reference_image: Mapped[bool] = mapped_column(Boolean, default=False)
    reference_image_prompt: Mapped[str] = mapped_column(Text, default="")
    reference_image_asset_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    video_generation_prompt: Mapped[str] = mapped_column(Text)
    shot_plan_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    video_asset_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    local_video_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gcs_video_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class TimelineSegmentRecord(Base):
    __tablename__ = "timeline_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    segment_index: Mapped[int] = mapped_column(Integer, index=True)
    start_time_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    end_time_seconds: Mapped[float] = mapped_column(Float, default=8.0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=8.0)
    transition_in: Mapped[str] = mapped_column(String(32), default="cut")
    transition_out: Mapped[str] = mapped_column(String(32), default="cut")
    ayah_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    segment_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RenderJobRecord(Base):
    __tablename__ = "render_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="16:9")
    width: Mapped[int] = mapped_column(Integer, default=1920)
    height: Mapped[int] = mapped_column(Integer, default=1080)
    fps: Mapped[int] = mapped_column(Integer, default=24)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    output_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ffmpeg_command: Mapped[str] = mapped_column(Text, default="")
    technical_validation_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductionCheckpointRecord(Base):
    __tablename__ = "production_checkpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    checkpoint_key: Mapped[str] = mapped_column(String(128), index=True)
    state: Mapped[str] = mapped_column(String(32))
    completed_shot_indices: Mapped[list[int]] = mapped_column(JSON, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



# ==========================================
# 2. AI EXECUTION & BUDGET
# ==========================================


class ModelRegistryEntryRecord(Base):
    __tablename__ = "model_registry_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role: Mapped[str] = mapped_column(String(32), index=True)
    model_id: Mapped[str] = mapped_column(String(128), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="vertex_ai")
    location: Mapped[str] = mapped_column(String(64))
    modalities_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    max_clip_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supported_resolutions_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    supported_aspect_ratios_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    supports_reference_images: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_audio_generation: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_structured_output: Mapped[bool] = mapped_column(Boolean, default=False)
    pricing_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    availability_status: Mapped[str] = mapped_column(String(32), default="unverified")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ModelRequestRecord(Base):
    __tablename__ = "model_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    role: Mapped[str] = mapped_column(String(32), index=True)
    model_id: Mapped[str] = mapped_column(String(128), index=True)
    location: Mapped[str] = mapped_column(String(64))
    operation_type: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GenerationAttemptRecord(Base):
    __tablename__ = "generation_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), index=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    model_id: Mapped[str] = mapped_column(String(128))
    prompt_text: Mapped[str] = mapped_column(Text)
    generation_mode: Mapped[str] = mapped_column(String(32), default="text_to_video")
    operation_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    output_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AsyncOperationRecord(Base):
    __tablename__ = "async_operations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    operation_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), index=True)
    model_id: Mapped[str] = mapped_column(String(128))
    location: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    result_gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    result_local_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PromptVersionRecord(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), nullable=True, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    prompt_type: Mapped[str] = mapped_column(String(32), default="video")
    prompt_text: Mapped[str] = mapped_column(Text)
    revision_reason: Mapped[str] = mapped_column(Text, default="initial")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QualityAssessmentRecord(Base):
    __tablename__ = "quality_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), nullable=True, index=True
    )
    review_layer: Mapped[str] = mapped_column(String(32), index=True)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0)
    rubric_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    explanation: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RetryDecisionRecord(Base):
    __tablename__ = "retry_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), index=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    revised_prompt: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FailureRecord(Base):
    __tablename__ = "failure_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    component: Mapped[str] = mapped_column(String(64), index=True)
    error_class: Mapped[str] = mapped_column(String(128))
    error_message: Mapped[str] = mapped_column(Text)
    recoverable: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UsageRecord(Base):
    __tablename__ = "usage_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_request_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("model_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    model_id: Mapped[str] = mapped_column(String(128), index=True)
    modality: Mapped[str] = mapped_column(String(32), index=True)
    input_units: Mapped[float] = mapped_column(Float, default=0.0)
    output_units: Mapped[float] = mapped_column(Float, default=0.0)
    unit_type: Mapped[str] = mapped_column(String(32), default="tokens")
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    reported_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    usage_date: Mapped[str] = mapped_column(String(16), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CostEstimateRecord(Base):
    __tablename__ = "cost_estimates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    shot_count: Mapped[int] = mapped_column(Integer, default=0)
    total_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    base_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    retry_reserve_usd: Mapped[float] = mapped_column(Float, default=0.0)
    total_reserved_usd: Mapped[float] = mapped_column(Float, default=0.0)
    within_budget: Mapped[bool] = mapped_column(Boolean, default=True)
    breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BudgetReservationRecord(Base):
    __tablename__ = "budget_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    reservation_date: Mapped[str] = mapped_column(String(16), index=True)
    reserved_amount_usd: Mapped[float] = mapped_column(Float, default=0.0)
    consumed_amount_usd: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


# ==========================================
# 3. QURAN KNOWLEDGE
# ==========================================


class QuranSurahRecord(Base):
    __tablename__ = "quran_surahs"

    surah_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_arabic: Mapped[str] = mapped_column(String(128))
    name_english: Mapped[str] = mapped_column(String(128))
    name_translation: Mapped[str] = mapped_column(String(255))
    revelation_type: Mapped[str] = mapped_column(String(32))
    ayah_count: Mapped[int] = mapped_column(Integer)
    text_hash_sha256: Mapped[str] = mapped_column(String(64), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class QuranAyahRecord(Base):
    __tablename__ = "quran_ayahs"
    __table_args__ = (
        UniqueConstraint("surah_number", "ayah_number", name="uq_surah_ayah"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    surah_number: Mapped[int] = mapped_column(
        Integer, ForeignKey("quran_surahs.surah_number", ondelete="CASCADE"), index=True
    )
    ayah_number: Mapped[int] = mapped_column(Integer, index=True)
    number_in_quran: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    text_uthmani: Mapped[str] = mapped_column(Text)
    juz: Mapped[int] = mapped_column(Integer, default=1)
    page: Mapped[int] = mapped_column(Integer, default=1)
    hizb_quarter: Mapped[int] = mapped_column(Integer, default=1)
    sajda: Mapped[bool] = mapped_column(Boolean, default=False)
    text_hash_sha256: Mapped[str] = mapped_column(String(64))
    source_edition: Mapped[str] = mapped_column(String(64), default="quran-uthmani")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



class TranslationEditionRecord(Base):
    __tablename__ = "translation_editions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    identifier: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(255))
    translator: Mapped[str] = mapped_column(String(255), default="")
    source_provider: Mapped[str] = mapped_column(String(128), default="alquran.cloud")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AyahTranslationRecord(Base):
    __tablename__ = "ayah_translations"
    __table_args__ = (
        UniqueConstraint("surah_number", "ayah_number", "edition_identifier", name="uq_ayah_trans_edition"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    surah_number: Mapped[int] = mapped_column(Integer, index=True)
    ayah_number: Mapped[int] = mapped_column(Integer, index=True)
    edition_identifier: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    translation_text: Mapped[str] = mapped_column(Text)
    text_hash_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TafsirSourceRecord(Base):
    __tablename__ = "tafsir_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    identifier: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    author: Mapped[str] = mapped_column(String(255))
    language: Mapped[str] = mapped_column(String(16))
    source_url: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TafsirReferenceRecord(Base):
    __tablename__ = "tafsir_references"
    __table_args__ = (
        UniqueConstraint("surah_number", "ayah_number", "tafsir_identifier", name="uq_ayah_tafsir_source"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    surah_number: Mapped[int] = mapped_column(Integer, index=True)
    ayah_number: Mapped[int] = mapped_column(Integer, index=True)
    tafsir_identifier: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str] = mapped_column(String(16))
    tafsir_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SpiritualExegesisPassageRecord(Base):
    """Persistent indexed passage from Haqa'iq al-Tafsir (al-Sulami) for Spiritual Intelligence & Hybrid RAG."""

    __tablename__ = "spiritual_exegesis_passages"
    __table_args__ = (
        Index("ix_sp_surah_ayah", "surah_number", "ayah_number_start", "ayah_number_end"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_identifier: Mapped[str] = mapped_column(
        String(64), default="haqaiq_al_tafsir_sulami_bn", index=True
    )
    work_title: Mapped[str] = mapped_column(
        String(255), default="Haqa'iq al-Tafsir (হাকায়েকুত তাফসীর)"
    )
    author_name: Mapped[str] = mapped_column(
        String(255), default="Abu Abd al-Rahman al-Sulami (d. 412 AH / 1021 CE)"
    )
    surah_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ayah_number_start: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    ayah_number_end: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    page_number_start: Mapped[int] = mapped_column(Integer, index=True)
    page_number_end: Mapped[int] = mapped_column(Integer, index=True)
    arabic_reference_snippet: Mapped[str] = mapped_column(String(512), default="")
    raw_bengali_text: Mapped[str] = mapped_column(Text)
    normalized_bengali_text: Mapped[str] = mapped_column(Text)
    attributed_scholars_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    spiritual_concepts_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    zahir_context: Mapped[str] = mapped_column(Text, default="")
    batin_insight: Mapped[str] = mapped_column(Text, default="")
    isharah_indication: Mapped[str] = mapped_column(Text, default="")
    mapping_status: Mapped[str] = mapped_column(String(32), default="exact_ayah", index=True)
    quality_flags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    extraction_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    text_hash_sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_vector_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReciterRecord(Base):
    __tablename__ = "reciters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    identifier: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name_english: Mapped[str] = mapped_column(String(255))
    name_arabic: Mapped[str] = mapped_column(String(255), default="")
    style: Mapped[str] = mapped_column(String(64), default="Murattal")
    source_provider: Mapped[str] = mapped_column(String(128), default="islamic.network")
    license_notes: Mapped[str] = mapped_column(String(255), default="Non-commercial / Educational Quran Recitation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecitationRecordingRecord(Base):
    __tablename__ = "recitation_recordings"
    __table_args__ = (
        UniqueConstraint("surah_number", "ayah_number", "reciter_identifier", name="uq_ayah_reciter_audio"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    surah_number: Mapped[int] = mapped_column(Integer, index=True)
    ayah_number: Mapped[int] = mapped_column(Integer, index=True)
    number_in_quran: Mapped[int] = mapped_column(Integer, index=True)
    reciter_identifier: Mapped[str] = mapped_column(String(64), index=True)
    source_url: Mapped[str] = mapped_column(String(512))
    local_audio_path: Mapped[str] = mapped_column(String(512))
    gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    sample_rate: Mapped[int] = mapped_column(Integer, default=44100)
    sha256_hash: Mapped[str] = mapped_column(String(64), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



class RecitationTimingRecord(Base):
    __tablename__ = "recitation_timings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    surah_number: Mapped[int] = mapped_column(Integer, index=True)
    ayah_number: Mapped[int] = mapped_column(Integer, index=True)
    reciter_identifier: Mapped[str] = mapped_column(String(64), index=True)
    start_time_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    end_time_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    boundary_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SourceProvenanceRecord(Base):
    __tablename__ = "source_provenance_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_type: Mapped[str] = mapped_column(String(64), index=True)
    source_identifier: Mapped[str] = mapped_column(String(128), index=True)
    source_url: Mapped[str] = mapped_column(String(512))
    dataset_version: Mapped[str] = mapped_column(String(64), default="v1.0")
    license_info: Mapped[str] = mapped_column(String(255), default="Open Quranic Data / Verified")
    sha256_digest: Mapped[str] = mapped_column(String(64))
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContentVerificationRecord(Base):
    __tablename__ = "content_verification_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    surah_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    verification_type: Mapped[str] = mapped_column(String(64), index=True)
    passed: Mapped[bool] = mapped_column(Boolean, default=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ==========================================
# 4. ASSET MANAGEMENT
# ==========================================


class MediaAssetRecord(Base):
    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    asset_type: Mapped[str] = mapped_column(String(32), index=True)
    content_hash_sha256: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(64), default="vertex_ai")
    model_id: Mapped[str] = mapped_column(String(128), default="")
    generation_prompt: Mapped[str] = mapped_column(Text, default="")
    generation_settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="16:9")
    semantic_tags_text: Mapped[str] = mapped_column(Text, default="")
    visual_characteristics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    quality_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    quality_approved: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    license_info: Mapped[str] = mapped_column(String(255), default="Owned / Vertex AI Generated")
    gcs_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    local_cache_path: Mapped[str] = mapped_column(String(512))
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssetTagRecord(Base):
    __tablename__ = "asset_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), index=True
    )
    tag: Mapped[str] = mapped_column(String(64), index=True)


class VisualIdentityRecord(Base):
    __tablename__ = "visual_identity_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    identity_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssetUsageHistoryRecord(Base):
    __tablename__ = "asset_usage_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), index=True
    )
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reused: Mapped[bool] = mapped_column(Boolean, default=False)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)



# ==========================================
# 5. PUBLISHING
# ==========================================


class ExportProfileRecord(Base):
    __tablename__ = "export_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    aspect_ratio: Mapped[str] = mapped_column(String(16))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    fps: Mapped[int] = mapped_column(Integer, default=24)
    max_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_codec: Mapped[str] = mapped_column(String(32), default="libx264")
    audio_codec: Mapped[str] = mapped_column(String(32), default="aac")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PublicationDraftRecord(Base):
    __tablename__ = "publication_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    captions_summary: Mapped[str] = mapped_column(Text, default="")
    source_attribution: Mapped[str] = mapped_column(Text, default="")
    ai_disclosure: Mapped[str] = mapped_column(Text, default="")
    export_video_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlatformAccountRecord(Base):
    __tablename__ = "platform_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    account_identifier: Mapped[str] = mapped_column(String(128), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    credentials_configured: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PublicationApprovalRecord(Base):
    __tablename__ = "publication_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    reviewer: Mapped[str] = mapped_column(String(128), default="owner")
    religious_review_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    technical_review_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    publish_approved: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PublicationJobRecord(Base):
    __tablename__ = "publication_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    draft_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("publication_drafts.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    package_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    external_post_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PublishedVideoReferenceRecord(Base):
    __tablename__ = "published_video_references"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(255))
    external_url: Mapped[str] = mapped_column(String(512), default="")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PublicationStatusHistoryRecord(Base):
    __tablename__ = "publication_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("publication_jobs.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ==========================================
# 6. COMMERCIAL SECURITY, TENANCY & PRESETS
# ==========================================


class UserAccountRecord(Base):
    __tablename__ = "user_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="owner", index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    organization_name: Mapped[str] = mapped_column(String(255), default="Ayah Studio")
    tier: Mapped[str] = mapped_column(String(32), default="enterprise")
    max_production_budget_usd: Mapped[float] = mapped_column(Float, default=25.0)
    max_daily_budget_usd: Mapped[float] = mapped_column(Float, default=50.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def display_name(self) -> str:
        return self.full_name

    @property
    def production_budget_limit_usd(self) -> float:
        return self.max_production_budget_usd


class UserSessionRecord(Base):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="127.0.0.1")
    user_agent: Mapped[str] = mapped_column(String(512), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLogRecord(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    action: Mapped[str] = mapped_column(String(128), index=True)
    resource_type: Mapped[str] = mapped_column(String(64), index=True)
    resource_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="127.0.0.1")
    status: Mapped[str] = mapped_column(String(32), default="allowed")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CommercialAccessRequestRecord(Base):
    __tablename__ = "commercial_access_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    request_type: Mapped[str] = mapped_column(String(32), default="commercial")
    full_name: Mapped[str] = mapped_column(String(255))
    work_email: Mapped[str] = mapped_column(String(255), index=True)
    organization: Mapped[str] = mapped_column(String(255), default="")
    role_title: Mapped[str] = mapped_column(String(128), default="")
    use_case: Mapped[str] = mapped_column(String(128), default="quran_tadabbur")
    estimated_monthly_volume: Mapped[str] = mapped_column(String(64), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="received", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreativeStylePresetRecord(Base):
    __tablename__ = "creative_style_presets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    production_mode: Mapped[str] = mapped_column(String(32), default="quran", index=True)
    category: Mapped[str] = mapped_column(String(128), default="Spiritual & Sacred")
    description: Mapped[str] = mapped_column(Text, default="")
    camera_language: Mapped[str] = mapped_column(String(512), default="")
    lighting_philosophy: Mapped[str] = mapped_column(String(512), default="")
    color_palette_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    visual_motifs_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ==========================================
# 7. UNIVERSAL AUTONOMOUS CINEMATIC INTELLIGENCE (WORLD, REASONING, REVISIONS & LEARNING)
# ==========================================


class CinematicUniverseRecord(Base):
    __tablename__ = "cinematic_universes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    canon_rules_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    style_bible_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    continuity_ledger_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    episode_count: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WorldEntityRecord(Base):
    __tablename__ = "world_entities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    universe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cinematic_universes.id", ondelete="CASCADE"), index=True
    )
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    entity_key: Mapped[str] = mapped_column(String(128), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    canonical_name: Mapped[str] = mapped_column(String(255), index=True)
    identity_signature: Mapped[str] = mapped_column(Text, default="")
    appearance_spec_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    wardrobe_proportions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    history_motivations_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    relationships_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    reference_asset_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WorldChronologyStateRecord(Base):
    __tablename__ = "world_chronology_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    universe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cinematic_universes.id", ondelete="CASCADE"), index=True
    )
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    act_index: Mapped[int] = mapped_column(Integer, default=1)
    chapter_index: Mapped[int] = mapped_column(Integer, default=1)
    scene_index: Mapped[int] = mapped_column(Integer, default=1)
    shot_index: Mapped[int] = mapped_column(Integer, default=1, index=True)
    narrative_timestamp: Mapped[str] = mapped_column(String(128), default="Day 1")
    environment_time_weather_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    character_states_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    object_states_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    audience_knowledge_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    prior_events_summary: Mapped[str] = mapped_column(Text, default="")
    future_hooks_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreativeTreatmentRecord(Base):
    __tablename__ = "creative_treatments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), unique=True, index=True
    )
    intention_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    candidates_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    selected_treatment_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    departments_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    rights_clearance_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductionActRecord(Base):
    __tablename__ = "production_acts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    act_index: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(255))
    dramatic_purpose: Mapped[str] = mapped_column(Text, default="")
    emotional_shift: Mapped[str] = mapped_column(String(255), default="")
    planned_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    chapters_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductionVersionRecord(Base):
    __tablename__ = "production_versions"
    __table_args__ = (
        UniqueConstraint("production_id", "version_number", name="uq_prod_version_num"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, default=1, index=True)
    parent_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revision_instruction: Mapped[str] = mapped_column(Text, default="initial_production_plan")
    impact_plan_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    storyboard_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    locked_shot_indices_json: Mapped[list[int]] = mapped_column(JSON, default=list)
    shot_video_map_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    timeline_snapshot_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    master_video_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), default="director")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssetLockRecord(Base):
    __tablename__ = "asset_locks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    shot_index: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    lock_type: Mapped[str] = mapped_column(String(32), default="shot_approval")
    reason: Mapped[str] = mapped_column(String(255), default="Preserved approved material")
    locked_by: Mapped[str] = mapped_column(String(128), default="owner")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CompleteFilmReviewRecord(Base):
    __tablename__ = "complete_film_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    passed: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    overall_experience_score: Mapped[float] = mapped_column(Float, default=0.85)
    deterministic_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    multimodal_review_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    blind_evaluation_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    human_feedback_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CreativeLearningMemoryRecord(Base):
    __tablename__ = "creative_learning_memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), default="tenant_owner", index=True)
    universe_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    production_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    epistemic_category: Mapped[str] = mapped_column(String(32), default="project_fact", index=True)
    memory_type: Mapped[str] = mapped_column(String(64), default="creative_decision", index=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    context_tags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    lesson_summary: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    authority_weight: Mapped[float] = mapped_column(Float, default=1.0)
    applied_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StoryGraphEventRecord(Base):
    __tablename__ = "story_graph_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    universe_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("cinematic_universes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    production_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_runs.id", ondelete="CASCADE"), index=True
    )
    world_version: Mapped[int] = mapped_column(Integer, default=1, index=True)
    node_key: Mapped[str] = mapped_column(String(128), index=True)
    act_index: Mapped[int] = mapped_column(Integer, default=1)
    scene_index: Mapped[int] = mapped_column(Integer, default=1)
    beat_index: Mapped[int] = mapped_column(Integer, default=1)
    shot_index: Mapped[int] = mapped_column(Integer, default=1, index=True)
    actor_ids_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    location_id: Mapped[str] = mapped_column(String(128), default="")
    objective: Mapped[str] = mapped_column(Text, default="")
    action_text: Mapped[str] = mapped_column(Text, default="")
    consequence_text: Mapped[str] = mapped_column(Text, default="")
    causal_parent_keys_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    setup_payoff_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    knowledge_delta_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    object_state_changes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    contradictions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    epistemic_status: Mapped[str] = mapped_column(String(32), default="approved_canon", index=True)
    source_citation: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EntityVisualIdentityRecord(Base):
    __tablename__ = "entity_visual_identities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    universe_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("cinematic_universes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    identity_key: Mapped[str] = mapped_column(String(128), index=True)
    category: Mapped[str] = mapped_column(String(32), default="character", index=True)
    canonical_name: Mapped[str] = mapped_column(String(255), index=True)
    physical_geometry_spec: Mapped[str] = mapped_column(Text, default="")
    surface_and_wardrobe_spec: Mapped[str] = mapped_column(Text, default="")
    viewing_angles_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    approved_states_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    reference_paths_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    perceptual_signature_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    conditioning_prompt: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)




