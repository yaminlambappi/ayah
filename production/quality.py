"""Dual-layer Quality Assurance: Deterministic FFprobe/FFmpeg technical review + Multimodal AI review."""

from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    CinematicReviewResult,
    ProductionMode,
    ShotPlanContract,
    TechnicalReviewResult,
)
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import AIExecutionRepository
from ayah.providers.vertex import VertexAIProvider

logger = logging.getLogger("ayah.production.quality")


def extract_sample_frames(
    video_path: str | Path, output_dir: str | Path, num_frames: int = 3
) -> list[Path]:
    """Extracts representative JPEG frames across the video duration for visual inspection."""
    vpath = Path(video_path)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(vpath),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    dur = float(json.loads(probe.stdout or "{}").get("format", {}).get("duration", 4.0))
    frames: list[Path] = []
    for i in range(num_frames):
        ts = round(max(0.1, dur * ((i + 0.5) / num_frames)), 2)
        f_dest = out / f"{vpath.stem}_frame_{i + 1}.jpg"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                str(ts),
                "-i",
                str(vpath),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(f_dest),
            ],
            capture_output=True,
            check=False,
        )
        if f_dest.exists() and f_dest.stat().st_size > 0:
            frames.append(f_dest)
    return frames


class QualityInspector:
    """Executes deterministic technical inspection and multimodal AI cinematic inspection."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VertexAIProvider | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider or VertexAIProvider(self.settings)

    def inspect_technical(
        self,
        video_path: str | Path,
        *,
        require_audio: bool = False,
        min_duration_seconds: float = 1.0,
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> TechnicalReviewResult:
        p = Path(video_path)
        if not p.exists() or p.stat().st_size == 0:
            res = TechnicalReviewResult(
                passed=False,
                file_exists=False,
                issues=["Video file is missing or zero bytes."],
            )
            self._persist_assessment(
                production_id=production_id,
                shot_id=shot_id,
                layer="technical",
                passed=False,
                score=0.0,
                rubric=res.model_dump(),
                explanation="Missing or empty file.",
            )
            return res

        cmd_probe = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(p),
        ]
        proc = subprocess.run(cmd_probe, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            res = TechnicalReviewResult(
                passed=False,
                file_exists=True,
                file_size_bytes=p.stat().st_size,
                corrupted_frames_detected=True,
                issues=[f"ffprobe failed: {proc.stderr.strip()}"],
            )
            self._persist_assessment(
                production_id=production_id,
                shot_id=shot_id,
                layer="technical",
                passed=False,
                score=0.0,
                rubric=res.model_dump(),
                explanation="Corrupted media container.",
            )
            return res

        data = json.loads(proc.stdout or "{}")
        fmt = data.get("format", {})
        streams = data.get("streams", [])
        dur = float(fmt.get("duration", 0.0))
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        issues: list[str] = []
        width = int(v_stream.get("width", 0)) if v_stream else 0
        height = int(v_stream.get("height", 0)) if v_stream else 0
        v_codec = str(v_stream.get("codec_name", "")) if v_stream else ""
        a_codec = str(a_stream.get("codec_name", "")) if a_stream else ""

        fps = 0.0
        if v_stream and v_stream.get("r_frame_rate"):
            r_str = str(v_stream["r_frame_rate"])
            if "/" in r_str:
                num, den = r_str.split("/", 1)
                fps = round(float(num) / max(1.0, float(den)), 2)
            else:
                fps = float(r_str)

        if v_stream is None:
            issues.append("Missing video stream.")
        if dur < min_duration_seconds:
            issues.append(f"Duration {dur:.2f}s is shorter than minimum {min_duration_seconds:.2f}s.")
        if width < 640 or height < 360:
            issues.append(f"Resolution {width}x{height} below minimum threshold.")
        if require_audio and a_stream is None:
            issues.append("Required audio stream is missing.")

        # Detect black frames via ffmpeg blackdetect
        black_proc = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "info",
                "-i",
                str(p),
                "-vf",
                "blackdetect=d=0.5:pix_th=0.10",
                "-an",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        black_durations = [
            float(m)
            for m in re.findall(r"black_duration:([0-9.]+)", black_proc.stderr or "")
        ]
        black_ratio = round(sum(black_durations) / max(1.0, dur), 4)
        if black_ratio > 0.35:
            issues.append(f"Excessive black frame ratio ({black_ratio:.1%}).")

        passed = len(issues) == 0
        res = TechnicalReviewResult(
            passed=passed,
            file_exists=True,
            file_size_bytes=p.stat().st_size,
            duration_seconds=round(dur, 3),
            width=width,
            height=height,
            fps=fps,
            video_codec=v_codec,
            audio_present=(a_stream is not None),
            audio_codec=a_codec,
            black_frame_ratio=black_ratio,
            frozen_frame_ratio=0.0,
            corrupted_frames_detected=False,
            issues=issues,
        )
        self._persist_assessment(
            production_id=production_id,
            shot_id=shot_id,
            layer="technical",
            passed=passed,
            score=1.0 if passed else 0.2,
            rubric=res.model_dump(),
            explanation="Deterministic FFprobe/FFmpeg inspection passed."
            if passed
            else "; ".join(issues),
        )
        return res

    def inspect_cinematic(
        self,
        video_path: str | Path,
        *,
        shot_plan: ShotPlanContract,
        production_mode: ProductionMode = ProductionMode.QURAN,
        entity_anchor_paths: list[str | Path] | None = None,
        production_id: str | None = None,
        shot_id: str | None = None,
    ) -> CinematicReviewResult:
        """Evaluates actual rendered video clip + extracted frames + canonical entity anchors using VISION_MODEL."""
        vpath = Path(video_path)
        frames_dir = vpath.parent / "qa_frames"
        frames = extract_sample_frames(vpath, frames_dir, num_frames=4)
        if not frames:
            res = CinematicReviewResult(
                passed=False,
                overall_score=0.0,
                semantic_alignment_score=0.0,
                visual_composition_score=0.0,
                photorealism_score=0.0,
                motion_coherence_score=0.0,
                lighting_consistency_score=0.0,
                temporal_continuity_score=0.0,
                has_visible_artifacts=True,
                explanation="Could not extract frames for visual review.",
                regeneration_reason="Frame extraction failed.",
            )
            self._persist_assessment(
                production_id=production_id,
                shot_id=shot_id,
                layer="cinematic",
                passed=False,
                score=0.0,
                rubric=res.model_dump(),
                explanation=res.explanation,
            )
            return res

        media_inputs: list[str | Path] = []
        valid_anchors = [Path(ap) for ap in (entity_anchor_paths or []) if ap and Path(ap).exists()][:2]
        media_inputs.extend(valid_anchors)
        if vpath.exists() and vpath.stat().st_size <= 16 * 1024 * 1024:
            media_inputs.append(vpath)
        else:
            media_inputs.extend(frames)

        if production_mode == ProductionMode.QURAN:
            sys_prompt = (
                "You are the Spiritual, Semantic & Cinematic Quality Assurance Lead of Ayah Studio. "
                "Inspect the actual rendered video frames objectively against the shot plan's outward meaning (Zahir), "
                "inward spiritual insight (Batin/Isharah), spiritual concepts, and visual storytelling justification. "
                "Strictly reject any depiction of Allah, Prophets, Angels, any implication that light/nature embodies Allah, "
                "visible AI artifacts, or unintended burned-in text."
            )
            review_prompt = (
                f"Evaluate Shot {shot_plan.shot_index} (Mode: quran, Reference: {shot_plan.source_reference}).\n"
                f"Intended Subject & Environment: {shot_plan.subject} in {shot_plan.environment}\n"
                f"Zahir: {shot_plan.zahir_meaning}\nBatin & Isharah: {shot_plan.batin_insight} | {shot_plan.isharah_indication}\n"
                f"Visual Justification: {shot_plan.visual_storytelling_justification}\n"
                f"Prompt: {shot_plan.video_generation_prompt}\nThreshold: {self.settings.QUALITY_THRESHOLD}\n"
                f"Score all rubric dimensions objectively between 0.0 and 1.0."
            )
        else:
            anchor_note = (
                f"First {len(valid_anchors)} image(s) provided are CANONICAL ENTITY ANCHORS — verify that the character faces, wardrobe, or vehicle/product geometry in the video match them!"
                if valid_anchors
                else "Verify intra-shot subject identity stability."
            )
            dlg_note = (
                f"Expected Spoken Dialogue on Camera: \"{shot_plan.dialogue_line}\" — critically inspect lip-sync alignment, vocal naturalness, and speaker framing."
                if shot_plan.dialogue_line
                else "Non-dialogue shot — verify natural diegetic foley/environmental sound and absence of unwanted speech or burned-in text."
            )
            sys_prompt = (
                "You are a ruthless theatrical & commercial Film Quality Supervisor. Do NOT inflate scores. "
                "Evaluate actual video motion, physics (wheel rotation, gravity, cloth/water inertia, object permanence), "
                "human acting micro-expressions, identity match against canonical anchors, 180-degree camera framing, "
                "audio realism, lip-sync accuracy, and absence of morphing or burned-in text."
            )
            review_prompt = (
                f"Critically inspect Shot {shot_plan.shot_index} ({shot_plan.expected_duration_seconds}s).\n"
                f"{anchor_note}\n{dlg_note}\n"
                f"Subject & Environment: {shot_plan.subject} in {shot_plan.environment}\n"
                f"Camera & Performance: {shot_plan.composition}, {shot_plan.camera_movement} | {shot_plan.performance_direction}\n"
                f"Prompt: {shot_plan.video_generation_prompt}\n"
                f"Score semantic_alignment_score, photorealism_score, visual_composition_score, motion_coherence_score, "
                f"physics_realism_score, acting_believability_score, identity_consistency_score, audio_and_lipsync_score, "
                f"lighting_consistency_score, temporal_continuity_score, artifact_avoidance_score (0.0-1.0). "
                f"If passed=False or any dimension < 0.72, provide a concrete revised_video_prompt fixing the exact physical/visual defect."
            )

        res = self.provider.inspect_multimodal(
            media_paths=media_inputs,
            prompt=review_prompt,
            schema_cls=CinematicReviewResult,
            system_instruction=sys_prompt,
            production_id=production_id,
            shot_id=shot_id,
        )

        weighted = (
            res.compute_general_cinematic_score()
            if production_mode == ProductionMode.GENERAL
            else res.compute_weighted_score()
        )
        res.overall_score = weighted
        res.passed = bool(res.passed and weighted >= 0.70)

        # Enforce mandatory religious and technical pass/fail gates
        if self.settings.REJECT_VISIBLE_ARTIFACTS and res.has_visible_artifacts and weighted < 0.80:
            res.passed = False
            res.regeneration_reason = res.regeneration_reason or "Visible AI artifacts detected."
        if self.settings.REJECT_UNINTENDED_TEXT and res.has_unintended_text:
            res.passed = False
            res.regeneration_reason = "Unintended text detected in raw generated footage."
        if (
            production_mode == ProductionMode.QURAN
            and self.settings.REJECT_INACCURATE_RELIGIOUS_CONTENT
            and res.has_religious_content_concerns
        ):
            res.passed = False
            res.regeneration_reason = "Religious content concern flagged by mandatory gate."

        self._persist_assessment(
            production_id=production_id,
            shot_id=shot_id,
            layer="cinematic",
            passed=res.passed,
            score=res.overall_score,
            rubric=res.model_dump(),
            explanation=res.explanation,
        )
        return res

    def evaluate_storyboard_spiritual_quality(
        self,
        shots: list[ShotPlanContract],
        production_id: str | None = None,
    ) -> dict[str, Any]:
        """Evaluates storyboard shots for spiritual relevance, Zahir/Batin fidelity, visual storytelling, and religious compliance."""
        from ayah.director import enforce_religious_prompt_guardrails

        shot_evaluations: list[dict[str, Any]] = []
        for s in shots:
            violations = enforce_religious_prompt_guardrails(s.video_generation_prompt, self.settings)
            has_zahir = bool(s.zahir_meaning and len(s.zahir_meaning.strip()) > 10)
            has_batin = bool(s.batin_insight and len(s.batin_insight.strip()) > 10)
            has_isharah = bool(s.isharah_indication and len(s.isharah_indication.strip()) > 10)
            has_justif = bool(s.visual_storytelling_justification and len(s.visual_storytelling_justification.strip()) > 15)
            has_refs = len(s.spiritual_source_references) >= 2
            has_concepts = len(s.spiritual_concepts) >= 1

            sp_rel = round(
                0.30 * float(has_zahir)
                + 0.30 * float(has_batin)
                + 0.20 * float(has_isharah)
                + 0.20 * float(has_concepts and has_refs),
                3,
            )
            vis_story = round(
                0.50 * float(has_justif)
                + 0.25 * float(len(s.physical_movement.strip()) > 10)
                + 0.25 * float(len(s.video_generation_prompt) > 80),
                3,
            )
            emo_depth = round(
                0.50 * float(len(s.emotional_purpose.strip()) > 12)
                + 0.50 * float(len(s.narrative_purpose.strip()) > 12),
                3,
            )
            rel_ok = len(violations) == 0
            combined = round(0.35 * sp_rel + 0.35 * vis_story + 0.30 * emo_depth, 4) if rel_ok else 0.0
            shot_evaluations.append(
                {
                    "shot_index": s.shot_index,
                    "ayah_range": f"{s.ayah_number_start}-{s.ayah_number_end}",
                    "spiritual_relevance_score": sp_rel,
                    "visual_storytelling_score": vis_story,
                    "emotional_depth_score": emo_depth,
                    "religious_integrity_passed": rel_ok,
                    "overall_spiritual_storyboard_score": combined,
                    "violations": violations,
                }
            )

        avg_score = round(
            sum(x["overall_spiritual_storyboard_score"] for x in shot_evaluations)
            / max(1, len(shot_evaluations)),
            4,
        )
        return {
            "passed": all(x["religious_integrity_passed"] and x["overall_spiritual_storyboard_score"] >= 0.80 for x in shot_evaluations),
            "overall_spiritual_storyboard_score": avg_score,
            "shot_evaluations": shot_evaluations,
        }

    @staticmethod
    def generate_contact_sheet(
        shot_clip_paths: list[str | Path],
        final_video_path: str | Path | None,
        output_jpg_path: str | Path,
    ) -> Path:
        """Creates a visual contact sheet grid (JPEG) from all shot clips and final subtitled output."""
        from PIL import Image, ImageDraw

        dest = Path(output_jpg_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp_frames_dir = dest.parent / "contact_frames"
        temp_frames_dir.mkdir(parents=True, exist_ok=True)

        thumbs: list[tuple[str, Path]] = []
        for idx, cp in enumerate(shot_clip_paths, start=1):
            extracted = extract_sample_frames(cp, temp_frames_dir, num_frames=2)
            for f_i, fp in enumerate(extracted, start=1):
                thumbs.append((f"Shot {idx} (F{f_i})", fp))

        if final_video_path and Path(final_video_path).exists():
            final_frames = extract_sample_frames(final_video_path, temp_frames_dir, num_frames=4)
            for f_i, fp in enumerate(final_frames, start=1):
                thumbs.append((f"Master Final (Sub {f_i})", fp))

        if not thumbs:
            canvas = Image.new("RGB", (1280, 720), color=(15, 20, 28))
            canvas.save(dest, quality=90)
            return dest

        cols = 4
        rows = (len(thumbs) + cols - 1) // cols
        cell_w, cell_h = 480, 270
        pad = 16
        canvas_w = cols * cell_w + (cols + 1) * pad
        canvas_h = rows * (cell_h + 32) + (rows + 1) * pad
        canvas = Image.new("RGB", (canvas_w, canvas_h), color=(12, 16, 22))
        draw = ImageDraw.Draw(canvas)

        for i, (label, fp) in enumerate(thumbs):
            r = i // cols
            c = i % cols
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + 32 + pad)
            try:
                with Image.open(fp) as im:
                    resized = im.convert("RGB").resize((cell_w, cell_h))
                    canvas.paste(resized, (x, y))
            except Exception:
                pass
            draw.text((x + 6, y + cell_h + 6), label, fill=(220, 235, 245))

        canvas.save(dest, quality=92)
        return dest

    def _persist_assessment(
        self,
        *,
        production_id: str | None,
        shot_id: str | None,
        layer: str,
        passed: bool,
        score: float,
        rubric: dict[str, Any],
        explanation: str,
    ) -> None:
        if not production_id:
            return
        try:
            with session_scope(self.settings) as session:
                AIExecutionRepository(session).record_quality_assessment(
                    production_id=production_id,
                    shot_id=shot_id,
                    review_layer=layer,
                    passed=passed,
                    overall_score=score,
                    rubric_json=rubric,
                    explanation=explanation,
                )
        except Exception as exc:
            logger.warning("Could not persist quality assessment: %s", exc)


