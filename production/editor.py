"""Deterministic FFmpeg cinematic editing, normalization, subtitle burn-in, and multi-aspect-ratio rendering."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope, utcnow
from ayah.persistence.models import RenderJobRecord
from ayah.production.quality import QualityInspector

logger = logging.getLogger("ayah.production.editor")


class CinematicEditor:
    """Assembles normalized shots, master audio, chapter markers, and burned-in ASS subtitles via FFmpeg."""

    def __init__(
        self,
        settings: Settings | None = None,
        quality_inspector: QualityInspector | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.quality = quality_inspector or QualityInspector(self.settings)

    def normalize_clip_to_segment(
        self,
        *,
        input_clip_path: str | Path,
        output_segment_path: str | Path,
        target_duration_seconds: float,
        width: int = 1920,
        height: int = 1080,
        fps: int = 24,
        fade_in: bool = False,
        fade_out: bool = False,
    ) -> Path:
        """Normalizes a raw clip to target resolution, frame rate, yuv420p, and exact segment duration."""
        src = Path(input_clip_path)
        dest = Path(output_segment_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        # Aspect-ratio-aware center-crop + scale so visual content is never stretched
        vf_parts = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"fps={fps}",
            "format=yuv420p",
            "eq=contrast=1.03:saturation=1.04",
        ]
        if fade_in:
            vf_parts.append("fade=t=in:st=0:d=0.5")
        if fade_out and target_duration_seconds > 1.0:
            st_out = max(0.0, round(target_duration_seconds - 0.5, 2))
            vf_parts.append(f"fade=t=out:st={st_out}:d=0.5")

        vf_str = ",".join(vf_parts)
        cmd = [
            "ffmpeg",
            "-y",
            "-threads",
            "2",
            "-stream_loop",
            "-1",
            "-i",
            str(src),
            "-t",
            f"{target_duration_seconds:.3f}",
            "-vf",
            vf_str,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return dest

    def render_master_video(
        self,
        *,
        production_id: str,
        segment_clip_paths: list[str | Path],
        master_audio_path: str | Path,
        output_mp4_path: str | Path,
        subtitle_ass_path: str | Path | None = None,
        width: int = 1920,
        height: int = 1080,
        fps: int = 24,
        aspect_ratio: str = "16:9",
        require_audio: bool = True,
    ) -> dict[str, Any]:
        """Concatenates normalized segments, burns in ASS subtitles if present, and muxes master audio."""
        if not segment_clip_paths:
            raise ValueError("Cannot render master video without segment clips.")

        dest = Path(output_mp4_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        work_dir = dest.parent / f"render_work_{aspect_ratio.replace(':', 'x')}"
        work_dir.mkdir(parents=True, exist_ok=True)

        concat_file = work_dir / "segments_concat.txt"
        concat_lines = [f"file '{Path(p).resolve()}'" for p in segment_clip_paths]
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        stitched_video = work_dir / "stitched_video_only.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                str(stitched_video),
            ],
            check=True,
            capture_output=True,
        )

        vf_filters: list[str] = []
        if subtitle_ass_path and Path(subtitle_ass_path).exists():
            ass_abs = str(Path(subtitle_ass_path).resolve()).replace("\\", "/").replace(":", r"\:")
            vf_filters.append(f"ass='{ass_abs}'")

        cmd: list[str] = [
            "ffmpeg",
            "-y",
            "-threads",
            "2",
            "-i",
            str(stitched_video),
            "-i",
            str(Path(master_audio_path).resolve()),
        ]
        if vf_filters:
            cmd.extend(["-vf", ",".join(vf_filters)])
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
        else:
            cmd.extend(["-c:v", "copy"])

        cmd.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                str(self.settings.AUDIO_SAMPLE_RATE or 48000),
                "-shortest",
                "-movflags",
                "+faststart",
                str(dest),
            ]
        )

        with session_scope(self.settings) as session:
            job = RenderJobRecord(
                production_id=production_id,
                aspect_ratio=aspect_ratio,
                width=width,
                height=height,
                fps=fps,
                status="running",
                output_path=str(dest),
                ffmpeg_command=" ".join(cmd),
            )
            session.add(job)
            session.flush()
            job_id = job.id

        subprocess.run(cmd, check=True, capture_output=True)

        tech = self.quality.inspect_technical(
            dest,
            require_audio=require_audio,
            min_duration_seconds=1.0,
            production_id=production_id,
        )
        with session_scope(self.settings) as session:
            job_rec = session.get(RenderJobRecord, job_id)
            if job_rec is not None:
                job_rec.status = "completed" if tech.passed else "failed"
                job_rec.technical_validation_json = tech.model_dump()
                job_rec.completed_at = utcnow()

        if not tech.passed:
            raise RuntimeError(f"Final rendered video failed technical validation: {tech.issues}")

        thumb_path = dest.parent / f"{dest.stem}_thumb.jpg"
        self.extract_thumbnail(dest, thumb_path)

        return {
            "video_path": str(dest),
            "thumbnail_path": str(thumb_path),
            "technical_review": tech.model_dump(),
        }

    @staticmethod
    def extract_thumbnail(video_path: str | Path, output_jpg_path: str | Path) -> Path:
        vpath = Path(video_path)
        dest = Path(output_jpg_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                "1.5",
                "-i",
                str(vpath),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(dest),
            ],
            check=False,
            capture_output=True,
        )
        return dest

