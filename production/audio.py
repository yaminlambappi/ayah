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

    def build_general_cinematic_soundtrack(
        self,
        *,
        duration_seconds: float,
        output_wav_path: str | Path,
        sound_profile: str = "ambient",
        voiceover_audio_path: str | Path | None = None,
        shots: list[Any] | None = None,
        provider: Any | None = None,
        production_id: str | None = None,
    ) -> dict[str, Any]:
        """Builds a synchronized multitrack -16 LUFS General Cinema master (dialogue/narration + foley + underscore)."""
        dest = Path(output_wav_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        work_dir = dest.parent / "multitrack_audio"
        work_dir.mkdir(parents=True, exist_ok=True)
        sr = int(self.settings.AUDIO_SAMPLE_RATE or 48000)
        ch = int(self.settings.AUDIO_CHANNELS or 2)
        target_lufs = float(self.settings.AUDIO_TARGET_LUFS or -16.0)
        dur = max(1.0, float(duration_seconds))

        if sound_profile == "silent":
            res = self.build_ambient_bed_audio(dur, dest, audio_mode="silent")
            return {**res, "sound_profile": "silent", "speech_cues_mixed": 0, "dialogue_sync_mode": "none"}

        fade_out_st = max(0.0, round(dur - 1.0, 2))
        silence_drop = ""
        if shots:
            cur_t = 0.0
            drops = []
            for s in shots:
                sd = float(getattr(s, "expected_duration_seconds", 6.0) or 6.0)
                if getattr(getattr(s, "audio_spec", None), "allow_silence", False):
                    drops.append(f"between(t,{cur_t:.2f},{cur_t + min(sd, 2.5):.2f})")
                cur_t += sd
            if drops:
                silence_drop = f",volume=enable='{'+'.join(drops)}':volume=0.08"

        if sound_profile == "natural_silent_drama":
            fc = f"anoisesrc=d={dur:.2f}:c=pink:r={sr}:a=0.024,lowpass=f=1100,highpass=f=70{silence_drop},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st}:d=1.0,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[outa]"
        elif sound_profile == "luxury_commercial":
            fc = f"sine=f=65:d={dur:.2f}:r={sr},volume=0.055[sub];sine=f=195:d={dur:.2f}:r={sr},volume=0.022[harm];anoisesrc=d={dur:.2f}:c=brown:r={sr}:a=0.016,lowpass=f=680,highpass=f=45[air];[sub][harm][air]amix=inputs=3:duration=first{silence_drop},afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_st}:d=0.9,loudnorm=I={target_lufs}:TP=-1.5:LRA=9[outa]"
        elif sound_profile == "epic_orchestral_atmosphere":
            fc = f"sine=f=55:d={dur:.2f}:r={sr},volume=0.052[ped1];sine=f=82.4:d={dur:.2f}:r={sr},volume=0.032[ped2];anoisesrc=d={dur:.2f}:c=pink:r={sr}:a=0.024,lowpass=f=520,highpass=f=40[sea];[ped1][ped2][sea]amix=inputs=3:duration=first{silence_drop},afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_st}:d=1.2,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[outa]"
        else:
            fc = f"anoisesrc=d={dur:.2f}:c=brown:r={sr}:a=0.020,lowpass=f=480,highpass=f=50{silence_drop},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st}:d=1.0,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[outa]"

        bed_wav = work_dir / "bed_stem.wav"
        subprocess.run(["ffmpeg", "-y", "-threads", "2", "-filter_complex", fc, "-map", "[outa]", "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(bed_wav)], check=True, capture_output=True)
        return self._mix_dialogue_and_finalize(
            bed_wav=bed_wav, dest=dest, work_dir=work_dir, dur=dur, sr=sr, ch=ch,
            target_lufs=target_lufs, sound_profile=sound_profile,
            voiceover_audio_path=voiceover_audio_path, shots=shots,
            provider=provider, production_id=production_id,
        )

    def _mix_dialogue_and_finalize(
        self,
        *,
        bed_wav: Path,
        dest: Path,
        work_dir: Path,
        dur: float,
        sr: int,
        ch: int,
        target_lufs: float,
        sound_profile: str,
        voiceover_audio_path: str | Path | None,
        shots: list[Any] | None,
        provider: Any | None,
        production_id: str | None,
    ) -> dict[str, Any]:
        cue_files: list[tuple[Path, int, str]] = []
        live_auth = bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False))
        if shots and sound_profile != "natural_silent_drama":
            t_cursor = 0.0
            for idx, s in enumerate(shots):
                sd = float(getattr(s, "expected_duration_seconds", 6.0) or 6.0)
                aud_sp = getattr(s, "audio_spec", None)
                cues = list(getattr(aud_sp, "dialogue_cues", []) or []) if aud_sp else []
                narr = str(getattr(aud_sp, "narration_text", "") or "").strip() if aud_sp else ""
                j_lead = float(getattr(aud_sp, "j_cut_lead_seconds", 0.0) or 0.0) if aud_sp else 0.0
                if cues and str(cues[0].line_text or "").strip():
                    c0 = cues[0]
                    c_wav = work_dir / f"cue_{idx + 1:03d}.wav"
                    st_ms = int(max(0.0, t_cursor + float(c0.start_offset_seconds) - j_lead) * 1000)
                    m_used = self._render_speech_cue(str(c0.line_text).strip(), c0.voice_name, min(sd, float(c0.duration_seconds)), c_wav, sr, ch, live_auth, provider, production_id)
                    cue_files.append((c_wav, st_ms, m_used))
                elif narr:
                    c_wav = work_dir / f"narr_{idx + 1:03d}.wav"
                    st_ms = int(max(0.0, t_cursor + 0.25) * 1000)
                    m_used = self._render_speech_cue(narr, "Charon", max(1.8, sd - 0.5), c_wav, sr, ch, live_auth, provider, production_id)
                    cue_files.append((c_wav, st_ms, m_used))
                t_cursor += sd

        sync_mode = "none"
        if voiceover_audio_path and Path(voiceover_audio_path).exists():
            sync_mode = "authorized_voice_file_ducked"
            mix_fc = f"[0:a]loudnorm=I={target_lufs}:TP=-1.5:LRA=9[vo];[1:a]volume=0.22[bg];[vo][bg]amix=inputs=2:duration=longest:dropout_transition=2,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[finala]"
            subprocess.run(["ffmpeg", "-y", "-threads", "2", "-i", str(voiceover_audio_path), "-i", str(bed_wav), "-filter_complex", mix_fc, "-map", "[finala]", "-t", f"{dur:.2f}", "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(dest)], check=True, capture_output=True)
        elif cue_files:
            sync_mode = cue_files[0][2]
            inputs: list[str] = ["-i", str(bed_wav)]
            delay_nodes = ["[0:a]volume=0.26[bg]"]
            mix_refs = ["[bg]"]
            for c_i, (cw, ms, _) in enumerate(cue_files[:20], start=1):
                inputs.extend(["-i", str(cw)])
                delay_nodes.append(f"[{c_i}:a]adelay={ms}|{ms},volume=1.15[sp{c_i}]")
                mix_refs.append(f"[sp{c_i}]")
            full_fc = ";".join(delay_nodes) + f";{''.join(mix_refs)}amix=inputs={len(mix_refs)}:duration=first:dropout_transition=2,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[finala]"
            subprocess.run(["ffmpeg", "-y", "-threads", "2", *inputs, "-filter_complex", full_fc, "-map", "[finala]", "-t", f"{dur:.2f}", "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(dest)], check=True, capture_output=True)
        else:
            import shutil

            shutil.copy2(bed_wav, dest)

        info = inspect_audio_file(dest)
        return {
            "audio_path": str(dest), "duration_seconds": float(info["duration_seconds"]),
            "sample_rate": int(info["sample_rate"]), "sound_profile": sound_profile,
            "speech_cues_mixed": len(cue_files) + (1 if (voiceover_audio_path and Path(voiceover_audio_path).exists()) else 0),
            "dialogue_sync_mode": sync_mode,
        }

    @staticmethod
    def _render_speech_cue(
        text: str, voice_name: str, cue_dur: float, out_wav: Path,
        sr: int, ch: int, live_auth: bool, provider: Any | None, production_id: str | None,
    ) -> str:
        if live_auth and provider is not None:
            try:
                provider.synthesize_speech(text, out_wav, voice_name=voice_name, production_id=production_id)
                return "vertex_speech_offscreen_synced"
            except Exception as exc:
                logger.warning("Vertex speech fallback to offline guide cue: %s", exc)
        f0 = 132 if voice_name in ("Charon", "Fenrir") else 208
        dc = max(1.2, min(6.5, float(cue_dur)))
        fc = (
            f"sine=f={f0}:d={dc:.2f}:r={sr},tremolo=f=4.5:d=0.65,volume=0.14[v1];"
            f"sine=f={f0 * 2}:d={dc:.2f}:r={sr},tremolo=f=4.5:d=0.55,volume=0.05[v2];"
            f"[v1][v2]amix=inputs=2:duration=first,lowpass=f=1800,afade=t=in:st=0:d=0.08,afade=t=out:st={max(0.1, dc - 0.12):.2f}:d=0.10[outc]"
        )
        subprocess.run(["ffmpeg", "-y", "-threads", "2", "-filter_complex", fc, "-map", "[outc]", "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(out_wav)], check=True, capture_output=True)
        return "offline_dialogue_guide_non_lipsync"

    def detect_clip_speech_end_seconds(
        self,
        clip_path: str | Path,
        planned_duration_seconds: float,
    ) -> float:
        """Detects the actual end timestamp of spoken dialogue in a native-audio clip so edits never cut mid-word."""
        import json as _json
        import re as _re

        sp = Path(clip_path)
        if not sp.exists() or sp.stat().st_size == 0:
            return planned_duration_seconds

        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(sp)],
            capture_output=True, text=True, check=False,
        )
        pdata = _json.loads(pr.stdout or "{}")
        clip_dur = float(pdata.get("format", {}).get("duration", 0.0) or 0.0)
        has_aud = any(s.get("codec_type") == "audio" for s in (pdata.get("streams") or []))
        if not has_aud or clip_dur <= planned_duration_seconds + 0.08:
            return min(planned_duration_seconds, max(1.5, clip_dur)) if clip_dur > 0 else planned_duration_seconds

        sd_proc = subprocess.run(
            ["ffmpeg", "-i", str(sp), "-af", "silencedetect=noise=-31dB:d=0.20", "-vn", "-f", "null", "-"],
            capture_output=True, text=True, check=False,
        )
        stderr_txt = sd_proc.stderr or ""
        s_starts = [float(x) for x in _re.findall(r"silence_start:\s*([0-9.]+)", stderr_txt)]
        s_ends = [float(x) for x in _re.findall(r"silence_end:\s*([0-9.]+)", stderr_txt)]

        # Reconstruct active non-silent intervals [a, b]
        active_intervals: list[tuple[float, float]] = []
        cursor = 0.0
        for idx, st in enumerate(s_starts):
            if st - cursor >= 0.18:
                active_intervals.append((cursor, st))
            cursor = s_ends[idx] if idx < len(s_ends) else clip_dur
        if clip_dur - cursor >= 0.22 and (not s_starts or len(s_ends) >= len(s_starts)):
            active_intervals.append((cursor, clip_dur))

        if not active_intervals:
            return planned_duration_seconds

        last_speech_end = active_intervals[-1][1]
        safe_end = min(round(clip_dur - 0.04, 3), round(last_speech_end + 0.36, 3))
        if safe_end > planned_duration_seconds + 0.12:
            logger.info(
                "Extending dialogue shot %s duration from %.2fs to %.2fs so spoken line finishes cleanly.",
                sp.name,
                planned_duration_seconds,
                safe_end,
            )
            return safe_end
        return planned_duration_seconds

    def master_native_clip_soundtrack(
        self,
        *,
        segment_clip_paths: list[str | Path],
        output_wav_path: str | Path,
        sound_profile: str = "ambient",
    ) -> dict[str, Any] | None:
        """Extracts & masters sample-locked native Veo 3.1 48kHz audio across segments with -16 LUFS EBU R128 normalization."""
        import json as _json
        import re as _re

        if not segment_clip_paths or sound_profile == "silent":
            return None

        sr = int(self.settings.AUDIO_SAMPLE_RATE or 48000)
        ch = int(self.settings.AUDIO_CHANNELS or 2)
        target_lufs = float(self.settings.AUDIO_TARGET_LUFS or -16.0)
        dest = Path(output_wav_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        work_dir = dest.parent / "native_clip_audio"
        work_dir.mkdir(parents=True, exist_ok=True)

        wav_parts: list[Path] = []
        active_native_count = 0
        total_dur = 0.0

        for idx, seg_p in enumerate(segment_clip_paths, start=1):
            sp = Path(seg_p)
            pr = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(sp)],
                capture_output=True, text=True, check=False,
            )
            pdata = _json.loads(pr.stdout or "{}")
            sdur = float(pdata.get("format", {}).get("duration", 4.0) or 4.0)
            total_dur += sdur
            has_aud = any(s.get("codec_type") == "audio" for s in (pdata.get("streams") or []))
            part_wav = work_dir / f"seg_aud_{idx:03d}.wav"

            used_native = False
            if has_aud:
                vol_pr = subprocess.run(
                    ["ffmpeg", "-i", str(sp), "-af", "volumedetect", "-vn", "-f", "null", "-"],
                    capture_output=True, text=True, check=False,
                )
                m_vol = _re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", vol_pr.stderr or "")
                mean_db = float(m_vol.group(1)) if m_vol else -91.0
                if mean_db > -62.0:
                    f_out = max(0.04, round(sdur - 0.05, 3))
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-threads", "2", "-i", str(sp), "-vn",
                            "-af", f"aresample={sr},aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.04,afade=t=out:st={f_out}:d=0.05",
                            "-t", f"{sdur:.3f}", "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(part_wav),
                        ],
                        check=True, capture_output=True,
                    )
                    used_native = True
                    active_native_count += 1

            if not used_native:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi",
                        "-i", f"anoisesrc=d={sdur:.3f}:c=pink:r={sr}:a=0.004",
                        "-af", "lowpass=f=600,highpass=f=60",
                        "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(part_wav),
                    ],
                    check=True, capture_output=True,
                )
            wav_parts.append(part_wav)

        if active_native_count == 0 or active_native_count < max(1, len(segment_clip_paths) // 2):
            return None

        concat_txt = work_dir / "native_concat.txt"
        concat_txt.write_text("\n".join(f"file '{wp.resolve()}'" for wp in wav_parts) + "\n", encoding="utf-8")
        raw_stitched = work_dir / "native_stitched_raw.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(raw_stitched)],
            check=True, capture_output=True,
        )

        # Blend ultra-subtle room-tone continuity floor (-32dB) so cuts never drop to dead digital silence,
        # then run precision two-pass EBU R128 loudnorm to hit -16.0 LUFS accurately.
        f_end = max(0.0, round(total_dur - 0.35, 2))
        premix_wav = work_dir / "native_premix_unnormalized.wav"
        fc_pre = (
            f"[0:a]highpass=f=55[nat];"
            f"anoisesrc=d={max(1.0, total_dur):.2f}:c=pink:r={sr}:a=0.0025,lowpass=f=520,highpass=f=60[rt];"
            f"[nat][rt]amix=inputs=2:duration=first:weights='1 0.06',afade=t=in:st=0:d=0.12,afade=t=out:st={f_end}:d=0.35[prea]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-threads", "2", "-i", str(raw_stitched),
                "-filter_complex", fc_pre, "-map", "[prea]",
                "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(premix_wav),
            ],
            check=True, capture_output=True,
        )

        p1 = subprocess.run(
            [
                "ffmpeg", "-i", str(premix_wav),
                "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, check=False,
        )
        m_json = _re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p1.stderr or "")
        ln_filter = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11"
        if m_json:
            try:
                stats = _json.loads(m_json.group(0))
                in_i = float(stats.get("input_i", -24.0))
                in_tp = float(stats.get("input_tp", -2.0))
                in_lra = float(stats.get("input_lra", 7.0))
                in_th = float(stats.get("input_thresh", -34.0))
                t_off = float(stats.get("target_offset", 0.0))
                if -70.0 < in_i < 0.0:
                    ln_filter = (
                        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:"
                        f"measured_I={in_i:.2f}:measured_TP={in_tp:.2f}:measured_LRA={in_lra:.2f}:"
                        f"measured_thresh={in_th:.2f}:offset={t_off:.2f}:linear=true"
                    )
            except Exception:
                pass

        subprocess.run(
            [
                "ffmpeg", "-y", "-threads", "2", "-i", str(premix_wav),
                "-af", ln_filter,
                "-ar", str(sr), "-ac", str(ch), "-c:a", "pcm_s16le", str(dest),
            ],
            check=True, capture_output=True,
        )
        info = inspect_audio_file(dest)
        return {
            "audio_path": str(dest),
            "duration_seconds": float(info["duration_seconds"]),
            "sample_rate": int(info["sample_rate"]),
            "native_clip_audio_preserved": True,
            "active_native_segments": active_native_count,
            "total_segments": len(segment_clip_paths),
            "dialogue_sync_mode": "veo_native_48khz_synced",
        }



