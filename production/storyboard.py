"""Hierarchical storyboard management (Production -> Chapters -> Sequences -> Scenes -> Shots)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from ayah.config import Settings, get_settings
from ayah.contracts import ShotPlanContract, StoryboardContract
from ayah.persistence.database import session_scope
from ayah.persistence.models import ScreenplayRecord, StoryboardRecord
from ayah.persistence.repositories import ProductionRepository

logger = logging.getLogger("ayah.production.storyboard")


class StoryboardManager:
    """Persists and retrieves hierarchical storyboards, chapters, scenes, and shots."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def persist_storyboard(
        self, production_id: str, storyboard: StoryboardContract
    ) -> list[dict[str, Any]]:
        chapters_map: dict[int, dict[str, Any]] = {}
        for shot in storyboard.shots:
            ch = chapters_map.setdefault(
                shot.chapter_index,
                {
                    "chapter_index": shot.chapter_index,
                    "chapter_title": shot.chapter_title,
                    "sequences": set(),
                    "shot_indices": [],
                },
            )
            ch["sequences"].add(shot.sequence_index)
            ch["shot_indices"].append(shot.shot_index)

        chapters_list = [
            {
                "chapter_index": k,
                "chapter_title": v["chapter_title"],
                "sequence_indices": sorted(v["sequences"]),
                "shot_indices": v["shot_indices"],
            }
            for k, v in sorted(chapters_map.items())
        ]

        sb_dict = storyboard.model_dump(mode="json")
        shots_data = [s.model_dump(mode="json") for s in storyboard.shots]

        with session_scope(self.settings) as session:
            from ayah.persistence.repositories import WorldAndLearningRepository

            repo = ProductionRepository(session)
            shot_records = repo.save_storyboard_and_shots(
                production_id=production_id,
                storyboard_dict=sb_dict,
                shots_data=shots_data,
            )

            acts_map: dict[int, dict[str, Any]] = {}
            for shot in storyboard.shots:
                act_entry = acts_map.setdefault(
                    shot.act_index,
                    {
                        "act_index": shot.act_index,
                        "title": shot.act_title or f"Act {shot.act_index}",
                        "dramatic_purpose": shot.narrative_purpose[:200],
                        "emotional_shift": shot.emotional_purpose[:180],
                        "planned_duration_seconds": 0.0,
                        "chapters": set(),
                    },
                )
                act_entry["planned_duration_seconds"] = round(
                    float(act_entry["planned_duration_seconds"]) + float(shot.expected_duration_seconds), 2
                )
                act_entry["chapters"].add(shot.chapter_index)

            acts_payload = [
                {
                    "act_index": k,
                    "title": v["title"],
                    "dramatic_purpose": v["dramatic_purpose"],
                    "emotional_shift": v["emotional_shift"],
                    "planned_duration_seconds": v["planned_duration_seconds"],
                    "chapters": sorted(v["chapters"]),
                }
                for k, v in sorted(acts_map.items())
            ]
            WorldAndLearningRepository(session).save_production_acts(production_id, acts_payload)

            stmt_sp = select(ScreenplayRecord).where(
                ScreenplayRecord.production_id == production_id
            )
            sp = session.execute(stmt_sp).scalar_one_or_none()
            if sp is None:
                session.add(
                    ScreenplayRecord(
                        production_id=production_id,
                        narrative_summary=storyboard.creative_brief.narrative_structure,
                        chapters_json=chapters_list,
                    )
                )
            else:
                sp.narrative_summary = storyboard.creative_brief.narrative_structure
                sp.chapters_json = chapters_list

            return [
                {
                    "id": sr.id,
                    "shot_index": sr.shot_index,
                    "state": sr.state,
                    "expected_duration_seconds": sr.expected_duration_seconds,
                    "video_generation_prompt": sr.video_generation_prompt,
                    "use_reference_image": sr.use_reference_image,
                    "reference_image_prompt": sr.reference_image_prompt,
                }
                for sr in shot_records
            ]

    def load_storyboard(self, production_id: str) -> StoryboardContract | None:
        with session_scope(self.settings) as session:
            stmt = select(StoryboardRecord).where(
                StoryboardRecord.production_id == production_id
            )
            rec = session.execute(stmt).scalar_one_or_none()
            if rec is None or not rec.storyboard_json:
                return None
            return StoryboardContract.model_validate(rec.storyboard_json)
