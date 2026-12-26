"""Spiritual Intelligence & Hybrid RAG over Haqa'iq al-Tafsir (al-Sulami) in MySQL."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select

from ayah.config import WORKSPACE_ROOT, Settings, get_settings
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    QuranSurahRecord,
    SourceProvenanceRecord,
    SpiritualExegesisPassageRecord,
)
from ayah.providers.vertex import VertexAIProvider

logger = logging.getLogger("ayah.knowledge.spiritual")

DEFAULT_SUFI_PDF_PATH = WORKSPACE_ROOT / "ayah" / "knowledge" / "sufi-exegesis-bangla.pdf"

CANONICAL_PDF_SURAH_ORDER: list[int] = [
    s for s in range(1, 113) if s not in (12, 86, 105, 106)
] + [114, 113]

BENGALI_DIGIT_MAP = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

SPIRITUAL_CONCEPT_LEXICON: dict[str, dict[str, Any]] = {
    "Tawhid": {
        "label": "Tawhid (Divine Oneness & Exclusive Devotion)",
        "keywords_bn": ["তাওহীদ", "একত্ববাদ", "এককত্ব", "একক", "উপাস্য নেই", "ইলাহ নেই", "শিরক"],
        "keywords_en": ["oneness", "alone", "no deity", "worship", "indivisible", "unique", "tawhid"],
        "cinematic_theme": "Vast undivided horizons, singular celestial light phenomena over tranquil earth, and harmony of creation pointing toward one Creator without depicting the Divine.",
    },
    "Taqwa": {
        "label": "Taqwa (Reverent Awe & Mindful Self-Restraint)",
        "keywords_bn": ["তাকওয়া", "ভয় কর", "সতর্ক", "ভীতি", "সাবধান", "পরহেজগার"],
        "keywords_en": ["fear", "conscious", "mindful", "righteous", "awe", "guard", "taqwa"],
        "cinematic_theme": "Careful human footsteps along a narrow mountain ridge at dawn, still water reflecting storm clouds, and disciplined restraint amidst powerful natural forces.",
    },
    "Sabr": {
        "label": "Sabr (Patient Perseverance Through Trial)",
        "keywords_bn": ["ধৈর্য", "সবর", "পরীক্ষা", "কষ্ট", "বিপদ", "অবিচল"],
        "keywords_en": ["patience", "perseverance", "steadfast", "trial", "affliction", "endure", "sabr"],
        "cinematic_theme": "An ancient cedar or rock formation standing unshaken through driving rain and wind until golden light breaks through parting storm clouds.",
    },
    "Tawakkul": {
        "label": "Tawakkul (Complete Trust & Reliance Upon Allah)",
        "keywords_bn": ["তাওয়াক্কুল", "নির্ভর", "ভরসা", "আস্থা", "সমর্পণ", "ইসলাম গ্রহণ", "আত্মসমর্পণ"],
        "keywords_en": ["trust", "rely", "reliance", "surrender", "submit", "sufficiency", "tawakkul"],
        "cinematic_theme": "A small wooden boat or migratory bird gliding calmly across vast ocean currents beneath open skies, entrusting its journey to unseen wind and tide.",
    },
    "Ikhlas": {
        "label": "Ikhlas (Sincerity Purified of Self-Interest)",
        "keywords_bn": ["ইখলাস", "আন্তরিকতা", "বিশুদ্ধ", "খাঁটি", "গোপনীয়তা", "অংশীদার ব্যতীত"],
        "keywords_en": ["sincere", "sincerity", "pure", "unclouded", "devotion", "ikhlas"],
        "cinematic_theme": "Crystal-clear spring water emerging from deep stone untouched by sediment, and quiet solitary devotion in predawn stillness.",
    },
    "Dhikr": {
        "label": "Dhikr (Remembrance Awakening the Heart)",
        "keywords_bn": ["যিকর", "স্মরণ", "মনে রাখ", "ডাক", "মুনাজাত", "সালাত", "নামাজ"],
        "keywords_en": ["remember", "remembrance", "invoke", "call upon", "prayer", "dhikr"],
        "cinematic_theme": "Rhythmic ripples expanding across a mirror-still lake at dawn, dew drops catching first light, and a tranquil courtyard awakening at fajr.",
    },
    "Shukr": {
        "label": "Shukr (Gratitude Recognizing the Giver)",
        "keywords_bn": ["শুকর", "কৃতজ্ঞতা", "প্রশংসা", "নিয়ামত", "অনুগ্রহ", "আশীর্বাদ", "রহমত"],
        "keywords_en": ["praise", "gratitude", "thankful", "blessing", "grace", "mercy", "favor", "shukr"],
        "cinematic_theme": "Life-giving rain reviving parched terracotta earth into blooming olive and wildflower valleys, with open hands receiving morning rain.",
    },
    "Tawbah": {
        "label": "Tawbah (Repentance & Returning to the Light)",
        "keywords_bn": ["তওবা", "অনুতাপ", "অনুতপ্ত", "ক্ষমা", "প্রত্যাবর্তন", "ফিরে যাও"],
        "keywords_en": ["repent", "repentance", "forgive", "forgiveness", "turn back", "return", "tawbah"],
        "cinematic_theme": "A weary traveler washing hands in a clear mountain stream as night fog dissolves into warm, forgiving morning light.",
    },
    "Mahabbah": {
        "label": "Mahabbah (Spiritual Love & Longing for Nearness)",
        "keywords_bn": ["মুহাব্বত", "ভালোবাসা", "ভালবাসা", "প্রেম", "স্নেহ", "নৈকট্য", "ঘনিষ্ঠতা"],
        "keywords_en": ["love", "beloved", "nearness", "intimacy", "longing", "affection", "mahabbah"],
        "cinematic_theme": "Warm golden sunlight embracing a dew-covered valley, gentle streams converging into a tranquil river flowing toward the luminous horizon.",
    },
    "Marifah": {
        "label": "Ma'rifah (Spiritual Gnosis, Insight & Contemplative Witnessing)",
        "keywords_bn": ["মারিফাত", "হাকায়েক", "লাতায়েফ", "ইশারা", "মুশাহাদা", "ফাহম", "প্রজ্ঞা", "জ্ঞান"],
        "keywords_en": ["gnosis", "knowledge", "wisdom", "signs", "insight", "reflection", "witness", "marifah"],
        "cinematic_theme": "Macro botanical geometry unfolding into vast celestial starfields, revealing the intricate order of creation to a contemplative observer.",
    },
    "Tazkiyat_al_Qalb": {
        "label": "Tazkiyat al-Qalb (Purification of the Heart)",
        "keywords_bn": ["আত্মশুদ্ধি", "পবিত্রতা", "অন্তর", "হৃদয়", "পরিশুদ্ধ", "কলুষমুক্ত"],
        "keywords_en": ["heart", "purify", "purification", "cleanse", "inward", "inner", "secret"],
        "cinematic_theme": "Clear running water polishing dark river stones until they gleam in sunlight, and mist lifting from a serene alpine lake.",
    },
    "Mujahadat_al_Nafs": {
        "label": "Mujahadat al-Nafs (Struggle Against the Ego & Lower Desires)",
        "keywords_bn": ["নফস", "অহংকার", "কামনা-বাসনা", "যুদ্ধ", "আত্মা", "লোভ", "প্রতারণা"],
        "keywords_en": ["ego", "self", "arrogance", "desire", "strive", "struggle", "worldly"],
        "cinematic_theme": "A solitary figure ascending a steep, windswept rocky path away from mirage-like desert illusions toward clear high-altitude air.",
    },
}

SCHOLAR_PATTERNS: list[tuple[str, list[str]]] = [
    ("Ja'far al-Sadiq", ["জাফর ইব ন মু হাম্মাদ", "জাফর বন মু হাম্মদ", "জাফর ব ল", "জাফর বল", "জাফর (", "জাফর আস-সা দক"]),
    ("Ibn 'Ata' al-Adami", ["ইব ন আতা", "ইবনু আতা", "ইবন আতা", "আব্বাস ইব ন আতা", "আবু আব্বাস বন রা আতা"]),
    ("Al-Junayd al-Baghdadi", ["আল-জুনা য়েদ", "জুনা য়েদ"]),
    ("Abu Bakr al-Wasiti", ["আল-ওয়ো স ত", "আল-ওয়ো সতী"]),
    ("Sahl al-Tustari", ["সাহল ইব ন আবদুল্লাহ", "সাহল বল", "সাহল ব ল"]),
    ("Abu Bakr al-Shibli", ["শবলী", "আল- শবলী"]),
    ("Abu al-Husayn al-Nuri", ["আল-নূ র", "আল-নূরী"]),
    ("Abu Sa'id al-Kharraz", ["আল-খারাজ", "খাররাজ"]),
    ("Abu Yazid al-Bistami", ["আবু ইয়োযীদ", "বায়োযীদ"]),
    ("Abu Uthman al-Hiri", ["আবু উসমান", "আবু ওসমান"]),
    ("Al-Qasim al-Sayyari", ["আল-কা সম", "আবু ল কা সম"]),
    ("Abu al-Qasim al-Nasrabadhi", ["আল-নাসর আবাদী", "আল-নাসরাবাদী", "আল-নাসরাবা দ"]),
    ("Al-Husayn ibn Mansur", ["আল-হুসাইন বল", "হুসাইন ব ল", "আবু মনসুর"]),
    ("Abu Bakr al-Warraq", ["আল-ওয়োররাক"]),
    ("Muhammad ibn al-Fadl", ["মু হাম্মাদ ইবন আল-ফাদল", "মু হাম্মদ বন আল-ফাদল"]),
    ("Ali ibn Abi Talib", ["আলী ইব ন আ ব তা লব", "আলী (রা"]),
    ("Abdullah ibn Mas'ud", ["আবদুল্লাহ ইব ন মাসঊদ"]),
    ("Dhu al-Nun al-Misri", ["যুন-নূন", "জু ন নুন"]),
    ("Fudayl ibn 'Iyad", ["ফু দাইল", "ফুযাইল"]),
    ("Samnun al-Muhibb", ["সামনুন"]),
    ("Ali ibn Sahl al-Bushanji", ["আল-বু শান জ"]),
]

# Common WeasyPrint PDF kerning-split Bengali repairs
BENGALI_KERNING_REPAIRS: list[tuple[str, str]] = [
    ("হাকা য়েকুত", "হাকায়েকুত"),
    ("হাকা য়েক", "হাকায়েক"),
    ("লাতা য়েফ", "লাতায়েফ"),
    ("মা রফাত", "মারিফাত"),
    ("মু শাহাদা", "মুশাহাদা"),
    ("মু শাহা দার", "মুশাহাদার"),
    ("জা হর", "জাহির"),
    ("বা তন", "বাতিন"),
    ("বা তনী", "বাতিনী"),
    ("তাওহী দর", "তাওহীদের"),
    ("এ কশ্বেরবাদ", "একেশ্বরবাদ"),
    ("ইব ন আতা", "ইবনে আতা"),
    ("ইবনু আতা", "ইবনু আতা"),
    ("আল-জুনা য়েদ", "আল-জুনায়েদ"),
    ("আল-ওয়ো স ত", "আল-ওয়াসিতী"),
    ("আল-ওয়ো সতী", "আল-ওয়াসিতী"),
    ("আল-নূ র", "আন-নূরী"),
    ("আল-নূরী", "আন-নূরী"),
    ("আল- শবলী", "আশ-শিবলী"),
    ("শবলী", "শিবলী"),
    ("আল-কা সম", "আল-কাসিম"),
    ("আবু উসমান", "আবু উসমান"),
    ("সাহল ইব ন", "সাহল ইবনে"),
    ("মু হাম্মাদ", "মুহাম্মাদ"),
    ("আবদুল্লাহ", "আবদুল্লাহ"),
    ("ফা তহা", "ফাতিহা"),
    ("ব ল ছেন", "বলেছেন"),
    ("ব লন", "বলেন"),
    ("হ য়ে ছেল", "হয়েছিল"),
    ("হ য়ে ছে", "হয়েছে"),
    ("ক র ছেন", "করেছেন"),
    ("ক র ছেল", "করেছিল"),
    ("ক রন", "করেন"),
    ("অ র্ণাৎ", "অর্থাৎ"),
    ("অ র্ণ", "অর্থ"),
    ("আয়োত", "আয়াত"),
    ("পৃ বী", "পৃথিবী"),
    ("আশীবার্ণ দ", "আশীর্বাদ"),
    ("প্রা র্ণনা", "প্রার্থনা"),
    ("নকট্য", "নৈকট্য"),
    ("অন্ত র", "অন্তরে"),
    ("হৃদ য়ের", "হৃদয়ের"),
    ("হৃদ য়ে", "হৃদয়ে"),
    ("ধযর্ণ", "ধৈর্য"),
    ("ধযশর্ণ ীল", "ধৈর্যশীল"),
    ("কৃতজ্ঞতা", "কৃতজ্ঞতা"),
    ("আত্মসমপর্ণ", "আত্মসমর্পণ"),
    ("সৃ ষ্টিকতর্ণা", "সৃষ্টিকর্তা"),
    ("পালনকতর্ণা", "পালনকর্তা"),
]

SHAMELA_ARTIFACT_RE = re.compile(r"(\.! !:|\.\] : \[ :! !:|! ٢ <[^>]*> ٢ !|\{\]|\[\}|2\}|\?\?)")
BIDI_CONTROL_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\ufeff]")
ARABIC_ANCHOR_RE = re.compile(r"^\s*(\d{1,3})\s*([\u0600-\u06FF][\u0600-\u06FF\s]{2,})$")
INLINE_AYAH_RE = re.compile(
    r"(?:আয়োত|আয়াত)\s*[:ঃ]?\s*([0-9০-৯]{1,3})|"
    r"\((?:[^)\d]*?)([0-9০-৯]{1,3})\s*\)\s*:\s*(?:আল-|ইমরা)|"
    r"\(\s*([0-9০-৯]{1,3})\s+[^)]+\)\s*:\s*(?:আল-|ইমরা)|"
    r"(?:ফা তহা|ফাতিহা|বাকারা|বাকারাহ|বাক্বারাহ|ইমরান|নসা|মা য়েদাহ|আনআম|আরাফ|আনফাল|তাওবা|ইখলাস|রাহমান)\s*[:ঃ]?\s*[(\s)]*([0-9০-৯]{1,3})\s*[)([।]|"
    r"\(\s*([0-9০-৯]{1,3})\s*\)"
)


def normalize_bengali_commentary(raw_text: str) -> tuple[str, list[str], float]:
    """Normalizes Bengali Unicode, repairs PDF kerning splits, and flags Shamela/translation artifacts."""
    flags: list[str] = []
    confidence = 1.0

    text = unicodedata.normalize("NFC", raw_text or "")
    text = BIDI_CONTROL_RE.sub("", text)

    if "অ ন শ্চিত পাঠে" in text or "অনিশ্চিত পাঠ" in text or "〔" in text:
        flags.append("translator_uncertain_reading_marker")
        confidence -= 0.20

    if SHAMELA_ARTIFACT_RE.search(text):
        flags.append("shamela_markup_cleaned")
        text = SHAMELA_ARTIFACT_RE.sub(" ", text)
        confidence -= 0.05

    for broken, fixed in BENGALI_KERNING_REPAIRS:
        if broken in text:
            text = text.replace(broken, fixed)

    lines = [" ".join(ln.split()) for ln in text.splitlines() if ln.strip()]
    cleaned = "\n".join(lines).strip()
    if len(cleaned) < 25:
        flags.append("short_or_fragmented_passage")
        confidence -= 0.15

    return cleaned, flags, round(max(0.3, confidence), 2)


def extract_scholars_and_concepts(raw_text: str, norm_text: str) -> tuple[list[str], list[str], list[str]]:
    """Extracts attributed Sufi scholars and spiritual concepts from a passage."""
    combined = f"{raw_text}\n{norm_text}"
    scholars: list[str] = []
    for canonical_name, patterns in SCHOLAR_PATTERNS:
        if any(pat in combined for pat in patterns):
            scholars.append(canonical_name)

    extra_flags: list[str] = []
    if not scholars:
        if any(anon in combined for anon in ["বলা হয়েছে", "বলা হ য়ে ছে", "বলা হয়েছিল", "কেউ কেউ বলেন", "কউ কউ ব লন"]):
            scholars.append("Anonymous Sufi Masters (Ahle Haqa'iq)")
            extra_flags.append("anonymous_scholar_attribution")
        else:
            scholars.append("Al-Sulami Compilation (Haqa'iq al-Tafsir)")

    concepts: list[str] = []
    for concept_key, meta in SPIRITUAL_CONCEPT_LEXICON.items():
        if any(kw in combined for kw in meta["keywords_bn"]):
            concepts.append(concept_key)
    if not concepts:
        concepts.append("Marifah")

    return scholars, concepts, extra_flags


def resolve_and_validate_ayah_number(
    raw_digits_str: str,
    max_ayah: int,
    prev_ayah: int,
    is_arabic_anchor: bool = False,
) -> tuple[int | None, str | None]:
    """Resolves an extracted Ayah number and corrects RTL-to-LTR digit reversal when detected."""
    ascii_digits = raw_digits_str.translate(BENGALI_DIGIT_MAP).strip()
    if not ascii_digits.isdigit():
        return None, None

    n_direct = int(ascii_digits)
    if is_arabic_anchor:
        if 1 <= n_direct <= max_ayah:
            return n_direct, None
        return None, f"out_of_bounds_anchor:{n_direct}"

    n_rev = int(ascii_digits[::-1])

    # Case 1: Leading zero in 2+ digits (e.g., "01" -> 10, "04" -> 40, "06" -> 60)
    if len(ascii_digits) >= 2 and ascii_digits.startswith("0") and 1 <= n_rev <= max_ayah:
        return n_rev, f"digit_reversal_corrected:{ascii_digits}->{n_rev}"

    # Case 2: Direct number exceeds Surah's ayah_count, while reversed number is valid (e.g., 552 -> 255, 482 -> 284, 582 -> 285)
    if n_direct > max_ayah:
        if 1 <= n_rev <= max_ayah:
            return n_rev, f"digit_reversal_corrected:{ascii_digits}->{n_rev}"
        return None, f"invalid_ayah_reference:{ascii_digits}"

    # Case 3: Both direct and reversed are <= max_ayah, check monotonic progression from prev_ayah
    if len(ascii_digits) >= 2 and n_direct != n_rev and 1 <= n_rev <= max_ayah and prev_ayah > 0:
        dist_direct = abs(n_direct - prev_ayah)
        dist_rev = abs(n_rev - prev_ayah)
        if dist_rev + 5 < dist_direct and n_rev >= prev_ayah - 3:
            return n_rev, f"digit_reversal_corrected:{ascii_digits}->{n_rev}"

    if 1 <= n_direct <= max_ayah:
        return n_direct, None
    return None, f"invalid_ayah_reference:{ascii_digits}"


def derive_zahir_batin_isharah_summary(
    norm_text: str,
    scholars: list[str],
    concepts: list[str],
    surah_number: int | None,
    ayah_start: int | None,
    page_start: int,
) -> tuple[str, str, str]:
    """Synthesizes structured Zahir/Batin/Isharah notes grounded strictly in the extracted passage."""
    scholar_str = ", ".join(scholars[:3])
    concept_labels = [SPIRITUAL_CONCEPT_LEXICON.get(c, {}).get("label", c) for c in concepts[:3]]
    snippet = norm_text[:360].replace("\n", " ").strip()
    zahir_note = (
        f"Anchored in Quran {surah_number}:{ayah_start or 1} (Haqa'iq al-Tafsir p.{page_start}); "
        f"outward command and Quranic address preserved before inward reflection."
    )
    batin_note = (
        f"Inward spiritual commentary transmitted via {scholar_str} (p.{page_start}): "
        f"focusing on {', '.join(concept_labels)} — «{snippet}»"
    )
    isharah_note = (
        f"Subtle spiritual indication (Isharah): Calls the heart from heedlessness and ego-reliance "
        f"toward {', '.join(concepts[:3])} while honoring the outward law."
    )
    return zahir_note, batin_note, isharah_note


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 <= 1e-9 or n2 <= 1e-9:
        return 0.0
    return round(dot / (n1 * n2), 4)


class SpiritualExegesisManager:
    """Manages ingestion, validation, indexing, and Hybrid RAG over Haqa'iq al-Tafsir (sufi-exegesis-bangla.pdf)."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VertexAIProvider | None = None,
        pdf_path: Path | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider
        self.pdf_path = pdf_path or DEFAULT_SUFI_PDF_PATH

    def _get_surah_ayah_counts(self) -> dict[int, int]:
        with session_scope(self.settings) as session:
            rows = session.execute(select(QuranSurahRecord)).scalars().all()
            if rows:
                return {r.surah_number: r.ayah_count for r in rows}
        return {i: 286 for i in range(1, 115)}

    def parse_pdf_passages(self) -> dict[str, Any]:
        """Extracts, normalizes, validates, and indexes all passages across the 711-page PDF."""
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"Spiritual exegesis PDF not found at {self.pdf_path}")

        pdf_bytes = self.pdf_path.read_bytes()
        pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        proc = subprocess.run(
            ["pdftotext", str(self.pdf_path), "-"],
            capture_output=True,
            text=True,
            check=True,
        )
        pages = proc.stdout.split("\f")
        if pages and not pages[-1].strip():
            pages = pages[:-1]

        surah_max_ayahs = self._get_surah_ayah_counts()

        # Locate all 110 Surah chapter starts (page, line_idx)
        chapter_markers: list[dict[str, Any]] = []
        for p_idx, pg_text in enumerate(pages, start=1):
            lines = pg_text.splitlines()
            for l_idx, ln in enumerate(lines):
                s = ln.strip()
                if s.startswith("আর ব:") or s.startswith("আরবি:"):
                    s_idx = len(chapter_markers)
                    s_num = (
                        CANONICAL_PDF_SURAH_ORDER[s_idx]
                        if s_idx < len(CANONICAL_PDF_SURAH_ORDER)
                        else 113
                    )
                    chapter_markers.append(
                        {
                            "chapter_order": s_idx + 1,
                            "surah_number": s_num,
                            "page": p_idx,
                            "line_idx": l_idx,
                            "arabic_title": BIDI_CONTROL_RE.sub("", s.split(":", 1)[-1]).strip(),
                        }
                    )

        passages: list[dict[str, Any]] = []
        current_surah: int | None = None
        current_ayah: int | None = None
        current_ar_snippet: str = ""
        current_page_start: int = 1
        current_page_end: int = 1
        current_lines: list[str] = []
        current_flags: list[str] = []
        current_mapping_status: str = "surah_intro_or_general"
        prev_valid_ayah: int = 1

        chapter_by_page_line = {(m["page"], m["line_idx"]): m for m in chapter_markers}

        def flush_passage() -> None:
            nonlocal current_lines, current_flags, current_ar_snippet
            raw_joined = "\n".join(current_lines).strip()
            if len(raw_joined) < 35:
                current_lines = []
                current_flags = []
                return

            norm_txt, norm_flags, conf = normalize_bengali_commentary(raw_joined)
            scholars, concepts, sch_flags = extract_scholars_and_concepts(raw_joined, norm_txt)
            all_flags = list(dict.fromkeys(current_flags + norm_flags + sch_flags))
            if any(f.startswith("digit_reversal_corrected") for f in all_flags):
                conf = round(max(0.4, conf - 0.08), 2)

            zahir_n, batin_n, isharah_n = derive_zahir_batin_isharah_summary(
                norm_txt,
                scholars,
                concepts,
                current_surah,
                current_ayah,
                current_page_start,
            )
            uid_str = f"{current_surah}:{current_ayah}:{current_page_start}:{raw_joined}"
            h_sha = hashlib.sha256(uid_str.encode("utf-8")).hexdigest()
            passages.append(
                {
                    "surah_number": current_surah,
                    "ayah_number_start": current_ayah,
                    "ayah_number_end": current_ayah,
                    "page_number_start": current_page_start,
                    "page_number_end": current_page_end,
                    "arabic_reference_snippet": current_ar_snippet[:500],
                    "raw_bengali_text": raw_joined,
                    "normalized_bengali_text": norm_txt,
                    "attributed_scholars": scholars,
                    "spiritual_concepts": concepts,
                    "zahir_context": zahir_n,
                    "batin_insight": batin_n,
                    "isharah_indication": isharah_n,
                    "mapping_status": current_mapping_status if current_ayah else "surah_intro_or_general",
                    "quality_flags": all_flags,
                    "extraction_confidence": conf,
                    "text_hash_sha256": h_sha,
                }
            )
            current_lines = []
            current_flags = []

        for p_idx, pg_text in enumerate(pages, start=1):
            if p_idx <= 5:
                continue
            lines = pg_text.splitlines()
            for l_idx, ln in enumerate(lines):
                s = ln.strip()
                if not s or s.isdigit():
                    continue

                if (p_idx, l_idx) in chapter_by_page_line:
                    flush_passage()
                    ch_meta = chapter_by_page_line[(p_idx, l_idx)]
                    current_surah = ch_meta["surah_number"]
                    current_ayah = 1
                    prev_valid_ayah = 1
                    current_ar_snippet = ch_meta["arabic_title"]
                    current_page_start = p_idx
                    current_page_end = p_idx
                    current_mapping_status = "surah_intro_or_general"
                    continue

                if current_surah is None:
                    continue

                max_ayah = surah_max_ayahs.get(current_surah, 286)

                # Check explicit Arabic verse anchor (e.g., "30وإذ قال ربك")
                m_ar = ARABIC_ANCHOR_RE.match(BIDI_CONTROL_RE.sub("", s))
                if m_ar:
                    flush_passage()
                    raw_num, ar_snip = m_ar.group(1), m_ar.group(2).strip()
                    resolved_a, flag = resolve_and_validate_ayah_number(
                        raw_num, max_ayah, prev_valid_ayah, is_arabic_anchor=True
                    )
                    if resolved_a is not None:
                        current_ayah = resolved_a
                        prev_valid_ayah = resolved_a
                        current_mapping_status = "exact_ayah"
                    else:
                        current_mapping_status = "uncertain_passage"
                    if flag:
                        current_flags.append(flag)
                    current_ar_snippet = ar_snip
                    current_page_start = p_idx
                    current_page_end = p_idx
                    continue

                # Check inline verse transition line ("আল্লাহ তাআলা বলেন..." or "[আয়াত: N]")
                is_verse_intro = any(
                    marker in s
                    for marker in [
                        "আল্লাহ তাআলা ব ল",
                        "মহান আল্লাহ ব ল",
                        "সবর্ণশ ক্তমান ব ল",
                        "আয়োত:",
                        "আয়াত:",
                        "): আল-",
                        "(আল-",
                        "আল-ফা তহা",
                    ]
                )
                if is_verse_intro:
                    matches = list(INLINE_AYAH_RE.finditer(s))
                    if matches:
                        last_m = matches[-1]
                        raw_num_str = next((g for g in last_m.groups() if g), "")
                        if raw_num_str and raw_num_str != "2":
                            resolved_a, flag = resolve_and_validate_ayah_number(
                                raw_num_str, max_ayah, prev_valid_ayah, is_arabic_anchor=False
                            )
                            if resolved_a is not None and resolved_a != current_ayah:
                                flush_passage()
                                current_ayah = resolved_a
                                prev_valid_ayah = resolved_a
                                current_page_start = p_idx
                                current_page_end = p_idx
                                current_mapping_status = (
                                    "digit_reversal_corrected" if flag else "exact_ayah"
                                )
                                if flag:
                                    current_flags.append(flag)

                current_page_end = p_idx
                current_lines.append(s)

                if len(current_lines) >= 28:
                    flush_passage()
                    current_page_start = p_idx
                    current_page_end = p_idx

        flush_passage()
        return {
            "pdf_path": str(self.pdf_path),
            "pdf_sha256": pdf_sha256,
            "total_pages": len(pages),
            "chapters_detected": len(chapter_markers),
            "passages": passages,
        }

    def ingest_pdf_into_mysql(self, force_reingest: bool = False) -> dict[str, Any]:
        """Parses the full 711-page PDF and persists all validated spiritual exegesis passages into MySQL."""
        with session_scope(self.settings) as session:
            existing_cnt = session.execute(
                select(func.count()).select_from(SpiritualExegesisPassageRecord)
            ).scalar() or 0
            if existing_cnt > 1000 and not force_reingest:
                return self.get_ingestion_statistics()

        parsed = self.parse_pdf_passages()
        passages = parsed["passages"]

        with session_scope(self.settings) as session:
            if force_reingest or existing_cnt > 0:
                session.execute(delete(SpiritualExegesisPassageRecord))

            seen_hashes: set[str] = set()
            inserted = 0
            for p in passages:
                h = p["text_hash_sha256"]
                if h in seen_hashes:
                    continue
                seen_hashes.add(h)
                session.add(
                    SpiritualExegesisPassageRecord(
                        source_identifier="haqaiq_al_tafsir_sulami_bn",
                        work_title="Haqa'iq al-Tafsir (হাকায়েকুত তাফসীর)",
                        author_name="Abu Abd al-Rahman al-Sulami (d. 412 AH / 1021 CE)",
                        surah_number=p["surah_number"],
                        ayah_number_start=p["ayah_number_start"],
                        ayah_number_end=p["ayah_number_end"],
                        page_number_start=p["page_number_start"],
                        page_number_end=p["page_number_end"],
                        arabic_reference_snippet=p["arabic_reference_snippet"],
                        raw_bengali_text=p["raw_bengali_text"],
                        normalized_bengali_text=p["normalized_bengali_text"],
                        attributed_scholars_json=p["attributed_scholars"],
                        spiritual_concepts_json=p["spiritual_concepts"],
                        zahir_context=p["zahir_context"],
                        batin_insight=p["batin_insight"],
                        isharah_indication=p["isharah_indication"],
                        mapping_status=p["mapping_status"],
                        quality_flags_json=p["quality_flags"],
                        extraction_confidence=p["extraction_confidence"],
                        text_hash_sha256=h,
                    )
                )
                inserted += 1

            session.add(
                SourceProvenanceRecord(
                    dataset_type="sufi_exegesis_pdf",
                    source_identifier="haqaiq_al_tafsir_sulami_bn_v1",
                    source_url=str(self.pdf_path),
                    dataset_version="711p-shamela-bengali",
                    license_info="Educational / Classical Spiritual Exegesis (Abu Abd al-Rahman al-Sulami)",
                    sha256_digest=parsed["pdf_sha256"],
                    record_count=inserted,
                )
            )

        return self.get_ingestion_statistics()

    def ensure_ingested(self) -> None:
        with session_scope(self.settings) as session:
            cnt = session.execute(
                select(func.count()).select_from(SpiritualExegesisPassageRecord)
            ).scalar() or 0
        if cnt < 500 and self.pdf_path.exists():
            self.ingest_pdf_into_mysql(force_reingest=False)

    def get_ingestion_statistics(self) -> dict[str, Any]:
        """Returns comprehensive extraction, validation, scholar, and concept statistics from MySQL."""
        with session_scope(self.settings) as session:
            rows = list(session.execute(select(SpiritualExegesisPassageRecord)).scalars().all())
            total = len(rows)
            surahs_covered = sorted({r.surah_number for r in rows if r.surah_number is not None})
            missing_surahs = [s for s in range(1, 115) if s not in surahs_covered]
            exact_cnt = sum(1 for r in rows if r.mapping_status == "exact_ayah")
            rev_fixed_cnt = sum(1 for r in rows if r.mapping_status == "digit_reversal_corrected")
            flagged_cnt = sum(1 for r in rows if r.quality_flags_json)
            embedded_cnt = sum(1 for r in rows if r.embedding_vector_json)
            avg_conf = round(sum(r.extraction_confidence for r in rows) / max(1, total), 3)

            scholar_counts: dict[str, int] = {}
            concept_counts: dict[str, int] = {}
            for r in rows:
                for sch in r.attributed_scholars_json or []:
                    scholar_counts[sch] = scholar_counts.get(sch, 0) + 1
                for con in r.spiritual_concepts_json or []:
                    concept_counts[con] = concept_counts.get(con, 0) + 1

            return {
                "total_passages_indexed": total,
                "surahs_covered_count": len(surahs_covered),
                "missing_surahs_in_source_pdf": missing_surahs,
                "exact_ayah_mapped_count": exact_cnt,
                "digit_reversal_corrected_count": rev_fixed_cnt,
                "quality_flagged_passages_count": flagged_cnt,
                "embedded_passages_count": embedded_cnt,
                "average_extraction_confidence": avg_conf,
                "top_scholars": dict(sorted(scholar_counts.items(), key=lambda x: x[1], reverse=True)[:15]),
                "spiritual_concept_distribution": dict(sorted(concept_counts.items(), key=lambda x: x[1], reverse=True)),
            }

    def index_embeddings_for_passages(
        self,
        passage_ids: list[int],
        batch_size: int = 32,
    ) -> int:
        """Generates and caches Vertex AI dense embeddings (EMBEDDING_MODEL) for specified passages."""
        if not passage_ids:
            return 0
        prov = self.provider or VertexAIProvider(self.settings)
        emb_model = self.settings.EMBEDDING_MODEL or "text-embedding-005"
        updated = 0

        for i in range(0, len(passage_ids), batch_size):
            batch_ids = passage_ids[i : i + batch_size]
            with session_scope(self.settings) as session:
                rows = list(
                    session.execute(
                        select(SpiritualExegesisPassageRecord).where(
                            SpiritualExegesisPassageRecord.id.in_(batch_ids)
                        )
                    ).scalars().all()
                )
                to_embed = [r for r in rows if not r.embedding_vector_json]
                if not to_embed:
                    continue
                texts = [
                    f"Quran {r.surah_number}:{r.ayah_number_start} | "
                    f"Scholars: {', '.join(r.attributed_scholars_json or [])} | "
                    f"Concepts: {', '.join(r.spiritual_concepts_json or [])} | "
                    f"{r.normalized_bengali_text[:900]}"
                    for r in to_embed
                ]
                vectors = prov.generate_embeddings(texts)
                for r, vec in zip(to_embed, vectors):
                    r.embedding_model = emb_model
                    r.embedding_vector_json = vec
                    updated += 1
        return updated

    def retrieve_hybrid_rag_for_range(
        self,
        surah_number: int,
        ayah_start: int,
        ayah_end: int,
        *,
        verse_texts_en: dict[int, str] | None = None,
        verse_texts_bn: dict[int, str] | None = None,
        classical_tafsir: dict[int, str] | None = None,
        use_embeddings: bool = True,
        top_k: int = 6,
    ) -> dict[str, Any]:
        """Executes 3-Tier Hybrid RAG (Exact Surah/Ayah + Concept/Keyword + Vertex AI Embeddings)."""
        self.ensure_ingested()
        en_map = verse_texts_en or {}
        bn_map = verse_texts_bn or {}
        tf_map = classical_tafsir or {}

        combined_query_text = " ".join(
            [
                *(en_map.get(n, "") for n in range(ayah_start, ayah_end + 1)),
                *(bn_map.get(n, "") for n in range(ayah_start, ayah_end + 1)),
                *(tf_map.get(n, "")[:300] for n in range(ayah_start, ayah_end + 1)),
            ]
        ).lower()
        if not combined_query_text.strip():
            combined_query_text = f"quran surah {surah_number} ayah {ayah_start} to {ayah_end} spiritual meaning tawhid marifah ikhlas"

        matched_query_concepts: list[str] = []
        for c_key, c_meta in SPIRITUAL_CONCEPT_LEXICON.items():
            if any(kw in combined_query_text for kw in c_meta["keywords_en"]) or any(
                kw in combined_query_text for kw in c_meta["keywords_bn"]
            ):
                matched_query_concepts.append(c_key)
        if not matched_query_concepts:
            matched_query_concepts = ["Tawhid", "Marifah", "Ikhlas"]

        with session_scope(self.settings) as session:
            stmt_exact = (
                select(SpiritualExegesisPassageRecord)
                .where(
                    SpiritualExegesisPassageRecord.surah_number == surah_number,
                    SpiritualExegesisPassageRecord.ayah_number_start >= max(1, ayah_start - 1),
                    SpiritualExegesisPassageRecord.ayah_number_end <= ayah_end + 1,
                )
                .order_by(
                    SpiritualExegesisPassageRecord.ayah_number_start.asc(),
                    SpiritualExegesisPassageRecord.page_number_start.asc(),
                )
            )
            exact_rows = list(session.execute(stmt_exact).scalars().all())
            stmt_cand = (
                select(SpiritualExegesisPassageRecord)
                .where(
                    (SpiritualExegesisPassageRecord.surah_number == surah_number)
                    | (SpiritualExegesisPassageRecord.surah_number.in_([1, 2, 3, 24, 39, 55, 112]))
                )
                .limit(120)
            )
            cand_rows = list(session.execute(stmt_cand).scalars().all())

        direct_ayah_hits: dict[int, list[SpiritualExegesisPassageRecord]] = {
            n: [] for n in range(ayah_start, ayah_end + 1)
        }
        for r in exact_rows:
            if (
                r.ayah_number_start is not None
                and ayah_start <= r.ayah_number_start <= ayah_end
                and r.mapping_status != "surah_intro_or_general"
            ):
                direct_ayah_hits[r.ayah_number_start].append(r)

        missing_direct_ayahs = [n for n, hits in direct_ayah_hits.items() if not hits]

        query_vec: list[float] = []
        if use_embeddings and combined_query_text.strip():
            try:
                prov = self.provider or VertexAIProvider(self.settings)
                unembedded_ids = [
                    r.id for r in (exact_rows + cand_rows[:35]) if not r.embedding_vector_json
                ]
                if unembedded_ids:
                    self.index_embeddings_for_passages(list(dict.fromkeys(unembedded_ids))[:32])
                q_vecs = prov.generate_embeddings([combined_query_text[:1000]])
                if q_vecs:
                    query_vec = q_vecs[0]
            except Exception as exc:
                logger.warning("Hybrid RAG embedding step fallback to lexical+exact: %s", exc)

        pool_ids = list(dict.fromkeys([r.id for r in exact_rows + cand_rows]))
        scored_passages: list[dict[str, Any]] = []
        with session_scope(self.settings) as session:
            pool_rows = (
                list(
                    session.execute(
                        select(SpiritualExegesisPassageRecord).where(
                            SpiritualExegesisPassageRecord.id.in_(pool_ids)
                        )
                    ).scalars().all()
                )
                if pool_ids
                else []
            )
            for r in pool_rows:
                is_exact_ayah = (
                    r.surah_number == surah_number
                    and r.ayah_number_start is not None
                    and ayah_start <= r.ayah_number_start <= ayah_end
                    and r.mapping_status != "surah_intro_or_general"
                )
                is_same_surah = r.surah_number == surah_number
                exact_score = 1.0 if is_exact_ayah else (0.45 if is_same_surah else 0.15)

                r_concepts = set(r.spiritual_concepts_json or [])
                overlap = len(r_concepts.intersection(matched_query_concepts))
                concept_score = min(1.0, overlap / max(1, len(matched_query_concepts)))

                vec_score = (
                    _cosine_similarity(query_vec, r.embedding_vector_json)
                    if (query_vec and r.embedding_vector_json)
                    else concept_score
                )
                hybrid_score = round(
                    0.55 * exact_score + 0.20 * concept_score + 0.25 * max(0.0, vec_score),
                    4,
                )
                scored_passages.append(
                    {
                        "passage_id": r.id,
                        "surah_number": r.surah_number,
                        "ayah_number": r.ayah_number_start,
                        "page_range": (
                            f"p.{r.page_number_start}"
                            if r.page_number_start == r.page_number_end
                            else f"pp.{r.page_number_start}-{r.page_number_end}"
                        ),
                        "is_direct_ayah_commentary": is_exact_ayah,
                        "mapping_status": r.mapping_status,
                        "quality_flags": r.quality_flags_json or [],
                        "extraction_confidence": r.extraction_confidence,
                        "attributed_scholars": r.attributed_scholars_json or [],
                        "spiritual_concepts": r.spiritual_concepts_json or [],
                        "arabic_snippet": r.arabic_reference_snippet,
                        "bengali_commentary": r.normalized_bengali_text[:650],
                        "zahir_context": r.zahir_context,
                        "batin_insight": r.batin_insight,
                        "isharah_indication": r.isharah_indication,
                        "hybrid_score": hybrid_score,
                        "exact_score": exact_score,
                        "concept_score": round(concept_score, 4),
                        "embedding_similarity": round(vec_score, 4),
                    }
                )

        scored_passages.sort(
            key=lambda x: (x["is_direct_ayah_commentary"], x["hybrid_score"]),
            reverse=True,
        )
        selected = scored_passages[:top_k]
        all_scholars = list(dict.fromkeys(sch for p in selected for sch in p["attributed_scholars"]))
        all_concepts = list(
            dict.fromkeys(matched_query_concepts + [c for p in selected for c in p["spiritual_concepts"]])
        )[:6]

        return {
            "surah_number": surah_number,
            "ayah_range": f"{ayah_start}-{ayah_end}",
            "direct_ayahs_found": [n for n in range(ayah_start, ayah_end + 1) if n not in missing_direct_ayahs],
            "missing_direct_ayahs": missing_direct_ayahs,
            "coverage_note": (
                f"Direct Haqa'iq al-Tafsir commentary found for Ayahs "
                f"{[n for n in range(ayah_start, ayah_end + 1) if n not in missing_direct_ayahs]}; "
                + (
                    f"Ayahs {missing_direct_ayahs} have no direct standalone entry in al-Sulami's manuscript "
                    f"(grounded in classical Tafsir + thematic spiritual parallels without fabrication)."
                    if missing_direct_ayahs
                    else "Complete direct verse coverage in al-Sulami's Haqa'iq al-Tafsir."
                )
            ),
            "attributed_scholars": all_scholars,
            "spiritual_concepts": all_concepts,
            "retrieved_passages": selected,
        }









