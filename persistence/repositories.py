"""Transactional repository operations for Ayah Studio MySQL persistence."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ayah.contracts import (
    ProductionState,
    ShotState,
    validate_production_transition,
    validate_shot_transition,
)
from ayah.persistence.database import utcnow
from ayah.persistence.models import (
    AsyncOperationRecord,
    AssetTagRecord,
    AssetUsageHistoryRecord,
    AyahTranslationRecord,
    BudgetReservationRecord,
    ContentVerificationRecord,
    CostEstimateRecord,
    CreativeBriefRecord,
    ExportProfileRecord,
    FailureRecord,
    GenerationAttemptRecord,
    MediaAssetRecord,
    ModelRegistryEntryRecord,
    ModelRequestRecord,
    PlatformAccountRecord,
    ProductionCheckpointRecord,
    ProductionRequestRecord,
    ProductionRunRecord,
    ProductionSettingsSnapshotRecord,
    ProductionStageRecord,
    ProjectRecord,
    PromptVersionRecord,
    PublicationApprovalRecord,
    PublicationDraftRecord,
    PublicationJobRecord,
    PublicationStatusHistoryRecord,
    PublishedVideoReferenceRecord,
    QualityAssessmentRecord,
    QuranAyahRecord,
    QuranSurahRecord,
    RecitationRecordingRecord,
    RecitationTimingRecord,
    ReciterRecord,
    RenderJobRecord,
    RetryDecisionRecord,
    SceneRecord,
    ScreenplayRecord,
    ShotRecord,
    SourceProvenanceRecord,
    StoryboardRecord,
    TafsirReferenceRecord,
    TafsirSourceRecord,
    TimelineSegmentRecord,
    TranslationEditionRecord,
    UsageRecord,
    UserAccountRecord,
    UserSessionRecord,
    AuditLogRecord,
    CommercialAccessRequestRecord,
    CreativeStylePresetRecord,
    VisualIdentityRecord,
)


def today_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class ProductionRepository:
    """Manages persistent production runs, state transitions, shots, and checkpoints."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_or_create_project(
        self,
        slug: str,
        name: str,
        description: str = "",
        mode: str = "quran",
        owner_user_id: str | None = None,
        tenant_id: str = "tenant_owner",
    ) -> ProjectRecord:
        stmt = select(ProjectRecord).where(ProjectRecord.slug == slug)
        project = self.session.execute(stmt).scalar_one_or_none()
        if project is None:
            project = ProjectRecord(
                slug=slug,
                name=name,
                description=description,
                production_mode=mode,
                owner_user_id=owner_user_id,
                tenant_id=tenant_id or "tenant_owner",
            )
            self.session.add(project)
            self.session.flush()
        return project

    def create_production_run(
        self,
        *,
        production_mode: str,
        title: str,
        surah_number: int | None = None,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        prompt: str = "",
        requested_duration_seconds: float | None = None,
        quality_mode: str = "maximum",
        target_aspect_ratio: str = "16:9",
        target_width: int = 1920,
        target_height: int = 1080,
        subtitle_languages: str = "ar,en,bn",
        max_budget_usd: float = 25.0,
        redacted_settings: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        owner_user_id: str | None = None,
        tenant_id: str = "tenant_owner",
    ) -> ProductionRunRecord:
        project_slug = f"surah-{surah_number}" if surah_number else "general-productions"
        project = self.get_or_create_project(
            slug=project_slug,
            name=f"Surah {surah_number}" if surah_number else "General Cinematic Productions",
            mode=production_mode,
            owner_user_id=owner_user_id,
            tenant_id=tenant_id or "tenant_owner",
        )
        idem = idempotency_key or hashlib.sha256(
            f"{production_mode}:{surah_number}:{ayah_start}:{ayah_end}:{prompt}:{utcnow().isoformat()}".encode()
        ).hexdigest()[:40]

        req = ProductionRequestRecord(
            project_id=project.id,
            idempotency_key=idem,
            production_mode=production_mode,
            surah_number=surah_number,
            ayah_start=ayah_start,
            ayah_end=ayah_end,
            reciter_id=reciter_id,
            prompt=prompt,
            requested_duration_seconds=requested_duration_seconds,
            quality_mode=quality_mode,
            target_aspect_ratio=target_aspect_ratio,
            target_width=target_width,
            target_height=target_height,
            subtitle_languages=subtitle_languages,
            max_budget_usd=max_budget_usd,
        )
        self.session.add(req)
        self.session.flush()

        run = ProductionRunRecord(
            request_id=req.id,
            title=title,
            production_mode=production_mode,
            surah_number=surah_number,
            ayah_start=ayah_start,
            ayah_end=ayah_end,
            state=ProductionState.CREATED.value,
            current_stage="created",
            owner_user_id=owner_user_id,
            tenant_id=tenant_id or "tenant_owner",
        )
        self.session.add(run)
        self.session.flush()

        if redacted_settings:
            snap = ProductionSettingsSnapshotRecord(
                production_id=run.id,
                redacted_settings_json=redacted_settings,
            )
            self.session.add(snap)
            self.session.flush()

        return run

    def transition_production_state(
        self,
        production_id: str,
        target_state: ProductionState,
        stage_name: str | None = None,
        details: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> ProductionRunRecord:
        run = self.get_production(production_id)
        current = ProductionState(run.state)
        validate_production_transition(current, target_state)

        run.state = target_state.value
        run.current_stage = stage_name or target_state.value
        if error_message is not None:
            run.error_message = error_message
        if target_state == ProductionState.COMPLETED:
            run.completed_at = utcnow()

        stage = ProductionStageRecord(
            production_id=run.id,
            stage_name=run.current_stage,
            from_state=current.value,
            to_state=target_state.value,
            status="failed" if target_state == ProductionState.FAILED else "completed",
            details=details or {},
        )
        self.session.add(stage)
        self.session.flush()
        return run

    def get_production(
        self,
        production_id: str,
        tenant_id: str | None = None,
    ) -> ProductionRunRecord:
        run = self.session.get(ProductionRunRecord, production_id)
        if run is None:
            raise ValueError(f"Production '{production_id}' not found.")
        if tenant_id and run.tenant_id and run.tenant_id != tenant_id:
            raise PermissionError(
                f"Tenant isolation enforced: '{tenant_id}' cannot access production owned by '{run.tenant_id}'."
            )
        return run

    def get_request(self, request_id: str) -> ProductionRequestRecord | None:
        return self.session.get(ProductionRequestRecord, request_id)

    def list_productions(
        self,
        limit: int = 50,
        tenant_id: str | None = None,
    ) -> list[ProductionRunRecord]:
        stmt = select(ProductionRunRecord)
        if tenant_id:
            stmt = stmt.where(ProductionRunRecord.tenant_id == tenant_id)
        stmt = stmt.order_by(ProductionRunRecord.created_at.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def save_storyboard_and_shots(
        self,
        production_id: str,
        storyboard_dict: dict[str, Any],
        shots_data: list[dict[str, Any]],
    ) -> list[ShotRecord]:
        brief_data = storyboard_dict.get("creative_brief", {})
        stmt_b = select(CreativeBriefRecord).where(
            CreativeBriefRecord.production_id == production_id
        )
        brief = self.session.execute(stmt_b).scalar_one_or_none()
        if brief is None:
            brief = CreativeBriefRecord(
                production_id=production_id,
                title=str(brief_data.get("title", "Production Brief"))[:255],
                logline=brief_data.get("logline", ""),
                brief_json=brief_data,
            )
            self.session.add(brief)
        else:
            brief.brief_json = brief_data

        vis_data = brief_data.get("visual_identity", {})
        stmt_v = select(VisualIdentityRecord).where(
            VisualIdentityRecord.production_id == production_id
        )
        vis = self.session.execute(stmt_v).scalar_one_or_none()
        if vis is None:
            vis = VisualIdentityRecord(
                production_id=production_id,
                identity_json=vis_data,
            )
            self.session.add(vis)
        else:
            vis.identity_json = vis_data

        stmt_sb = select(StoryboardRecord).where(
            StoryboardRecord.production_id == production_id
        )
        sb = self.session.execute(stmt_sb).scalar_one_or_none()
        total_dur = float(storyboard_dict.get("total_planned_duration_seconds", 0.0))
        if sb is None:
            sb = StoryboardRecord(
                production_id=production_id,
                total_planned_duration_seconds=total_dur,
                storyboard_json=storyboard_dict,
            )
            self.session.add(sb)
        else:
            sb.total_planned_duration_seconds = total_dur
            sb.storyboard_json = storyboard_dict

        existing_shots = {s.shot_index: s for s in self.list_shots(production_id)}
        records: list[ShotRecord] = []
        for s_item in shots_data:
            idx = int(s_item["shot_index"])
            if idx in existing_shots:
                rec = existing_shots[idx]
                rec.shot_plan_json = s_item
                rec.act_index = int(s_item.get("act_index", rec.act_index or 1))
                rec.chapter_index = int(s_item.get("chapter_index", rec.chapter_index or 1))
                rec.sequence_index = int(s_item.get("sequence_index", rec.sequence_index or 1))
                rec.scene_index = int(s_item.get("scene_index", rec.scene_index or idx))
                rec.expected_duration_seconds = float(s_item.get("expected_duration_seconds", rec.expected_duration_seconds or 8.0))
                rec.importance_tier = str(s_item.get("shot_value_tier", rec.importance_tier or "standard"))
                rec.character_ids_json = list(s_item.get("character_ids") or rec.character_ids_json or [])
                rec.location_id = s_item.get("location_id") or rec.location_id
                if not rec.locked:
                    rec.video_generation_prompt = s_item["video_generation_prompt"]
                records.append(rec)
                continue

            scene = SceneRecord(
                production_id=production_id,
                chapter_index=int(s_item.get("chapter_index", 1)),
                sequence_index=int(s_item.get("sequence_index", 1)),
                scene_index=int(s_item.get("scene_index", idx)),
                title=str(s_item.get("scene_title") or s_item.get("chapter_title", f"Scene {idx}"))[:255],
                narrative_purpose=s_item.get("narrative_purpose", ""),
                duration_seconds=float(s_item.get("expected_duration_seconds", 8.0)),
            )
            self.session.add(scene)
            self.session.flush()

            loc_raw = str(s_item.get("location_id") or "").strip()
            shot = ShotRecord(
                production_id=production_id,
                scene_id=scene.id,
                shot_index=idx,
                act_index=int(s_item.get("act_index", 1)),
                chapter_index=int(s_item.get("chapter_index", 1)),
                sequence_index=int(s_item.get("sequence_index", 1)),
                scene_index=int(s_item.get("scene_index", idx)),
                state=ShotState.PENDING.value,
                locked=bool(s_item.get("locked", False)),
                importance_tier=str(s_item.get("shot_value_tier", "standard"))[:32],
                character_ids_json=list(s_item.get("character_ids") or []),
                location_id=(loc_raw[:64] if loc_raw else None),
                ayah_number_start=s_item.get("ayah_number_start"),
                ayah_number_end=s_item.get("ayah_number_end"),
                expected_duration_seconds=float(s_item.get("expected_duration_seconds", 8.0)),
                use_reference_image=bool(s_item.get("use_reference_image", False)),
                reference_image_prompt=s_item.get("reference_image_prompt", ""),
                video_generation_prompt=s_item["video_generation_prompt"],
                shot_plan_json=s_item,
            )
            self.session.add(shot)
            self.session.flush()

            pv = PromptVersionRecord(
                production_id=production_id,
                shot_id=shot.id,
                version_number=1,
                prompt_type="video",
                prompt_text=shot.video_generation_prompt,
                revision_reason="initial_director_plan",
            )
            self.session.add(pv)
            records.append(shot)

        self.session.flush()
        return records

    def list_shots(self, production_id: str) -> list[ShotRecord]:
        stmt = (
            select(ShotRecord)
            .where(ShotRecord.production_id == production_id)
            .order_by(ShotRecord.shot_index.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def get_shot(self, shot_id: str) -> ShotRecord:
        shot = self.session.get(ShotRecord, shot_id)
        if shot is None:
            raise ValueError(f"Shot '{shot_id}' not found.")
        return shot

    def transition_shot_state(
        self,
        shot_id: str,
        target_state: ShotState,
        rejection_reason: str | None = None,
        revised_prompt: str | None = None,
    ) -> ShotRecord:
        shot = self.get_shot(shot_id)
        current = ShotState(shot.state)
        validate_shot_transition(current, target_state)
        shot.state = target_state.value
        if rejection_reason:
            shot.last_rejection_reason = rejection_reason
        if revised_prompt:
            shot.video_generation_prompt = revised_prompt
            pv = PromptVersionRecord(
                production_id=shot.production_id,
                shot_id=shot.id,
                version_number=shot.retry_count + 2,
                prompt_type="video",
                prompt_text=revised_prompt,
                revision_reason=rejection_reason or "selective_regeneration",
            )
            self.session.add(pv)
        self.session.flush()
        return shot

    def save_checkpoint(
        self,
        production_id: str,
        checkpoint_key: str,
        state: str,
        completed_shot_indices: list[int],
        payload: dict[str, Any] | None = None,
    ) -> ProductionCheckpointRecord:
        cp = ProductionCheckpointRecord(
            production_id=production_id,
            checkpoint_key=checkpoint_key,
            state=state,
            completed_shot_indices=completed_shot_indices,
            payload_json=payload or {},
        )
        self.session.add(cp)
        self.session.flush()
        return cp

    def get_latest_checkpoint(self, production_id: str) -> ProductionCheckpointRecord | None:
        stmt = (
            select(ProductionCheckpointRecord)
            .where(ProductionCheckpointRecord.production_id == production_id)
            .order_by(ProductionCheckpointRecord.id.desc())
            .limit(1)
        )
        return self.session.execute(stmt).scalar_one_or_none()

class AIExecutionRepository:
    """Persists model registry entries, requests, async operations, and quality reviews."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def upsert_model_registry_entry(
        self,
        *,
        role: str,
        model_id: str,
        location: str,
        modalities: list[str],
        max_clip_duration_seconds: int | None,
        supported_resolutions: list[str],
        supported_aspect_ratios: list[str],
        supports_reference_images: bool,
        supports_audio_generation: bool,
        supports_structured_output: bool,
        pricing_config: dict[str, Any],
        availability_status: str,
        verified_at: datetime | None = None,
    ) -> ModelRegistryEntryRecord:
        stmt = select(ModelRegistryEntryRecord).where(
            ModelRegistryEntryRecord.role == role,
            ModelRegistryEntryRecord.model_id == model_id,
        )
        entry = self.session.execute(stmt).scalar_one_or_none()
        if entry is None:
            entry = ModelRegistryEntryRecord(
                role=role,
                model_id=model_id,
                location=location,
                modalities_json=modalities,
                max_clip_duration_seconds=max_clip_duration_seconds,
                supported_resolutions_json=supported_resolutions,
                supported_aspect_ratios_json=supported_aspect_ratios,
                supports_reference_images=supports_reference_images,
                supports_audio_generation=supports_audio_generation,
                supports_structured_output=supports_structured_output,
                pricing_config_json=pricing_config,
                availability_status=availability_status,
                verified_at=verified_at,
            )
            self.session.add(entry)
        else:
            entry.location = location
            entry.modalities_json = modalities
            entry.max_clip_duration_seconds = max_clip_duration_seconds
            entry.supported_resolutions_json = supported_resolutions
            entry.supported_aspect_ratios_json = supported_aspect_ratios
            entry.supports_reference_images = supports_reference_images
            entry.supports_audio_generation = supports_audio_generation
            entry.supports_structured_output = supports_structured_output
            entry.pricing_config_json = pricing_config
            entry.availability_status = availability_status
            if verified_at:
                entry.verified_at = verified_at
        self.session.flush()
        return entry

    def record_model_request(
        self,
        *,
        role: str,
        model_id: str,
        location: str,
        operation_type: str,
        status: str,
        latency_ms: int = 0,
        estimated_cost_usd: float = 0.0,
        production_id: str | None = None,
        shot_id: str | None = None,
        error_type: str | None = None,
        error_message: str | None = None,
        input_units: float = 0.0,
        output_units: float = 0.0,
        unit_type: str = "tokens",
    ) -> ModelRequestRecord:
        req = ModelRequestRecord(
            production_id=production_id,
            shot_id=shot_id,
            role=role,
            model_id=model_id,
            location=location,
            operation_type=operation_type,
            status=status,
            latency_ms=latency_ms,
            estimated_cost_usd=estimated_cost_usd,
            error_type=error_type,
            error_message=error_message,
        )
        self.session.add(req)
        self.session.flush()

        if estimated_cost_usd > 0 or input_units > 0 or output_units > 0:
            usage = UsageRecord(
                production_id=production_id,
                model_request_id=req.id,
                model_id=model_id,
                modality=operation_type,
                input_units=input_units,
                output_units=output_units,
                unit_type=unit_type,
                estimated_cost_usd=estimated_cost_usd,
                usage_date=today_utc_str(),
            )
            self.session.add(usage)
            if production_id and estimated_cost_usd > 0:
                run = self.session.get(ProductionRunRecord, production_id)
                if run is not None:
                    run.actual_cost_usd = round(run.actual_cost_usd + estimated_cost_usd, 6)
            self.session.flush()

        return req

    def find_active_async_operation(self, idempotency_key: str) -> AsyncOperationRecord | None:
        stmt = (
            select(AsyncOperationRecord)
            .where(
                AsyncOperationRecord.idempotency_key == idempotency_key,
                AsyncOperationRecord.status.in_(["running", "succeeded"]),
            )
            .order_by(AsyncOperationRecord.created_at.desc())
            .limit(1)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def register_async_operation(
        self,
        *,
        operation_name: str,
        idempotency_key: str,
        model_id: str,
        location: str,
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> AsyncOperationRecord:
        op = AsyncOperationRecord(
            operation_name=operation_name,
            production_id=production_id,
            shot_id=shot_id,
            idempotency_key=idempotency_key,
            model_id=model_id,
            location=location,
            status="running",
        )
        self.session.add(op)
        self.session.flush()
        return op

    def update_async_operation(
        self,
        operation_name: str,
        status: str,
        result_gcs_uri: str | None = None,
        result_local_path: str | None = None,
        error_message: str | None = None,
    ) -> AsyncOperationRecord | None:
        stmt = select(AsyncOperationRecord).where(
            AsyncOperationRecord.operation_name == operation_name
        )
        op = self.session.execute(stmt).scalar_one_or_none()
        if op is not None:
            op.status = status
            if result_gcs_uri:
                op.result_gcs_uri = result_gcs_uri
            if result_local_path:
                op.result_local_path = result_local_path
            if error_message:
                op.error_message = error_message
            self.session.flush()
        return op

    def record_quality_assessment(
        self,
        *,
        production_id: str,
        shot_id: str | None,
        review_layer: str,
        passed: bool,
        overall_score: float,
        rubric_json: dict[str, Any],
        explanation: str,
    ) -> QualityAssessmentRecord:
        qa = QualityAssessmentRecord(
            production_id=production_id,
            shot_id=shot_id,
            review_layer=review_layer,
            passed=passed,
            overall_score=overall_score,
            rubric_json=rubric_json,
            explanation=explanation,
        )
        self.session.add(qa)
        self.session.flush()
        return qa

    def record_retry_decision(
        self,
        *,
        production_id: str,
        shot_id: str,
        attempt_number: int,
        decision: str,
        reason: str,
        revised_prompt: str = "",
    ) -> RetryDecisionRecord:
        rd = RetryDecisionRecord(
            production_id=production_id,
            shot_id=shot_id,
            attempt_number=attempt_number,
            decision=decision,
            reason=reason,
            revised_prompt=revised_prompt,
        )
        self.session.add(rd)
        self.session.flush()
        return rd


class BudgetRepository:
    """Atomic budget checking, cost estimation persistence, and concurrent reservation locking."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_daily_spend_and_active_reservations(self, date_str: str | None = None) -> float:
        d = date_str or today_utc_str()
        stmt_usage = select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0.0)).where(
            UsageRecord.usage_date == d
        )
        actual_spend = float(self.session.execute(stmt_usage).scalar_one())

        stmt_res = (
            select(BudgetReservationRecord)
            .where(
                BudgetReservationRecord.reservation_date == d,
                BudgetReservationRecord.status == "active",
            )
            .with_for_update()
        )
        active_reservations = list(self.session.execute(stmt_res).scalars().all())
        unconsumed_reserved = sum(
            max(0.0, r.reserved_amount_usd - r.consumed_amount_usd) for r in active_reservations
        )
        return round(actual_spend + unconsumed_reserved, 6)

    def reserve_budget(
        self,
        *,
        production_id: str,
        reserved_amount_usd: float,
        max_production_budget_usd: float,
        max_daily_budget_usd: float,
    ) -> BudgetReservationRecord:
        if reserved_amount_usd > max_production_budget_usd:
            raise ValueError(
                f"Estimated reserved cost (${reserved_amount_usd:.4f}) exceeds "
                f"MAX_PRODUCTION_COST_USD (${max_production_budget_usd:.2f})."
            )

        d = today_utc_str()
        current_committed = self.get_daily_spend_and_active_reservations(d)
        stmt_existing = (
            select(BudgetReservationRecord)
            .where(BudgetReservationRecord.production_id == production_id)
            .with_for_update()
        )
        existing = self.session.execute(stmt_existing).scalar_one_or_none()
        existing_unconsumed = (
            max(0.0, existing.reserved_amount_usd - existing.consumed_amount_usd)
            if existing and existing.status == "active"
            else 0.0
        )

        projected_daily = current_committed - existing_unconsumed + reserved_amount_usd
        if projected_daily > max_daily_budget_usd:
            raise ValueError(
                f"Projected daily expenditure (${projected_daily:.4f}) exceeds "
                f"MAX_DAILY_COST_USD (${max_daily_budget_usd:.2f})."
            )

        if existing is None:
            existing = BudgetReservationRecord(
                production_id=production_id,
                reservation_date=d,
                reserved_amount_usd=reserved_amount_usd,
                consumed_amount_usd=0.0,
                status="active",
            )
            self.session.add(existing)
        else:
            existing.reserved_amount_usd = reserved_amount_usd
            existing.status = "active"

        run = self.session.get(ProductionRunRecord, production_id)
        if run is not None:
            run.reserved_budget_usd = reserved_amount_usd
        self.session.flush()
        return existing

    def consume_budget(
        self,
        production_id: str,
        amount_usd: float,
        stop_on_limit: bool = True,
    ) -> BudgetReservationRecord | None:
        stmt = (
            select(BudgetReservationRecord)
            .where(BudgetReservationRecord.production_id == production_id)
            .with_for_update()
        )
        res = self.session.execute(stmt).scalar_one_or_none()
        if res is None:
            return None
        new_consumed = round(res.consumed_amount_usd + amount_usd, 6)
        if stop_on_limit and new_consumed > res.reserved_amount_usd + 1e-5:
            raise ValueError(
                f"Budget limit reached for production '{production_id}': "
                f"consumed ${new_consumed:.4f} > reserved ${res.reserved_amount_usd:.4f}."
            )
        res.consumed_amount_usd = new_consumed
        self.session.flush()
        return res

    def settle_reservation(self, production_id: str) -> None:
        stmt = select(BudgetReservationRecord).where(
            BudgetReservationRecord.production_id == production_id
        )
        res = self.session.execute(stmt).scalar_one_or_none()
        if res is not None:
            res.status = "settled"
            self.session.flush()

class AssetRepository:
    """Persistent media asset registry with SHA-256 deduplication and semantic tag retrieval."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def find_by_hash(self, content_hash_sha256: str) -> MediaAssetRecord | None:
        stmt = select(MediaAssetRecord).where(
            MediaAssetRecord.content_hash_sha256 == content_hash_sha256
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def register_asset(
        self,
        *,
        asset_type: str,
        content_hash_sha256: str,
        local_cache_path: str,
        gcs_uri: str | None = None,
        source: str = "vertex_ai",
        model_id: str = "",
        generation_prompt: str = "",
        generation_settings: dict[str, Any] | None = None,
        duration_seconds: float = 0.0,
        width: int = 0,
        height: int = 0,
        aspect_ratio: str = "16:9",
        tags: list[str] | None = None,
        visual_characteristics: dict[str, Any] | None = None,
        quality_score: float = 0.0,
        quality_approved: bool = False,
        production_id: str | None = None,
        shot_id: str | None = None,
        deduplicate: bool = True,
    ) -> MediaAssetRecord:
        existing = self.find_by_hash(content_hash_sha256) if deduplicate else None
        if existing is not None:
            existing.usage_count += 1
            if gcs_uri and not existing.gcs_uri:
                existing.gcs_uri = gcs_uri
            if quality_score > existing.quality_score:
                existing.quality_score = quality_score
            if quality_approved:
                existing.quality_approved = True
            asset = existing
        else:
            clean_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
            asset = MediaAssetRecord(
                asset_type=asset_type,
                content_hash_sha256=content_hash_sha256,
                source=source,
                model_id=model_id,
                generation_prompt=generation_prompt,
                generation_settings_json=generation_settings or {},
                duration_seconds=duration_seconds,
                width=width,
                height=height,
                aspect_ratio=aspect_ratio,
                semantic_tags_text=", ".join(clean_tags),
                visual_characteristics_json=visual_characteristics or {},
                quality_score=quality_score,
                quality_approved=quality_approved,
                gcs_uri=gcs_uri,
                local_cache_path=local_cache_path,
                usage_count=1,
            )
            self.session.add(asset)
            self.session.flush()
            for t in clean_tags:
                self.session.add(AssetTagRecord(asset_id=asset.id, tag=t[:64]))

        if production_id:
            self.session.add(
                AssetUsageHistoryRecord(
                    asset_id=asset.id,
                    production_id=production_id,
                    shot_id=shot_id,
                    reused=existing is not None,
                )
            )
        self.session.flush()
        return asset

    def list_assets(
        self,
        asset_type: str | None = None,
        approved_only: bool = False,
        search_query: str = "",
        limit: int = 100,
    ) -> list[MediaAssetRecord]:
        stmt = select(MediaAssetRecord)
        if asset_type:
            stmt = stmt.where(MediaAssetRecord.asset_type == asset_type)
        if approved_only:
            stmt = stmt.where(MediaAssetRecord.quality_approved.is_(True))
        if search_query.strip():
            q = f"%{search_query.strip()}%"
            stmt = stmt.where(
                MediaAssetRecord.generation_prompt.ilike(q)
                | MediaAssetRecord.semantic_tags_text.ilike(q)
            )
        stmt = stmt.order_by(MediaAssetRecord.created_at.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())


class CommercialRepository:
    """Preserves commercial security, authentication, RBAC, tenant isolation, audit logging, and backups."""

    ROLE_PERMISSIONS: dict[str, set[str]] = {
        "owner": {"read", "preview", "prepare", "launch_paid", "regenerate", "approve", "publish", "backup", "admin"},
        "admin": {"read", "preview", "prepare", "launch_paid", "regenerate", "approve", "publish", "backup", "admin"},
        "director": {"read", "preview", "prepare", "launch_paid", "regenerate"},
        "reviewer": {"read", "preview", "approve", "publish"},
        "viewer": {"read", "preview"},
    }

    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def hash_password(password: str, salt: str = "ayah_studio_salt_v1") -> str:
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
        return f"pbkdf2_sha256$120000${salt}${dk.hex()}"

    @classmethod
    def verify_password(cls, password: str, stored_hash: str) -> bool:
        if not stored_hash or "$" not in stored_hash:
            return False
        parts = stored_hash.split("$")
        if len(parts) != 4:
            return False
        return cls.hash_password(password, salt=parts[2]) == stored_hash

    def ensure_default_accounts_and_presets(self) -> UserAccountRecord:
        stmt = select(UserAccountRecord).where(UserAccountRecord.email == "owner@ayahstudio.local")
        owner = self.session.execute(stmt).scalar_one_or_none()
        if owner is None:
            owner = UserAccountRecord(
                email="owner@ayahstudio.local",
                full_name="Yamin · Studio Owner & Executive Director",
                role="owner",
                tenant_id="tenant_owner",
                password_hash=self.hash_password("ayah-studio-owner"),
                max_daily_budget_usd=50.0,
                max_production_budget_usd=25.0,
                is_active=True,
            )
            self.session.add(owner)
            self.session.flush()
        else:
            owner.password_hash = self.hash_password("ayah-studio-owner")
            self.session.flush()

        stmt_partner = select(UserAccountRecord).where(UserAccountRecord.email == "partner@crescentmedia.org")
        if self.session.execute(stmt_partner).scalar_one_or_none() is None:
            self.session.add(
                UserAccountRecord(
                    email="partner@crescentmedia.org",
                    full_name="Crescent Media Partner Studio",
                    role="director",
                    tenant_id="tenant_crescent",
                    password_hash=self.hash_password("crescent-partner"),
                    max_daily_budget_usd=25.0,
                    max_production_budget_usd=15.0,
                    is_active=True,
                )
            )
            self.session.flush()

        default_presets = [
            (
                "sacred-emerald-dawn",
                "Sacred Emerald & Desert Dawn",
                "quran",
                "Warm golden dawn rays piercing atmospheric highland mist with deep obsidian shadows and emerald botanical detail.",
                ["#050608", "#D4A853", "#10B981", "#1E293B"],
                "Slow 50mm anamorphic dolly glides & contemplative macro transitions",
                "Diffused golden-hour rim light with volumetric atmospheric rays",
                ["Tawhid", "Tawakkul", "Shukr", "Tazkiyat_al_Qalb"],
            ),
            (
                "celestial-ayat-reflection",
                "Celestial Ayat & Cosmic Awe",
                "quran",
                "High-altitude night-to-dawn horizons, desert starlight transitioning into breaking morning light over ancient stone valleys.",
                ["#030712", "#E5C158", "#38BDF8", "#0F172A"],
                "Wide 35mm crane ascents & stabilized aerial horizon sweeps",
                "Deep twilight contrast into warm amber sunrise",
                ["Tawhid", "Taqwa", "Dhikr", "Ma'rifah"],
            ),
            (
                "imax-natural-expedition",
                "IMAX Natural Expedition",
                "general",
                "Photorealistic 24fps nature documentary cinematography with crisp optical depth, flowing alpine water, and ancient cedar forests.",
                ["#0A0D13", "#38BDF8", "#F59E0B", "#10B981"],
                "Stabilized gimbal tracking & 85mm telephoto natural detail",
                "Crisp directional sunlight through misty canopy",
                ["Contemplation", "Creation Wonder"],
            ),
        ]
        for slug, name, pmode, desc, pal, cam, light, focus in default_presets:
            stmt_p = select(CreativeStylePresetRecord).where(CreativeStylePresetRecord.slug == slug)
            if self.session.execute(stmt_p).scalar_one_or_none() is None:
                self.session.add(
                    CreativeStylePresetRecord(
                        tenant_id="tenant_owner",
                        slug=slug,
                        name=name,
                        production_mode=pmode,
                        description=desc,
                        color_palette_json=pal,
                        camera_language=cam,
                        lighting_philosophy=light,
                        visual_motifs_json=focus,
                    )
                )
        self.session.flush()
        return owner

    def list_accounts(self) -> list[UserAccountRecord]:
        self.ensure_default_accounts_and_presets()
        stmt = (
            select(UserAccountRecord)
            .where(UserAccountRecord.is_active.is_(True))
            .order_by(UserAccountRecord.created_at.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def get_account_by_email(self, email: str) -> UserAccountRecord | None:
        self.ensure_default_accounts_and_presets()
        stmt = select(UserAccountRecord).where(UserAccountRecord.email == (email or "").strip())
        return self.session.execute(stmt).scalar_one_or_none()

    def check_permission(self, email_or_role: str | None, action: str) -> UserAccountRecord:
        if not email_or_role or str(email_or_role).strip().lower() in ("anonymous", "guest", "none"):
            self.record_audit_log(
                user_id=None,
                tenant_id="anonymous",
                action=action,
                resource_type="studio_security",
                status="blocked_anonymous",
                details={"reason": "Anonymous visitors cannot execute protected studio operations."},
            )
            raise PermissionError("Authentication required: anonymous visitors cannot execute paid or mutating studio actions.")

        acct = self.get_account_by_email(email_or_role)
        role = acct.role if acct else str(email_or_role).strip().lower()
        allowed = self.ROLE_PERMISSIONS.get(role, set())
        if action not in allowed:
            self.record_audit_log(
                user_id=acct.id if acct else None,
                tenant_id=acct.tenant_id if acct else "unknown",
                action=action,
                resource_type="studio_security",
                status="forbidden_role",
                details={"role": role, "required_action": action},
            )
            raise PermissionError(f"Role '{role}' is not authorized to perform '{action}'.")
        if acct is None:
            acct = self.ensure_default_accounts_and_presets()
        return acct

    def record_audit_log(
        self,
        *,
        user_id: str | None,
        tenant_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        status: str = "allowed",
        details: dict[str, Any] | None = None,
        ip_address: str = "127.0.0.1",
    ) -> AuditLogRecord:
        entry = AuditLogRecord(
            user_id=user_id,
            tenant_id=tenant_id or "tenant_owner",
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            status=status,
            details_json=details or {},
        )
        self.session.add(entry)
        self.session.flush()
        return entry

    def list_audit_logs(self, limit: int = 25, tenant_id: str | None = None) -> list[AuditLogRecord]:
        stmt = select(AuditLogRecord)
        if tenant_id:
            stmt = stmt.where(AuditLogRecord.tenant_id == tenant_id)
        stmt = stmt.order_by(AuditLogRecord.id.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def list_style_presets(self, production_mode: str | None = None) -> list[CreativeStylePresetRecord]:
        self.ensure_default_accounts_and_presets()
        stmt = select(CreativeStylePresetRecord)
        if production_mode:
            stmt = stmt.where(CreativeStylePresetRecord.production_mode == production_mode)
        stmt = stmt.order_by(CreativeStylePresetRecord.created_at.asc())
        return list(self.session.execute(stmt).scalars().all())

    def create_recovery_backup_snapshot(self, backup_dir: Any) -> dict[str, Any]:
        import json
        from pathlib import Path

        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        ts = utcnow().strftime("%Y%m%d_%H%M%S")
        out_path = bdir / f"ayah_studio_backup_{ts}.json"

        runs = list(self.session.execute(select(ProductionRunRecord).order_by(ProductionRunRecord.created_at.desc()).limit(100)).scalars().all())
        assets = list(self.session.execute(select(MediaAssetRecord).order_by(MediaAssetRecord.created_at.desc()).limit(200)).scalars().all())
        presets = self.list_style_presets()

        payload = {
            "backup_timestamp_utc": utcnow().isoformat(),
            "production_count": len(runs),
            "asset_count": len(assets),
            "preset_count": len(presets),
            "productions": [
                {
                    "id": r.id,
                    "title": r.title,
                    "mode": r.production_mode,
                    "surah_number": r.surah_number,
                    "ayah_start": r.ayah_start,
                    "ayah_end": r.ayah_end,
                    "state": r.state,
                    "duration_seconds": r.total_duration_seconds,
                    "actual_cost_usd": r.actual_cost_usd,
                    "quality_score": r.quality_score,
                    "final_video_path": r.final_video_path,
                    "final_gcs_uri": r.final_gcs_uri,
                    "tenant_id": r.tenant_id,
                }
                for r in runs
            ],
            "style_presets": [
                {
                    "slug": p.slug,
                    "name": p.name,
                    "mode": p.production_mode,
                    "palette": p.color_palette_json,
                }
                for p in presets
            ],
        }
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.record_audit_log(
            user_id=None,
            tenant_id="tenant_owner",
            action="create_recovery_backup",
            resource_type="database_snapshot",
            resource_id=out_path.name,
            status="allowed",
            details={"production_count": len(runs), "asset_count": len(assets)},
        )
        return {
            "ok": True,
            "backup_path": str(out_path),
            "production_count": len(runs),
            "asset_count": len(assets),
            "preset_count": len(presets),
        }


CommercialSecurityRepository = CommercialRepository


class WorldAndLearningRepository:
    """Repository for Persistent Cinematic Worlds, Versions, Asset Locks, Whole-Film Reviews, and Learning."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_or_create_universe(
        self,
        slug: str,
        name: str,
        description: str = "",
        canon_rules: list[str] | None = None,
        style_bible: dict[str, Any] | None = None,
        tenant_id: str = "tenant_owner",
    ) -> Any:
        from ayah.persistence.models import CinematicUniverseRecord

        stmt = select(CinematicUniverseRecord).where(CinematicUniverseRecord.slug == slug[:128])
        uni = self.session.execute(stmt).scalar_one_or_none()
        if uni is None:
            uni = CinematicUniverseRecord(
                slug=slug[:128],
                name=(name or "Original Universe")[:255],
                description=description,
                tenant_id=(tenant_id or "tenant_owner")[:64],
                canon_rules_json=canon_rules or [],
                style_bible_json=style_bible or {},
                continuity_ledger_json={},
            )
            self.session.add(uni)
            self.session.flush()
        else:
            if canon_rules:
                merged = list(dict.fromkeys((uni.canon_rules_json or []) + canon_rules))
                uni.canon_rules_json = merged
            if style_bible:
                uni.style_bible_json = {**(uni.style_bible_json or {}), **style_bible}
            self.session.flush()
        return uni

    def list_universes(self, tenant_id: str | None = None, limit: int = 50) -> list[Any]:
        from ayah.persistence.models import CinematicUniverseRecord

        stmt = select(CinematicUniverseRecord)
        if tenant_id:
            stmt = stmt.where(CinematicUniverseRecord.tenant_id == tenant_id)
        stmt = stmt.order_by(CinematicUniverseRecord.updated_at.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def upsert_world_entity(
        self,
        *,
        universe_id: str,
        production_id: str | None,
        entity_key: str,
        entity_type: str,
        canonical_name: str,
        identity_signature: str,
        appearance_spec: dict[str, Any] | None = None,
        wardrobe_proportions: dict[str, Any] | None = None,
        history_motivations: dict[str, Any] | None = None,
        relationships: dict[str, Any] | None = None,
        reference_asset_id: str | None = None,
    ) -> Any:
        from ayah.persistence.models import WorldEntityRecord

        ekey = (entity_key or "ent_1")[:128]
        etype = (entity_type or "object")[:32]
        cname = (canonical_name or "Entity")[:255]
        stmt = select(WorldEntityRecord).where(
            WorldEntityRecord.universe_id == universe_id,
            WorldEntityRecord.entity_key == ekey,
        )
        rec = self.session.execute(stmt).scalar_one_or_none()
        if rec is None:
            rec = WorldEntityRecord(
                universe_id=universe_id,
                production_id=production_id,
                entity_key=ekey,
                entity_type=etype,
                canonical_name=cname,
                identity_signature=identity_signature,
                appearance_spec_json=appearance_spec or {},
                wardrobe_proportions_json=wardrobe_proportions or {},
                history_motivations_json=history_motivations or {},
                relationships_json=relationships or {},
                reference_asset_id=reference_asset_id,
            )
            self.session.add(rec)
        else:
            if not rec.locked:
                rec.identity_signature = identity_signature or rec.identity_signature
                if appearance_spec:
                    rec.appearance_spec_json = {**(rec.appearance_spec_json or {}), **appearance_spec}
                if wardrobe_proportions:
                    rec.wardrobe_proportions_json = {**(rec.wardrobe_proportions_json or {}), **wardrobe_proportions}
                if history_motivations:
                    rec.history_motivations_json = {**(rec.history_motivations_json or {}), **history_motivations}
                if relationships:
                    rec.relationships_json = {**(rec.relationships_json or {}), **relationships}
            if reference_asset_id and not rec.reference_asset_id:
                rec.reference_asset_id = reference_asset_id
        self.session.flush()
        return rec

    def list_world_entities(self, universe_id: str, entity_type: str | None = None) -> list[Any]:
        from ayah.persistence.models import WorldEntityRecord

        stmt = select(WorldEntityRecord).where(WorldEntityRecord.universe_id == universe_id)
        if entity_type:
            stmt = stmt.where(WorldEntityRecord.entity_type == entity_type)
        stmt = stmt.order_by(WorldEntityRecord.created_at.asc())
        return list(self.session.execute(stmt).scalars().all())

    def record_chronology_snapshot(
        self,
        *,
        universe_id: str,
        production_id: str,
        act_index: int,
        chapter_index: int,
        scene_index: int,
        shot_index: int,
        narrative_timestamp: str,
        environment_time_weather: dict[str, Any],
        character_states: dict[str, Any],
        object_states: dict[str, Any],
        audience_knowledge: list[str],
        prior_events_summary: str = "",
        future_hooks: list[str] | None = None,
    ) -> Any:
        from ayah.persistence.models import WorldChronologyStateRecord

        rec = WorldChronologyStateRecord(
            universe_id=universe_id,
            production_id=production_id,
            act_index=act_index,
            chapter_index=chapter_index,
            scene_index=scene_index,
            shot_index=shot_index,
            narrative_timestamp=(narrative_timestamp or "Day 1")[:128],
            environment_time_weather_json=environment_time_weather,
            character_states_json=character_states,
            object_states_json=object_states,
            audience_knowledge_json=audience_knowledge,
            prior_events_summary=prior_events_summary,
            future_hooks_json=future_hooks or [],
        )
        self.session.add(rec)
        self.session.flush()
        return rec

    def list_chronology(self, universe_id: str, production_id: str | None = None) -> list[Any]:
        from ayah.persistence.models import WorldChronologyStateRecord

        stmt = select(WorldChronologyStateRecord).where(WorldChronologyStateRecord.universe_id == universe_id)
        if production_id:
            stmt = stmt.where(WorldChronologyStateRecord.production_id == production_id)
        stmt = stmt.order_by(WorldChronologyStateRecord.id.asc())
        return list(self.session.execute(stmt).scalars().all())

    def save_creative_treatment(
        self,
        *,
        production_id: str,
        intention: dict[str, Any],
        candidates: list[dict[str, Any]],
        selected_treatment: dict[str, Any],
        departments: dict[str, Any],
        rights_clearance: dict[str, Any],
    ) -> Any:
        from ayah.persistence.models import CreativeTreatmentRecord

        stmt = select(CreativeTreatmentRecord).where(CreativeTreatmentRecord.production_id == production_id)
        rec = self.session.execute(stmt).scalar_one_or_none()
        if rec is None:
            rec = CreativeTreatmentRecord(
                production_id=production_id,
                intention_json=intention,
                candidates_json=candidates,
                selected_treatment_json=selected_treatment,
                departments_json=departments,
                rights_clearance_json=rights_clearance,
            )
            self.session.add(rec)
        else:
            rec.intention_json = intention
            rec.candidates_json = candidates
            rec.selected_treatment_json = selected_treatment
            rec.departments_json = departments
            rec.rights_clearance_json = rights_clearance
        self.session.flush()
        return rec

    def get_creative_treatment(self, production_id: str) -> Any | None:
        from ayah.persistence.models import CreativeTreatmentRecord

        stmt = select(CreativeTreatmentRecord).where(CreativeTreatmentRecord.production_id == production_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def save_production_version(
        self,
        *,
        production_id: str,
        version_number: int,
        parent_version_number: int | None,
        revision_instruction: str,
        impact_plan: dict[str, Any],
        storyboard_snapshot: dict[str, Any],
        locked_shot_indices: list[int],
        shot_video_map: dict[str, Any],
        timeline_snapshot: list[dict[str, Any]],
        master_video_path: str | None = None,
        created_by: str = "director",
    ) -> Any:
        from ayah.persistence.models import ProductionVersionRecord

        stmt = select(ProductionVersionRecord).where(
            ProductionVersionRecord.production_id == production_id,
            ProductionVersionRecord.version_number == version_number,
        )
        rec = self.session.execute(stmt).scalar_one_or_none()
        if rec is None:
            rec = ProductionVersionRecord(
                production_id=production_id,
                version_number=version_number,
                parent_version_number=parent_version_number,
                revision_instruction=revision_instruction,
                impact_plan_json=impact_plan,
                storyboard_snapshot_json=storyboard_snapshot,
                locked_shot_indices_json=locked_shot_indices,
                shot_video_map_json=shot_video_map,
                timeline_snapshot_json=timeline_snapshot,
                master_video_path=master_video_path,
                created_by=created_by,
            )
            self.session.add(rec)
        else:
            rec.storyboard_snapshot_json = storyboard_snapshot
            rec.shot_video_map_json = shot_video_map
            rec.master_video_path = master_video_path
        run = self.session.get(ProductionRunRecord, production_id)
        if run is not None:
            run.current_version = version_number
        self.session.flush()
        return rec

    def list_production_versions(self, production_id: str) -> list[Any]:
        from ayah.persistence.models import ProductionVersionRecord

        stmt = (
            select(ProductionVersionRecord)
            .where(ProductionVersionRecord.production_id == production_id)
            .order_by(ProductionVersionRecord.version_number.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def set_shot_lock(
        self,
        *,
        production_id: str,
        shot_index: int,
        locked: bool = True,
        reason: str = "Preserved approved material",
        locked_by: str = "owner",
    ) -> None:
        from ayah.persistence.models import AssetLockRecord

        stmt_s = select(ShotRecord).where(
            ShotRecord.production_id == production_id,
            ShotRecord.shot_index == shot_index,
        )
        shot = self.session.execute(stmt_s).scalar_one_or_none()
        if shot is not None:
            shot.locked = locked
        stmt_l = select(AssetLockRecord).where(
            AssetLockRecord.production_id == production_id,
            AssetLockRecord.shot_index == shot_index,
        )
        existing = self.session.execute(stmt_l).scalar_one_or_none()
        if existing is None and locked:
            self.session.add(
                AssetLockRecord(
                    production_id=production_id,
                    shot_index=shot_index,
                    lock_type="shot_lock",
                    reason=reason[:255],
                    locked_by=locked_by,
                    active=True,
                )
            )
        elif existing is not None:
            existing.active = locked
            existing.reason = reason[:255]
        self.session.flush()

    def list_locked_shot_indices(self, production_id: str) -> list[int]:
        stmt = (
            select(ShotRecord.shot_index)
            .where(ShotRecord.production_id == production_id, ShotRecord.locked.is_(True))
            .order_by(ShotRecord.shot_index.asc())
        )
        return [int(x) for x in self.session.execute(stmt).scalars().all()]

    def save_production_acts(self, production_id: str, acts: list[dict[str, Any]]) -> None:
        from sqlalchemy import delete
        from ayah.persistence.models import ProductionActRecord

        self.session.execute(
            delete(ProductionActRecord).where(ProductionActRecord.production_id == production_id)
        )
        for act in acts:
            self.session.add(
                ProductionActRecord(
                    production_id=production_id,
                    act_index=int(act.get("act_index", 1)),
                    title=str(act.get("title", "Act I"))[:255],
                    dramatic_purpose=str(act.get("dramatic_purpose", "")),
                    emotional_shift=str(act.get("emotional_shift", ""))[:255],
                    planned_duration_seconds=float(act.get("planned_duration_seconds", 0.0)),
                    chapters_json=list(act.get("chapters", [])),
                )
            )
        self.session.flush()

    def list_production_acts(self, production_id: str) -> list[Any]:
        from ayah.persistence.models import ProductionActRecord

        stmt = (
            select(ProductionActRecord)
            .where(ProductionActRecord.production_id == production_id)
            .order_by(ProductionActRecord.act_index.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def save_complete_film_review(
        self,
        *,
        production_id: str,
        version_number: int,
        passed: bool,
        overall_experience_score: float,
        deterministic_metrics: dict[str, Any],
        multimodal_review: dict[str, Any],
        blind_evaluation: dict[str, Any] | None = None,
        human_feedback: dict[str, Any] | None = None,
        summary: str = "",
    ) -> Any:
        from ayah.persistence.models import CompleteFilmReviewRecord

        rec = CompleteFilmReviewRecord(
            production_id=production_id,
            version_number=version_number,
            passed=passed,
            overall_experience_score=overall_experience_score,
            deterministic_metrics_json=deterministic_metrics,
            multimodal_review_json=multimodal_review,
            blind_evaluation_json=blind_evaluation or {},
            human_feedback_json=human_feedback or {},
            summary=summary,
        )
        self.session.add(rec)
        self.session.flush()
        return rec

    def get_latest_complete_film_review(self, production_id: str) -> Any | None:
        from ayah.persistence.models import CompleteFilmReviewRecord

        stmt = (
            select(CompleteFilmReviewRecord)
            .where(CompleteFilmReviewRecord.production_id == production_id)
            .order_by(CompleteFilmReviewRecord.created_at.desc())
            .limit(1)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def record_learning_memory(
        self,
        *,
        epistemic_category: str,
        memory_type: str,
        lesson_summary: str,
        context_tags: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        authority_weight: float = 1.0,
        production_id: str | None = None,
        universe_id: str | None = None,
        model_id: str | None = None,
        tenant_id: str = "tenant_owner",
    ) -> Any:
        from ayah.persistence.models import CreativeLearningMemoryRecord

        rec = CreativeLearningMemoryRecord(
            tenant_id=(tenant_id or "tenant_owner")[:64],
            universe_id=universe_id,
            production_id=production_id,
            epistemic_category=(epistemic_category or "project_fact")[:32],
            memory_type=(memory_type or "creative_decision")[:64],
            model_id=(model_id[:128] if model_id else None),
            context_tags_json=[t.strip().lower()[:64] for t in (context_tags or []) if t.strip()],
            lesson_summary=lesson_summary,
            payload_json=payload or {},
            authority_weight=authority_weight,
        )
        self.session.add(rec)
        self.session.flush()
        return rec

    def list_learning_memories(
        self,
        *,
        tenant_id: str = "tenant_owner",
        universe_id: str | None = None,
        epistemic_category: str | None = None,
        limit: int = 100,
    ) -> list[Any]:
        from ayah.persistence.models import CreativeLearningMemoryRecord

        stmt = select(CreativeLearningMemoryRecord).where(
            CreativeLearningMemoryRecord.tenant_id == tenant_id
        )
        if universe_id:
            stmt = stmt.where(
                (CreativeLearningMemoryRecord.universe_id == universe_id)
                | (CreativeLearningMemoryRecord.universe_id.is_(None))
            )
        if epistemic_category:
            stmt = stmt.where(CreativeLearningMemoryRecord.epistemic_category == epistemic_category)
        stmt = stmt.order_by(
            CreativeLearningMemoryRecord.authority_weight.desc(),
            CreativeLearningMemoryRecord.created_at.desc(),
        ).limit(limit)
        return list(self.session.execute(stmt).scalars().all())

    def save_story_graph_nodes(
        self,
        *,
        production_id: str,
        universe_id: str | None,
        world_version: int,
        nodes: list[dict[str, Any]],
        contradictions: list[dict[str, Any]] | None = None,
    ) -> None:
        from sqlalchemy import delete
        from ayah.persistence.models import StoryGraphEventRecord

        self.session.execute(
            delete(StoryGraphEventRecord).where(
                StoryGraphEventRecord.production_id == production_id,
                StoryGraphEventRecord.world_version == world_version,
            )
        )
        by_node_contra: dict[str, list[dict[str, Any]]] = {}
        for c in contradictions or []:
            by_node_contra.setdefault(str(c.get("node_key", "")), []).append(c)

        for n in nodes:
            nk = str(n.get("node_key", "node_1"))[:128]
            self.session.add(
                StoryGraphEventRecord(
                    universe_id=universe_id,
                    production_id=production_id,
                    world_version=world_version,
                    node_key=nk,
                    act_index=int(n.get("act_index", 1)),
                    scene_index=int(n.get("scene_index", 1)),
                    beat_index=int(n.get("beat_index", 1)),
                    shot_index=int(n.get("shot_index", 1)),
                    actor_ids_json=list(n.get("actor_ids", [])),
                    location_id=str(n.get("location_id", ""))[:128],
                    objective=str(n.get("objective", "")),
                    action_text=str(n.get("action", "")),
                    consequence_text=str(n.get("consequence", "")),
                    causal_parent_keys_json=list(n.get("causal_parent_keys", [])),
                    setup_payoff_json={
                        "setup_key": n.get("setup_key", ""),
                        "payoff_for_key": n.get("payoff_for_key", ""),
                        "unresolved_conflict": n.get("unresolved_conflict", ""),
                        "emotional_transition": n.get("emotional_transition", ""),
                    },
                    knowledge_delta_json={
                        "character_knowledge_gain": n.get("character_knowledge_gain", {}),
                        "required_character_knowledge": n.get("required_character_knowledge", {}),
                        "audience_knowledge_gain": n.get("audience_knowledge_gain", []),
                    },
                    object_state_changes_json=dict(n.get("object_state_changes", {})),
                    contradictions_json=by_node_contra.get(nk, []),
                    epistemic_status=str(n.get("epistemic_status", "approved_canon"))[:32],
                    source_citation=str(n.get("source_citation", ""))[:512],
                )
            )
        self.session.flush()

    def list_story_graph_nodes(
        self, production_id: str | None = None, universe_id: str | None = None
    ) -> list[Any]:
        from ayah.persistence.models import StoryGraphEventRecord

        stmt = select(StoryGraphEventRecord)
        if production_id:
            stmt = stmt.where(StoryGraphEventRecord.production_id == production_id)
        elif universe_id:
            stmt = stmt.where(StoryGraphEventRecord.universe_id == universe_id)
        stmt = stmt.order_by(StoryGraphEventRecord.world_version.desc(), StoryGraphEventRecord.shot_index.asc())
        return list(self.session.execute(stmt).scalars().all())

    def upsert_visual_identity_record(
        self,
        *,
        universe_id: str | None,
        identity_key: str,
        category: str,
        canonical_name: str,
        physical_geometry_spec: str,
        surface_and_wardrobe_spec: str,
        viewing_angles: list[str] | None = None,
        approved_states: dict[str, Any] | None = None,
        reference_paths: list[str] | None = None,
        perceptual_signature: dict[str, Any] | None = None,
        conditioning_prompt: str = "",
    ) -> Any:
        from ayah.persistence.models import EntityVisualIdentityRecord

        ikey = (identity_key or "id_1")[:128]
        cat_low = (category or "prop").lower()
        if any(w in cat_low for w in ("vehicle", "coupe", "car", "auto", "tourer", "vessel")):
            norm_cat = "vehicle"
        elif any(w in cat_low for w in ("product", "device", "watch", "hardware")):
            norm_cat = "product"
        elif any(w in cat_low for w in ("character", "person", "protagonist", "driver", "speaker", "actor")):
            norm_cat = "character"
        elif any(w in cat_low for w in ("location", "environment", "setting", "exterior", "interior")):
            norm_cat = "location"
        else:
            norm_cat = (category or "prop")[:32]
        cname = (canonical_name or "Entity")[:255]

        stmt = select(EntityVisualIdentityRecord).where(
            EntityVisualIdentityRecord.universe_id == universe_id,
            EntityVisualIdentityRecord.identity_key == ikey,
        )
        rec = self.session.execute(stmt).scalar_one_or_none()
        if rec is None:
            rec = EntityVisualIdentityRecord(
                universe_id=universe_id,
                identity_key=ikey,
                category=norm_cat,
                canonical_name=cname,
                physical_geometry_spec=physical_geometry_spec,
                surface_and_wardrobe_spec=surface_and_wardrobe_spec,
                viewing_angles_json=viewing_angles or ["front_three_quarter", "profile", "wide_full_body"],
                approved_states_json=approved_states or {},
                reference_paths_json=reference_paths or [],
                perceptual_signature_json=perceptual_signature or {},
                conditioning_prompt=conditioning_prompt,
            )
            self.session.add(rec)
        else:
            rec.canonical_name = canonical_name or rec.canonical_name
            rec.physical_geometry_spec = physical_geometry_spec or rec.physical_geometry_spec
            rec.surface_and_wardrobe_spec = surface_and_wardrobe_spec or rec.surface_and_wardrobe_spec
            if viewing_angles:
                rec.viewing_angles_json = viewing_angles
            if approved_states:
                rec.approved_states_json = {**(rec.approved_states_json or {}), **approved_states}
            if reference_paths:
                rec.reference_paths_json = list(dict.fromkeys((rec.reference_paths_json or []) + reference_paths))
            if perceptual_signature:
                rec.perceptual_signature_json = perceptual_signature
            if conditioning_prompt:
                rec.conditioning_prompt = conditioning_prompt
        self.session.flush()
        return rec

    def list_visual_identity_records(
        self, universe_id: str | None = None, category: str | None = None, limit: int = 80
    ) -> list[Any]:
        from ayah.persistence.models import EntityVisualIdentityRecord

        stmt = select(EntityVisualIdentityRecord)
        if universe_id:
            stmt = stmt.where(EntityVisualIdentityRecord.universe_id == universe_id)
        if category:
            stmt = stmt.where(EntityVisualIdentityRecord.category == category)
        stmt = stmt.order_by(EntityVisualIdentityRecord.updated_at.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())













