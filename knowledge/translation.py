"""Quran translation ingestion and retrieval for English, Bengali, and configured editions."""

from __future__ import annotations

import logging
import unicodedata
from typing import Any

import httpx
from sqlalchemy import select

from ayah.config import Settings, get_settings
from ayah.knowledge.quran import ALQURAN_CLOUD_BASE, compute_text_sha256
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    AyahTranslationRecord,
    SourceProvenanceRecord,
    TranslationEditionRecord,
)

logger = logging.getLogger("ayah.knowledge.translation")

EDITION_METADATA: dict[str, dict[str, str]] = {
    "en.sahih": {
        "language": "en",
        "name": "Saheeh International",
        "translator": "Saheeh International",
    },
    "bn.bengali": {
        "language": "bn",
        "name": "Muhiuddin Khan",
        "translator": "Muhiuddin Khan",
    },
}


class TranslationManager:
    """Downloads, verifies, and retrieves authoritative English and Bengali Quran translations."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def sync_surah_translations(
        self, surah_number: int, editions: list[str] | None = None
    ) -> dict[str, int]:
        target_editions = editions or self.settings.translation_editions_list
        counts: dict[str, int] = {}

        for edition in target_editions:
            url = f"{ALQURAN_CLOUD_BASE}/surah/{surah_number}/{edition}"
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()["data"]

            ayahs = data.get("ayahs", [])
            meta = EDITION_METADATA.get(
                edition,
                {
                    "language": edition.split(".")[0],
                    "name": data.get("edition", {}).get("englishName", edition),
                    "translator": data.get("edition", {}).get("name", edition),
                },
            )
            with session_scope(self.settings) as session:
                stmt_ed = select(TranslationEditionRecord).where(
                    TranslationEditionRecord.identifier == edition
                )
                ed_rec = session.execute(stmt_ed).scalar_one_or_none()
                if ed_rec is None:
                    ed_rec = TranslationEditionRecord(
                        identifier=edition,
                        language=meta["language"],
                        name=meta["name"],
                        translator=meta["translator"],
                        source_provider="alquran.cloud",
                    )
                    session.add(ed_rec)
                    session.flush()

                for a in ayahs:
                    ayah_num = int(a["numberInSurah"])
                    txt = unicodedata.normalize("NFC", a["text"].strip())
                    h = compute_text_sha256(txt)
                    stmt_t = select(AyahTranslationRecord).where(
                        AyahTranslationRecord.surah_number == surah_number,
                        AyahTranslationRecord.ayah_number == ayah_num,
                        AyahTranslationRecord.edition_identifier == edition,
                    )
                    existing = session.execute(stmt_t).scalar_one_or_none()
                    if existing is None:
                        session.add(
                            AyahTranslationRecord(
                                surah_number=surah_number,
                                ayah_number=ayah_num,
                                edition_identifier=edition,
                                language=meta["language"],
                                translation_text=txt,
                                text_hash_sha256=h,
                            )
                        )
                    else:
                        existing.translation_text = txt
                        existing.text_hash_sha256 = h

                session.add(
                    SourceProvenanceRecord(
                        dataset_type="quran_translation",
                        source_identifier=f"surah_{surah_number}_{edition}",
                        source_url=url,
                        dataset_version="v1.0",
                        sha256_digest=compute_text_sha256(resp.text),
                        record_count=len(ayahs),
                    )
                )
            counts[edition] = len(ayahs)
        return counts

    def get_translations_for_range(
        self,
        surah_number: int,
        ayah_start: int,
        ayah_end: int,
    ) -> dict[int, dict[str, str]]:
        """Returns {ayah_number: {'en': ..., 'bn': ...}} for the specified verse range."""
        result: dict[int, dict[str, str]] = {n: {} for n in range(ayah_start, ayah_end + 1)}
        with session_scope(self.settings) as session:
            stmt = select(AyahTranslationRecord).where(
                AyahTranslationRecord.surah_number == surah_number,
                AyahTranslationRecord.ayah_number >= ayah_start,
                AyahTranslationRecord.ayah_number <= ayah_end,
            )
            for row in session.execute(stmt).scalars().all():
                result.setdefault(row.ayah_number, {})[row.language] = row.translation_text
        return result
