"""Recognized Tafsir ingestion and retrieval for contextual Quranic reflection."""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx
from sqlalchemy import select

from ayah.config import Settings, get_settings
from ayah.knowledge.quran import compute_text_sha256
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    SourceProvenanceRecord,
    TafsirReferenceRecord,
    TafsirSourceRecord,
)

logger = logging.getLogger("ayah.knowledge.tafsir")

QURAN_COM_API_V4 = "https://api.quran.com/api/v4"

TAFSIR_CATALOG: dict[str, dict[str, Any]] = {
    "ibn_kathir_en_169": {
        "api_id": 169,
        "name": "Tafsir Ibn Kathir (Abridged)",
        "author": "Hafiz Ibn Kathir",
        "language": "en",
    },
    "ar_muyassar_16": {
        "api_id": 16,
        "name": "Al-Tafsir Al-Muyassar",
        "author": "King Fahd Glorious Quran Printing Complex",
        "language": "ar",
    },
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def strip_html_tags(raw: str) -> str:
    cleaned = _HTML_TAG_RE.sub(" ", raw or "")
    return " ".join(cleaned.split())


class TafsirManager:
    """Ingests and retrieves recognized Tafsir commentary with explicit source attribution."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def sync_surah_tafsir(
        self, surah_number: int, sources: list[str] | None = None
    ) -> dict[str, int]:
        target_sources = sources or self.settings.tafsir_sources_list
        counts: dict[str, int] = {}

        for src_id in target_sources:
            meta = TAFSIR_CATALOG.get(src_id)
            if not meta:
                continue
            api_id = meta["api_id"]
            url = f"{QURAN_COM_API_V4}/tafsirs/{api_id}/by_chapter/{surah_number}?per_page=300"
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url)
                resp.raise_for_status()
                payload = resp.json()

            tafsirs = payload.get("tafsirs", [])
            with session_scope(self.settings) as session:
                stmt_s = select(TafsirSourceRecord).where(TafsirSourceRecord.identifier == src_id)
                src_rec = session.execute(stmt_s).scalar_one_or_none()
                if src_rec is None:
                    src_rec = TafsirSourceRecord(
                        identifier=src_id,
                        name=meta["name"],
                        author=meta["author"],
                        language=meta["language"],
                        source_url=url,
                    )
                    session.add(src_rec)
                    session.flush()

                for item in tafsirs:
                    verse_key = item.get("verse_key", "")
                    if ":" in verse_key:
                        ayah_num = int(verse_key.split(":")[1])
                    else:
                        ayah_num = int(item.get("verse_number", 1))
                    text_clean = strip_html_tags(item.get("text", ""))
                    if not text_clean:
                        continue
                    stmt_ref = select(TafsirReferenceRecord).where(
                        TafsirReferenceRecord.surah_number == surah_number,
                        TafsirReferenceRecord.ayah_number == ayah_num,
                        TafsirReferenceRecord.tafsir_identifier == src_id,
                    )
                    existing = session.execute(stmt_ref).scalar_one_or_none()
                    if existing is None:
                        session.add(
                            TafsirReferenceRecord(
                                surah_number=surah_number,
                                ayah_number=ayah_num,
                                tafsir_identifier=src_id,
                                language=meta["language"],
                                tafsir_text=text_clean,
                            )
                        )
                    else:
                        existing.tafsir_text = text_clean

                session.add(
                    SourceProvenanceRecord(
                        dataset_type="quran_tafsir",
                        source_identifier=f"surah_{surah_number}_{src_id}",
                        source_url=url,
                        dataset_version="v4",
                        sha256_digest=compute_text_sha256(resp.text),
                        record_count=len(tafsirs),
                    )
                )
            counts[src_id] = len(tafsirs)
        return counts

    def get_tafsir_for_range(
        self, surah_number: int, ayah_start: int, ayah_end: int
    ) -> dict[str | int, str]:
        result: dict[int, str] = {}
        with session_scope(self.settings) as session:
            stmt = select(TafsirReferenceRecord).where(
                TafsirReferenceRecord.surah_number == surah_number,
                TafsirReferenceRecord.ayah_number >= ayah_start,
                TafsirReferenceRecord.ayah_number <= ayah_end,
            )
            for row in session.execute(stmt).scalars().all():
                if row.language == "en" or row.ayah_number not in result:
                    result[row.ayah_number] = row.tafsir_text[:800]

        missing = [n for n in range(ayah_start, ayah_end + 1) if n not in result]
        if missing and len(missing) <= 20:
            try:
                with httpx.Client(timeout=20.0) as client:
                    for ayah_num in missing:
                        url = f"{QURAN_COM_API_V4}/tafsirs/169/by_ayah/{surah_number}:{ayah_num}"
                        resp = client.get(url)
                        if resp.status_code == 200:
                            t_obj = resp.json().get("tafsir", {})
                            txt_clean = strip_html_tags(t_obj.get("text", ""))
                            if txt_clean:
                                result[ayah_num] = txt_clean[:800]
                                with session_scope(self.settings) as session:
                                    stmt_r = select(TafsirReferenceRecord).where(
                                        TafsirReferenceRecord.surah_number == surah_number,
                                        TafsirReferenceRecord.ayah_number == ayah_num,
                                        TafsirReferenceRecord.tafsir_identifier == "ibn_kathir_en_169",
                                    )
                                    if session.execute(stmt_r).scalar_one_or_none() is None:
                                        session.add(
                                            TafsirReferenceRecord(
                                                surah_number=surah_number,
                                                ayah_number=ayah_num,
                                                tafsir_identifier="ibn_kathir_en_169",
                                                language="en",
                                                tafsir_text=txt_clean,
                                            )
                                        )
            except Exception as exc:
                logger.warning("On-demand verse tafsir fetch note: %s", exc)

        return result
