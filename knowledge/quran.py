"""Authoritative 114-Surah Quranic Arabic text ingestion, immutability, and verification."""

from __future__ import annotations

import hashlib
import logging
import unicodedata
from typing import Any

import httpx
from sqlalchemy import func, select

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    ContentVerificationRecord,
    QuranAyahRecord,
    QuranSurahRecord,
    SourceProvenanceRecord,
)

logger = logging.getLogger("ayah.knowledge.quran")

ALQURAN_CLOUD_BASE = "https://api.alquran.cloud/v1"


def compute_text_sha256(text: str) -> str:
    """Computes SHA-256 over canonical NFC-normalized sacred text without altering diacritics."""
    normalized = unicodedata.normalize("NFC", text.strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class QuranKnowledgeManager:
    """Manages verified 114-Surah index, immutable Uthmani Arabic verses, and integrity verification."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def sync_all_surah_metadata(self) -> int:
        """Fetches and persists metadata for all 114 Surahs of the Quran."""
        url = f"{ALQURAN_CLOUD_BASE}/surah"
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            payload = resp.json()

        surahs_data = payload.get("data", [])
        if len(surahs_data) != 114:
            raise ValueError(f"Expected 114 Surahs from authoritative index, got {len(surahs_data)}.")

        digest = hashlib.sha256(resp.content).hexdigest()
        with session_scope(self.settings) as session:
            for item in surahs_data:
                num = int(item["number"])
                rec = session.get(QuranSurahRecord, num)
                if rec is None:
                    rec = QuranSurahRecord(
                        surah_number=num,
                        name_arabic=item["name"],
                        name_english=item["englishName"],
                        name_translation=item["englishNameTranslation"],
                        revelation_type=item["revelationType"],
                        ayah_count=int(item["numberOfAyahs"]),
                        verified=True,
                    )
                    session.add(rec)
                else:
                    rec.name_arabic = item["name"]
                    rec.name_english = item["englishName"]
                    rec.name_translation = item["englishNameTranslation"]
                    rec.revelation_type = item["revelationType"]
                    rec.ayah_count = int(item["numberOfAyahs"])

            session.add(
                SourceProvenanceRecord(
                    dataset_type="quran_surah_index",
                    source_identifier=self.settings.QURAN_TEXT_SOURCE,
                    source_url=url,
                    dataset_version="v1.0-tanzil-uthmani",
                    sha256_digest=digest,
                    record_count=len(surahs_data),
                )
            )
        return len(surahs_data)

    def list_all_surahs(self) -> list[dict[str, Any]]:
        """Returns all 114 Surahs ordered by number, syncing from authoritative index if needed."""
        with session_scope(self.settings) as session:
            stmt = select(QuranSurahRecord).order_by(QuranSurahRecord.surah_number.asc())
            rows = list(session.execute(stmt).scalars().all())
            if len(rows) < 114:
                pass
            else:
                return [
                    {
                        "surah_number": r.surah_number,
                        "name_english": r.name_english,
                        "name_arabic": r.name_arabic,
                        "name_translation": r.name_translation,
                        "revelation_type": r.revelation_type,
                        "ayah_count": r.ayah_count,
                        "display_label": (
                            f"{r.surah_number:03d} — {r.name_english} ({r.name_arabic}) · "
                            f"{r.name_translation} [{r.ayah_count} Ayahs · {r.revelation_type}]"
                        ),
                    }
                    for r in rows
                ]

        self.sync_all_surah_metadata()
        with session_scope(self.settings) as session:
            stmt = select(QuranSurahRecord).order_by(QuranSurahRecord.surah_number.asc())
            rows = list(session.execute(stmt).scalars().all())
            return [
                {
                    "surah_number": r.surah_number,
                    "name_english": r.name_english,
                    "name_arabic": r.name_arabic,
                    "name_translation": r.name_translation,
                    "revelation_type": r.revelation_type,
                    "ayah_count": r.ayah_count,
                    "display_label": (
                        f"{r.surah_number:03d} — {r.name_english} ({r.name_arabic}) · "
                        f"{r.name_translation} [{r.ayah_count} Ayahs · {r.revelation_type}]"
                    ),
                }
                for r in rows
            ]

    def get_surah_metadata(self, surah_number: int) -> dict[str, Any]:
        """Returns authoritative metadata and exact verse count for a Surah (1..114)."""
        if not (1 <= int(surah_number) <= 114):
            raise ValueError(f"Surah number must be between 1 and 114 (got {surah_number}).")
        all_surahs = {s["surah_number"]: s for s in self.list_all_surahs()}
        return all_surahs[int(surah_number)]

    def sync_surah_text(self, surah_number: int) -> dict[str, Any]:
        """Fetches and persists verified Uthmani Arabic text for a Surah."""
        if not (1 <= surah_number <= 114):
            raise ValueError(f"Surah number must be between 1 and 114 (got {surah_number}).")

        url = f"{ALQURAN_CLOUD_BASE}/surah/{surah_number}/quran-uthmani"
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()["data"]

        ayahs = data.get("ayahs", [])
        expected_count = int(data.get("numberOfAyahs", len(ayahs)))
        if len(ayahs) != expected_count:
            raise ValueError(
                f"Surah {surah_number} ayah count mismatch: expected {expected_count}, got {len(ayahs)}"
            )

        concat_hashes: list[str] = []
        with session_scope(self.settings) as session:
            surah_rec = session.get(QuranSurahRecord, surah_number)
            if surah_rec is None:
                surah_rec = QuranSurahRecord(
                    surah_number=surah_number,
                    name_arabic=data["name"],
                    name_english=data["englishName"],
                    name_translation=data["englishNameTranslation"],
                    revelation_type=data["revelationType"],
                    ayah_count=expected_count,
                    verified=True,
                )
                session.add(surah_rec)
                session.flush()

            for idx, a in enumerate(ayahs, start=1):
                num_in_surah = int(a["numberInSurah"])
                if num_in_surah != idx:
                    raise ValueError(
                        f"Verse ordering violation in Surah {surah_number}: expected {idx}, got {num_in_surah}"
                    )
                text_uth = unicodedata.normalize("NFC", a["text"].strip())
                h = compute_text_sha256(text_uth)
                concat_hashes.append(h)

                stmt = select(QuranAyahRecord).where(
                    QuranAyahRecord.surah_number == surah_number,
                    QuranAyahRecord.ayah_number == num_in_surah,
                )
                existing = session.execute(stmt).scalar_one_or_none()
                if existing is None:
                    existing = QuranAyahRecord(
                        surah_number=surah_number,
                        ayah_number=num_in_surah,
                        number_in_quran=int(a["number"]),
                        text_uthmani=text_uth,
                        juz=int(a.get("juz", 1)),
                        page=int(a.get("page", 1)),
                        hizb_quarter=int(a.get("hizbQuarter", 1)),
                        sajda=bool(a.get("sajda", False)),
                        text_hash_sha256=h,
                        source_edition="quran-uthmani",
                    )
                    session.add(existing)
                else:
                    if existing.text_hash_sha256 != h:
                        raise ValueError(
                            f"Immutable Quran text hash mismatch on {surah_number}:{num_in_surah}"
                        )

            surah_hash = hashlib.sha256(":".join(concat_hashes).encode("utf-8")).hexdigest()
            surah_rec.text_hash_sha256 = surah_hash
            surah_rec.verified = True

            session.add(
                SourceProvenanceRecord(
                    dataset_type="quran_uthmani_text",
                    source_identifier=f"surah_{surah_number}_quran_uthmani",
                    source_url=url,
                    dataset_version="v1.0-tanzil-uthmani",
                    sha256_digest=surah_hash,
                    record_count=len(ayahs),
                )
            )
        return {
            "surah_number": surah_number,
            "name_english": data["englishName"],
            "ayah_count": len(ayahs),
            "sha256": surah_hash,
        }

    def verify_surah_integrity(
        self, surah_number: int, production_id: str | None = None
    ) -> dict[str, Any]:
        """Verifies exact verse count, consecutive ordering, and SHA-256 immutability."""
        with session_scope(self.settings) as session:
            surah = session.get(QuranSurahRecord, surah_number)
            if surah is None:
                return {"passed": False, "error": f"Surah {surah_number} not synced."}

            stmt = (
                select(QuranAyahRecord)
                .where(QuranAyahRecord.surah_number == surah_number)
                .order_by(QuranAyahRecord.ayah_number.asc())
            )
            ayahs = list(session.execute(stmt).scalars().all())
            if not ayahs:
                return {"passed": False, "error": f"Surah {surah_number} has 0 synced ayahs."}

            issues: list[str] = []
            if len(ayahs) != surah.ayah_count:
                issues.append(f"Expected {surah.ayah_count} ayahs, found {len(ayahs)}.")

            hashes: list[str] = []
            for idx, a in enumerate(ayahs, start=1):
                if a.ayah_number != idx:
                    issues.append(f"Ayah ordering gap at index {idx}: found {a.ayah_number}.")
                actual_h = compute_text_sha256(a.text_uthmani)
                if actual_h != a.text_hash_sha256:
                    issues.append(f"Hash mismatch on Ayah {surah_number}:{a.ayah_number}.")
                hashes.append(actual_h)

            computed_surah_hash = hashlib.sha256(":".join(hashes).encode("utf-8")).hexdigest()
            if surah.text_hash_sha256 and computed_surah_hash != surah.text_hash_sha256:
                issues.append("Surah-level SHA-256 digest mismatch.")

            passed = len(issues) == 0
            session.add(
                ContentVerificationRecord(
                    production_id=production_id,
                    surah_number=surah_number,
                    verification_type="quran_text_integrity",
                    passed=passed,
                    details_json={
                        "ayah_count": len(ayahs),
                        "sha256": computed_surah_hash,
                        "issues": issues,
                    },
                )
            )
            return {
                "passed": passed,
                "surah_number": surah_number,
                "name_english": surah.name_english,
                "name_arabic": surah.name_arabic,
                "ayah_count": len(ayahs),
                "sha256": computed_surah_hash,
                "issues": issues,
            }

    def get_verified_ayahs(
        self,
        surah_number: int,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
    ) -> tuple[QuranSurahRecord, list[QuranAyahRecord]]:
        with session_scope(self.settings) as session:
            surah = session.get(QuranSurahRecord, surah_number)
            stmt = select(QuranAyahRecord).where(QuranAyahRecord.surah_number == surah_number)
            count = len(list(session.execute(stmt).scalars().all()))

        if surah is None or count == 0:
            self.sync_surah_text(surah_number)

        ver = self.verify_surah_integrity(surah_number)
        if not ver["passed"]:
            raise ValueError(
                f"Quran integrity check failed for Surah {surah_number}: {ver.get('issues') or ver.get('error')}"
            )

        with session_scope(self.settings) as session:
            surah_rec = session.get(QuranSurahRecord, surah_number)
            if surah_rec is None:
                raise ValueError(f"Surah {surah_number} missing after sync.")
            start_n = ayah_start or 1
            end_n = ayah_end or surah_rec.ayah_count
            if start_n < 1 or end_n > surah_rec.ayah_count or start_n > end_n:
                raise ValueError(
                    f"Invalid Ayah range {start_n}..{end_n} for Surah {surah_number} (1..{surah_rec.ayah_count})."
                )
            stmt_r = (
                select(QuranAyahRecord)
                .where(
                    QuranAyahRecord.surah_number == surah_number,
                    QuranAyahRecord.ayah_number >= start_n,
                    QuranAyahRecord.ayah_number <= end_n,
                )
                .order_by(QuranAyahRecord.ayah_number.asc())
            )
            rows = list(session.execute(stmt_r).scalars().all())
            return surah_rec, rows

    def verify_all_synced_surahs(self) -> dict[str, Any]:
        with session_scope(self.settings) as session:
            surahs = list(
                session.execute(
                    select(QuranSurahRecord).order_by(QuranSurahRecord.surah_number.asc())
                ).scalars().all()
            )
            synced_surah_nums = list(
                session.execute(
                    select(QuranAyahRecord.surah_number).distinct()
                ).scalars().all()
            )

        verified_results = [
            self.verify_surah_integrity(int(s_num)) for s_num in sorted(synced_surah_nums)
        ]
        all_passed = len(surahs) == 114 and all(r["passed"] for r in verified_results)
        return {
            "passed": all_passed,
            "surah_index_count": len(surahs),
            "synced_surah_count": len(verified_results),
            "results": verified_results,
        }


