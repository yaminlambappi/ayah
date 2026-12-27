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


class CinematicCycleStage(StrEnum):
    """Continuous 11-stage autonomous filmmaking cycle."""

    UNDERSTAND = "understand"
    IMAGINE = "imagine"
    PLAN = "plan"
    VISUALIZE = "visualize"
    GENERATE = "generate"
    WATCH = "watch"
    CRITICIZE = "criticize"
    CORRECT = "correct"
    EDIT = "edit"
    EXPERIENCE = "experience"
    DELIVER = "deliver"


class KnowledgeEpistemicCategory(StrEnum):
    """Strict epistemic separation for continuous creative learning and world canon."""

    VERIFIED_FACT = "verified_fact"
    APPROVED_CANON = "approved_canon"
    PROJECT_FACT = "project_fact"
    USER_PREFERENCE = "user_preference"
    PRODUCTION_EXPERIENCE = "production_experience"
    AI_HYPOTHESIS = "ai_hypothesis"
    AI_ASSUMPTION = "ai_assumption"


class MediaProvenanceClassification(StrEnum):
    """Explicit media provenance classification for benchmark & production integrity."""

    OFFLINE_FIXTURE = "OFFLINE_FIXTURE"
    EXISTING_MEDIA_ASSEMBLY = "EXISTING_MEDIA_ASSEMBLY"
    LIVE_ORIGINAL_GENERATION = "LIVE_ORIGINAL_GENERATION"
    HYBRID_PRODUCTION = "HYBRID_PRODUCTION"


class GenerationStrategyType(StrEnum):
    """Intelligent shot-level generation & conditioning strategy."""

    TEXT_TO_VIDEO = "text_to_video"
    IMAGE_TO_VIDEO = "image_to_video"
    REFERENCE_CONDITIONED = "reference_conditioned"
    FRAME_CONDITIONED = "frame_conditioned"
    VIDEO_CONTINUATION = "video_continuation"
    DETERMINISTIC_COMPOSITING = "deterministic_compositing"
    AUTHORIZED_EXISTING_FOOTAGE = "authorized_existing_footage"
    SELECTIVE_REGENERATION = "selective_regeneration"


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
        ProductionState.PLANNING,
        ProductionState.GENERATING,
        ProductionState.QUALITY_REVIEW,
        ProductionState.EDITING,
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


class PerformanceDirectionSpec(BaseModel):
    """Professional performance direction for a dramatic shot."""

    model_config = ConfigDict(extra="ignore")

    character_objective: str = ""
    emotional_motivation: str = ""
    subtext: str = ""
    physical_behavior: str = ""
    facial_expression: str = ""
    gesture: str = ""
    posture: str = ""
    eye_direction: str = ""
    interaction: str = ""
    emotional_transition: str = ""


class SpatialCinematographySpec(BaseModel):
    """Spatially coherent cinematography & 180-degree blocking specification."""

    model_config = ConfigDict(extra="ignore")

    shot_size: str = "medium"
    subject_placement: str = "center-left rule-of-thirds"
    camera_position: str = "eye-level on 180-degree axis"
    camera_movement: str = "motivated dolly push"
    movement_motivation: str = ""
    screen_direction_axis: str = "left_to_right"
    eyeline_vector: str = "looking camera-right"
    environmental_layout: str = ""
    lighting_continuity_key: str = "key_left_natural"
    depth_layers: str = "foreground texture, midground subject, atmospheric background"
    match_on_action_cue: str = ""


class DialogueCueSpec(BaseModel):
    """Single timed character dialogue or narration cue with explicit sync provenance."""

    model_config = ConfigDict(extra="ignore")

    speaker_id: str = ""
    speaker_name: str = ""
    voice_name: str = "Charon"
    line_text: str = ""
    delivery_subtext: str = ""
    start_offset_seconds: float = 0.2
    duration_seconds: float = 3.0
    sync_mode: str = "offscreen_dialogue"


class ShotAudioSpec(BaseModel):
    """Synchronized multitrack audio requirements for a shot."""

    model_config = ConfigDict(extra="ignore")

    dialogue_cues: list[DialogueCueSpec] = Field(default_factory=list)
    narration_text: str = ""
    ambience_cue: str = ""
    foley_cues: list[str] = Field(default_factory=list)
    music_cue: str = ""
    allow_silence: bool = False
    j_cut_lead_seconds: float = 0.0
    l_cut_trail_seconds: float = 0.0


class ShotPlanContract(BaseModel):
    """Complete shot-level cinematic direction produced by the Central AI Director."""

    model_config = ConfigDict(extra="ignore")

    shot_uid: str = Field(default="")
    shot_index: int = Field(ge=1)
    act_index: int = Field(default=1, ge=1)
    act_title: str = Field(default="Act I")
    chapter_index: int = Field(default=1, ge=1)
    chapter_title: str = Field(default="Chapter 1")
    sequence_index: int = Field(default=1, ge=1)
    sequence_title: str = Field(default="Sequence 1")
    scene_index: int = Field(default=1, ge=1)
    scene_title: str = Field(default="Scene 1")
    beat_index: int = Field(default=1, ge=1)
    beat_title: str = Field(default="Beat 1")
    dramatic_beat_purpose: str = Field(default="")
    observable_action: str = Field(default="")
    entry_state: str = Field(default="")
    exit_state: str = Field(default="")
    generation_strategy: str = Field(default="text_to_video")
    shot_value_tier: str = Field(default="standard")
    risk_level: str = Field(default="low")
    character_ids: list[str] = Field(default_factory=list)
    location_id: str = Field(default="")
    object_ids: list[str] = Field(default_factory=list)
    performance_direction: str = Field(default="")
    performance_spec: PerformanceDirectionSpec = Field(default_factory=PerformanceDirectionSpec)
    spatial_camera_spec: SpatialCinematographySpec = Field(default_factory=SpatialCinematographySpec)
    audio_spec: ShotAudioSpec = Field(default_factory=ShotAudioSpec)
    dialogue_line: str = Field(default="")
    speaker_id: str = Field(default="")
    sound_stems: list[str] = Field(default_factory=list)
    color_grade_profile: str = Field(default="natural_cinema")
    editing_transition: str = Field(default="cut")
    continuity_anchor_text: str = Field(default="")
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    dependencies: list[str] = Field(default_factory=list)
    revision_history: list[dict[str, Any]] = Field(default_factory=list)
    locked: bool = Field(default=False)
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
    acting_believability_score: float = Field(default=0.85, ge=0.0, le=1.0)
    physics_realism_score: float = Field(default=0.85, ge=0.0, le=1.0)
    audio_and_lipsync_score: float = Field(default=0.85, ge=0.0, le=1.0)
    identity_consistency_score: float = Field(default=0.85, ge=0.0, le=1.0)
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

    def compute_general_cinematic_score(self) -> float:
        """Computes the General Cinema holistic score incorporating acting, physics, identity, and audio/lip-sync."""
        base = self.compute_weighted_score()
        craft = (
            0.30 * self.acting_believability_score
            + 0.25 * self.physics_realism_score
            + 0.25 * self.identity_consistency_score
            + 0.20 * self.audio_and_lipsync_score
        )
        return round(0.55 * base + 0.45 * craft, 4)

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


class RightsClearanceContract(BaseModel):
    """Source-rights, public-domain, brand-concept, and religious clearance assessment."""

    model_config = ConfigDict(extra="ignore")

    cleared: bool = True
    source_classification: str = "original"
    attribution_notice: str = ""
    disclaimer_required: str = ""
    blocking_issues: list[str] = Field(default_factory=list)


class AlternativeTreatmentContract(BaseModel):
    """Candidate creative treatment generated and scored internally before selection."""

    model_config = ConfigDict(extra="ignore")

    treatment_id: str
    title: str
    creative_angle: str
    narrative_approach: str
    visual_grammar: str
    sound_strategy: str
    pacing_profile: str
    narrative_depth_score: float = Field(default=0.85, ge=0.0, le=1.0)
    emotional_resonance_score: float = Field(default=0.85, ge=0.0, le=1.0)
    visual_originality_score: float = Field(default=0.85, ge=0.0, le=1.0)
    continuity_feasibility_score: float = Field(default=0.85, ge=0.0, le=1.0)
    budget_efficiency_score: float = Field(default=0.85, ge=0.0, le=1.0)
    composite_score: float = Field(default=0.85, ge=0.0, le=1.0)
    tradeoffs: str = ""


class DepartmentCapabilitiesContract(BaseModel):
    """Integrated 14 professional filmmaking department plans under one creative authority."""

    model_config = ConfigDict(extra="ignore")

    producer_plan: str = ""
    researcher_grounding: str = ""
    screenwriter_structure: str = ""
    director_vision: str = ""
    casting_direction: str = ""
    production_design: str = ""
    cinematography_plan: str = ""
    performance_direction: str = ""
    vfx_supervision: str = ""
    sound_design_plan: str = ""
    dialogue_voice_direction: str = ""
    film_editing_plan: str = ""
    colorist_grade_plan: str = ""
    quality_supervision_plan: str = ""
    selected_techniques: list[str] = Field(default_factory=list)


class AutonomousCreativeReasoningContract(BaseModel):
    """Complete pre-footage autonomous creative reasoning package."""

    model_config = ConfigDict(extra="ignore")

    deep_intention: str
    audience_profile: str
    intended_emotional_experience: str
    research_grounding: list[str] = Field(default_factory=list)
    dramatic_tension_release_curve: list[dict[str, Any]] = Field(default_factory=list)
    visual_symbolism: list[str] = Field(default_factory=list)
    candidate_treatments: list[AlternativeTreatmentContract] = Field(default_factory=list)
    selected_treatment_id: str = ""
    selection_justification: str = ""
    departments: DepartmentCapabilitiesContract = Field(default_factory=DepartmentCapabilitiesContract)
    rights_clearance: RightsClearanceContract = Field(default_factory=RightsClearanceContract)


class CharacterEntityContract(BaseModel):
    """Persistent character identity, physical appearance, wardrobe, proportions, and psychology."""

    model_config = ConfigDict(extra="ignore")

    entity_id: str
    canonical_name: str
    role_archetype: str = "protagonist"
    age_description: str = ""
    facial_characteristics: str = ""
    hair_and_eyes: str = ""
    skin_and_complexion: str = ""
    wardrobe_specification: str = ""
    physical_proportions: str = ""
    history_and_backstory: str = ""
    motivations: str = ""
    relationships: dict[str, str] = Field(default_factory=dict)
    baseline_knowledge: list[str] = Field(default_factory=list)
    voice_profile: str = ""
    conditioning_anchor_prompt: str = ""
    reference_asset_id: str | None = None


class LocationEntityContract(BaseModel):
    """Persistent architectural, geographic, and atmospheric world location."""

    model_config = ConfigDict(extra="ignore")

    entity_id: str
    canonical_name: str
    geography_and_era: str = ""
    architectural_details: str = ""
    materials_and_textures: str = ""
    default_lighting_and_weather: str = ""
    conditioning_anchor_prompt: str = ""
    reference_asset_id: str | None = None


class ObjectEntityContract(BaseModel):
    """Persistent hero object, vehicle, vessel, or symbolic prop and its physical rules."""

    model_config = ConfigDict(extra="ignore")

    entity_id: str
    canonical_name: str
    category: str = "prop"
    physical_design_spec: str = ""
    surface_materials: str = ""
    motion_physics_rules: str = ""
    initial_physical_state: str = ""
    conditioning_anchor_prompt: str = ""
    reference_asset_id: str | None = None


class WorldChronologySnapshotContract(BaseModel):
    """Evolving world state at a specific Act / Chapter / Scene / Shot boundary."""

    model_config = ConfigDict(extra="ignore")

    act_index: int = 1
    chapter_index: int = 1
    scene_index: int = 1
    shot_index: int = 1
    narrative_timestamp: str = "Day 1"
    time_of_day: str = "dawn"
    weather_and_atmosphere: str = "clear"
    lighting_state: str = "natural directional light"
    character_states: dict[str, dict[str, Any]] = Field(default_factory=dict)
    object_states: dict[str, str] = Field(default_factory=dict)
    audience_knowledge: list[str] = Field(default_factory=list)
    prior_events_summary: str = ""
    future_narrative_hooks: list[str] = Field(default_factory=list)


class PersistentWorldModelContract(BaseModel):
    """Structured evolving world model spanning scenes, restarts, sequels, and series."""

    model_config = ConfigDict(extra="ignore")

    universe_id: str = ""
    universe_slug: str = ""
    universe_name: str = ""
    canon_rules: list[str] = Field(default_factory=list)
    characters: list[CharacterEntityContract] = Field(default_factory=list)
    locations: list[LocationEntityContract] = Field(default_factory=list)
    objects: list[ObjectEntityContract] = Field(default_factory=list)
    chronology: list[WorldChronologySnapshotContract] = Field(default_factory=list)


class FootageDefectCategory(StrEnum):
    IDENTITY_DRIFT = "identity_drift"
    CONTINUITY_VIOLATION = "continuity_violation"
    POOR_ACTING = "poor_acting"
    UNNATURAL_MOTION = "unnatural_motion"
    PHYSICAL_INCONSISTENCY = "physical_inconsistency"
    INCORRECT_VISUAL_MEANING = "incorrect_visual_meaning"
    WEAK_COMPOSITION = "weak_composition"
    EMOTIONAL_FAILURE = "emotional_failure"
    NARRATIVE_REDUNDANCY = "narrative_redundancy"
    UNNECESSARY_SCENE = "unnecessary_scene"
    TECHNICAL_IMPERFECTION = "technical_imperfection"


class FootageDefectFinding(BaseModel):
    """Root-cause defect finding and minimal surgical correction strategy."""

    model_config = ConfigDict(extra="ignore")

    category: FootageDefectCategory
    severity: str = "medium"
    root_cause: str
    smallest_correction_action: str = "regenerate_with_identity_lock"
    evidence: str = ""
    revised_instruction: str = ""


class CompleteFilmReviewResult(BaseModel):
    """Whole-film audience experience evaluation combining deterministic telemetry, AI critic, and human authority."""

    model_config = ConfigDict(extra="ignore")

    passed: bool = True
    overall_experience_score: float = Field(default=0.85, ge=0.0, le=1.0)
    story_coherence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    meaning_communication_score: float = Field(default=0.85, ge=0.0, le=1.0)
    action_clarity_score: float = Field(default=0.85, ge=0.0, le=1.0)
    emotional_progression_score: float = Field(default=0.85, ge=0.0, le=1.0)
    character_recognizability_score: float = Field(default=0.85, ge=0.0, le=1.0)
    editing_intentionality_score: float = Field(default=0.85, ge=0.0, le=1.0)
    visual_audio_continuity_score: float = Field(default=0.85, ge=0.0, le=1.0)
    ending_delivery_score: float = Field(default=0.85, ge=0.0, le=1.0)
    deterministic_metrics: dict[str, Any] = Field(default_factory=dict)
    defects_across_film: list[dict[str, Any]] = Field(default_factory=list)
    human_feedback_applied: bool = False
    human_override_notes: str = ""
    audience_experience_summary: str = ""


class RevisionImpactPlan(BaseModel):
    """Dependency-aware surgical revision plan preserving unaffected approved shots."""

    model_config = ConfigDict(extra="ignore")

    instruction: str
    revision_type: str = "selective_scene_refinement"
    target_scope: str = "targeted_shots"
    affected_shot_indices: list[int] = Field(default_factory=list)
    preserved_locked_shot_indices: list[int] = Field(default_factory=list)
    removed_shot_indices: list[int] = Field(default_factory=list)
    world_model_updates: dict[str, Any] = Field(default_factory=dict)
    timeline_updates: dict[str, Any] = Field(default_factory=dict)
    new_shots_to_append: int = 0
    create_continuation_episode: bool = False
    strip_dialogue_to_visual: bool = False
    compress_target_ratio: float | None = None
    time_jump_years: int = 0
    summary: str = ""


class StoryGraphNodeContract(BaseModel):
    """Single causal event node in the persistent cinematic story graph."""

    model_config = ConfigDict(extra="ignore")

    node_key: str
    act_index: int = 1
    scene_index: int = 1
    beat_index: int = 1
    shot_index: int = 1
    actor_ids: list[str] = Field(default_factory=list)
    location_id: str = ""
    objective: str = ""
    action: str = ""
    consequence: str = ""
    causal_parent_keys: list[str] = Field(default_factory=list)
    setup_key: str = ""
    payoff_for_key: str = ""
    character_knowledge_gain: dict[str, list[str]] = Field(default_factory=dict)
    required_character_knowledge: dict[str, list[str]] = Field(default_factory=dict)
    audience_knowledge_gain: list[str] = Field(default_factory=list)
    object_state_changes: dict[str, str] = Field(default_factory=dict)
    unresolved_conflict: str = ""
    emotional_transition: str = ""
    epistemic_status: str = "approved_canon"
    source_citation: str = ""


class StoryContradictionFinding(BaseModel):
    """Detected plot hole, premature revelation, impossible knowledge, or state contradiction."""

    model_config = ConfigDict(extra="ignore")

    contradiction_type: str
    severity: str = "high"
    node_key: str = ""
    shot_index: int = 1
    description: str
    auto_repair_action: str = ""


class StoryGraphContract(BaseModel):
    """Complete causal story graph with setup/payoff tracking and contradiction audit."""

    model_config = ConfigDict(extra="ignore")

    universe_id: str = ""
    production_id: str = ""
    world_version: int = 1
    central_conflict: str = ""
    thematic_thesis: str = ""
    nodes: list[StoryGraphNodeContract] = Field(default_factory=list)
    contradictions: list[StoryContradictionFinding] = Field(default_factory=list)
    unresolved_hooks: list[str] = Field(default_factory=list)
    causality_valid: bool = True


class VisualIdentityRecordContract(BaseModel):
    """Reusable visual identity record with perceptual reference signatures across angles/states."""

    model_config = ConfigDict(extra="ignore")

    identity_key: str
    universe_id: str = ""
    category: str = "character"
    canonical_name: str
    physical_geometry_spec: str = ""
    surface_and_wardrobe_spec: str = ""
    viewing_angles: list[str] = Field(default_factory=lambda: ["front_three_quarter", "profile", "wide_full_body"])
    approved_appearance_states: dict[str, str] = Field(default_factory=dict)
    reference_image_paths: list[str] = Field(default_factory=list)
    perceptual_signature: dict[str, Any] = Field(default_factory=dict)
    conditioning_prompt: str = ""


class TemporalDefectEvidence(BaseModel):
    """Timestamped defect finding from adaptive temporal visual & reference inspection."""

    model_config = ConfigDict(extra="ignore")

    category: FootageDefectCategory
    severity: str = "medium"
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    timestamp_start_sec: float = 0.0
    timestamp_end_sec: float = 0.0
    measured_evidence: str = ""
    root_cause: str = ""
    proposed_correction: str = "approve"
    expected_improvement: float = 0.15
    additional_cost_usd: float = 0.0
    revised_instruction: str = ""


class EntityIdentityComparisonResult(BaseModel):
    """Entity-level multimodal visual identity comparison between canonical anchor and shot frames."""

    model_config = ConfigDict(extra="ignore")

    entity_name: str = ""
    entity_category: str = "character"
    same_entity_verified: bool = True
    facial_or_geometry_consistency: float = Field(default=0.85, ge=0.0, le=1.0)
    wardrobe_or_surface_consistency: float = Field(default=0.85, ge=0.0, le=1.0)
    proportion_and_material_consistency: float = Field(default=0.85, ge=0.0, le=1.0)
    overall_identity_score: float = Field(default=0.85, ge=0.0, le=1.0)
    observed_drift_notes: str = ""


class BlindFilmInterpretationResult(BaseModel):
    """Zero-leakage blind evaluation of an assembled film without screenplay/prompt exposure."""

    model_config = ConfigDict(extra="ignore")

    evaluator_mode: str = "automated_offline_media_audit"
    blind_input_verified: bool = True
    observed_events_summary: str = ""
    observed_characters_and_wants: list[str] = Field(default_factory=list)
    observed_spoken_lines: list[str] = Field(default_factory=list)
    observed_transformation: str = ""
    observed_emotions: list[str] = Field(default_factory=list)
    observed_main_message: str = ""
    confusing_or_weak_scenes: list[str] = Field(default_factory=list)
    ending_understandable: bool = True
    character_or_product_consistency_score: float = Field(default=0.80, ge=0.0, le=1.0)
    acting_and_motion_realism_score: float = Field(default=0.80, ge=0.0, le=1.0)
    cinematography_and_editing_score: float = Field(default=0.80, ge=0.0, le=1.0)
    audio_clarity_and_realism_score: float = Field(default=0.80, ge=0.0, le=1.0)
    lip_sync_naturalness_score: float = Field(default=0.80, ge=0.0, le=1.0)
    would_independent_viewer_watch_or_buy: bool = True
    honest_viewer_verdict: str = ""
    intended_vs_observed_alignment: float = Field(default=0.0, ge=0.0, le=1.0)
    discrepancies: list[str] = Field(default_factory=list)
    recommended_fixes: list[str] = Field(default_factory=list)


class BenchmarkIntegrityReport(BaseModel):
    """Honest media provenance and defect report per Section 21."""

    model_config = ConfigDict(extra="ignore")

    production_id: str
    media_provenance: MediaProvenanceClassification
    human_review_status: str = "pending"
    technical_verification_only: bool = False
    newly_generated_footage_pct: float = 0.0
    existing_footage_pct: float = 0.0
    offline_fixture_footage_pct: float = 0.0
    repeated_footage_pct: float = 0.0
    actual_provider_requests: int = 0
    estimated_cost_usd: float = 0.0
    actual_provider_cost_usd: float = 0.0
    failed_attempts: int = 0
    manual_interventions: int = 0
    narrative_defects: list[str] = Field(default_factory=list)
    technical_defects: list[str] = Field(default_factory=list)
    visual_evidence_paths: list[str] = Field(default_factory=list)
    remaining_limitations: list[str] = Field(default_factory=list)





