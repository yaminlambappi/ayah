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
        color_grade_profile: str = "natural_cinema",
        lighting_hint: str = "",
        transition_style: str = "cut",
        preserve_clip_audio: bool = False,
    ) -> Path:
        """Normalizes a raw clip to target resolution, 24fps, dynamic lighting-aware colorist grade, and exact duration."""
        import json as _json

        src = Path(input_clip_path)
        dest = Path(output_segment_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        grade_filters = {
            "natural_cinema": "eq=contrast=1.03:saturation=1.04",
            "luxury_obsidian_tungsten": "eq=contrast=1.10:brightness=-0.02:saturation=0.94,colorbalance=rs=0.04:gs=0.01:bs=-0.02",
            "mythic_bronze_sea": "eq=contrast=1.07:saturation=0.96,colorbalance=rs=0.03:gs=0.01:bs=-0.02",
            "intimate_monsoon_realism": "eq=contrast=1.05:saturation=0.92,colorbalance=rs=0.01:gs=0.02:bs=0.02",
            "ffmpeg_color_match": "eq=contrast=1.04:gamma=1.03:saturation=1.00",
        }
        grade_vf = grade_filters.get(color_grade_profile, grade_filters["natural_cinema"])
        l_low = (lighting_hint or "").lower()
        if "amber" in l_low or "warm" in l_low:
            grade_vf += ",colorbalance=rm=0.03:bm=-0.02"
        elif "cool" in l_low or "pre-dawn" in l_low or "twilight" in l_low:
            grade_vf += ",colorbalance=rm=-0.02:bm=0.03"

        vf_parts = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"fps={fps}",
            "format=yuv420p",
            grade_vf,
        ]
        if fade_in or transition_style == "dissolve":
            vf_parts.append(f"fade=t=in:st=0:d={'0.25' if transition_style == 'dissolve' else '0.5'}")
        if (fade_out or transition_style == "dissolve") and target_duration_seconds > 1.0:
            d_out = 0.25 if (transition_style == "dissolve" and not fade_out) else 0.5
            st_out = max(0.0, round(target_duration_seconds - d_out, 2))
            vf_parts.append(f"fade=t=out:st={st_out}:d={d_out}")

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(src)],
            capture_output=True, text=True, check=False,
        )
        p_data = _json.loads(probe.stdout or "{}")
        src_dur = float(p_data.get("format", {}).get("duration", 0.0) or 0.0)
        has_audio_stream = any(st.get("codec_type") == "audio" for st in (p_data.get("streams") or []))
        loop_args = ["-stream_loop", "-1"] if src_dur < (target_duration_seconds - 0.08) else []

        vf_str = ",".join(vf_parts)
        sr = int(self.settings.AUDIO_SAMPLE_RATE or 48000)
        if preserve_clip_audio and has_audio_stream and not loop_args:
            af_out = max(0.04, round(target_duration_seconds - 0.05, 3))
            af_str = f"aresample={sr},aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.04,afade=t=out:st={af_out}:d=0.05"
            cmd = [
                "ffmpeg", "-y", "-threads", "2",
                "-i", str(src),
                "-t", f"{target_duration_seconds:.3f}",
                "-vf", vf_str,
                "-af", af_str,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(sr), "-ac", "2",
                str(dest),
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-threads", "2",
                *loop_args, "-i", str(src),
                "-t", f"{target_duration_seconds:.3f}",
                "-vf", vf_str, "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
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

        # 8 GB RAM Incremental Chapter-Chunked Disk Stitching (never loads full long-form film into memory)
        chunk_sz = max(4, int(getattr(self.settings, "MAX_RENDER_MEMORY_CHUNK_SEGMENTS", 16) or 16))
        stitched_video = work_dir / "stitched_video_only.mp4"
        if len(segment_clip_paths) > chunk_sz:
            chunk_files: list[Path] = []
            for c_idx in range(0, len(segment_clip_paths), chunk_sz):
                batch_segs = segment_clip_paths[c_idx : c_idx + chunk_sz]
                c_txt = work_dir / f"chunk_{c_idx // chunk_sz:03d}.txt"
                c_mp4 = work_dir / f"chunk_{c_idx // chunk_sz:03d}.mp4"
                c_txt.write_text(
                    "\n".join(f"file '{Path(p).resolve()}'" for p in batch_segs) + "\n",
                    encoding="utf-8",
                )
                subprocess.run(
                    ["ffmpeg", "-y", "-threads", "2", "-f", "concat", "-safe", "0", "-i", str(c_txt), "-c", "copy", str(c_mp4)],
                    check=True,
                    capture_output=True,
                )
                chunk_files.append(c_mp4)
            master_concat = work_dir / "chunks_master_concat.txt"
            master_concat.write_text(
                "\n".join(f"file '{cp.resolve()}'" for cp in chunk_files) + "\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["ffmpeg", "-y", "-threads", "2", "-f", "concat", "-safe", "0", "-i", str(master_concat), "-c", "copy", str(stitched_video)],
                check=True,
                capture_output=True,
            )
        else:
            concat_file = work_dir / "segments_concat.txt"
            concat_lines = [f"file '{Path(p).resolve()}'" for p in segment_clip_paths]
            concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-threads",
                    "2",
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
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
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

