"""Deterministic Arabic (Uthmani RTL), English, and Bengali subtitle rendering via libass (.ass & .srt)."""

from __future__ import annotations

import logging
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import VerseTimingSegment
from ayah.knowledge.quran import compute_text_sha256

logger = logging.getLogger("ayah.production.subtitles")


def format_ass_timestamp(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_sec = total_cs // 100
    s = total_sec % 60
    total_min = total_sec // 60
    m = total_min % 60
    h = total_min // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_sec = total_ms // 1000
    s = total_sec % 60
    total_min = total_sec // 60
    m = total_min % 60
    h = total_min // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def escape_ass_text(text: str) -> str:
    clean = unicodedata.normalize("NFC", text.replace("\ufeff", "").strip())
    return clean.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


class SubtitleEngine:
    """Generates and validates deterministic Arabic, English, and Bengali ASS & SRT subtitle files."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def generate_quran_subtitles(
        self,
        *,
        verse_segments: list[VerseTimingSegment],
        output_ass_path: str | Path,
        output_srt_path: str | Path,
        languages: list[str] | None = None,
        play_res_x: int = 1920,
        play_res_y: int = 1080,
        authoritative_arabic_hashes: dict[int, str] | None = None,
    ) -> dict[str, Any]:
        """Generates .ass (libass shaped) and .srt subtitle tracks from verified source strings."""
        langs = languages or self.settings.subtitle_language_list
        ass_dest = Path(output_ass_path)
        srt_dest = Path(output_srt_path)
        ass_dest.parent.mkdir(parents=True, exist_ok=True)
        srt_dest.parent.mkdir(parents=True, exist_ok=True)

        if authoritative_arabic_hashes:
            for seg in verse_segments:
                expected_h = authoritative_arabic_hashes.get(seg.ayah_number)
                if expected_h:
                    actual_h = compute_text_sha256(seg.arabic_text)
                    if actual_h != expected_h:
                        raise ValueError(
                            f"Subtitle integrity check failed on Ayah {seg.surah_number}:{seg.ayah_number}: "
                            f"hash {actual_h} != authoritative {expected_h}"
                        )

        ar_size = max(36, int(play_res_y * 0.046))
        en_size = max(24, int(play_res_y * 0.028))
        bn_size = max(24, int(play_res_y * 0.028))
        margin_h = max(60, int(play_res_x * 0.06))
        margin_v_ar = max(145, int(play_res_y * 0.145))
        margin_v_en = max(85, int(play_res_y * 0.085))
        margin_v_bn = max(35, int(play_res_y * 0.035))

        ass_lines = [
            "[Script Info]",
            "Title: Ayah Studio Verified Quranic Subtitles",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            f"PlayResX: {play_res_x}",
            f"PlayResY: {play_res_y}",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: QuranArabic,KacstQurn,{ar_size},&H00D4F7FF,&H000000FF,&H00101820,&H90000000,"
            f"0,0,0,0,100,100,0,0,1,2.6,1.5,2,{margin_h},{margin_h},{margin_v_ar},1",
            f"Style: TranslationEN,DejaVu Sans,{en_size},&H00FFFFFF,&H000000FF,&H00101820,&H90000000,"
            f"0,0,0,0,100,100,0,0,1,2.0,1.2,2,{margin_h},{margin_h},{margin_v_en},1",
            f"Style: TranslationBN,Lohit Bengali,{bn_size},&H00E8F8F5,&H000000FF,&H00101820,&H90000000,"
            f"0,0,0,0,100,100,0,0,1,2.0,1.2,2,{margin_h},{margin_h},{margin_v_bn},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]

        srt_blocks: list[str] = []
        for idx, seg in enumerate(verse_segments, start=1):
            st_ass = format_ass_timestamp(seg.start_time_seconds)
            et_ass = format_ass_timestamp(seg.end_time_seconds)
            st_srt = format_srt_timestamp(seg.start_time_seconds)
            et_srt = format_srt_timestamp(seg.end_time_seconds)

            srt_text_lines: list[str] = []
            if "ar" in langs and seg.arabic_text:
                ar_escaped = escape_ass_text(seg.arabic_text)
                ass_lines.append(
                    f"Dialogue: 2,{st_ass},{et_ass},QuranArabic,,0,0,0,,\u202b{ar_escaped} \ufd3f{seg.ayah_number}\ufd3e\u202c"
                )
                srt_text_lines.append(f"\u202b{seg.arabic_text} ({seg.ayah_number})\u202c")

            if "en" in langs and seg.english_translation:
                en_escaped = escape_ass_text(seg.english_translation)
                ass_lines.append(
                    f"Dialogue: 1,{st_ass},{et_ass},TranslationEN,,0,0,0,,{en_escaped} [{seg.surah_number}:{seg.ayah_number}]"
                )
                srt_text_lines.append(
                    f"{seg.english_translation} [{seg.surah_number}:{seg.ayah_number}]"
                )

            if "bn" in langs and seg.bengali_translation:
                bn_escaped = escape_ass_text(seg.bengali_translation)
                ass_lines.append(
                    f"Dialogue: 1,{st_ass},{et_ass},TranslationBN,,0,0,0,,{bn_escaped}"
                )
                srt_text_lines.append(seg.bengali_translation)

            if srt_text_lines:
                srt_blocks.append(
                    f"{idx}\n{st_srt} --> {et_srt}\n" + "\n".join(srt_text_lines)
                )

        ass_dest.write_text("\n".join(ass_lines) + "\n", encoding="utf-8")
        srt_dest.write_text("\n\n".join(srt_blocks) + "\n", encoding="utf-8")

        # Also write dedicated subtitles/arabic.ass, subtitles/english.srt, subtitles/bengali.srt
        subs_dir = ass_dest.parent / "subtitles"
        subs_dir.mkdir(parents=True, exist_ok=True)
        ar_only_ass = [
            line
            for line in ass_lines
            if not line.startswith("Dialogue:") or ",QuranArabic," in line
        ]
        (subs_dir / "arabic.ass").write_text("\n".join(ar_only_ass) + "\n", encoding="utf-8")

        en_blocks: list[str] = []
        bn_blocks: list[str] = []
        for idx, seg in enumerate(verse_segments, start=1):
            st_s = format_srt_timestamp(seg.start_time_seconds)
            et_s = format_srt_timestamp(seg.end_time_seconds)
            if seg.english_translation:
                en_blocks.append(
                    f"{idx}\n{st_s} --> {et_s}\n{seg.english_translation} [{seg.surah_number}:{seg.ayah_number}]"
                )
            if seg.bengali_translation:
                bn_blocks.append(f"{idx}\n{st_s} --> {et_s}\n{seg.bengali_translation}")

        (subs_dir / "english.srt").write_text("\n\n".join(en_blocks) + "\n", encoding="utf-8")
        (subs_dir / "bengali.srt").write_text("\n\n".join(bn_blocks) + "\n", encoding="utf-8")

        return {
            "ass_path": str(ass_dest),
            "srt_path": str(srt_dest),
            "arabic_ass_path": str(subs_dir / "arabic.ass"),
            "english_srt_path": str(subs_dir / "english.srt"),
            "bengali_srt_path": str(subs_dir / "bengali.srt"),
            "event_count": len(verse_segments),
            "languages": langs,
        }

