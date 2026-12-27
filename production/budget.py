"""Adaptive budget estimation, pricing verification, and atomic reservation enforcement."""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import CostEstimateBreakdown, ProductionMode
from ayah.persistence.database import session_scope
from ayah.persistence.models import CostEstimateRecord, ProductionRunRecord
from ayah.persistence.repositories import BudgetRepository
from ayah.providers.registry import KNOWN_MODEL_CATALOG

logger = logging.getLogger("ayah.production.budget")


class BudgetManager:
    """Computes pre-production cost estimates, enforces budget caps, and manages atomic reservations."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _verify_pricing_configured(self, model_id: str) -> dict[str, Any]:
        cat = KNOWN_MODEL_CATALOG.get(model_id, {})
        pricing = cat.get("pricing_config", {})
        if not pricing or "pricing_verified_at" not in pricing:
            raise ValueError(
                f"Verified pricing configuration is unavailable for model '{model_id}'. "
                f"Configure an explicit rate in KNOWN_MODEL_CATALOG before paid generation."
            )
        return pricing

    def estimate_production_cost(
        self,
        *,
        shot_count: int,
        total_duration_seconds: float,
        reference_image_count: int = 0,
        reusable_asset_count: int = 0,
        production_mode: ProductionMode = ProductionMode.QURAN,
        max_production_budget_override: float | None = None,
        production_id: str | None = None,
        persist: bool = True,
    ) -> CostEstimateBreakdown:
        """Calculates a complete pre-production cost estimate with retry reserves and budget feasibility."""
        dir_pricing = self._verify_pricing_configured(self.settings.DIRECTOR_MODEL)
        img_pricing = self._verify_pricing_configured(self.settings.IMAGE_MODEL)
        vid_pricing = self._verify_pricing_configured(self.settings.VIDEO_MODEL)
        vis_pricing = self._verify_pricing_configured(self.settings.VISION_MODEL)

        net_new_shots = max(0, shot_count - reusable_asset_count)
        clip_dur = float(self.settings.TARGET_SHOT_DURATION_SECONDS or 8)
        net_video_seconds = net_new_shots * clip_dur

        batches = max(1, math.ceil(shot_count / 10))
        director_cost = round(
            batches
            * (
                2.5 * float(dir_pricing.get("input_usd_per_1k", 0.00125))
                + 2.5 * float(dir_pricing.get("output_usd_per_1k", 0.01))
            ),
            4,
        )

        ref_imgs = reference_image_count if self.settings.ENABLE_REFERENCE_IMAGES else 0
        image_cost = round(ref_imgs * float(img_pricing.get("usd_per_image", 0.039)), 4)

        use_native_aud = bool(self.settings.ENABLE_NATIVE_VIDEO_AUDIO and production_mode == ProductionMode.GENERAL)
        sec_rate = float(
            vid_pricing.get("usd_per_second_with_audio", vid_pricing.get("usd_per_second", 0.15))
            if use_native_aud
            else vid_pricing.get("usd_per_second", 0.15)
        )
        video_cost = round(net_video_seconds * sec_rate, 4)

        vision_cost = 0.0
        if self.settings.ENABLE_VISUAL_REVIEW:
            vision_cost = round(
                net_new_shots
                * (
                    2.0 * float(vis_pricing.get("input_usd_per_1k", 0.0003))
                    + 0.4 * float(vis_pricing.get("output_usd_per_1k", 0.0025))
                ),
                4,
            )

        base_cost = round(director_cost + image_cost + video_cost + vision_cost, 4)
        reserve_pct = float(self.settings.GENERATION_RETRY_RESERVE_PERCENT)
        retry_reserve = round(base_cost * (reserve_pct / 100.0), 4)
        total_reserved = round(base_cost + retry_reserve, 4)

        max_prod_budget = (
            float(max_production_budget_override)
            if max_production_budget_override is not None
            else float(self.settings.MAX_PRODUCTION_COST_USD)
        )
        max_daily_budget = float(self.settings.MAX_DAILY_COST_USD)

        current_daily = 0.0
        try:
            with session_scope(self.settings) as session:
                current_daily = BudgetRepository(
                    session
                ).get_daily_spend_and_active_reservations()
        except Exception:
            pass

        within_prod = total_reserved <= max_prod_budget
        within_daily = (current_daily + total_reserved) <= max_daily_budget

        alt_plan: str | None = None
        if not within_prod or not within_daily:
            cost_per_shot_with_reserve = max(
                0.01, (sec_rate * clip_dur) * (1.0 + reserve_pct / 100.0)
            )
            available_budget = min(max_prod_budget, max(0.0, max_daily_budget - current_daily))
            feasible_shots = max(1, int((available_budget - director_cost) // cost_per_shot_with_reserve))
            alt_plan = (
                f"Requested {shot_count} shots (${total_reserved:.2f} with {reserve_pct:.0f}% reserve) "
                f"exceeds budget limit (${available_budget:.2f} available). "
                f"Feasible Cinematic Alternative Plan (without downgrading to a slideshow): "
                f"Produce in chaptered Ayah-range installments of up to {feasible_shots} shots "
                f"(~{feasible_shots * int(clip_dur)}s per installment) or reuse approved library assets."
            )

        breakdown = CostEstimateBreakdown(
            production_mode=production_mode,
            shot_count=shot_count,
            total_duration_seconds=round(total_duration_seconds, 2),
            director_text_cost_usd=director_cost,
            reference_image_cost_usd=image_cost,
            video_generation_cost_usd=video_cost,
            vision_review_cost_usd=vision_cost,
            base_estimated_cost_usd=base_cost,
            retry_reserve_percent=reserve_pct,
            retry_reserve_cost_usd=retry_reserve,
            total_reserved_cost_usd=total_reserved,
            max_production_budget_usd=max_prod_budget,
            max_daily_budget_usd=max_daily_budget,
            current_daily_spend_usd=current_daily,
            within_production_budget=within_prod,
            within_daily_budget=within_daily,
            reusable_asset_count=reusable_asset_count,
            feasible_alternative_plan=alt_plan,
            pricing_verified_at=datetime.now(timezone.utc),
        )

        if persist:
            try:
                with session_scope(self.settings) as session:
                    session.add(
                        CostEstimateRecord(
                            production_id=production_id,
                            shot_count=shot_count,
                            total_duration_seconds=total_duration_seconds,
                            base_cost_usd=base_cost,
                            retry_reserve_usd=retry_reserve,
                            total_reserved_usd=total_reserved,
                            within_budget=(within_prod and within_daily),
                            breakdown_json=breakdown.model_dump(mode="json"),
                        )
                    )
                    if production_id:
                        run = session.get(ProductionRunRecord, production_id)
                        if run is not None:
                            run.estimated_cost_usd = total_reserved
            except Exception as exc:
                logger.warning("Could not persist cost estimate: %s", exc)

        return breakdown

    def reserve_for_production(
        self,
        production_id: str,
        estimate: CostEstimateBreakdown,
    ) -> None:
        with session_scope(self.settings) as session:
            from ayah.persistence.models import BudgetReservationRecord
            from sqlalchemy import select

            stmt = select(BudgetReservationRecord).where(
                BudgetReservationRecord.production_id == production_id
            )
            existing = session.execute(stmt).scalar_one_or_none()
            already_consumed = existing.consumed_amount_usd if existing else 0.0
            needed_total = min(
                estimate.max_production_budget_usd,
                round(already_consumed + estimate.total_reserved_cost_usd, 4),
            )
            BudgetRepository(session).reserve_budget(
                production_id=production_id,
                reserved_amount_usd=needed_total,
                max_production_budget_usd=estimate.max_production_budget_usd,
                max_daily_budget_usd=estimate.max_daily_budget_usd,
            )

