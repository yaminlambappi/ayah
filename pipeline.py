"""Deterministic Production Orchestrator for Ayah Studio."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    CostEstimateBreakdown,
    ProductionMode,
    ProductionState,
    ShotPlanContract,
    ShotState,
    StoryboardContract,
    VerseTimingSegment,
)
from ayah.director import CentralDirector
from ayah.knowledge.quran import QuranKnowledgeManager
from ayah.knowledge.recitation import RECITER_CATALOG, RecitationManager
from ayah.knowledge.spiritual import SpiritualExegesisManager
from ayah.knowledge.tafsir import TafsirManager
from ayah.knowledge.translation import TranslationManager
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    CreativeBriefRecord,
    QualityAssessmentRecord,
    ShotRecord,
    StoryboardRecord,
)
from ayah.persistence.repositories import (
    AIExecutionRepository,
    BudgetRepository,
    ProductionRepository,
)
from ayah.production.assets import AssetManager
from ayah.production.audio import AudioProcessor
from ayah.production.budget import BudgetManager
from ayah.production.editor import CinematicEditor
from ayah.production.footage import FootageGenerator
from ayah.production.quality import QualityInspector
from ayah.production.storyboard import StoryboardManager
from ayah.production.subtitles import SubtitleEngine
from ayah.production.timeline import TimelineBuilder
from ayah.production.visual import VisualDevelopmentManager
from ayah.providers.storage import CloudStorageManager
from ayah.providers.vertex import VertexAIProvider
from ayah.publishing.exports import PLATFORM_EXPORT_PROFILES, ExportAndPublishManager

logger = logging.getLogger("ayah.pipeline")

_ACTIVE_LAUNCH_SIGNATURES: set[str] = set()
_PROHIBITED_PROMPT_TERMS = (
    "depict allah",
    "face of allah",
    "draw prophet muhammad",
    "depict prophet",
    "literal jannah",
    "literal jahannam",
)


class ProductionOrchestrator:
    """Central deterministic orchestrator coordinating knowledge, director, generation, QA, and rendering."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.storage = CloudStorageManager(self.settings)
        self.provider = VertexAIProvider(self.settings, self.storage)
        self.director = CentralDirector(self.settings, self.provider)
        self.quran = QuranKnowledgeManager(self.settings)
        self.translations = TranslationManager(self.settings)
        self.tafsir = TafsirManager(self.settings)
        self.spiritual = SpiritualExegesisManager(self.settings, provider=self.provider)
        self.recitation = RecitationManager(self.settings)
        self.assets = AssetManager(self.settings, self.storage)
        self.budget = BudgetManager(self.settings)
        self.storyboard_mgr = StoryboardManager(self.settings)
        self.visual_mgr = VisualDevelopmentManager(self.settings, self.provider, self.assets)
        self.footage_mgr = FootageGenerator(self.settings, self.provider, self.assets)
        self.audio_mgr = AudioProcessor(self.settings)
        self.timeline_mgr = TimelineBuilder(self.settings)
        self.subtitle_mgr = SubtitleEngine(self.settings)
        self.quality_mgr = QualityInspector(self.settings, self.provider)
        self.editor = CinematicEditor(self.settings, self.quality_mgr)
        self.publisher = ExportAndPublishManager(self.settings)

    def validate_production_inputs(
        self,
        *,
        mode: str,
        surah_number: int | None = None,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        subtitle_languages: list[str] | str | None = None,
        prompt: str = "",
        duration_seconds: float | None = None,
        quality_mode: str | None = None,
        target_aspect_ratio: str | None = None,
        max_budget_usd: float | None = None,
        audio_mode: str = "ambient",
    ) -> dict[str, Any]:
        """Validates all user/UI selections against authoritative registries and religious/technical rules."""
        norm_mode = (mode or "quran").strip().lower()
        if norm_mode not in ("quran", "general"):
            raise ValueError(f"Unsupported production mode '{mode}'. Choose 'quran' or 'general'.")

        q_raw = (quality_mode or self.settings.QUALITY_MODE or "standard").strip().lower()
        if q_raw == "auto":
            q_mode = "standard"
        elif q_raw in ("draft", "standard", "maximum"):
            q_mode = q_raw
        else:
            raise ValueError(f"Unsupported quality mode '{quality_mode}'. Supported: auto, draft, standard, maximum.")

        ar = (target_aspect_ratio or self.settings.TARGET_ASPECT_RATIO or "16:9").strip()
        if ar not in ("16:9", "9:16"):
            raise ValueError(f"Unsupported aspect ratio '{ar}'. Supported: '16:9' or '9:16'.")
        width, height = (1920, 1080) if ar == "16:9" else (1080, 1920)

        budget_cap = (
            float(max_budget_usd) if max_budget_usd is not None else float(self.settings.MAX_PRODUCTION_COST_USD)
        )
        if budget_cap < 0.50 or budget_cap > 1000.0:
            raise ValueError(f"Budget cap must be between $0.50 and $1,000.00 USD (got ${budget_cap:.2f}).")

        combined_text = (prompt or "").strip().lower()
        for forbidden in _PROHIBITED_PROMPT_TERMS:
            if forbidden in combined_text:
                raise ValueError(
                    "Religious Integrity Protection: Prompts requesting literal depictions of Allah, "
                    "Prophets, Angels, or literal unseen realms are strictly prohibited."
                )

        if norm_mode == "quran":
            return self._validate_quran_inputs(
                surah_number=surah_number,
                ayah_start=ayah_start,
                ayah_end=ayah_end,
                reciter_id=reciter_id,
                subtitle_languages=subtitle_languages,
                q_mode=q_mode,
                ar=ar,
                width=width,
                height=height,
                budget_cap=budget_cap,
                prompt=prompt,
            )
        clean_prompt = (prompt or "").strip()
        if len(clean_prompt) < 5:
            raise ValueError("Please enter a clear natural-language video idea (at least 5 characters) for General mode.")
        dur = float(duration_seconds) if (duration_seconds and float(duration_seconds) > 0) else 16.0
        if dur < 4.0 or dur > 600.0:
            raise ValueError(f"Target duration must be between 4 seconds and 600 seconds (got {dur}s).")
        a_mode = (audio_mode or "ambient").strip().lower()
        if a_mode not in ("ambient", "silent"):
            raise ValueError(f"Unsupported audio mode '{audio_mode}'. Supported: ambient, silent.")
        return {
            "mode": "general",
            "prompt": clean_prompt,
            "duration_seconds": dur,
            "audio_mode": a_mode,
            "quality_mode": q_mode,
            "target_aspect_ratio": ar,
            "target_width": width,
            "target_height": height,
            "max_budget_usd": budget_cap,
        }

    def _validate_quran_inputs(
        self,
        *,
        surah_number: int | None,
        ayah_start: int | None,
        ayah_end: int | None,
        reciter_id: str | None,
        subtitle_languages: list[str] | str | None,
        q_mode: str,
        ar: str,
        width: int,
        height: int,
        budget_cap: float,
        prompt: str,
    ) -> dict[str, Any]:
        if surah_number is None:
            raise ValueError("Please select a Surah (1 to 114).")
        s_num = int(surah_number)
        surah_meta = self.quran.get_surah_metadata(s_num)
        max_ayah = int(surah_meta["ayah_count"])
        a_start = int(ayah_start) if (ayah_start is not None and int(ayah_start) > 0) else 1
        a_end = int(ayah_end) if (ayah_end is not None and int(ayah_end) > 0) else max_ayah

        if a_start < 1 or a_start > max_ayah:
            raise ValueError(
                f"Starting Ayah ({a_start}) is out of range for Surah {s_num} ({surah_meta['name_english']}), which has {max_ayah} Ayahs."
            )
        if a_end < 1 or a_end > max_ayah:
            raise ValueError(
                f"Ending Ayah ({a_end}) is out of range for Surah {s_num} ({surah_meta['name_english']}), which has {max_ayah} Ayahs."
            )
        if a_start > a_end:
            raise ValueError(f"Invalid Ayah range: Starting Ayah ({a_start}) cannot be greater than Ending Ayah ({a_end}).")

        reciter = (reciter_id or self.settings.DEFAULT_RECITER or "ar.alafasy").strip()
        if reciter not in RECITER_CATALOG:
            raise ValueError(f"Unsupported reciter '{reciter}'. Supported: {', '.join(RECITER_CATALOG.keys())}.")

        if subtitle_languages is None:
            langs = list(self.settings.subtitle_language_list)
        elif isinstance(subtitle_languages, str):
            langs = [x.strip().lower() for x in subtitle_languages.split(",") if x.strip()]
        else:
            langs = [str(x).strip().lower() for x in subtitle_languages if str(x).strip()]

        invalid_langs = [x for x in langs if x not in ("ar", "en", "bn")]
        if invalid_langs:
            raise ValueError(f"Unsupported subtitle languages: {invalid_langs}. Supported: ar, en, bn.")
        if not langs:
            langs = ["ar"]

        return {
            "mode": "quran",
            "surah_number": s_num,
            "surah_meta": surah_meta,
            "ayah_start": a_start,
            "ayah_end": a_end,
            "ayah_count": a_end - a_start + 1,
            "reciter_id": reciter,
            "reciter_meta": RECITER_CATALOG[reciter],
            "subtitle_languages": langs,
            "quality_mode": q_mode,
            "target_aspect_ratio": ar,
            "target_width": width,
            "target_height": height,
            "max_budget_usd": budget_cap,
            "user_instructions": (prompt or "").strip(),
        }

    def preview_production_plan(
        self,
        *,
        mode: str = "quran",
        surah_number: int | None = 112,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        subtitle_languages: list[str] | str | None = None,
        prompt: str = "",
        category: str = "",
        visual_style: str = "",
        duration_seconds: float | None = 16.0,
        quality_mode: str | None = "auto",
        target_aspect_ratio: str | None = "16:9",
        max_budget_usd: float | None = None,
        audio_mode: str = "ambient",
    ) -> dict[str, Any]:
        """Builds a pre-launch production summary, model routing plan, and cost estimate without paid API calls."""
        v = self.validate_production_inputs(
            mode=mode,
            surah_number=surah_number,
            ayah_start=ayah_start,
            ayah_end=ayah_end,
            reciter_id=reciter_id,
            subtitle_languages=subtitle_languages,
            prompt=prompt,
            duration_seconds=duration_seconds,
            quality_mode=quality_mode,
            target_aspect_ratio=target_aspect_ratio,
            max_budget_usd=max_budget_usd,
            audio_mode=audio_mode,
        )
        q_mode = v["quality_mode"]
        video_model = self.settings.VIDEO_PREVIEW_MODEL if q_mode == "draft" else self.settings.VIDEO_MODEL
        use_refs = self.settings.ENABLE_REFERENCE_IMAGES and q_mode != "draft"
        models_sel = {
            "director": self.settings.DIRECTOR_MODEL,
            "video": video_model,
            "reference_image": self.settings.IMAGE_MODEL if use_refs else "Disabled (Draft Mode)",
            "quality_critic": self.settings.VISION_MODEL,
        }

        if v["mode"] == "quran":
            s_num, a_start, a_end, a_count = v["surah_number"], v["ayah_start"], v["ayah_end"], v["ayah_count"]
            reciter = v["reciter_id"]
            rec_dir = self.settings.data_dir / "recitations" / reciter / f"surah_{s_num:03d}"
            all_cached = all((rec_dir / f"ayah_{n:03d}.mp3").exists() for n in range(a_start, a_end + 1))
            if a_count <= 20 or all_cached:
                pkg = self.acquire_verified_quran_package(s_num, a_start, a_end, reciter)
                total_dur = float(pkg["total_duration_seconds"])
                dur_src = "Exact Authentic Recitation (Measured via FFprobe)"
                shot_count = sum(
                    max(1, math.ceil((seg.audio_duration_seconds + seg.trailing_pause_seconds) / 8.0))
                    for seg in pkg["verse_segments"]
                )
                if a_count > 12:
                    shot_count = max(1, math.ceil(total_dur / 8.0))
            else:
                total_dur = round(a_count * 6.5, 1)
                dur_src = f"Estimated from {a_count} Ayahs (Exact audio measured on launch)"
                shot_count = max(1, math.ceil(total_dur / 8.0))

            est = self.budget.estimate_production_cost(
                shot_count=shot_count,
                total_duration_seconds=total_dur,
                reference_image_count=max(1, shot_count // 3) if use_refs else 0,
                production_mode=ProductionMode.QURAN,
                max_production_budget_override=v["max_budget_usd"],
                persist=False,
            )
            sp_rag = self.spiritual.retrieve_hybrid_rag_for_range(
                surah_number=s_num,
                ayah_start=a_start,
                ayah_end=a_end,
                use_embeddings=False,
                top_k=4,
            )
            sm = v["surah_meta"]
            return {
                "valid": True,
                "mode": "quran",
                "title": f"Surah {s_num:03d} — {sm['name_english']} ({sm['name_arabic']}) · Ayahs {a_start}–{a_end}",
                "content_summary": f"Surah {s_num} ({sm['name_english']} · {sm['name_translation']}) · Ayahs {a_start}–{a_end} ({a_count} {'Ayah' if a_count == 1 else 'Ayahs'})",
                "reciter_display": v["reciter_meta"]["display_label"],
                "subtitle_languages": v["subtitle_languages"],
                "duration_seconds": total_dur,
                "duration_source": dur_src,
                "planned_shot_count": shot_count,
                "quality_mode": q_mode,
                "target_aspect_ratio": v["target_aspect_ratio"],
                "resolution": f"{v['target_width']}×{v['target_height']} @ {self.settings.TARGET_FPS}fps",
                "models_selected": models_sel,
                "spiritual_preview": sp_rag,
                "estimate": est.model_dump(mode="json"),
            }

        total_dur = float(v["duration_seconds"])
        shot_count = max(1, math.ceil(total_dur / 8.0))
        est = self.budget.estimate_production_cost(
            shot_count=shot_count,
            total_duration_seconds=total_dur,
            reference_image_count=max(1, shot_count // 2) if use_refs else 0,
            production_mode=ProductionMode.GENERAL,
            max_production_budget_override=v["max_budget_usd"],
            persist=False,
        )
        return {
            "valid": True,
            "mode": "general",
            "title": v["prompt"][:90],
            "content_summary": f"{category or 'Cinematic Film'} · {visual_style or 'Photorealistic Nature & Atmosphere'}",
            "audio_mode": v["audio_mode"],
            "duration_seconds": total_dur,
            "duration_source": "AI Director Paced Timeline",
            "planned_shot_count": shot_count,
            "quality_mode": q_mode,
            "target_aspect_ratio": v["target_aspect_ratio"],
            "resolution": f"{v['target_width']}×{v['target_height']} @ {self.settings.TARGET_FPS}fps",
            "models_selected": models_sel,
            "estimate": est.model_dump(mode="json"),
        }

    def acquire_verified_quran_package(
        self,
        surah_number: int,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        production_id: str | None = None,
    ) -> dict[str, Any]:
        """Acquires and verifies Arabic text, English/Bengali translations, Tafsir, and authentic recitation."""
        surah_rec, ayah_rows = self.quran.get_verified_ayahs(
            surah_number, ayah_start=ayah_start, ayah_end=ayah_end
        )
        start_n = ayah_rows[0].ayah_number
        end_n = ayah_rows[-1].ayah_number

        arabic_map = {r.ayah_number: r.text_uthmani for r in ayah_rows}
        hash_map = {r.ayah_number: r.text_hash_sha256 for r in ayah_rows}
        trans_map = self.translations.get_translations_for_range(surah_number, start_n, end_n)
        if any(not trans_map.get(n) for n in range(start_n, end_n + 1)):
            self.translations.sync_surah_translations(surah_number)
            trans_map = self.translations.get_translations_for_range(surah_number, start_n, end_n)

        tafsir_map = self.tafsir.get_tafsir_for_range(surah_number, start_n, end_n)
        if not tafsir_map:
            self.tafsir.sync_surah_tafsir(surah_number)
            tafsir_map = self.tafsir.get_tafsir_for_range(surah_number, start_n, end_n)

        verse_segments = self.recitation.acquire_recitation_for_range(
            surah_number=surah_number,
            ayah_start=start_n,
            ayah_end=end_n,
            reciter_id=reciter_id,
            arabic_texts=arabic_map,
            translations=trans_map,
            tafsirs=tafsir_map,
            production_id=production_id,
        )
        total_dur = round(verse_segments[-1].end_time_seconds + verse_segments[-1].trailing_pause_seconds, 2)
        return {
            "surah_number": surah_number,
            "surah_name_english": surah_rec.name_english,
            "surah_name_arabic": surah_rec.name_arabic,
            "ayah_start": start_n,
            "ayah_end": end_n,
            "ayah_count": len(ayah_rows),
            "arabic_hashes": hash_map,
            "verse_segments": verse_segments,
            "total_duration_seconds": total_dur,
        }

    def estimate_surah(
        self,
        surah_number: int,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        max_shots_override: int | None = None,
    ) -> dict[str, Any]:
        pkg = self.acquire_verified_quran_package(surah_number, ayah_start, ayah_end)
        total_dur = float(pkg["total_duration_seconds"])
        clip_dur = float(self.settings.TARGET_SHOT_DURATION_SECONDS or 8)
        if max_shots_override:
            shot_count = max_shots_override
        elif pkg["ayah_count"] <= 8:
            shot_count = int(pkg["ayah_count"])
        else:
            shot_count = max(1, math.ceil(total_dur / clip_dur))

        ref_imgs = max(1, shot_count // 3) if self.settings.ENABLE_REFERENCE_IMAGES else 0
        est = self.budget.estimate_production_cost(
            shot_count=shot_count,
            total_duration_seconds=total_dur,
            reference_image_count=ref_imgs,
            production_mode=ProductionMode.QURAN,
            persist=True,
        )
        return {
            "surah_number": surah_number,
            "surah_name_english": pkg["surah_name_english"],
            "ayah_range": f"{pkg['ayah_start']}-{pkg['ayah_end']}",
            "ayah_count": pkg["ayah_count"],
            "recitation_duration_seconds": total_dur,
            "planned_shot_count": shot_count,
            "estimate": est.model_dump(mode="json"),
        }

    def prepare_production_package(
        self,
        *,
        mode: str = "quran",
        surah_number: int = 55,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        subtitle_languages: list[str] | str | None = None,
        prompt: str = "",
        category: str = "",
        visual_style: str = "",
        duration_seconds: float = 16.0,
        quality_mode: str | None = "auto",
        target_aspect_ratio: str | None = "16:9",
        max_budget_usd: float | None = None,
        max_shots: int = 12,
    ) -> dict[str, Any]:
        """Prepares complete Storyboard, Production Bible, Timeline, and Cost Report without paid video generation."""
        v = self.validate_production_inputs(
            mode=mode,
            surah_number=surah_number,
            ayah_start=ayah_start,
            ayah_end=ayah_end,
            reciter_id=reciter_id,
            subtitle_languages=subtitle_languages,
            prompt=prompt,
            duration_seconds=duration_seconds,
            quality_mode=quality_mode,
            target_aspect_ratio=target_aspect_ratio,
            max_budget_usd=max_budget_usd,
        )
        if v["mode"] == "quran":
            return self.prepare_flagship_package(
                surah_number=v["surah_number"],
                ayah_start=v["ayah_start"],
                ayah_end=v["ayah_end"],
                max_shots=max_shots,
                reciter_id=v["reciter_id"],
                user_instructions=v["user_instructions"],
                quality_mode=v["quality_mode"],
                max_budget_usd=v["max_budget_usd"],
            )

        full_prompt = v["prompt"]
        if category:
            full_prompt = f"[{category}] {full_prompt}"
        if visual_style:
            full_prompt = f"{full_prompt} — Visual Style: {visual_style}"

        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.create_production_run(
                production_mode="general",
                title=f"Production Package — {v['prompt'][:80]}",
                prompt=full_prompt,
                requested_duration_seconds=v["duration_seconds"],
                quality_mode=v["quality_mode"],
                target_aspect_ratio=v["target_aspect_ratio"],
                target_width=v["target_width"],
                target_height=v["target_height"],
                subtitle_languages="",
                max_budget_usd=v["max_budget_usd"],
                redacted_settings=self.settings.redacted_dict(),
            )
            prod_id = run.id
            repo.transition_production_state(prod_id, ProductionState.VALIDATING, "validating_request")
            repo.transition_production_state(prod_id, ProductionState.PLANNING, "director_package_planning")

        storyboard = self.director.plan_general_production(
            user_prompt=full_prompt,
            target_duration_seconds=v["duration_seconds"],
            production_id=prod_id,
        )
        self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
        timeline = self.timeline_mgr.build_and_persist_timeline(
            production_id=prod_id,
            shots=storyboard.shots,
            verse_segments=None,
        )
        est = self.budget.estimate_production_cost(
            shot_count=len(storyboard.shots),
            total_duration_seconds=storyboard.total_planned_duration_seconds,
            reference_image_count=sum(1 for s in storyboard.shots if s.use_reference_image),
            production_mode=ProductionMode.GENERAL,
            max_production_budget_override=v["max_budget_usd"],
            production_id=prod_id,
            persist=True,
        )
        out_dir = self.settings.output_dir / f"prod_{prod_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "storyboard.json").write_text(
            json.dumps(storyboard.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "timeline.json").write_text(
            json.dumps(timeline, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "cost_report.json").write_text(
            json.dumps(est.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run_rec = repo.get_production(prod_id)
            run_rec.total_duration_seconds = float(storyboard.total_planned_duration_seconds)
            repo.transition_production_state(
                prod_id,
                ProductionState.AWAITING_REVIEW,
                "package_ready_no_paid_video",
                details={"estimated_full_cost_usd": est.total_reserved_cost_usd},
            )
        return {
            "production_id": prod_id,
            "state": ProductionState.AWAITING_REVIEW.value,
            "mode": "general",
            "title": v["prompt"][:80],
            "total_duration_seconds": storyboard.total_planned_duration_seconds,
            "shot_count": len(storyboard.shots),
            "cost_estimate": est.model_dump(mode="json"),
            "package_path": str(out_dir / "storyboard.json"),
        }

    def prepare_flagship_package(
        self,
        surah_number: int = 55,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        max_shots: int = 12,
        reciter_id: str | None = None,
        user_instructions: str = "",
        quality_mode: str | None = None,
        max_budget_usd: float | None = None,
    ) -> dict[str, Any]:
        """Prepares complete flagship production readiness package without overspending budget."""
        pkg = self.acquire_verified_quran_package(surah_number, ayah_start, ayah_end, reciter_id=reciter_id)
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.create_production_run(
                production_mode="quran",
                title=f"Flagship Production — Surah {surah_number} ({pkg['surah_name_english']})",
                surah_number=surah_number,
                ayah_start=pkg["ayah_start"],
                ayah_end=pkg["ayah_end"],
                reciter_id=reciter_id or self.settings.DEFAULT_RECITER,
                quality_mode=quality_mode or self.settings.QUALITY_MODE,
                max_budget_usd=float(max_budget_usd or self.settings.MAX_PRODUCTION_COST_USD),
                redacted_settings=self.settings.redacted_dict(),
            )
            prod_id = run.id
            repo.transition_production_state(prod_id, ProductionState.VALIDATING, "validating_quran_sources")
            repo.transition_production_state(prod_id, ProductionState.PLANNING, "director_flagship_planning")

        if user_instructions and user_instructions.strip():
            default_instructions = user_instructions.strip()
        elif surah_number == 1:
            default_instructions = (
                "Surah Al-Fatihah benchmark production communicating Mercy, Gratitude, Worship, Humility, "
                "Accountability, Dependence upon Allah, and Guidance. Develop a distinct lush natural valley, "
                "temperate rainforest canopy, and crystal mountain river visual identity completely distinct from Al-Ikhlas."
            )
        elif surah_number == 55:
            default_instructions = (
                "Flagship Surah Ar-Rahman production emphasizing cosmic, oceanic, botanical, and atmospheric majesty, "
                "treating the recurring refrain 'So which of the favors of your Lord would you deny?' as an evolving "
                "visual motif across creation rather than repeating identical footage."
            )
        else:
            default_instructions = f"Flagship Surah {surah_number} ({pkg['surah_name_english']}) cinematic production."

        storyboard = self.director.plan_quran_production(
            surah_number=surah_number,
            surah_name_english=pkg["surah_name_english"],
            surah_name_arabic=pkg["surah_name_arabic"],
            verse_segments=pkg["verse_segments"],
            user_instructions=default_instructions,
            max_shots_override=max_shots,
            production_id=prod_id,
        )
        self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
        timeline = self.timeline_mgr.build_and_persist_timeline(
            production_id=prod_id,
            shots=storyboard.shots,
            verse_segments=pkg["verse_segments"],
        )

        full_shot_count = max(1, math.ceil(pkg["total_duration_seconds"] / 8.0))
        est = self.budget.estimate_production_cost(
            shot_count=full_shot_count,
            total_duration_seconds=pkg["total_duration_seconds"],
            reference_image_count=max(1, full_shot_count // 4),
            production_mode=ProductionMode.QURAN,
            production_id=prod_id,
            persist=True,
        )

        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run_rec = repo.get_production(prod_id)
            run_rec.total_duration_seconds = pkg["total_duration_seconds"]
            repo.transition_production_state(
                prod_id,
                ProductionState.AWAITING_REVIEW,
                "flagship_package_ready",
                details={"estimated_full_cost_usd": est.total_reserved_cost_usd},
            )

        out_dir = self.settings.output_dir / f"flagship_surah_{surah_number:03d}_{prod_id[:8]}"
        out_dir.mkdir(parents=True, exist_ok=True)
        sp_eval = self.quality_mgr.evaluate_storyboard_spiritual_quality(
            storyboard.shots, production_id=prod_id
        )
        flagship_manifest = {
            "production_id": prod_id,
            "surah_number": surah_number,
            "surah_name_english": pkg["surah_name_english"],
            "surah_name_arabic": pkg["surah_name_arabic"],
            "ayah_count": pkg["ayah_count"],
            "total_recitation_duration_seconds": pkg["total_duration_seconds"],
            "creative_brief": storyboard.creative_brief.model_dump(mode="json"),
            "visual_identity": storyboard.creative_brief.visual_identity.model_dump(mode="json"),
            "detailed_shot_plan": [s.model_dump(mode="json") for s in storyboard.shots],
            "spiritual_storyboard_evaluation": sp_eval,
            "recitation_timeline_segments": timeline,
            "cost_estimate": est.model_dump(mode="json"),
            "quality_acceptance_criteria": {
                "quality_threshold": self.settings.QUALITY_THRESHOLD,
                "reject_visible_artifacts": self.settings.REJECT_VISIBLE_ARTIFACTS,
                "reject_unintended_text": self.settings.REJECT_UNINTENDED_TEXT,
                "require_religious_review": self.settings.ENABLE_RELIGIOUS_REVIEW,
            },
            "platform_export_plan": PLATFORM_EXPORT_PROFILES,
        }
        pkg_file = out_dir / "flagship_package.json"
        pkg_file.write_text(
            json.dumps(flagship_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (out_dir / "source_provenance.json").write_text(
            json.dumps(
                {
                    "production_id": prod_id,
                    "surah_number": surah_number,
                    "surah_name_english": pkg["surah_name_english"],
                    "surah_name_arabic": pkg["surah_name_arabic"],
                    "ayah_count": pkg["ayah_count"],
                    "arabic_sha256_by_ayah": pkg["arabic_hashes"],
                    "verses": [v.model_dump(mode="json") for v in pkg["verse_segments"]],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (out_dir / "creative_treatment.json").write_text(
            json.dumps(storyboard.creative_brief.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "production_bible.json").write_text(
            json.dumps(
                {
                    "production_id": prod_id,
                    "surah_number": surah_number,
                    "central_creative_intention": storyboard.creative_brief.subject_understanding,
                    "visual_identity": storyboard.creative_brief.visual_identity.model_dump(mode="json"),
                    "sound_design": storyboard.creative_brief.sound_design_direction,
                    "religious_constraints": storyboard.creative_brief.religious_compliance_notes,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (out_dir / "storyboard.json").write_text(
            json.dumps(storyboard.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "timeline.json").write_text(
            json.dumps(timeline, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "cost_report.json").write_text(
            json.dumps(est.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        flagship_manifest["package_path"] = str(pkg_file)
        return flagship_manifest

    def run_quran_production(
        self,
        *,
        surah_number: int,
        ayah_start: int | None = None,
        ayah_end: int | None = None,
        reciter_id: str | None = None,
        subtitle_languages: list[str] | str | None = None,
        target_aspect_ratio: str | None = None,
        enable_environmental_audio: bool | None = None,
        quality_mode: str | None = None,
        user_instructions: str = "",
        max_shots_override: int | None = None,
        max_budget_usd: float | None = None,
        auto_export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        """Executes a complete audio-first Quranic cinematic production from verified sources to final MP4."""
        v = self.validate_production_inputs(
            mode="quran",
            surah_number=surah_number,
            ayah_start=ayah_start,
            ayah_end=ayah_end,
            reciter_id=reciter_id,
            subtitle_languages=subtitle_languages,
            prompt=user_instructions,
            quality_mode=quality_mode,
            target_aspect_ratio=target_aspect_ratio,
            max_budget_usd=max_budget_usd,
        )
        sig = f"quran:{v['surah_number']}:{v['ayah_start']}:{v['ayah_end']}:{v['reciter_id']}"
        if sig in _ACTIVE_LAUNCH_SIGNATURES:
            raise ValueError(
                f"A production for Surah {v['surah_number']} (Ayahs {v['ayah_start']}–{v['ayah_end']}) is already running."
            )
        _ACTIVE_LAUNCH_SIGNATURES.add(sig)
        try:
            pkg = self.acquire_verified_quran_package(
                v["surah_number"], v["ayah_start"], v["ayah_end"], v["reciter_id"]
            )
            q_mode = v["quality_mode"]
            budget_cap = v["max_budget_usd"]
            sub_langs = v["subtitle_languages"]
            ar = v["target_aspect_ratio"]
            width, height = v["target_width"], v["target_height"]

            with session_scope(self.settings) as session:
                repo = ProductionRepository(session)
                run = repo.create_production_run(
                    production_mode="quran",
                    title=f"Surah {v['surah_number']} {pkg['surah_name_english']} ({pkg['ayah_start']}-{pkg['ayah_end']})",
                    surah_number=v["surah_number"],
                    ayah_start=pkg["ayah_start"],
                    ayah_end=pkg["ayah_end"],
                    reciter_id=v["reciter_id"],
                    prompt=v["user_instructions"],
                    requested_duration_seconds=pkg["total_duration_seconds"],
                    quality_mode=q_mode,
                    target_aspect_ratio=ar,
                    target_width=width,
                    target_height=height,
                    subtitle_languages=",".join(sub_langs),
                    max_budget_usd=budget_cap,
                    redacted_settings=self.settings.redacted_dict(),
                )
                prod_id = run.id
                repo.transition_production_state(prod_id, ProductionState.VALIDATING, "validating_quran_sources")

            prod_dir = self.settings.output_dir / f"prod_{prod_id}"
            prod_dir.mkdir(parents=True, exist_ok=True)

            master_wav = prod_dir / "master_recitation.wav"
            audio_res = self.audio_mgr.build_quran_master_audio(
                pkg["verse_segments"],
                master_wav,
                enable_environmental_audio=enable_environmental_audio,
            )
            ass_path = prod_dir / "subtitles.ass"
            srt_path = prod_dir / "subtitles.srt"
            self.subtitle_mgr.generate_quran_subtitles(
                verse_segments=pkg["verse_segments"],
                output_ass_path=ass_path,
                output_srt_path=srt_path,
                languages=sub_langs,
                play_res_x=width,
                play_res_y=height,
                authoritative_arabic_hashes=pkg["arabic_hashes"],
            )

            with session_scope(self.settings) as session:
                repo = ProductionRepository(session)
                run_rec = repo.get_production(prod_id)
                run_rec.master_audio_path = str(master_wav)
                run_rec.subtitle_ass_path = str(ass_path)
                run_rec.subtitle_srt_path = str(srt_path)
                run_rec.total_duration_seconds = float(audio_res["duration_seconds"])
                repo.transition_production_state(prod_id, ProductionState.PLANNING, "director_storyboard_planning")

            storyboard = self.director.plan_quran_production(
                surah_number=v["surah_number"],
                surah_name_english=pkg["surah_name_english"],
                surah_name_arabic=pkg["surah_name_arabic"],
                verse_segments=pkg["verse_segments"],
                user_instructions=v["user_instructions"],
                max_shots_override=max_shots_override,
                production_id=prod_id,
            )
            self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
            timeline = self.timeline_mgr.build_and_persist_timeline(
                production_id=prod_id,
                shots=storyboard.shots,
                verse_segments=pkg["verse_segments"],
            )

            # Write required structured planning and provenance artifacts
            provenance_payload = {
                "production_id": prod_id,
                "surah_number": v["surah_number"],
                "surah_name_english": pkg["surah_name_english"],
                "surah_name_arabic": pkg["surah_name_arabic"],
                "ayah_range": f"{pkg['ayah_start']}-{pkg['ayah_end']}",
                "quran_text_source": self.settings.QURAN_TEXT_SOURCE,
                "translation_editions": self.settings.translation_editions_list,
                "tafsir_sources": self.settings.tafsir_sources_list,
                "recitation_source": self.settings.RECITATION_SOURCE,
                "reciter": v["reciter_id"],
                "arabic_sha256_by_ayah": pkg["arabic_hashes"],
                "verses": [vs.model_dump(mode="json") for vs in pkg["verse_segments"]],
            }
            (prod_dir / "source_provenance.json").write_text(
                json.dumps(provenance_payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            brief_json = storyboard.creative_brief.model_dump(mode="json")
            (prod_dir / "creative_treatment.json").write_text(
                json.dumps(brief_json, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            (prod_dir / "brief.json").write_text(
                json.dumps(brief_json, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            vis = storyboard.creative_brief.visual_identity
            production_bible_payload = {
                "production_id": prod_id,
                "central_creative_intention": storyboard.creative_brief.subject_understanding,
                "verified_source_references": [
                    f"Quran {v['surah_number']}:{vs.ayah_number}" for vs in pkg["verse_segments"]
                ],
                "emotional_progression": vis.emotional_progression,
                "visual_identity": vis.model_dump(mode="json"),
                "color_philosophy": ", ".join(vis.color_palette),
                "lighting_philosophy": vis.lighting_philosophy,
                "camera_language": vis.camera_movement_philosophy,
                "environmental_design": vis.environmental_continuity,
                "recurring_visual_motifs": vis.visual_motifs,
                "editing_philosophy": vis.scene_transition_strategy,
                "sound_design": storyboard.creative_brief.sound_design_direction,
                "religious_constraints": [
                    storyboard.creative_brief.religious_compliance_notes,
                    "Never depict Allah, Prophets, Angels, or literal unseen realms.",
                    "Never alter or synthesize Quranic recitation.",
                    "No background music; authentic recitation is the master timeline.",
                ],
                "continuity_requirements": vis.subject_consistency,
                "quality_acceptance_criteria": f"Weighted rubric >= {self.settings.QUALITY_THRESHOLD}, zero unintended text, zero religious violations.",
            }
            (prod_dir / "production_bible.json").write_text(
                json.dumps(production_bible_payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            (prod_dir / "storyboard.json").write_text(
                json.dumps(storyboard.model_dump(mode="json"), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            (prod_dir / "timeline.json").write_text(
                json.dumps(timeline, indent=2, ensure_ascii=False), encoding="utf-8"
            )

            res = self._execute_storyboard_generation_and_render(
                production_id=prod_id,
                production_mode=ProductionMode.QURAN,
                storyboard=storyboard,
                timeline_segments=timeline,
                master_audio_path=master_wav,
                subtitle_ass_path=ass_path,
                prod_dir=prod_dir,
                max_budget_usd=budget_cap,
            )
            if auto_export_formats and res.get("state") == ProductionState.COMPLETED.value:
                res["exports"] = [
                    self.publisher.export_production(prod_id, format_filter=fmt)
                    for fmt in auto_export_formats
                ]
            return res
        finally:
            _ACTIVE_LAUNCH_SIGNATURES.discard(sig)

    def run_general_production(
        self,
        *,
        prompt: str,
        category: str = "",
        visual_style: str = "",
        duration_seconds: float = 16.0,
        target_aspect_ratio: str | None = None,
        audio_mode: str = "ambient",
        user_instructions: str = "",
        quality_mode: str | None = None,
        max_budget_usd: float | None = None,
        auto_export_formats: list[str] | None = None,
    ) -> dict[str, Any]:
        """Executes a general-purpose cinematic production using the same core engine."""
        v = self.validate_production_inputs(
            mode="general",
            prompt=prompt,
            duration_seconds=duration_seconds,
            quality_mode=quality_mode,
            target_aspect_ratio=target_aspect_ratio,
            max_budget_usd=max_budget_usd,
            audio_mode=audio_mode,
        )
        full_prompt = v["prompt"]
        if category:
            full_prompt = f"[{category}] {full_prompt}"
        if visual_style:
            full_prompt = f"{full_prompt} — Visual Style: {visual_style}"
        if user_instructions and user_instructions.strip():
            full_prompt = f"{full_prompt} — Creative Direction: {user_instructions.strip()}"

        sig = f"general:{v['prompt'][:60]}:{v['duration_seconds']}"
        if sig in _ACTIVE_LAUNCH_SIGNATURES:
            raise ValueError("An identical General cinematic production is already running.")
        _ACTIVE_LAUNCH_SIGNATURES.add(sig)
        try:
            q_mode = v["quality_mode"]
            budget_cap = v["max_budget_usd"]

            with session_scope(self.settings) as session:
                repo = ProductionRepository(session)
                run = repo.create_production_run(
                    production_mode="general",
                    title=v["prompt"][:120] or "General Cinematic Production",
                    prompt=full_prompt,
                    requested_duration_seconds=v["duration_seconds"],
                    quality_mode=q_mode,
                    target_aspect_ratio=v["target_aspect_ratio"],
                    target_width=v["target_width"],
                    target_height=v["target_height"],
                    subtitle_languages="",
                    max_budget_usd=budget_cap,
                    redacted_settings=self.settings.redacted_dict(),
                )
                prod_id = run.id
                repo.transition_production_state(prod_id, ProductionState.VALIDATING, "validating_request")
                repo.transition_production_state(prod_id, ProductionState.PLANNING, "director_storyboard_planning")

            prod_dir = self.settings.output_dir / f"prod_{prod_id}"
            prod_dir.mkdir(parents=True, exist_ok=True)

            storyboard = self.director.plan_general_production(
                user_prompt=full_prompt,
                target_duration_seconds=v["duration_seconds"],
                production_id=prod_id,
            )
            self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
            timeline = self.timeline_mgr.build_and_persist_timeline(
                production_id=prod_id,
                shots=storyboard.shots,
                verse_segments=None,
            )

            total_dur = float(storyboard.total_planned_duration_seconds)
            master_wav = prod_dir / "master_ambient.wav"
            self.audio_mgr.build_ambient_bed_audio(
                total_dur, master_wav, audio_mode=v["audio_mode"]
            )

            with session_scope(self.settings) as session:
                run_rec = ProductionRepository(session).get_production(prod_id)
                run_rec.master_audio_path = str(master_wav)
                run_rec.total_duration_seconds = total_dur

            res = self._execute_storyboard_generation_and_render(
                production_id=prod_id,
                production_mode=ProductionMode.GENERAL,
                storyboard=storyboard,
                timeline_segments=timeline,
                master_audio_path=master_wav,
                subtitle_ass_path=None,
                prod_dir=prod_dir,
                max_budget_usd=budget_cap,
            )
            if auto_export_formats and res.get("state") == ProductionState.COMPLETED.value:
                res["exports"] = [
                    self.publisher.export_production(prod_id, format_filter=fmt)
                    for fmt in auto_export_formats
                ]
            return res
        finally:
            _ACTIVE_LAUNCH_SIGNATURES.discard(sig)

    def _execute_storyboard_generation_and_render(
        self,
        *,
        production_id: str,
        production_mode: ProductionMode,
        storyboard: StoryboardContract,
        timeline_segments: list[dict[str, Any]],
        master_audio_path: Path,
        subtitle_ass_path: Path | None,
        prod_dir: Path,
        max_budget_usd: float,
    ) -> dict[str, Any]:
        ref_count = sum(1 for s in storyboard.shots if s.use_reference_image)
        estimate = self.budget.estimate_production_cost(
            shot_count=len(storyboard.shots),
            total_duration_seconds=storyboard.total_planned_duration_seconds,
            reference_image_count=ref_count,
            production_mode=production_mode,
            max_production_budget_override=max_budget_usd,
            production_id=production_id,
            persist=True,
        )
        if not estimate.within_production_budget or not estimate.within_daily_budget:
            with session_scope(self.settings) as session:
                ProductionRepository(session).transition_production_state(
                    production_id,
                    ProductionState.AWAITING_REVIEW,
                    "budget_limit_exceeded",
                    details=estimate.model_dump(mode="json"),
                    error_message=estimate.feasible_alternative_plan,
                )
            return {
                "production_id": production_id,
                "state": ProductionState.AWAITING_REVIEW.value,
                "estimate": estimate.model_dump(mode="json"),
                "feasible_alternative_plan": estimate.feasible_alternative_plan,
            }

        self.budget.reserve_for_production(production_id, estimate)
        with session_scope(self.settings) as session:
            ProductionRepository(session).transition_production_state(
                production_id, ProductionState.GENERATING, "generating_shots"
            )

        shots_dir = prod_dir / "shots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        segments_dir = prod_dir / "segments"
        segments_dir.mkdir(parents=True, exist_ok=True)

        used_asset_ids: set[str] = set()
        completed_shot_indices: list[int] = []
        requires_human_escalation = False
        quality_scores: list[float] = []

        for shot_plan in storyboard.shots:
            with session_scope(self.settings) as session:
                repo = ProductionRepository(session)
                run_now = repo.get_production(production_id)
                if run_now.state == ProductionState.PAUSED.value:
                    logger.info("Production %s is paused; stopping shot loop.", production_id)
                    return {"production_id": production_id, "state": "paused"}
                shot_rows = {s.shot_index: s for s in repo.list_shots(production_id)}
                shot_rec = shot_rows[shot_plan.shot_index]
                shot_id = shot_rec.id
                if (
                    shot_rec.state == ShotState.APPROVED.value
                    and shot_rec.local_video_path
                    and Path(shot_rec.local_video_path).exists()
                ):
                    completed_shot_indices.append(shot_plan.shot_index)
                    if shot_rec.quality_score:
                        quality_scores.append(shot_rec.quality_score)
                    continue

            ref_img_info = self.visual_mgr.maybe_generate_reference_frame(
                production_id=production_id,
                shot_id=shot_id,
                shot_plan=shot_plan,
                visual_identity=storyboard.creative_brief.visual_identity,
                output_dir=shots_dir,
                aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
            )
            ref_img_path = ref_img_info["local_path"] if ref_img_info else None

            max_retries = int(self.settings.MAX_SHOT_RETRIES)
            attempt = 1
            shot_approved = False

            while attempt <= max_retries + 1 and not shot_approved:
                with session_scope(self.settings) as session:
                    ProductionRepository(session).transition_shot_state(
                        shot_id, ShotState.GENERATING
                    )

                clip_info = self.footage_mgr.acquire_or_generate_shot_clip(
                    production_id=production_id,
                    shot_id=shot_id,
                    shot_plan=shot_plan,
                    attempt_number=attempt,
                    output_dir=shots_dir,
                    aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
                    reference_image_path=ref_img_path,
                    used_asset_ids=used_asset_ids,
                )
                clip_path = Path(clip_info["local_path"])

                with session_scope(self.settings) as session:
                    repo = ProductionRepository(session)
                    repo.transition_shot_state(shot_id, ShotState.GENERATED)
                    repo.transition_shot_state(shot_id, ShotState.REVIEWING)

                tech_res = self.quality_mgr.inspect_technical(
                    clip_path,
                    require_audio=False,
                    min_duration_seconds=2.0,
                    production_id=production_id,
                    shot_id=shot_id,
                )
                cin_res = None
                if tech_res.passed and self.settings.ENABLE_VISUAL_REVIEW:
                    cin_res = self.quality_mgr.inspect_cinematic(
                        clip_path,
                        shot_plan=shot_plan,
                        production_mode=production_mode,
                        production_id=production_id,
                        shot_id=shot_id,
                    )

                decision = self.director.evaluate_shot_and_decide_retry(
                    shot_plan=shot_plan,
                    technical_review=tech_res,
                    cinematic_review=cin_res,
                    attempt_number=attempt,
                    max_retries=max_retries,
                )
                q_score = (
                    cin_res.overall_score
                    if cin_res is not None
                    else (0.95 if tech_res.passed else 0.0)
                )

                if decision["approved"]:
                    ingested = self.assets.ingest_generated_asset(
                        local_file_path=clip_path,
                        asset_type="video_clip",
                        model_id=self.settings.VIDEO_MODEL,
                        generation_prompt=shot_plan.video_generation_prompt,
                        duration_seconds=tech_res.duration_seconds,
                        width=tech_res.width or self.settings.TARGET_WIDTH,
                        height=tech_res.height or self.settings.TARGET_HEIGHT,
                        aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
                        quality_score=q_score,
                        quality_approved=True,
                        gcs_uri=clip_info.get("gcs_uri"),
                        production_id=production_id,
                        shot_id=shot_id,
                    )
                    used_asset_ids.add(ingested["asset_id"])
                    with session_scope(self.settings) as session:
                        repo = ProductionRepository(session)
                        s_row = repo.transition_shot_state(shot_id, ShotState.APPROVED)
                        s_row.local_video_path = str(clip_path)
                        s_row.gcs_video_uri = ingested.get("gcs_uri")
                        s_row.video_asset_id = ingested["asset_id"]
                        s_row.actual_duration_seconds = tech_res.duration_seconds
                        s_row.quality_score = q_score
                    shot_approved = True
                    quality_scores.append(q_score)
                    completed_shot_indices.append(shot_plan.shot_index)
                else:
                    with session_scope(self.settings) as session:
                        repo = ProductionRepository(session)
                        ai_repo = AIExecutionRepository(session)
                        ai_repo.record_retry_decision(
                            production_id=production_id,
                            shot_id=shot_id,
                            attempt_number=attempt,
                            decision=decision["decision"],
                            reason=decision["reason"],
                            revised_prompt=decision["revised_prompt"],
                        )
                        if decision["decision"] == "retry":
                            s_row = repo.transition_shot_state(
                                shot_id,
                                ShotState.RETRY_PENDING,
                                rejection_reason=decision["reason"],
                                revised_prompt=decision["revised_prompt"],
                            )
                            s_row.retry_count += 1
                            shot_plan.video_generation_prompt = decision["revised_prompt"]
                            # Clear reference image on retry so Veo is not locked to a mismatched keyframe
                            ref_img_path = None
                            attempt += 1
                        else:
                            s_row = repo.transition_shot_state(
                                shot_id,
                                ShotState.REJECTED,
                                rejection_reason=decision["reason"],
                            )
                            s_row.local_video_path = str(clip_path)
                            s_row.quality_score = q_score
                            requires_human_escalation = True
                            break

            if self.settings.ENABLE_CHECKPOINTS:
                with session_scope(self.settings) as session:
                    ProductionRepository(session).save_checkpoint(
                        production_id=production_id,
                        checkpoint_key=f"after_shot_{shot_plan.shot_index}",
                        state=ProductionState.GENERATING.value,
                        completed_shot_indices=list(completed_shot_indices),
                    )

        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            repo.transition_production_state(
                production_id, ProductionState.QUALITY_REVIEW, "post_generation_quality_review"
            )
            if requires_human_escalation:
                repo.transition_production_state(
                    production_id,
                    ProductionState.AWAITING_REVIEW,
                    "shots_require_human_review",
                    error_message="One or more shots exhausted retries and require human review.",
                )
                return {
                    "production_id": production_id,
                    "state": ProductionState.AWAITING_REVIEW.value,
                    "error": "One or more shots require human review before final rendering.",
                }

        return self.render_production(production_id)

    def render_production(self, production_id: str) -> dict[str, Any]:
        """Normalizes approved shot clips to timeline segments and renders the final MP4."""
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.get_production(production_id)
            if run.state not in (
                ProductionState.EDITING.value,
                ProductionState.RENDERING.value,
            ):
                repo.transition_production_state(
                    production_id, ProductionState.EDITING, "normalizing_segments"
                )
            shots = repo.list_shots(production_id)
            master_audio = run.master_audio_path
            subtitle_ass = run.subtitle_ass_path

        prod_dir = self.settings.output_dir / f"prod_{production_id}"
        segments_dir = prod_dir / "segments"
        segments_dir.mkdir(parents=True, exist_ok=True)

        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        shot_plans = {s.shot_index: s for s in (storyboard.shots if storyboard else [])}

        normalized_segments: list[Path] = []
        for idx, s_rec in enumerate(shots, start=1):
            if not s_rec.local_video_path or not Path(s_rec.local_video_path).exists():
                raise FileNotFoundError(
                    f"Shot {s_rec.shot_index} does not have a valid local video file."
                )
            sp = shot_plans.get(s_rec.shot_index)
            target_dur = float(
                sp.expected_duration_seconds if sp else s_rec.expected_duration_seconds
            )
            seg_out = segments_dir / f"segment_{idx:03d}.mp4"
            self.editor.normalize_clip_to_segment(
                input_clip_path=s_rec.local_video_path,
                output_segment_path=seg_out,
                target_duration_seconds=target_dur,
                width=self.settings.TARGET_WIDTH,
                height=self.settings.TARGET_HEIGHT,
                fps=self.settings.TARGET_FPS,
                fade_in=(idx == 1),
                fade_out=(idx == len(shots)),
            )
            normalized_segments.append(seg_out)

        with session_scope(self.settings) as session:
            ProductionRepository(session).transition_production_state(
                production_id, ProductionState.RENDERING, "ffmpeg_master_render"
            )

        final_dir = prod_dir / "final"
        final_dir.mkdir(parents=True, exist_ok=True)
        final_mp4 = final_dir / "master.mp4"
        render_res = self.editor.render_master_video(
            production_id=production_id,
            segment_clip_paths=normalized_segments,
            master_audio_path=master_audio or "",
            output_mp4_path=final_mp4,
            subtitle_ass_path=subtitle_ass,
            width=self.settings.TARGET_WIDTH,
            height=self.settings.TARGET_HEIGHT,
            fps=self.settings.TARGET_FPS,
            aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
            require_audio=True,
        )

        # Generate visual contact sheet for human creative & religious review
        shot_clip_files = [
            s.local_video_path for s in shots if s.local_video_path and Path(s.local_video_path).exists()
        ]
        contact_sheet_path = prod_dir / "contact_sheet.jpg"
        self.quality_mgr.generate_contact_sheet(
            shot_clip_paths=shot_clip_files,
            final_video_path=final_mp4,
            output_jpg_path=contact_sheet_path,
        )

        final_gcs_uri: str | None = None
        if self.settings.ENABLE_CLOUD_BACKUP and self.settings.GCS_BUCKET:
            try:
                final_gcs_uri = self.storage.upload_file(
                    final_mp4, f"productions/{production_id}/final/master.mp4"
                )
            except Exception as exc:
                logger.warning("GCS upload of final video note: %s", exc)

        with session_scope(self.settings) as session:
            from sqlalchemy import select
            from ayah.persistence.models import CostEstimateRecord, UsageRecord

            repo = ProductionRepository(session)
            BudgetRepository(session).settle_reservation(production_id)
            run_rec = repo.get_production(production_id)
            run_rec.final_video_path = str(final_mp4)
            run_rec.final_gcs_uri = final_gcs_uri
            run_rec.thumbnail_path = render_res.get("thumbnail_path")
            shot_rows_final = repo.list_shots(production_id)
            shot_scores = [s.quality_score for s in shot_rows_final if s.quality_score]
            if shot_scores:
                run_rec.quality_score = round(sum(shot_scores) / len(shot_scores), 4)
            repo.transition_production_state(
                production_id,
                ProductionState.COMPLETED,
                "completed",
                details={"final_video_path": str(final_mp4), "final_gcs_uri": final_gcs_uri},
            )
            actual_cost = run_rec.actual_cost_usd
            est_cost = run_rec.estimated_cost_usd
            res_cost = run_rec.reserved_budget_usd
            q_score_final = run_rec.quality_score
            rel_status = run_rec.religious_review_status
            hum_status = run_rec.human_review_status

            qa_rows = list(
                session.execute(
                    select(QualityAssessmentRecord).where(
                        QualityAssessmentRecord.production_id == production_id
                    )
                ).scalars().all()
            )
            usage_rows = list(
                session.execute(
                    select(UsageRecord).where(UsageRecord.production_id == production_id)
                ).scalars().all()
            )
            cost_report_payload = {
                "production_id": production_id,
                "estimated_total_reserved_usd": est_cost,
                "reserved_budget_usd": res_cost,
                "actual_recorded_cost_usd": actual_cost,
                "usage_records": [
                    {
                        "model_id": u.model_id,
                        "modality": u.modality,
                        "input_units": u.input_units,
                        "output_units": u.output_units,
                        "unit_type": u.unit_type,
                        "estimated_cost_usd": u.estimated_cost_usd,
                    }
                    for u in usage_rows
                ],
            }
            quality_report_payload = {
                "production_id": production_id,
                "overall_quality_score": q_score_final,
                "religious_review_status": rel_status,
                "human_review_status": hum_status,
                "contact_sheet_path": str(contact_sheet_path),
                "final_technical_review": render_res["technical_review"],
                "assessments": [
                    {
                        "shot_id": q.shot_id,
                        "layer": q.review_layer,
                        "passed": q.passed,
                        "overall_score": q.overall_score,
                        "explanation": q.explanation,
                        "rubric": q.rubric_json,
                    }
                    for q in qa_rows
                ],
            }

        (prod_dir / "cost_report.json").write_text(
            json.dumps(cost_report_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (prod_dir / "quality_report.json").write_text(
            json.dumps(quality_report_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        return {
            "production_id": production_id,
            "state": ProductionState.COMPLETED.value,
            "final_video_path": str(final_mp4),
            "final_gcs_uri": final_gcs_uri,
            "thumbnail_path": render_res.get("thumbnail_path"),
            "actual_cost_usd": actual_cost,
            "quality_score": q_score_final,
            "religious_review_status": rel_status,
            "human_review_status": hum_status,
            "technical_review": render_res["technical_review"],
        }

    def pause_production(self, production_id: str) -> dict[str, Any]:
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.transition_production_state(
                production_id, ProductionState.PAUSED, "user_paused"
            )
            return {"production_id": run.id, "state": run.state}

    def resume_production(self, production_id: str) -> dict[str, Any]:
        """Resumes an interrupted, paused, or awaiting_review production from its last valid checkpoint."""
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.get_production(production_id)
            prod_mode = ProductionMode(run.production_mode)
            master_audio = Path(run.master_audio_path) if run.master_audio_path else None
            sub_ass = Path(run.subtitle_ass_path) if run.subtitle_ass_path else None

        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        if storyboard is None:
            raise ValueError(f"Cannot resume production '{production_id}': storyboard not found.")

        prod_dir = self.settings.output_dir / f"prod_{production_id}"
        if master_audio is None or not master_audio.exists():
            master_audio = prod_dir / "master_ambient.wav"
            self.audio_mgr.build_ambient_bed_audio(
                storyboard.total_planned_duration_seconds, master_audio
            )

        return self._execute_storyboard_generation_and_render(
            production_id=production_id,
            production_mode=prod_mode,
            storyboard=storyboard,
            timeline_segments=[],
            master_audio_path=master_audio,
            subtitle_ass_path=sub_ass,
            prod_dir=prod_dir,
            max_budget_usd=float(self.settings.MAX_PRODUCTION_COST_USD),
        )

    def regenerate_shot(
        self,
        production_id: str,
        shot_index: int,
        revised_prompt: str | None = None,
    ) -> dict[str, Any]:
        """Selectively regenerates a single shot without regenerating approved neighboring shots."""
        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        if storyboard is None:
            raise ValueError(f"Storyboard not found for production '{production_id}'.")

        target_plan = next(
            (s for s in storyboard.shots if s.shot_index == shot_index), None
        )
        if target_plan is None:
            raise ValueError(f"Shot index {shot_index} not found in production '{production_id}'.")

        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            shots = {s.shot_index: s for s in repo.list_shots(production_id)}
            shot_rec = shots[shot_index]
            shot_id = shot_rec.id
            new_attempt = shot_rec.retry_count + 2
            shot_rec.retry_count += 1
            repo.transition_shot_state(
                shot_id,
                ShotState.RETRY_PENDING,
                rejection_reason="selective_regeneration",
                revised_prompt=revised_prompt,
            )
            repo.transition_shot_state(shot_id, ShotState.GENERATING)

        if revised_prompt and revised_prompt.strip():
            target_plan.video_generation_prompt = revised_prompt.strip()

        prod_dir = self.settings.output_dir / f"prod_{production_id}"
        shots_dir = prod_dir / "shots"
        clip_info = self.footage_mgr.acquire_or_generate_shot_clip(
            production_id=production_id,
            shot_id=shot_id,
            shot_plan=target_plan,
            attempt_number=new_attempt,
            output_dir=shots_dir,
            aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
            force_regenerate=True,
        )
        clip_path = Path(clip_info["local_path"])
        tech_res = self.quality_mgr.inspect_technical(
            clip_path, production_id=production_id, shot_id=shot_id
        )
        ingested = self.assets.ingest_generated_asset(
            local_file_path=clip_path,
            asset_type="video_clip",
            model_id=self.settings.VIDEO_MODEL,
            generation_prompt=target_plan.video_generation_prompt,
            duration_seconds=tech_res.duration_seconds,
            width=tech_res.width or self.settings.TARGET_WIDTH,
            height=tech_res.height or self.settings.TARGET_HEIGHT,
            aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
            quality_score=0.95 if tech_res.passed else 0.3,
            quality_approved=tech_res.passed,
            gcs_uri=clip_info.get("gcs_uri"),
            production_id=production_id,
            shot_id=shot_id,
        )
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            repo.transition_shot_state(shot_id, ShotState.GENERATED)
            s_row = repo.transition_shot_state(
                shot_id,
                ShotState.APPROVED if tech_res.passed else ShotState.REJECTED,
            )
            s_row.local_video_path = str(clip_path)
            s_row.gcs_video_uri = ingested.get("gcs_uri")
            s_row.video_asset_id = ingested["asset_id"]
            s_row.actual_duration_seconds = tech_res.duration_seconds
            s_row.quality_score = 0.95 if tech_res.passed else 0.3

        return {
            "production_id": production_id,
            "shot_index": shot_index,
            "shot_id": shot_id,
            "local_video_path": str(clip_path),
            "passed": tech_res.passed,
        }

    def inspect_production(self, production_id: str) -> dict[str, Any]:
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.get_production(production_id)
            shots = repo.list_shots(production_id)
            cp = repo.get_latest_checkpoint(production_id)
            cs_file = self.settings.output_dir / f"prod_{run.id}" / "contact_sheet.jpg"
            return {
                "production_id": run.id,
                "title": run.title,
                "production_mode": run.production_mode,
                "surah_number": run.surah_number,
                "ayah_range": f"{run.ayah_start}-{run.ayah_end}" if run.surah_number else None,
                "state": run.state,
                "current_stage": run.current_stage,
                "error_message": run.error_message,
                "created_at": run.created_at.strftime("%Y-%m-%d %H:%M UTC") if run.created_at else None,
                "completed_at": run.completed_at.strftime("%Y-%m-%d %H:%M UTC") if run.completed_at else None,
                "total_duration_seconds": run.total_duration_seconds,
                "estimated_cost_usd": run.estimated_cost_usd,
                "actual_cost_usd": run.actual_cost_usd,
                "reserved_budget_usd": run.reserved_budget_usd,
                "quality_score": run.quality_score,
                "religious_review_status": run.religious_review_status,
                "human_review_status": run.human_review_status,
                "master_audio_path": run.master_audio_path,
                "final_video_path": run.final_video_path,
                "final_gcs_uri": run.final_gcs_uri,
                "thumbnail_path": run.thumbnail_path,
                "contact_sheet_path": str(cs_file) if cs_file.exists() else None,
                "subtitle_ass_path": run.subtitle_ass_path,
                "subtitle_srt_path": run.subtitle_srt_path,
                "latest_checkpoint": cp.checkpoint_key if cp else None,
                "shots": [
                    {
                        "shot_index": s.shot_index,
                        "state": s.state,
                        "ayah_range": f"{s.ayah_number_start}-{s.ayah_number_end}" if s.ayah_number_start else None,
                        "expected_duration_seconds": s.expected_duration_seconds,
                        "actual_duration_seconds": s.actual_duration_seconds,
                        "retry_count": s.retry_count,
                        "quality_score": s.quality_score,
                        "local_video_path": s.local_video_path,
                        "gcs_video_uri": s.gcs_video_uri,
                        "rejection_reason": s.last_rejection_reason,
                        "prompt": s.video_generation_prompt[:140],
                        "full_prompt": s.video_generation_prompt,
                        "zahir_meaning": (s.shot_plan_json or {}).get("zahir_meaning", ""),
                        "batin_insight": (s.shot_plan_json or {}).get("batin_insight", ""),
                        "isharah_indication": (s.shot_plan_json or {}).get("isharah_indication", ""),
                        "spiritual_concepts": (s.shot_plan_json or {}).get("spiritual_concepts", []),
                        "spiritual_source_references": (s.shot_plan_json or {}).get("spiritual_source_references", []),
                        "visual_storytelling_justification": (s.shot_plan_json or {}).get("visual_storytelling_justification", ""),
                    }
                    for s in shots
                ],
            }









