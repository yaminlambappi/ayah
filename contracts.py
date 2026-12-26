"""Structured Pydantic contracts, state machines, and domain models for Ayah Studio."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductionMode(StrEnum):
    QURAN = "quran"
    GENERAL = "general"


class QualityMode(StrEnum):
    DRAFT = "draft"
    STANDARD = "standard"
    MAXIMUM = "maximum"


class ModelRole(StrEnum):
    DIRECTOR = "director"
    REASONING = "reasoning"
    IMAGE = "image"
    VIDEO = "video"
    VISION = "vision"
    EMBEDDING = "embedding"


class ProductionState(StrEnum):
    CREATED = "created"
    VALIDATING = "validating"
    PLANNING = "planning"
    AWAITING_REVIEW = "awaiting_review"
    GENERATING = "generating"
    QUALITY_REVIEW = "quality_review"
    EDITING = "editing"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class ShotState(StrEnum):
    PENDING = "pending"
    GENERATING = "generating"
    GENERATED = "generated"
    REVIEWING = "reviewing"
    APPROVED = "approved"
    REJECTED = "rejected"
    RETRY_PENDING = "retry_pending"
    FAILED = "failed"


VALID_PRODUCTION_TRANSITIONS: dict[ProductionState, set[ProductionState]] = {
    ProductionState.CREATED: {
        ProductionState.VALIDATING,
        ProductionState.PLANNING,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.VALIDATING: {
        ProductionState.PLANNING,
        ProductionState.AWAITING_REVIEW,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.PLANNING: {
        ProductionState.AWAITING_REVIEW,
        ProductionState.GENERATING,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.AWAITING_REVIEW: {
        ProductionState.GENERATING,
        ProductionState.EDITING,
        ProductionState.RENDERING,
        ProductionState.COMPLETED,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.GENERATING: {
        ProductionState.QUALITY_REVIEW,
        ProductionState.EDITING,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.QUALITY_REVIEW: {
        ProductionState.GENERATING,
        ProductionState.EDITING,
        ProductionState.AWAITING_REVIEW,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.EDITING: {
        ProductionState.RENDERING,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.RENDERING: {
        ProductionState.AWAITING_REVIEW,
        ProductionState.COMPLETED,
        ProductionState.PAUSED,
        ProductionState.FAILED,
        ProductionState.CANCELLED,
    },
    ProductionState.PAUSED: {
        ProductionState.VALIDATING,
        ProductionState.PLANNING,
        ProductionState.GENERATING,
        ProductionState.QUALITY_REVIEW,
        ProductionState.EDITING,
        ProductionState.RENDERING,
        ProductionState.CANCELLED,
        ProductionState.FAILED,
    },
    ProductionState.FAILED: {
        ProductionState.VALIDATING,
        ProductionState.PLANNING,
        ProductionState.GENERATING,
        ProductionState.EDITING,
        ProductionState.RENDERING,
        ProductionState.CANCELLED,
    },
    ProductionState.COMPLETED: {
        ProductionState.RENDERING,
        ProductionState.AWAITING_REVIEW,
    },
    ProductionState.CANCELLED: set(),
}

VALID_SHOT_TRANSITIONS: dict[ShotState, set[ShotState]] = {
    ShotState.PENDING: {
        ShotState.GENERATING,
        ShotState.APPROVED,
        ShotState.FAILED,
    },
    ShotState.GENERATING: {
        ShotState.GENERATED,
        ShotState.RETRY_PENDING,
        ShotState.FAILED,
    },
    ShotState.GENERATED: {
        ShotState.REVIEWING,
        ShotState.APPROVED,
        ShotState.REJECTED,
        ShotState.FAILED,
    },
    ShotState.REVIEWING: {
        ShotState.APPROVED,
        ShotState.REJECTED,
        ShotState.RETRY_PENDING,
        ShotState.FAILED,
    },
    ShotState.REJECTED: {
        ShotState.RETRY_PENDING,
        ShotState.GENERATING,
        ShotState.FAILED,
    },
    ShotState.RETRY_PENDING: {
        ShotState.GENERATING,
        ShotState.FAILED,
    },
    ShotState.APPROVED: {
        ShotState.REVIEWING,
        ShotState.RETRY_PENDING,
    },
    ShotState.FAILED: {
        ShotState.RETRY_PENDING,
        ShotState.GENERATING,
    },
}


def validate_production_transition(current: ProductionState, target: ProductionState) -> bool:
    if current == target:
        return True
    allowed = VALID_PRODUCTION_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise ValueError(f"Invalid production state transition: {current.value} -> {target.value}")
    return True


def validate_shot_transition(current: ShotState, target: ShotState) -> bool:
    if current == target:
        return True
    allowed = VALID_SHOT_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise ValueError(f"Invalid shot state transition: {current.value} -> {target.value}")
    return True


class VisualIdentityContract(BaseModel):
    """Defines the cohesive visual language of a production before clip generation."""

    model_config = ConfigDict(extra="ignore")

    overall_visual_language: str
    photorealism_requirements: str
    color_palette: list[str] = Field(default_factory=list)
    lighting_philosophy: str
    camera_movement_philosophy: str
    environmental_continuity: str
    visual_motifs: list[str] = Field(default_factory=list)
    emotional_progression: str
    scene_transition_strategy: str
    subject_consistency: str
    reference_image_strategy: str


class CreativeBriefContract(BaseModel):
    """Central AI Director's overarching creative concept and source interpretation."""

    model_config = ConfigDict(extra="ignore")

    title: str
    logline: str
    production_mode: ProductionMode = ProductionMode.QURAN
    subject_understanding: str
    source_interpretation: str
    zahir_established_meaning: str = ""
    batin_spiritual_insights: str = ""
    isharah_subtle_indications: str = ""
    spiritual_concepts_applied: list[str] = Field(default_factory=list)
    human_transformation_arc: str = ""
    epistemic_distinction_ledger: str = ""
    audience_understanding: str
    emotional_arc: str
    narrative_structure: str
    sound_design_direction: str
    religious_compliance_notes: str
    visual_identity: VisualIdentityContract


class ShotPlanContract(BaseModel):
    """Complete shot-level cinematic direction produced by the Central AI Director."""

    model_config = ConfigDict(extra="ignore")

    shot_index: int = Field(ge=1)
    chapter_index: int = Field(default=1, ge=1)
    chapter_title: str = Field(default="Chapter 1")
    sequence_index: int = Field(default=1, ge=1)
    scene_index: int = Field(default=1, ge=1)
    narrative_purpose: str
    emotional_purpose: str
    source_reference: str
    ayah_number_start: int | None = None
    ayah_number_end: int | None = None
    zahir_meaning: str = ""
    batin_insight: str = ""
    isharah_indication: str = ""
    spiritual_concepts: list[str] = Field(default_factory=list)
    spiritual_source_references: list[str] = Field(default_factory=list)
    visual_storytelling_justification: str = ""
    subject: str
    environment: str
    composition: str
    camera_angle: str
    camera_movement: str
    lens_characteristics: str
    lighting: str
    color_palette: str
    atmospheric_conditions: str
    physical_movement: str
    temporal_continuity: str
    expected_duration_seconds: float = Field(default=8.0, ge=0.1)
    preceding_shot_relationship: str
    following_shot_relationship: str
    use_reference_image: bool = False
    reference_image_prompt: str = ""
    video_generation_prompt: str
    visual_constraints: list[str] = Field(default_factory=list)
    quality_acceptance_criteria: str
    importance_weight: float = Field(default=1.0, ge=0.1, le=2.0)

    @field_validator("video_generation_prompt")
    @classmethod
    def validate_non_empty_prompt(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 15:
            raise ValueError("video_generation_prompt must be a detailed cinematic instruction.")
        return cleaned


class StoryboardContract(BaseModel):
    """Complete production storyboard linking Creative Brief and hierarchical Shots."""

    model_config = ConfigDict(extra="ignore")

    creative_brief: CreativeBriefContract
    shots: list[ShotPlanContract] = Field(default_factory=list, min_length=1)
    total_planned_duration_seconds: float = Field(default=8.0, ge=0.1)

    @field_validator("shots")
    @classmethod
    def validate_non_empty_shots(cls, v: list[ShotPlanContract]) -> list[ShotPlanContract]:
        if not v:
            raise ValueError("StoryboardContract.shots must contain at least 1 ShotPlanContract.")
        return v


class TechnicalReviewResult(BaseModel):
    """Deterministic FFprobe / FFmpeg technical inspection result."""

    passed: bool
    file_exists: bool
    file_size_bytes: int = 0
    duration_seconds: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str = ""
    audio_present: bool = False
    audio_codec: str = ""
    black_frame_ratio: float = 0.0
    frozen_frame_ratio: float = 0.0
    corrupted_frames_detected: bool = False
    issues: list[str] = Field(default_factory=list)


class ProductionBibleContract(BaseModel):
    """Persistent Production Bible governing all creative and technical decisions in a production."""

    model_config = ConfigDict(extra="ignore")

    central_creative_intention: str
    verified_source_references: list[str] = Field(default_factory=list)
    emotional_progression: str
    visual_identity: VisualIdentityContract
    color_philosophy: str
    lighting_philosophy: str
    camera_language: str
    environmental_design: str
    recurring_visual_motifs: list[str] = Field(default_factory=list)
    editing_philosophy: str
    sound_design: str
    religious_constraints: list[str] = Field(default_factory=list)
    continuity_requirements: str
    quality_acceptance_criteria: str


class CinematicReviewResult(BaseModel):
    """Multimodal AI quality inspection rubric output with spiritual, semantic, and cinematic gates."""

    model_config = ConfigDict(extra="ignore")

    passed: bool
    overall_score: float = Field(ge=0.0, le=1.0)
    semantic_alignment_score: float = Field(ge=0.0, le=1.0)
    spiritual_relevance_score: float = Field(default=0.90, ge=0.0, le=1.0)
    emotional_depth_score: float = Field(default=0.90, ge=0.0, le=1.0)
    visual_storytelling_score: float = Field(default=0.90, ge=0.0, le=1.0)
    photorealism_score: float = Field(ge=0.0, le=1.0)
    visual_composition_score: float = Field(ge=0.0, le=1.0)
    motion_coherence_score: float = Field(ge=0.0, le=1.0)
    lighting_consistency_score: float = Field(ge=0.0, le=1.0)
    temporal_continuity_score: float = Field(ge=0.0, le=1.0)
    artifact_avoidance_score: float = Field(default=0.95, ge=0.0, le=1.0)
    creative_originality_score: float = Field(default=0.90, ge=0.0, le=1.0)
    has_visible_artifacts: bool = False
    has_unintended_text: bool = False
    has_religious_content_concerns: bool = False
    explanation: str
    regeneration_reason: str = ""
    revised_video_prompt: str = ""

    def compute_weighted_score(self) -> float:
        """Computes the exact 8-dimension weighted score (20/15/15/15/10/10/10/5)."""
        return round(
            0.20 * self.semantic_alignment_score
            + 0.15 * self.photorealism_score
            + 0.15 * self.visual_composition_score
            + 0.15 * self.motion_coherence_score
            + 0.10 * self.lighting_consistency_score
            + 0.10 * self.temporal_continuity_score
            + 0.10 * self.artifact_avoidance_score
            + 0.05 * self.creative_originality_score,
            4,
        )

    def compute_spiritual_cinematic_score(self) -> float:
        """Computes the holistic score combining spiritual relevance, emotional depth, visual storytelling, and cinema."""
        base = self.compute_weighted_score()
        spiritual = (
            0.40 * self.spiritual_relevance_score
            + 0.30 * self.emotional_depth_score
            + 0.30 * self.visual_storytelling_score
        )
        return round(0.70 * base + 0.30 * spiritual, 4)


class CostEstimateBreakdown(BaseModel):
    """Pre-production cost estimate and adaptive budget feasibility report."""

    production_mode: ProductionMode
    shot_count: int
    total_duration_seconds: float
    director_text_cost_usd: float
    reference_image_cost_usd: float
    video_generation_cost_usd: float
    vision_review_cost_usd: float
    base_estimated_cost_usd: float
    retry_reserve_percent: float
    retry_reserve_cost_usd: float
    total_reserved_cost_usd: float
    max_production_budget_usd: float
    max_daily_budget_usd: float
    current_daily_spend_usd: float
    within_production_budget: bool
    within_daily_budget: bool
    reusable_asset_count: int = 0
    feasible_alternative_plan: str | None = None
    pricing_verified_at: datetime


class VerseTimingSegment(BaseModel):
    """Authoritative audio timing segment for a single Quranic Ayah."""

    surah_number: int
    ayah_number: int
    number_in_quran: int
    arabic_text: str
    english_translation: str = ""
    bengali_translation: str = ""
    tafsir_summary: str = ""
    spiritual_commentary_summary: str = ""
    spiritual_scholars: list[str] = Field(default_factory=list)
    spiritual_concepts: list[str] = Field(default_factory=list)
    spiritual_source_pages: str = ""
    spiritual_direct_match: bool = False
    audio_path: str
    audio_duration_seconds: float
    start_time_seconds: float
    end_time_seconds: float
    leading_pause_seconds: float = 0.0
    trailing_pause_seconds: float = 0.25


class PublicationPackageContract(BaseModel):
    """Generated metadata and platform export manifest for publishing."""

    model_config = ConfigDict(extra="ignore")

    title: str
    description: str
    tags: list[str] = Field(default_factory=list)
    source_attribution: str
    ai_visual_disclosure: str
    accessibility_caption_summary: str
    exports: dict[str, dict[str, Any]] = Field(default_factory=dict)

