"""Master audio assembly, EBU R128 loudness normalization (-16 LUFS), and environmental audio ducking."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from ayah.config import Settings, get_settings
from ayah.contracts import VerseTimingSegment
from ayah.knowledge.recitation import inspect_audio_file

logger = logging.getLogger("ayah.production.audio")


class AudioProcessor:
    """Builds the authentic recitation master track or general-mode audio track without distorting speech."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_quran_master_audio(
        self,
        verse_segments: list[VerseTimingSegment],
        output_wav_path: str | Path,
        enable_environmental_audio: bool | None = None,
    ) -> dict[str, float | str]:
        """Concatenates authentic verse recordings with exact pauses and normalizes loudness to -16 LUFS."""
        if not verse_segments:
            raise ValueError("Cannot build Quran master audio from empty verse_segments.")

        dest = Path(output_wav_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        work_dir = dest.parent / "audio_parts"
        work_dir.mkdir(parents=True, exist_ok=True)

        sr = int(self.settings.AUDIO_SAMPLE_RATE or 48000)
        ch = int(self.settings.AUDIO_CHANNELS or 2)
        target_lufs = float(self.settings.AUDIO_TARGET_LUFS or -16.0)

        concat_entries: list[str] = []
        for idx, seg in enumerate(verse_segments, start=1):
            norm_verse_wav = work_dir / f"verse_{idx:03d}.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    seg.audio_path,
                    "-ar",
                    str(sr),
                    "-ac",
                    str(ch),
                    "-c:a",
                    "pcm_s16le",
                    str(norm_verse_wav),
                ],
                check=True,
                capture_output=True,
            )
            concat_entries.append(f"file '{norm_verse_wav.resolve()}'")

            if seg.trailing_pause_seconds > 0:
                pause_wav = work_dir / f"pause_{idx:03d}.wav"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"anullsrc=r={sr}:cl={'stereo' if ch == 2 else 'mono'}",
                        "-t",
                        f"{seg.trailing_pause_seconds:.3f}",
                        "-c:a",
                        "pcm_s16le",
                        str(pause_wav),
                    ],
                    check=True,
                    capture_output=True,
                )
                concat_entries.append(f"file '{pause_wav.resolve()}'")

        concat_list = work_dir / "concat_audio.txt"
        concat_list.write_text("\n".join(concat_entries) + "\n", encoding="utf-8")

        raw_concat_wav = work_dir / "raw_concat.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:a",
                "pcm_s16le",
                str(raw_concat_wav),
            ],
            check=True,
            capture_output=True,
        )

        use_env = (
            enable_environmental_audio
            if enable_environmental_audio is not None
            else self.settings.ENABLE_ENVIRONMENTAL_AUDIO
        )
        if use_env and not self.settings.ENABLE_BACKGROUND_MUSIC:
            filter_complex = (
                f"[0:a]loudnorm=I={target_lufs}:TP=-1.5:LRA=11[rec];"
                f"anoisesrc=d=3600:c=pink:r={sr}:a=0.008,lowpass=f=350,highpass=f=60,aecho=0.8:0.88:60:0.4[env];"
                f"[rec][env]amix=inputs=2:duration=first:dropout_transition=2:weights='1 0.12'[outa]"
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(raw_concat_wav),
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "[outa]",
                    "-ar",
                    str(sr),
                    "-ac",
                    str(ch),
                    "-c:a",
                    "pcm_s16le",
                    str(dest),
                ],
                check=True,
                capture_output=True,
            )
        else:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(raw_concat_wav),
                    "-af",
                    f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11",
                    "-ar",
                    str(sr),
                    "-ac",
                    str(ch),
                    "-c:a",
                    "pcm_s16le",
                    str(dest),
                ],
                check=True,
                capture_output=True,
            )

        info = inspect_audio_file(dest)
        return {
            "audio_path": str(dest),
            "duration_seconds": float(info["duration_seconds"]),
            "sample_rate": int(info["sample_rate"]),
        }

    def build_ambient_bed_audio(
        self,
        duration_seconds: float,
        output_wav_path: str | Path,
        audio_mode: str = "ambient",
    ) -> dict[str, float | str]:
        """Generates a gentle natural ambient soundscape bed or silent track for general-purpose productions."""
        dest = Path(output_wav_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        sr = int(self.settings.AUDIO_SAMPLE_RATE or 48000)
        ch = int(self.settings.AUDIO_CHANNELS or 2)
        if audio_mode == "silent":
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=r={sr}:cl={'stereo' if ch == 2 else 'mono'}",
                    "-t",
                    f"{duration_seconds:.2f}",
                    "-ar",
                    str(sr),
                    "-ac",
                    str(ch),
                    "-c:a",
                    "pcm_s16le",
                    str(dest),
                ],
                check=True,
                capture_output=True,
            )
        else:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"anoisesrc=d={duration_seconds:.2f}:c=brown:r={sr}:a=0.015",
                    "-af",
                    "lowpass=f=400,highpass=f=50,afade=t=in:st=0:d=1.0",
                    "-ar",
                    str(sr),
                    "-ac",
                    str(ch),
                    "-c:a",
                    "pcm_s16le",
                    str(dest),
                ],
                check=True,
                capture_output=True,
            )
        info = inspect_audio_file(dest)
        return {
            "audio_path": str(dest),
            "duration_seconds": float(info["duration_seconds"]),
            "sample_rate": int(info["sample_rate"]),
        }

