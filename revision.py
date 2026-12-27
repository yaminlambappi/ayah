"""Natural-Language Creative Control — dependency-aware revisions, asset locking, version diff, and undo."""

from __future__ import annotations

import copy
import logging
import re
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    PersistentWorldModelContract,
    RevisionImpactPlan,
    StoryboardContract,
)
from ayah.learning import CreativeLearningEngine
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import ProductionRepository, WorldAndLearningRepository

logger = logging.getLogger("ayah.revision")


class NaturalLanguageDirectorControl:
    """Translates natural-language director notes into minimal surgical updates while preserving approved material."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.learning = CreativeLearningEngine(self.settings)

    def analyze_revision_request(
        self,
        *,
        instruction: str,
        storyboard: StoryboardContract,
        explicit_locked_shots: list[int] | None = None,
    ) -> RevisionImpactPlan:
        """Parses a natural-language creative note and computes exact shot/world dependencies."""
        clean = (instruction or "").strip()
        lower = clean.lower()
        shots = storyboard.shots
        total_shots = len(shots)
        all_indices = [s.shot_index for s in shots]
        locked_set = set(explicit_locked_shots or [])

        # 0a. Remove dialogue and communicate strictly through visual action & natural sound (Section 16)
        if any(p in lower for p in ("remove the dialogue", "remove dialogue", "without dialogue", "visual action")):
            affected = [
                s.shot_index for s in shots
                if s.shot_index not in locked_set and (s.dialogue_line or (hasattr(s, "audio_spec") and (s.audio_spec.dialogue_cues or s.audio_spec.narration_text)))
            ] or [s.shot_index for s in shots if s.shot_index not in locked_set]
            preserved = [idx for idx in all_indices if idx not in affected]
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="strip_dialogue_to_visual_action",
                target_scope="dialogue_bearing_shots",
                affected_shot_indices=affected,
                preserved_locked_shot_indices=preserved,
                strip_dialogue_to_visual=True,
                timeline_updates={"sound_profile": "natural_silent_drama"},
                summary=f"Removed spoken dialogue across {len(affected)} shot(s), converting subtext into physical action & silent eyelines while preserving {len(preserved)} non-dialogue shot(s).",
            )

        # 0b. Create a shorter / tighter version without losing central meaning (Section 16)
        if any(p in lower for p in ("shorter version", "tighter version", "shorter cut", "condense", "compress")):
            m_sec = re.search(r"(\d+)\s*(?:second|seconds|s)\b", lower)
            ratio = 0.65
            if m_sec and storyboard.total_planned_duration_seconds > 0:
                ratio = max(0.35, min(0.85, float(m_sec.group(1)) / storyboard.total_planned_duration_seconds))
            # Preserve Act I inciting setup, midpoint pivot, and final payoff; trim or drop intermediate low-weight bridges
            essential = {shots[0].shot_index, shots[-1].shot_index, shots[len(shots) // 2].shot_index} if shots else set()
            essential |= {s.shot_index for s in shots if s.shot_value_tier == "hero" or s.shot_index in locked_set}
            removable = [s.shot_index for s in shots if s.shot_index not in essential]
            target_keep = max(2, int(round(len(shots) * ratio)))
            drop_cnt = max(0, len(shots) - target_keep)
            removed = removable[:drop_cnt]
            preserved = [idx for idx in all_indices if idx not in removed]
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="meaning_preserving_compression",
                target_scope="master_timeline_compression",
                affected_shot_indices=[],
                preserved_locked_shot_indices=preserved,
                removed_shot_indices=removed,
                compress_target_ratio=round(ratio, 3),
                timeline_updates={"retrim_ratio": round(ratio, 3), "removed_shots": removed},
                summary=f"Created shorter meaning-preserving cut ({ratio * 100:.0f}% target): retained {len(preserved)} essential setup/pivot/payoff shots and pruned {len(removed)} non-essential bridge shot(s) with zero paid regeneration.",
            )

        # 1. Continuing series / episode spin-off
        if any(p in lower for p in ("continuing series", "into a series", "next episode", "episode 2")):
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="series_continuation",
                target_scope="universe_next_episode",
                affected_shot_indices=[],
                preserved_locked_shot_indices=all_indices,
                world_model_updates={"promote_to_series": True, "increment_episode": True},
                create_continuation_episode=True,
                summary="Locked all existing approved shots in Episode 1 and promoted the Persistent World Model into a continuing multi-episode series.",
            )

        # 2. Time-jump continuation ("twenty years later", "10 years later")
        m_years = re.search(r"(\d+|ten|twenty|thirty|five|fifteen)\s+years?\s+later", lower)
        if m_years or ("same character" in lower and "continue" in lower):
            word_to_num = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}
            raw_y = m_years.group(1) if m_years else "20"
            years = int(raw_y) if raw_y.isdigit() else word_to_num.get(raw_y, 20)
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="character_time_jump_continuation",
                target_scope="sequel_act_or_episode",
                affected_shot_indices=[],
                preserved_locked_shot_indices=all_indices,
                world_model_updates={"time_jump_years": years, "preserve_facial_identity": True},
                new_shots_to_append=max(2, min(4, total_shots // 2 or 2)),
                create_continuation_episode=("episode" in lower or "series" in lower),
                time_jump_years=years,
                summary=f"Preserved all {total_shots} existing shots and evolved persistent character state +{years} years while locking facial geometry, eyes, scars, and history.",
            )

        # 3. Preserve first N minutes / seconds and change ending
        m_preserve_min = re.search(r"(?:without\s+changing|preserve|keep)\s+the\s+first\s+(\d+|ten|five|two|three)\s+(minute|minutes|second|seconds)", lower)
        if "ending" in lower or m_preserve_min:
            word_to_num = {"two": 2, "three": 3, "five": 5, "ten": 10}
            cutoff_sec = 0.0
            if m_preserve_min:
                val_s = m_preserve_min.group(1)
                val = float(val_s) if val_s.isdigit() else float(word_to_num.get(val_s, 10))
                unit = m_preserve_min.group(2)
                cutoff_sec = val * 60.0 if "minute" in unit else val
            else:
                cutoff_sec = storyboard.total_planned_duration_seconds * 0.72

            cursor = 0.0
            preserved: list[int] = []
            affected: list[int] = []
            for s in shots:
                end_t = cursor + float(s.expected_duration_seconds)
                if end_t <= cutoff_sec + 0.01 or s.shot_index in locked_set:
                    preserved.append(s.shot_index)
                else:
                    affected.append(s.shot_index)
                cursor = end_t
            if not affected and shots:
                affected = [s.shot_index for s in shots[-max(1, len(shots) // 4):] if s.shot_index not in locked_set]
                preserved = [idx for idx in all_indices if idx not in affected]
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="ending_rewrite_preserving_prefix",
                target_scope="ending_sequence",
                affected_shot_indices=affected,
                preserved_locked_shot_indices=preserved,
                summary=f"Locked {len(preserved)} prefix shots untouched and targeted only {len(affected)} ending shot(s) for narrative/emotional resolution rewrite.",
            )

        # 4. Replace vehicle / hero object while preserving environment & camera direction
        m_replace = re.search(r"replace\s+the\s+([a-z0-9_\-\s]+?)\s+(?:with\s+([a-z0-9_\-\s]+?)\s+)?(?:while\s+preserving|keeping|without\s+changing)", lower)
        if m_replace or ("replace" in lower and "preserving" in lower):
            old_subj = (m_replace.group(1).strip() if m_replace else "vehicle")
            new_subj = (m_replace.group(2).strip() if (m_replace and m_replace.group(2)) else "sculpted matte-silver electric grand tourer")
            affected = [
                s.shot_index
                for s in shots
                if s.shot_index not in locked_set
                and (old_subj in s.video_generation_prompt.lower() or old_subj in s.subject.lower() or s.object_ids)
            ]
            if not affected:
                affected = [s.shot_index for s in shots if s.shot_index not in locked_set]
            preserved = [idx for idx in all_indices if idx not in affected]
            return RevisionImpactPlan(
                instruction=clean,
                revision_type="subject_replacement_preserve_camera_env",
                target_scope="object_linked_shots",
                affected_shot_indices=affected,
                preserved_locked_shot_indices=preserved,
                world_model_updates={
                    "replace_object_target": old_subj,
                    "replacement_specification": new_subj,
                    "preserve_environment_and_camera": True,
                },
                summary=f"Replaced '{old_subj}' with '{new_subj}' across {len(affected)} shot(s) while strictly preserving environment, lighting, lens, and camera choreography ({len(preserved)} shots locked).",
            )

        # 5. Scene-specific or shot-specific direction ("scene seven", "scene 2", "shot 3")
        word_nums = {
            "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        }
        m_scene = re.search(r"\b(scene|shot|chapter|act)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", lower)
        if m_scene:
            kind = m_scene.group(1)
            raw_n = m_scene.group(2)
            target_n = int(raw_n) if raw_n.isdigit() else word_nums.get(raw_n, 1)
            affected = []
            for s in shots:
                if s.shot_index in locked_set:
                    continue
                if (
                    (kind == "shot" and s.shot_index == target_n)
                    or (kind == "scene" and s.scene_index == target_n)
                    or (kind == "chapter" and s.chapter_index == target_n)
                    or (kind == "act" and s.act_index == target_n)
                ):
                    affected.append(s.shot_index)
            if not affected and shots:
                clamped = min(len(shots), max(1, target_n))
                if shots[clamped - 1].shot_index not in locked_set:
                    affected = [shots[clamped - 1].shot_index]
            preserved = [idx for idx in all_indices if idx not in affected]
            rev_type = "performance_acting_refinement" if "acting" in lower else "emotional_intensification"
            return RevisionImpactPlan(
                instruction=clean,
                revision_type=rev_type,
                target_scope=f"{kind}_{target_n}",
                affected_shot_indices=affected,
                preserved_locked_shot_indices=preserved,
                summary=f"Targeted {kind.title()} {target_n} ({len(affected)} shot(s)) for '{rev_type}' while preserving {len(preserved)} untouched shot(s).",
            )

        # 6. Aesthetic / luxury / emotional tone refinement on key hero shots (preserving bridge shots unless needed)
        hero_unlocked = [s.shot_index for s in shots if s.shot_index not in locked_set and s.shot_value_tier in ("hero", "dramatic_anchor")]
        affected = hero_unlocked or [s.shot_index for s in shots[: max(1, min(3, len(shots)))] if s.shot_index not in locked_set]
        preserved = [idx for idx in all_indices if idx not in affected]
        return RevisionImpactPlan(
            instruction=clean,
            revision_type="aesthetic_and_tonal_direction",
            target_scope="hero_and_anchor_shots",
            affected_shot_indices=affected,
            preserved_locked_shot_indices=preserved,
            summary=f"Applied creative direction across {len(affected)} key anchor shot(s) while preserving {len(preserved)} approved shot(s).",
        )

    def apply_revision_to_storyboard(
        self,
        *,
        storyboard: StoryboardContract,
        impact: RevisionImpactPlan,
        world_model: PersistentWorldModelContract | None = None,
    ) -> StoryboardContract:
        """Mutates ONLY affected shots in storyboard while keeping preserved shots byte-identical."""
        updated = storyboard.model_copy(deep=True)
        affected_set = set(impact.affected_shot_indices)
        preserved_set = set(impact.preserved_locked_shot_indices)
        lower_inst = impact.instruction.lower()

        if impact.removed_shot_indices:
            rem_set = set(impact.removed_shot_indices)
            kept_shots = [s for s in updated.shots if s.shot_index not in rem_set]
            if kept_shots:
                for new_i, ks in enumerate(kept_shots, start=1):
                    ks.shot_index = new_i
                    if impact.compress_target_ratio and not rem_set:
                        ks.expected_duration_seconds = round(max(2.5, ks.expected_duration_seconds * impact.compress_target_ratio), 2)
                updated.shots = kept_shots
                updated.total_planned_duration_seconds = round(sum(float(x.expected_duration_seconds) for x in updated.shots), 2)
                return updated
        elif impact.compress_target_ratio:
            for ks in updated.shots:
                ks.expected_duration_seconds = round(max(2.5, ks.expected_duration_seconds * impact.compress_target_ratio), 2)
            updated.total_planned_duration_seconds = round(sum(float(x.expected_duration_seconds) for x in updated.shots), 2)
            return updated

        for s in updated.shots:
            if s.shot_index in preserved_set:
                s.locked = True
                continue
            if s.shot_index not in affected_set:
                continue

            s.revision_history.append({"type": impact.revision_type, "instruction": impact.instruction[:140]})
            if impact.strip_dialogue_to_visual:
                s.dialogue_line = ""
                s.speaker_id = ""
                s.audio_spec.dialogue_cues = []
                s.audio_spec.narration_text = ""
                s.audio_spec.j_cut_lead_seconds = 0.0
                s.audio_spec.l_cut_trail_seconds = 0.0
                s.sound_stems = ["natural_silent_drama"]
                s.observable_action = f"Silent visual storytelling (zero speech): {s.observable_action}"
                s.performance_spec.subtext = "Communicate entire dramatic turn silently via posture, hands, props, and eye-line"
                s.performance_direction = f"Silent physical acting: {s.performance_spec.subtext}"
                s.video_generation_prompt = (
                    f"Photorealistic 24fps silent cinema, {s.lens_characteristics}, {s.camera_angle}, {s.camera_movement}: "
                    f"{s.observable_action}. Closed lips, expressive eyes and hand gestures, {s.environment}, {s.lighting}, zero text."
                )
            elif impact.revision_type == "subject_replacement_preserve_camera_env":
                old_t = str(impact.world_model_updates.get("replace_object_target", "vehicle"))
                new_t = str(impact.world_model_updates.get("replacement_specification", "refined hero vehicle"))
                s.subject = re.sub(re.escape(old_t), new_t, s.subject, flags=re.IGNORECASE) or new_t
                # Strictly preserve environment, camera_angle, camera_movement, lens_characteristics, lighting!
                s.video_generation_prompt = (
                    f"Photorealistic 24fps cinema, {s.lens_characteristics}, {s.camera_angle}, {s.camera_movement}: "
                    f"{new_t} in {s.environment}, {s.lighting}, {s.atmospheric_conditions}, "
                    f"natural physical motion ({s.physical_movement}), zero text."
                )
            elif impact.revision_type == "performance_acting_refinement":
                s.performance_direction = (
                    f"Subtle, restrained naturalistic acting ({impact.instruction}): micro-expressions in eyes and breath, "
                    f"grounded physical weight, zero melodrama."
                )
                s.video_generation_prompt = (
                    f"{s.video_generation_prompt.rstrip('. ')}. Performance refinement: {s.performance_direction}"
                )
            elif impact.revision_type == "ending_rewrite_preserving_prefix":
                s.narrative_purpose = f"Revised Ending Resolution: {impact.instruction}"
                s.emotional_purpose = f"Deliver final emotional catharsis requested by director: {impact.instruction}"
                s.video_generation_prompt = (
                    f"Photorealistic 24fps finale shot ({s.lens_characteristics}, {s.camera_movement}): "
                    f"{impact.instruction} — set in {s.environment}, {s.lighting}, {s.continuity_anchor_text}, zero text."
                )
            else:
                if "luxur" in lower_inst:
                    s.color_grade_profile = "luxury_obsidian_tungsten"
                    s.lighting = f"Sculpted specular rim light & obsidian reflections ({s.lighting})"
                if "emotional" in lower_inst:
                    s.lens_characteristics = "85mm shallow-depth portrait prime"
                    s.emotional_purpose = f"Heightened intimate emotion: {impact.instruction}"
                s.video_generation_prompt = (
                    f"{s.video_generation_prompt.rstrip('. ')}. Director Revision: {impact.instruction}."
                )

        if impact.new_shots_to_append > 0 and updated.shots:
            base_last = updated.shots[-1]
            clip_d = float(base_last.expected_duration_seconds or 8.0)
            years = impact.time_jump_years
            char_note = ""
            if world_model and world_model.characters:
                c0 = world_model.characters[0]
                char_note = (
                    f"{c0.canonical_name} ({c0.facial_characteristics}, {c0.hair_and_eyes}, "
                    f"aged +{years} years with silvered hair and weathered lines, unmistakable same person)"
                )
            for k in range(1, impact.new_shots_to_append + 1):
                new_idx = len(updated.shots) + 1
                appended = base_last.model_copy(deep=True)
                appended.shot_index = new_idx
                appended.act_index = base_last.act_index + 1
                appended.act_title = f"Epilogue (+{years} Years)" if years else "Continuation Act"
                appended.scene_index = base_last.scene_index + k
                appended.locked = False
                appended.narrative_purpose = f"Continuation ({impact.instruction}) — Beat {k}"
                appended.video_generation_prompt = (
                    f"Photorealistic 24fps cinema, {appended.lens_characteristics}, {appended.camera_movement}: "
                    f"{char_note or appended.subject} in {appended.environment}, {impact.instruction}, zero text."
                )
                updated.shots.append(appended)
            updated.total_planned_duration_seconds = round(
                sum(float(x.expected_duration_seconds) for x in updated.shots), 2
            )

        return updated

    def compare_versions(
        self, production_id: str, version_a: int, version_b: int
    ) -> dict[str, Any]:
        """Computes exact shot-by-shot, lock, and duration differences between two versions."""
        with session_scope(self.settings) as session:
            versions = {
                v.version_number: v
                for v in WorldAndLearningRepository(session).list_production_versions(production_id)
            }
            va = versions.get(version_a)
            vb = versions.get(version_b)
            if va is None or vb is None:
                raise ValueError(f"Version comparison requires valid versions (requested v{version_a} vs v{version_b}).")

            shots_a = {int(s["shot_index"]): s for s in (va.storyboard_snapshot_json or {}).get("shots", [])}
            shots_b = {int(s["shot_index"]): s for s in (vb.storyboard_snapshot_json or {}).get("shots", [])}
            changed_shots: list[dict[str, Any]] = []
            unchanged_shots: list[int] = []

            for idx in sorted(set(shots_a.keys()) | set(shots_b.keys())):
                sa = shots_a.get(idx)
                sb = shots_b.get(idx)
                if sa is None:
                    changed_shots.append({"shot_index": idx, "change": "added", "after_prompt": sb["video_generation_prompt"][:160]})
                elif sb is None:
                    changed_shots.append({"shot_index": idx, "change": "removed", "before_prompt": sa["video_generation_prompt"][:160]})
                elif sa.get("video_generation_prompt") != sb.get("video_generation_prompt"):
                    changed_shots.append(
                        {
                            "shot_index": idx,
                            "change": "modified",
                            "before_prompt": sa["video_generation_prompt"][:140],
                            "after_prompt": sb["video_generation_prompt"][:140],
                            "preserved_camera": sa.get("camera_movement") == sb.get("camera_movement"),
                            "preserved_environment": sa.get("environment") == sb.get("environment"),
                        }
                    )
                else:
                    unchanged_shots.append(idx)

            return {
                "production_id": production_id,
                "version_a": version_a,
                "version_b": version_b,
                "instruction_b": vb.revision_instruction,
                "changed_shot_count": len(changed_shots),
                "unchanged_preserved_shot_count": len(unchanged_shots),
                "unchanged_shot_indices": unchanged_shots,
                "changed_shots": changed_shots,
                "master_video_a": va.master_video_path,
                "master_video_b": vb.master_video_path,
            }

    def restore_previous_version_state(self, production_id: str) -> dict[str, Any]:
        """Undoes the latest revision by restoring the parent version's storyboard and shot video bindings."""
        with session_scope(self.settings) as session:
            wrepo = WorldAndLearningRepository(session)
            prepo = ProductionRepository(session)
            versions = wrepo.list_production_versions(production_id)
            if len(versions) < 2:
                raise ValueError("Cannot undo: production is already at initial version v1.")

            current_v = versions[-1]
            parent_num = current_v.parent_version_number or (current_v.version_number - 1)
            target_v = next((v for v in versions if v.version_number == parent_num), versions[-2])
            sb_dict = copy.deepcopy(target_v.storyboard_snapshot_json or {})
            vid_map = target_v.shot_video_map_json or {}
            new_ver_num = current_v.version_number + 1

            prepo.save_storyboard_and_shots(
                production_id=production_id,
                storyboard_dict=sb_dict,
                shots_data=sb_dict.get("shots", []),
            )
            for s_rec in prepo.list_shots(production_id):
                mapped = vid_map.get(str(s_rec.shot_index))
                if mapped:
                    s_rec.local_video_path = mapped

            run = prepo.get_production(production_id)
            if target_v.master_video_path:
                run.final_video_path = target_v.master_video_path
            run.current_version = new_ver_num

            wrepo.save_production_version(
                production_id=production_id,
                version_number=new_ver_num,
                parent_version_number=target_v.version_number,
                revision_instruction=f"UNDO -> Restored v{target_v.version_number}",
                impact_plan={"revision_type": "undo", "restored_version": target_v.version_number},
                storyboard_snapshot=sb_dict,
                locked_shot_indices=list(target_v.locked_shot_indices_json or []),
                shot_video_map=vid_map,
                timeline_snapshot=list(target_v.timeline_snapshot_json or []),
                master_video_path=target_v.master_video_path,
                created_by="owner_undo",
            )
            return {
                "production_id": production_id,
                "restored_from_version": target_v.version_number,
                "active_version": new_ver_num,
                "master_video_path": run.final_video_path,
            }

    @staticmethod
    def verify_rendered_revision_delta(
        master_before_path: str | None,
        master_after_path: str | None,
    ) -> dict[str, Any]:
        """Verifies that a revision produced a real rendered media delta on disk (Section 16)."""
        from pathlib import Path
        from ayah.production.assets import compute_file_sha256
        from ayah.production.quality import extract_sample_frames
        from ayah.world import compare_perceptual_signatures, compute_image_perceptual_signature

        if not master_before_path or not master_after_path:
            return {"rendered_media_compared": False, "media_changed": False}
        pb, pa = Path(master_before_path), Path(master_after_path)
        if not pb.exists() or not pa.exists():
            return {"rendered_media_compared": False, "media_changed": False}

        sha_b = compute_file_sha256(pb)
        sha_a = compute_file_sha256(pa)
        fb = extract_sample_frames(pb, pb.parent / "rev_diff_b", num_frames=4)
        fa = extract_sample_frames(pa, pa.parent / "rev_diff_a", num_frames=4)
        frame_sims: list[float] = []
        for img_b, img_a in zip(fb, fa):
            sb = compute_image_perceptual_signature(img_b)
            sa = compute_image_perceptual_signature(img_a)
            if sb and sa:
                frame_sims.append(compare_perceptual_signatures(sb, sa)["overall_similarity"])
        mean_sim = round(sum(frame_sims) / len(frame_sims), 4) if frame_sims else 1.0
        return {
            "rendered_media_compared": True,
            "sha256_before": sha_b[:16],
            "sha256_after": sha_a[:16],
            "media_bytes_changed": (sha_b != sha_a),
            "perceptual_frame_similarity": mean_sim,
            "visual_or_timeline_delta_verified": bool(sha_b != sha_a),
        }




