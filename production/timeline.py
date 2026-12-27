"""Master timeline construction synchronizing audio boundaries and visual shots."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete

from ayah.config import Settings, get_settings
from ayah.contracts import ShotPlanContract, VerseTimingSegment
from ayah.persistence.database import session_scope
from ayah.persistence.models import ShotRecord, TimelineSegmentRecord
from ayah.persistence.repositories import ProductionRepository

logger = logging.getLogger("ayah.production.timeline")


class TimelineBuilder:
    """Constructs and persists the synchronized master timeline for rendering."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_and_persist_timeline(
        self,
        *,
        production_id: str,
        shots: list[ShotPlanContract],
        verse_segments: list[VerseTimingSegment] | None = None,
    ) -> list[dict[str, Any]]:
        verse_by_num = {v.ayah_number: v for v in (verse_segments or [])}
        segments_out: list[dict[str, Any]] = []
        cursor = 0.0

        with session_scope(self.settings) as session:
            session.execute(
                delete(TimelineSegmentRecord).where(
                    TimelineSegmentRecord.production_id == production_id
                )
            )
            repo = ProductionRepository(session)
            shot_rows = {s.shot_index: s for s in repo.list_shots(production_id)}

            for idx, shot in enumerate(shots, start=1):
                same_range_shots = [
                    s
                    for s in shots
                    if s.ayah_number_start == shot.ayah_number_start
                    and s.ayah_number_end == shot.ayah_number_end
                ]
                if (
                    len(same_range_shots) == 1
                    and shot.ayah_number_start
                    and shot.ayah_number_end
                    and shot.ayah_number_start in verse_by_num
                    and shot.ayah_number_end in verse_by_num
                ):
                    v_start = verse_by_num[shot.ayah_number_start]
                    v_end = verse_by_num[shot.ayah_number_end]
                    start_t = v_start.start_time_seconds
                    end_t = round(v_end.end_time_seconds + v_end.trailing_pause_seconds, 4)
                    dur = round(end_t - start_t, 4)
                    cursor = end_t
                else:
                    dur = float(shot.expected_duration_seconds)
                    start_t = round(cursor, 4)
                    end_t = round(start_t + dur, 4)
                    cursor = end_t

                shot_rec: ShotRecord | None = shot_rows.get(shot.shot_index)
                trans_in = "fade_in" if idx == 1 else (shot.editing_transition or "cut")
                trans_out = "fade_out" if idx == len(shots) else (shot.editing_transition or "cut")
                j_lead = float(shot.audio_spec.j_cut_lead_seconds) if hasattr(shot, "audio_spec") else 0.0
                l_trail = float(shot.audio_spec.l_cut_trail_seconds) if hasattr(shot, "audio_spec") else 0.0
                seg_rec = TimelineSegmentRecord(
                    production_id=production_id,
                    shot_id=shot_rec.id if shot_rec else None,
                    segment_index=idx,
                    start_time_seconds=start_t,
                    end_time_seconds=end_t,
                    duration_seconds=dur,
                    transition_in=trans_in,
                    transition_out=trans_out,
                    ayah_number=shot.ayah_number_start,
                    segment_metadata={
                        "shot_uid": getattr(shot, "shot_uid", ""),
                        "shot_index": shot.shot_index,
                        "act_index": shot.act_index,
                        "chapter_index": shot.chapter_index,
                        "sequence_index": shot.sequence_index,
                        "scene_index": shot.scene_index,
                        "beat_index": getattr(shot, "beat_index", idx),
                        "j_cut_lead_seconds": j_lead,
                        "l_cut_trail_seconds": l_trail,
                        "ayah_start": shot.ayah_number_start,
                        "ayah_end": shot.ayah_number_end,
                    },
                )
                session.add(seg_rec)
                segments_out.append(
                    {
                        "segment_index": idx,
                        "shot_index": shot.shot_index,
                        "shot_id": shot_rec.id if shot_rec else None,
                        "start_time_seconds": start_t,
                        "end_time_seconds": end_t,
                        "duration_seconds": dur,
                        "transition": trans_in,
                        "j_cut_lead_seconds": j_lead,
                        "l_cut_trail_seconds": l_trail,
                        "ayah_start": shot.ayah_number_start,
                        "ayah_end": shot.ayah_number_end,
                    }
                )

        return segments_out
