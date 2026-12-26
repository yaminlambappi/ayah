"""Authentic Quranic recitation acquisition, ffprobe inspection, and audio-first timeline alignment."""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from ayah.config import Settings, get_settings
from ayah.contracts import VerseTimingSegment
from ayah.knowledge.quran import ALQURAN_CLOUD_BASE
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    RecitationRecordingRecord,
    RecitationTimingRecord,
    ReciterRecord,
    SourceProvenanceRecord,
)

logger = logging.getLogger("ayah.knowledge.recitation")

RECITER_CATALOG: dict[str, dict[str, str]] = {
    "ar.alafasy": {
        "name_english": "Sheikh Mishary Rashid Alafasy",
        "name_arabic": "مشاري راشد العفاسي",
        "style": "Murattal (Clear & Contemplative)",
        "source_provider": "islamic.network / everyayah",
        "display_label": "Sheikh Mishary Rashid Alafasy — Murattal (مشاري راشد العفاسي)",
    },
    "ar.abdulbasitmurattal": {
        "name_english": "Sheikh AbdulBaset AbdulSamad (Murattal)",
        "name_arabic": "عبد الباسط عبد الصمد",
        "style": "Murattal (Classic Reverent)",
        "source_provider": "islamic.network",
        "display_label": "Sheikh AbdulBaset AbdulSamad — Murattal (عبد الباسط عبد الصمد)",
    },
    "ar.husary": {
        "name_english": "Sheikh Mahmoud Khalil Al-Husary",
        "name_arabic": "محمود خليل الحصري",
        "style": "Murattal (Measured Tajweed)",
        "source_provider": "islamic.network",
        "display_label": "Sheikh Mahmoud Khalil Al-Husary — Murattal (محمود خليل الحصري)",
    },
    "ar.minshawi": {
        "name_english": "Sheikh Mohamed Siddiq Al-Minshawi",
        "name_arabic": "محمد صديق المنشاوي",
        "style": "Murattal (Deep Spiritual Tone)",
        "source_provider": "islamic.network",
        "display_label": "Sheikh Mohamed Siddiq Al-Minshawi — Murattal (محمد صديق المنشاوي)",
    },
}


def inspect_audio_file(audio_path: str | Path) -> dict[str, Any]:
    """Uses ffprobe to inspect audio duration, sample rate, channels, and codec."""
    p = Path(audio_path)
    if not p.exists() or p.stat().st_size == 0:
        raise FileNotFoundError(f"Audio file missing or empty: {p}")

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_name,sample_rate,channels",
        "-of",
        "json",
        str(p),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    s0 = streams[0] if streams else {}
    duration = float(fmt.get("duration", 0.0))
    if duration <= 0.0:
        raise ValueError(f"Audio file {p} reported invalid duration: {duration}")
    return {
        "duration_seconds": round(duration, 4),
        "sample_rate": int(s0.get("sample_rate", 44100)),
        "channels": int(s0.get("channels", 2)),
        "codec_name": str(s0.get("codec_name", "mp3")),
    }


class RecitationManager:
    """Acquires authentic human Quranic recitations and builds the master verse timeline."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def ensure_reciter_registered(self, reciter_id: str) -> None:
        meta = RECITER_CATALOG.get(
            reciter_id,
            {
                "name_english": reciter_id,
                "name_arabic": "",
                "style": "Murattal",
                "source_provider": "islamic.network",
            },
        )
        with session_scope(self.settings) as session:
            stmt = select(ReciterRecord).where(ReciterRecord.identifier == reciter_id)
            rec = session.execute(stmt).scalar_one_or_none()
            if rec is None:
                session.add(
                    ReciterRecord(
                        identifier=reciter_id,
                        name_english=meta["name_english"],
                        name_arabic=meta["name_arabic"],
                        style=meta["style"],
                        source_provider=meta["source_provider"],
                    )
                )

    def acquire_recitation_for_range(
        self,
        surah_number: int,
        ayah_start: int,
        ayah_end: int,
        *,
        reciter_id: str | None = None,
        arabic_texts: dict[int, str] | None = None,
        translations: dict[int, dict[str, str]] | None = None,
        tafsirs: dict[int, str] | None = None,
        production_id: str | None = None,
        inter_ayah_pause_seconds: float = 0.25,
    ) -> list[VerseTimingSegment]:
        """Downloads authentic verse recordings, inspects durations via ffprobe, and builds master timeline."""
        reciter = reciter_id or self.settings.DEFAULT_RECITER or "ar.alafasy"
        self.ensure_reciter_registered(reciter)

        recitation_dir = self.settings.data_dir / "recitations" / reciter / f"surah_{surah_number:03d}"
        recitation_dir.mkdir(parents=True, exist_ok=True)

        url = f"{ALQURAN_CLOUD_BASE}/surah/{surah_number}/{reciter}"
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()["data"]
            ayahs_data = {int(a["numberInSurah"]): a for a in data.get("ayahs", [])}

            segments: list[VerseTimingSegment] = []
            cursor_sec = 0.0

            for ayah_num in range(ayah_start, ayah_end + 1):
                if ayah_num not in ayahs_data:
                    raise ValueError(f"Recitation metadata missing for {surah_number}:{ayah_num}")
                a_meta = ayahs_data[ayah_num]
                audio_url = a_meta.get("audio")
                if not audio_url:
                    raise ValueError(f"Missing audio URL for {surah_number}:{ayah_num}")

                local_mp3 = recitation_dir / f"ayah_{ayah_num:03d}.mp3"
                if not local_mp3.exists() or local_mp3.stat().st_size == 0:
                    audio_resp = client.get(audio_url)
                    audio_resp.raise_for_status()
                    local_mp3.write_bytes(audio_resp.content)

                info = inspect_audio_file(local_mp3)
                dur = float(info["duration_seconds"])
                sha256 = hashlib.sha256(local_mp3.read_bytes()).hexdigest()

                start_t = round(cursor_sec, 4)
                end_t = round(start_t + dur, 4)
                cursor_sec = round(end_t + inter_ayah_pause_seconds, 4)

                with session_scope(self.settings) as session:
                    stmt = select(RecitationRecordingRecord).where(
                        RecitationRecordingRecord.surah_number == surah_number,
                        RecitationRecordingRecord.ayah_number == ayah_num,
                        RecitationRecordingRecord.reciter_identifier == reciter,
                    )
                    rec_row = session.execute(stmt).scalar_one_or_none()
                    if rec_row is None:
                        session.add(
                            RecitationRecordingRecord(
                                surah_number=surah_number,
                                ayah_number=ayah_num,
                                number_in_quran=int(a_meta["number"]),
                                reciter_identifier=reciter,
                                source_url=audio_url,
                                local_audio_path=str(local_mp3),
                                duration_seconds=dur,
                                sample_rate=int(info["sample_rate"]),
                                sha256_hash=sha256,
                                verified=True,
                            )
                        )
                    session.add(
                        RecitationTimingRecord(
                            production_id=production_id,
                            surah_number=surah_number,
                            ayah_number=ayah_num,
                            reciter_identifier=reciter,
                            start_time_seconds=start_t,
                            end_time_seconds=end_t,
                            duration_seconds=dur,
                            boundary_confidence=1.0,
                            requires_review=False,
                        )
                    )

                ar_txt = (arabic_texts or {}).get(ayah_num) or str(a_meta.get("text", "")).strip()
                tr_map = (translations or {}).get(ayah_num, {})
                tf_txt = (tafsirs or {}).get(ayah_num, "")

                segments.append(
                    VerseTimingSegment(
                        surah_number=surah_number,
                        ayah_number=ayah_num,
                        number_in_quran=int(a_meta["number"]),
                        arabic_text=ar_txt,
                        english_translation=tr_map.get("en", ""),
                        bengali_translation=tr_map.get("bn", ""),
                        tafsir_summary=tf_txt,
                        audio_path=str(local_mp3),
                        audio_duration_seconds=dur,
                        start_time_seconds=start_t,
                        end_time_seconds=end_t,
                        leading_pause_seconds=0.0,
                        trailing_pause_seconds=inter_ayah_pause_seconds,
                    )
                )

        return segments

