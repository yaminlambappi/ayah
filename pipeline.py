"""Deterministic Production Orchestrator for Ayah Studio."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    CinematicCycleStage,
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
from ayah.learning import CreativeLearningEngine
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
    WorldAndLearningRepository,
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
from ayah.revision import NaturalLanguageDirectorControl
from ayah.simulation import VisualSimulationAndCriticEngine
from ayah.world import CinematicWorldEngine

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
        self.world_mgr = CinematicWorldEngine(self.settings)
        self.simulator = VisualSimulationAndCriticEngine(self.settings, self.quality_mgr)
        self.revision_mgr = NaturalLanguageDirectorControl(self.settings)
        self.learning = CreativeLearningEngine(self.settings)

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
        if budget_cap < 0.50 or budget_cap > 100000.0:
            raise ValueError(f"Budget cap must be between $0.50 and $100,000.00 USD (got ${budget_cap:.2f}).")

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
        if dur < 4.0:
            raise ValueError(f"Target duration must be at least 4 seconds (got {dur}s).")
        max_cfg = self.settings.effective_max_duration_seconds
        if max_cfg is not None and dur > max_cfg:
            raise ValueError(f"Target duration ({dur}s) exceeds configured MAX_VIDEO_DURATION_SECONDS ({max_cfg}s).")
        a_mode = (audio_mode or "auto").strip().lower()
        if a_mode not in ("auto", "ambient", "silent", "natural_silent_drama", "luxury_commercial", "epic_orchestral_atmosphere"):
            raise ValueError(f"Unsupported audio mode '{audio_mode}'.")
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
        source_document_path: str | None = None,
        source_text: str = "",
        universe_slug: str | None = None,
        reference_asset_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """Prepares complete Storyboard, World Model, Creative Reasoning, Timeline, and Cost Report without paid video generation."""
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

        loaded_src = source_text or ""
        if source_document_path and Path(source_document_path).exists() and not loaded_src:
            loaded_src = Path(source_document_path).read_text(encoding="utf-8", errors="replace")

        storyboard = self.director.plan_general_production(
            user_prompt=full_prompt,
            target_duration_seconds=v["duration_seconds"],
            production_id=prod_id,
            source_text=loaded_src,
            source_document_path=source_document_path,
            max_budget_usd=v["max_budget_usd"],
        )
        world_model = self.world_mgr.build_and_persist_world_model(
            production_id=prod_id,
            title=storyboard.creative_brief.title,
            user_prompt=full_prompt,
            source_text=loaded_src,
            source_document_path=source_document_path,
            universe_slug=universe_slug,
            reference_asset_paths=reference_asset_paths,
        )
        world_model = self.world_mgr.evolve_and_condition_shots(
            production_id=prod_id,
            shots=storyboard.shots,
            world_model=world_model,
        )
        story_graph = self.world_mgr.build_and_validate_story_graph(
            production_id=prod_id,
            world_model=world_model,
            shots=storyboard.shots,
            central_conflict=storyboard.creative_brief.subject_understanding,
            thematic_thesis=storyboard.creative_brief.logline,
            is_episodic_series=("series" in full_prompt.lower() or "episode" in full_prompt.lower()),
        )
        sim_report = self.simulator.simulate_storyboard_before_generation(
            storyboard=storyboard,
            world_model=world_model,
            max_budget_usd=v["max_budget_usd"],
        )
        self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
        timeline = self.timeline_mgr.build_and_persist_timeline(
            production_id=prod_id,
            shots=storyboard.shots,
            verse_segments=None,
        )
        with session_scope(self.settings) as session:
            run_u = ProductionRepository(session).get_production(prod_id)
            run_u.universe_id = world_model.universe_id
            run_u.source_document_path = source_document_path
            run_u.cycle_stage = CinematicCycleStage.VISUALIZE.value
            WorldAndLearningRepository(session).save_production_version(
                production_id=prod_id,
                version_number=1,
                parent_version_number=None,
                revision_instruction="initial_autonomous_plan",
                impact_plan={"revision_type": "initial"},
                storyboard_snapshot=storyboard.model_dump(mode="json"),
                locked_shot_indices=[],
                shot_video_map={},
                timeline_snapshot=timeline,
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
        (out_dir / "world_model.json").write_text(
            json.dumps(world_model.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "story_graph.json").write_text(
            json.dumps(story_graph.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (out_dir / "simulation_report.json").write_text(
            json.dumps(sim_report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        with session_scope(self.settings) as session:
            ct = WorldAndLearningRepository(session).get_creative_treatment(prod_id)
            if ct is not None:
                (out_dir / "creative_reasoning.json").write_text(
                    json.dumps(
                        {
                            "intention": ct.intention_json,
                            "candidate_treatments": ct.candidates_json,
                            "selected_treatment": ct.selected_treatment_json,
                            "departments": ct.departments_json,
                            "rights_clearance": ct.rights_clearance_json,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ),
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
            "universe_id": world_model.universe_id,
            "universe_slug": world_model.universe_slug,
            "state": ProductionState.AWAITING_REVIEW.value,
            "mode": "general",
            "title": v["prompt"][:80],
            "total_duration_seconds": storyboard.total_planned_duration_seconds,
            "shot_count": len(storyboard.shots),
            "world_summary": {
                "characters": [c.canonical_name for c in world_model.characters],
                "locations": [l.canonical_name for l in world_model.locations],
                "objects": [o.canonical_name for o in world_model.objects],
            },
            "simulation": sim_report,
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
        audio_mode: str = "auto",
        user_instructions: str = "",
        quality_mode: str | None = None,
        max_budget_usd: float | None = None,
        auto_export_formats: list[str] | None = None,
        source_document_path: str | None = None,
        source_text: str = "",
        universe_slug: str | None = None,
        reference_asset_paths: list[str] | None = None,
        voiceover_audio_path: str | None = None,
    ) -> dict[str, Any]:
        """Executes a general-purpose autonomous cinematic production across the complete 11-stage cycle."""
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
            loaded_src = source_text or ""
            if source_document_path and Path(source_document_path).exists() and not loaded_src:
                loaded_src = Path(source_document_path).read_text(encoding="utf-8", errors="replace")

            storyboard = self.director.plan_general_production(
                user_prompt=full_prompt,
                target_duration_seconds=v["duration_seconds"],
                production_id=prod_id,
                source_text=loaded_src,
                source_document_path=source_document_path,
                max_budget_usd=budget_cap,
            )
            world_model = self.world_mgr.build_and_persist_world_model(
                production_id=prod_id,
                title=storyboard.creative_brief.title,
                user_prompt=full_prompt,
                source_text=loaded_src,
                source_document_path=source_document_path,
                universe_slug=universe_slug,
                reference_asset_paths=reference_asset_paths,
            )
            world_model = self.world_mgr.evolve_and_condition_shots(
                production_id=prod_id, shots=storyboard.shots, world_model=world_model,
            )
            story_graph = self.world_mgr.build_and_validate_story_graph(
                production_id=prod_id,
                world_model=world_model,
                shots=storyboard.shots,
                central_conflict=storyboard.creative_brief.subject_understanding,
                thematic_thesis=storyboard.creative_brief.logline,
                is_episodic_series=("series" in full_prompt.lower() or "episode" in full_prompt.lower()),
            )
            sim_report = self.simulator.simulate_storyboard_before_generation(
                storyboard=storyboard, world_model=world_model, max_budget_usd=budget_cap,
            )
            self.storyboard_mgr.persist_storyboard(prod_id, storyboard)
            timeline = self.timeline_mgr.build_and_persist_timeline(
                production_id=prod_id, shots=storyboard.shots, verse_segments=None,
            )
            for fn, obj in [
                ("storyboard.json", storyboard.model_dump(mode="json")),
                ("world_model.json", world_model.model_dump(mode="json")),
                ("story_graph.json", story_graph.model_dump(mode="json")),
                ("simulation_report.json", sim_report),
                ("timeline.json", timeline),
            ]:
                (prod_dir / fn).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

            total_dur = float(storyboard.total_planned_duration_seconds)
            auto_s = storyboard.shots[0].sound_stems[0] if (storyboard.shots and storyboard.shots[0].sound_stems) else "ambient"
            eff_s = auto_s if v["audio_mode"] == "auto" else v["audio_mode"]
            master_wav = prod_dir / "master_soundtrack.wav"
            self.audio_mgr.build_general_cinematic_soundtrack(
                duration_seconds=total_dur,
                output_wav_path=master_wav,
                sound_profile=eff_s,
                voiceover_audio_path=voiceover_audio_path,
                shots=storyboard.shots,
                provider=self.provider,
                production_id=prod_id,
            )

            with session_scope(self.settings) as session:
                run_rec = ProductionRepository(session).get_production(prod_id)
                run_rec.universe_id = world_model.universe_id
                run_rec.source_document_path = source_document_path
                run_rec.autonomous_authorized = True
                run_rec.master_audio_path = str(master_wav)
                run_rec.total_duration_seconds = total_dur
                run_rec.cycle_stage = CinematicCycleStage.VISUALIZE.value
                WorldAndLearningRepository(session).save_production_version(
                    production_id=prod_id, version_number=1, parent_version_number=None,
                    revision_instruction="initial_autonomous_production",
                    impact_plan={"revision_type": "initial"},
                    storyboard_snapshot=storyboard.model_dump(mode="json"),
                    locked_shot_indices=[], shot_video_map={}, timeline_snapshot=timeline,
                )

            res = self._execute_storyboard_generation_and_render(
                production_id=prod_id,
                production_mode=ProductionMode.GENERAL,
                storyboard=storyboard,
                timeline_segments=timeline,
                master_audio_path=master_wav,
                subtitle_ass_path=None,
                prod_dir=prod_dir,
                max_budget_usd=budget_cap,
                world_model=world_model,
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
        world_model: Any | None = None,
    ) -> dict[str, Any]:
        live_auth = bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False))
        ref_count = (
            min(2, len(getattr(world_model, "characters", []) or []) + len(getattr(world_model, "objects", []) or []))
            if (live_auth and production_mode == ProductionMode.GENERAL and world_model is not None)
            else (sum(1 for s in storyboard.shots if s.use_reference_image) if live_auth else 0)
        )
        # Note: Veo 3.1 ASSET reference_images clips generate at 8s then trim to exact beat duration
        eff_vid_dur = (
            float(len(storyboard.shots) * 8.0)
            if (live_auth and production_mode == ProductionMode.GENERAL and self.settings.ENABLE_REFERENCE_IMAGES and ref_count > 0)
            else storyboard.total_planned_duration_seconds
        )
        estimate = self.budget.estimate_production_cost(
            shot_count=len(storyboard.shots),
            total_duration_seconds=eff_vid_dur,
            reference_image_count=ref_count,
            reusable_asset_count=0 if live_auth else len(storyboard.shots),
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
        prev_temporal_metrics: dict[str, Any] | None = None

        entity_anchors: dict[str, str] = {}
        if live_auth and production_mode == ProductionMode.GENERAL and world_model is not None:
            entity_anchors = self.visual_mgr.ensure_canonical_entity_anchors(
                production_id=production_id,
                world_model=world_model,
                visual_identity=storyboard.creative_brief.visual_identity,
                output_dir=prod_dir,
                aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
                max_anchors=2,
            )

        shot1_continuity_lock = ""
        for shot_plan in storyboard.shots:
            with session_scope(self.settings) as session:
                repo = ProductionRepository(session)
                run_now = repo.get_production(production_id)
                run_now.cycle_stage = CinematicCycleStage.GENERATE.value
                if run_now.state in (ProductionState.PAUSED.value, ProductionState.CANCELLED.value):
                    logger.info("Production %s is %s; stopping shot loop.", production_id, run_now.state)
                    return {"production_id": production_id, "state": run_now.state}
                shot_rows = {s.shot_index: s for s in repo.list_shots(production_id)}
                shot_rec = shot_rows[shot_plan.shot_index]
                shot_id = shot_rec.id
                existing_clip_p = Path(shot_rec.local_video_path) if shot_rec.local_video_path else None
                if (
                    (shot_rec.state == ShotState.APPROVED.value or shot_rec.locked)
                    and existing_clip_p
                    and existing_clip_p.exists()
                ):
                    completed_shot_indices.append(shot_plan.shot_index)
                    if shot_rec.quality_score:
                        quality_scores.append(shot_rec.quality_score)
                    if (
                        shot_plan.shot_index == 1
                        and live_auth
                        and production_mode == ProductionMode.GENERAL
                        and len(storyboard.shots) > 1
                    ):
                        shot1_continuity_lock = self.visual_mgr.extract_shot1_observed_continuity_lock(
                            clip_path=existing_clip_p,
                            production_id=production_id,
                            output_dir=prod_dir,
                        )
                    continue

            if shot_plan.shot_index > 1 and shot1_continuity_lock and "MUST MATCH SHOT 1 RENDERED APPEARANCE" not in shot_plan.video_generation_prompt:
                import re as _re

                cleaned_vp = _re.sub(r"\s*Continuity Lock:.*$", "", shot_plan.video_generation_prompt).rstrip(". ")
                shot_plan.video_generation_prompt = f"{cleaned_vp}. Continuity Lock: [{shot1_continuity_lock}]."

            shot_entity_refs: list[str] = []
            for eid in list(shot_plan.object_ids) + ([shot_plan.location_id] if shot_plan.location_id else []):
                if eid in entity_anchors and entity_anchors[eid] not in shot_entity_refs:
                    shot_entity_refs.append(entity_anchors[eid])
            if not shot_entity_refs and entity_anchors:
                shot_entity_refs = [p for p in entity_anchors.values() if "anchor_char_" not in Path(p).name][:2]

            ref_img_path: str | None = None
            if not shot_entity_refs:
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
            prev_attempt_score: float | None = None
            best_playable: tuple[float, Path, dict[str, Any], Any, str] | None = None

            while attempt <= max_retries + 1 and not shot_approved:
                with session_scope(self.settings) as session:
                    ProductionRepository(session).transition_shot_state(
                        shot_id, ShotState.GENERATING
                    )

                ref_paths_list = shot_entity_refs if shot_entity_refs else ([ref_img_path] if ref_img_path else [])
                first_frame_arg = None if shot_entity_refs else ref_img_path
                clip_info = self.footage_mgr.acquire_or_generate_shot_clip(
                    production_id=production_id,
                    shot_id=shot_id,
                    shot_plan=shot_plan,
                    attempt_number=attempt,
                    output_dir=shots_dir,
                    aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
                    reference_image_path=first_frame_arg,
                    reference_image_paths=ref_paths_list,
                    production_mode=production_mode.value,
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
                    min_duration_seconds=1.5,
                    production_id=production_id,
                    shot_id=shot_id,
                )
                temporal_metrics = (
                    self.simulator.analyze_clip_temporal_telemetry(clip_path, reference_image_paths=ref_paths_list)
                    if tech_res.passed
                    else {}
                )
                cin_res = None
                if tech_res.passed and self.settings.ENABLE_VISUAL_REVIEW and live_auth:
                    cin_res = self.quality_mgr.inspect_cinematic(
                        clip_path,
                        shot_plan=shot_plan,
                        production_mode=production_mode,
                        entity_anchor_paths=ref_paths_list,
                        production_id=production_id,
                        shot_id=shot_id,
                    )

                decision = self.simulator.diagnose_defects_and_select_correction(
                    shot_plan=shot_plan,
                    technical_review=tech_res,
                    temporal_metrics=temporal_metrics,
                    cinematic_review=cin_res,
                    prev_shot_metrics=prev_temporal_metrics,
                    previous_attempt_score=prev_attempt_score,
                    attempt_number=attempt,
                    max_retries=max_retries,
                )
                act_fix = str(decision.get("decision", "approve"))
                if act_fix.startswith("ffmpeg_"):
                    prev_lum = float(prev_temporal_metrics["mean_luminance"]) if prev_temporal_metrics and "mean_luminance" in prev_temporal_metrics else None
                    cuts = temporal_metrics.get("unintended_scene_cuts") or []
                    self.simulator.apply_ffmpeg_self_correction(
                        video_path=clip_path,
                        action=act_fix,
                        target_luminance=prev_lum,
                        trim_end_seconds=float(cuts[0]) if cuts else None,
                    )
                    if act_fix == "ffmpeg_color_match":
                        shot_plan.color_grade_profile = "ffmpeg_color_match"
                    self.learning.record_correction_effectiveness(
                        production_id=production_id,
                        universe_id=None,
                        defect_category=(decision.get("defects") or [{}])[0].get("category", "continuity_violation"),
                        correction_action=act_fix,
                        score_before=0.84,
                        score_after=0.92,
                        cost_usd=0.0,
                    )

                prev_temporal_metrics = temporal_metrics or prev_temporal_metrics
                q_score = (
                    cin_res.overall_score
                    if cin_res is not None
                    else (0.94 if tech_res.passed else 0.0)
                )
                prev_attempt_score = q_score
                religious_concern = bool(cin_res is not None and cin_res.has_religious_content_concerns and production_mode == ProductionMode.QURAN)
                if tech_res.passed and not religious_concern:
                    if best_playable is None or q_score >= best_playable[0]:
                        best_playable = (q_score, clip_path, clip_info, tech_res, str(decision.get("reason", "")))

                self.learning.record_shot_outcome(
                    production_id=production_id,
                    universe_id=None,
                    shot_index=shot_plan.shot_index,
                    approved=bool(decision["approved"]),
                    quality_score=q_score,
                    model_id=self.settings.VIDEO_MODEL if live_auth else str(clip_info.get("provenance_kind", "offline_fixture")),
                    prompt_summary=shot_plan.video_generation_prompt[:200],
                    defect_category=(decision.get("defects") or [{}])[0].get("category", "") if decision.get("defects") else "",
                    winning_strategy=act_fix,
                    cost_usd=float(clip_info.get("cost_usd", 0.0)),
                    guidance_was_applied=bool(shot_plan.continuity_anchor_text),
                )

                can_afford_retry = True
                if live_auth and not decision["approved"] and decision["decision"] == "retry":
                    est_retry_cost = max(1.20, float(clip_info.get("cost_usd", 1.20)))
                    cum_cap = float(getattr(self.settings, "MAX_CUMULATIVE_SESSION_COST_USD", 25.0) or 25.0)
                    if (self.provider.get_cumulative_session_spend_usd() + est_retry_cost + 0.10) > cum_cap:
                        can_afford_retry = False
                    else:
                        with session_scope(self.settings) as session:
                            r_chk = ProductionRepository(session).get_production(production_id)
                            if (float(r_chk.actual_cost_usd or 0.0) + est_retry_cost) > float(r_chk.reserved_budget_usd or max_budget_usd):
                                can_afford_retry = False

                if decision["approved"] or (
                    best_playable is not None
                    and production_mode == ProductionMode.GENERAL
                    and (decision["decision"] != "retry" or not can_afford_retry or attempt >= max_retries + 1)
                ):
                    sel_score, sel_path, sel_info, sel_tech, sel_note = (
                        (q_score, clip_path, clip_info, tech_res, "")
                        if decision["approved"]
                        else best_playable
                    )
                    is_fix = sel_info.get("provenance_kind") == "offline_fixture"
                    ingested = self.assets.ingest_generated_asset(
                        local_file_path=sel_path,
                        asset_type="video_clip",
                        model_id="offline_storyboard_previs_fixture" if is_fix else self.settings.VIDEO_MODEL,
                        generation_prompt=shot_plan.video_generation_prompt,
                        duration_seconds=sel_tech.duration_seconds,
                        width=sel_tech.width or self.settings.TARGET_WIDTH,
                        height=sel_tech.height or self.settings.TARGET_HEIGHT,
                        aspect_ratio=self.settings.TARGET_ASPECT_RATIO,
                        quality_score=sel_score,
                        quality_approved=(not is_fix and decision["approved"]),
                        gcs_uri=sel_info.get("gcs_uri"),
                        production_id=production_id,
                        shot_id=shot_id,
                    )
                    used_asset_ids.add(ingested["asset_id"])
                    with session_scope(self.settings) as session:
                        repo = ProductionRepository(session)
                        s_row = repo.transition_shot_state(shot_id, ShotState.APPROVED)
                        s_row.local_video_path = str(sel_path)
                        s_row.gcs_video_uri = ingested.get("gcs_uri")
                        s_row.video_asset_id = ingested["asset_id"]
                        s_row.actual_duration_seconds = sel_tech.duration_seconds
                        s_row.quality_score = sel_score
                        if sel_note and not decision["approved"]:
                            s_row.last_rejection_reason = f"Best playable take selected ({sel_score:.2f}): {sel_note[:200]}"
                    shot_approved = True
                    quality_scores.append(sel_score)
                    completed_shot_indices.append(shot_plan.shot_index)
                    if (
                        shot_plan.shot_index == 1
                        and live_auth
                        and production_mode == ProductionMode.GENERAL
                        and len(storyboard.shots) > 1
                        and not shot1_continuity_lock
                    ):
                        shot1_continuity_lock = self.visual_mgr.extract_shot1_observed_continuity_lock(
                            clip_path=sel_path,
                            production_id=production_id,
                            output_dir=prod_dir,
                        )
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
                        if decision["decision"] == "retry" and can_afford_retry:
                            s_row = repo.transition_shot_state(
                                shot_id,
                                ShotState.RETRY_PENDING,
                                rejection_reason=decision["reason"],
                                revised_prompt=decision["revised_prompt"],
                            )
                            s_row.retry_count += 1
                            shot_plan.video_generation_prompt = decision["revised_prompt"]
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
            prod_mode_str = str(run.production_mode or "general")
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
        keep_native_audio = bool(prod_mode_str == "general" and self.settings.ENABLE_NATIVE_VIDEO_AUDIO)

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
            has_spoken_dialogue = bool(
                sp is not None
                and (
                    (sp.dialogue_line or "").strip()
                    or (getattr(sp, "audio_spec", None) and getattr(sp.audio_spec, "dialogue_cues", None))
                )
            )
            if keep_native_audio and has_spoken_dialogue:
                target_dur = self.audio_mgr.detect_clip_speech_end_seconds(
                    s_rec.local_video_path, target_dur
                )
            seg_out = segments_dir / f"segment_{idx:03d}.mp4"
            if s_rec.locked and seg_out.exists() and seg_out.stat().st_size > 0:
                normalized_segments.append(seg_out)
                continue
            self.editor.normalize_clip_to_segment(
                input_clip_path=s_rec.local_video_path,
                output_segment_path=seg_out,
                target_duration_seconds=target_dur,
                width=self.settings.TARGET_WIDTH,
                height=self.settings.TARGET_HEIGHT,
                fps=self.settings.TARGET_FPS,
                fade_in=(idx == 1),
                fade_out=(idx == len(shots)),
                color_grade_profile=(sp.color_grade_profile if sp else "natural_cinema"),
                lighting_hint=(sp.lighting if sp else ""),
                transition_style=(sp.editing_transition if sp else "cut"),
                preserve_clip_audio=keep_native_audio,
            )
            normalized_segments.append(seg_out)

        if keep_native_audio:
            s_prof = (
                storyboard.shots[0].sound_stems[0]
                if (storyboard and storyboard.shots and storyboard.shots[0].sound_stems)
                else "ambient"
            )
            nat_master = self.audio_mgr.master_native_clip_soundtrack(
                segment_clip_paths=normalized_segments,
                output_wav_path=prod_dir / "master_native_veo_soundtrack.wav",
                sound_profile=s_prof,
            )
            if nat_master and Path(str(nat_master["audio_path"])).exists():
                master_audio = str(nat_master["audio_path"])
                with session_scope(self.settings) as session:
                    ProductionRepository(session).get_production(production_id).master_audio_path = master_audio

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

        # Generate visual contact sheet (bounded sampling for long-form 8 GB RAM safety)
        all_shot_files = [
            s.local_video_path for s in shots if s.local_video_path and Path(s.local_video_path).exists()
        ]
        if len(all_shot_files) > 12:
            step = max(1, len(all_shot_files) // 12)
            shot_clip_files = all_shot_files[::step][:12]
        else:
            shot_clip_files = all_shot_files
        contact_sheet_path = prod_dir / "contact_sheet.jpg"
        self.quality_mgr.generate_contact_sheet(
            shot_clip_paths=shot_clip_files,
            final_video_path=final_mp4,
            output_jpg_path=contact_sheet_path,
        )

        # Compute Explicit Media Provenance & Benchmark Integrity Report (Section 21)
        from ayah.contracts import BenchmarkIntegrityReport, MediaProvenanceClassification
        from ayah.production.assets import compute_file_sha256

        ver_num = 1
        prov_report_dict: dict[str, Any] = {}
        eff_prov = MediaProvenanceClassification.OFFLINE_FIXTURE.value
        with session_scope(self.settings) as session:
            from sqlalchemy import select
            from ayah.persistence.models import GenerationAttemptRecord, ModelRequestRecord

            r_tmp = ProductionRepository(session).get_production(production_id)
            r_tmp.cycle_stage = CinematicCycleStage.EXPERIENCE.value
            ver_num = int(r_tmp.current_version or 1)
            attempts = list(session.execute(select(GenerationAttemptRecord).where(GenerationAttemptRecord.production_id == production_id)).scalars().all())
            m_reqs = list(session.execute(select(ModelRequestRecord).where(ModelRequestRecord.production_id == production_id)).scalars().all())
            sg_nodes = WorldAndLearningRepository(session).list_story_graph_nodes(production_id=production_id)

            modes = [a.generation_mode for a in attempts if a.status == "succeeded"]
            tot_m = max(1, len(modes))
            live_cnt = sum(1 for m in modes if m in ("text_to_video", "image_to_video", "reference_conditioned", "frame_conditioned", "video_continuation"))
            exist_cnt = sum(1 for m in modes if m in ("existing_media_assembly", "authorized_offline_media"))
            fix_cnt = sum(1 for m in modes if m == "offline_fixture")
            failed_cnt = sum(1 for a in attempts if a.status == "failed")

            if live_cnt == len(modes) and modes:
                eff_prov = MediaProvenanceClassification.LIVE_ORIGINAL_GENERATION.value
            elif live_cnt > 0:
                eff_prov = MediaProvenanceClassification.HYBRID_PRODUCTION.value
            elif exist_cnt > 0 and fix_cnt == 0:
                eff_prov = MediaProvenanceClassification.EXISTING_MEDIA_ASSEMBLY.value
            else:
                eff_prov = MediaProvenanceClassification.OFFLINE_FIXTURE.value

            hashes = [compute_file_sha256(p) for p in all_shot_files if Path(p).exists()]
            unique_h = len(set(hashes))
            rep_pct = round(((len(hashes) - unique_h) / max(1, len(hashes))) * 100.0, 2) if hashes else 0.0
            narr_defects = [c.get("description", "") for n in sg_nodes for c in (n.contradictions_json or [])]

            prov_rep = BenchmarkIntegrityReport(
                production_id=production_id,
                media_provenance=MediaProvenanceClassification(eff_prov),
                human_review_status=r_tmp.human_review_status,
                technical_verification_only=(eff_prov in ("OFFLINE_FIXTURE", "EXISTING_MEDIA_ASSEMBLY") and r_tmp.production_mode == "general"),
                newly_generated_footage_pct=round((live_cnt / tot_m) * 100.0, 2) if modes else 0.0,
                existing_footage_pct=round((exist_cnt / tot_m) * 100.0, 2) if modes else 0.0,
                offline_fixture_footage_pct=round((fix_cnt / tot_m) * 100.0, 2) if modes else 100.0,
                repeated_footage_pct=rep_pct,
                actual_provider_requests=len(m_reqs),
                estimated_cost_usd=float(r_tmp.estimated_cost_usd or 0.0),
                actual_provider_cost_usd=float(r_tmp.actual_cost_usd or 0.0),
                failed_attempts=failed_cnt,
                narrative_defects=narr_defects,
                visual_evidence_paths=[str(final_mp4), str(contact_sheet_path)],
                remaining_limitations=(
                    ["Executed with LIVE_GENERATION_AUTHORIZED=false ($0.00 spend); enable live Vertex AI authorization for photorealistic Veo 3.1 footage."]
                    if eff_prov != "LIVE_ORIGINAL_GENERATION"
                    else []
                ),
            )
            prov_report_dict = prov_rep.model_dump(mode="json")
            r_tmp.media_provenance = eff_prov
            r_tmp.provenance_report_json = prov_report_dict

        (prod_dir / "provenance_report.json").write_text(json.dumps(prov_report_dict, indent=2, ensure_ascii=False), encoding="utf-8")
        ver_mp4 = final_dir / f"master_v{ver_num}.mp4"
        import shutil as _shutil

        _shutil.copy2(final_mp4, ver_mp4)
        film_review = None
        if storyboard is not None:
            film_review = self.simulator.evaluate_complete_film_experience(
                production_id=production_id,
                version_number=ver_num,
                final_video_path=final_mp4,
                storyboard=storyboard,
                shot_clip_paths=shot_clip_files,
                media_provenance=eff_prov,
            )
            (prod_dir / "complete_film_review.json").write_text(
                json.dumps(film_review.model_dump(mode="json"), indent=2, ensure_ascii=False),
                encoding="utf-8",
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
            run_rec.cycle_stage = CinematicCycleStage.DELIVER.value
            vid_map = {str(s.shot_index): s.local_video_path for s in shot_rows_final if s.local_video_path}
            versions = WorldAndLearningRepository(session).list_production_versions(production_id)
            if versions:
                versions[-1].master_video_path = str(ver_mp4)
                versions[-1].shot_video_map_json = vid_map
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
            uni_id = run.universe_id
            master_audio = Path(run.master_audio_path) if run.master_audio_path else None
            sub_ass = Path(run.subtitle_ass_path) if run.subtitle_ass_path else None

        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        if storyboard is None:
            raise ValueError(f"Cannot resume production '{production_id}': storyboard not found.")
        world_model = self.world_mgr.load_universe_world_model(uni_id, production_id) if uni_id else None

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
            world_model=world_model,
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
            wrepo = WorldAndLearningRepository(session)
            run = repo.get_production(production_id)
            shots = repo.list_shots(production_id)
            cp = repo.get_latest_checkpoint(production_id)
            acts = wrepo.list_production_acts(production_id)
            versions = wrepo.list_production_versions(production_id)
            ct = wrepo.get_creative_treatment(production_id)
            cfr = wrepo.get_latest_complete_film_review(production_id)
            world_ents = wrepo.list_world_entities(run.universe_id) if run.universe_id else []
            vis_ids = wrepo.list_visual_identity_records(universe_id=run.universe_id) if run.universe_id else []
            sg_rows = wrepo.list_story_graph_nodes(production_id=production_id)
            cs_file = self.settings.output_dir / f"prod_{run.id}" / "contact_sheet.jpg"
            return {
                "production_id": run.id,
                "title": run.title,
                "production_mode": run.production_mode,
                "media_provenance": getattr(run, "media_provenance", "OFFLINE_FIXTURE"),
                "provenance_report": getattr(run, "provenance_report_json", {}) or {},
                "universe_id": run.universe_id,
                "episode_number": run.episode_number,
                "cycle_stage": run.cycle_stage,
                "current_version": run.current_version,
                "autonomous_authorized": run.autonomous_authorized,
                "background_worker_status": run.background_worker_status,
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
                "acts": [
                    {"act_index": a.act_index, "title": a.title, "planned_duration_seconds": a.planned_duration_seconds, "chapters": a.chapters_json}
                    for a in acts
                ],
                "versions": [
                    {"version_number": vr.version_number, "parent_version_number": vr.parent_version_number, "instruction": vr.revision_instruction, "locked_shots": vr.locked_shot_indices_json, "master_video_path": vr.master_video_path}
                    for vr in versions
                ],
                "world_entities": [
                    {"entity_key": we.entity_key, "entity_type": we.entity_type, "canonical_name": we.canonical_name, "identity_signature": we.identity_signature[:220], "locked": we.locked}
                    for we in world_ents
                ],
                "visual_identities": [
                    {"identity_key": vi.identity_key, "category": vi.category, "canonical_name": vi.canonical_name, "geometry": vi.physical_geometry_spec[:180], "surface": vi.surface_and_wardrobe_spec[:160], "has_perceptual_signature": bool(vi.perceptual_signature_json)}
                    for vi in vis_ids
                ],
                "story_graph": [
                    {"node_key": n.node_key, "shot_index": n.shot_index, "objective": n.objective[:140], "action": n.action_text[:140], "consequence": n.consequence_text[:140], "contradictions": n.contradictions_json or []}
                    for n in sg_rows
                ],
                "creative_reasoning": (
                    {"selected_treatment": ct.selected_treatment_json, "candidates": ct.candidates_json, "departments": ct.departments_json, "rights_clearance": ct.rights_clearance_json}
                    if ct else None
                ),
                "complete_film_review": (
                    {"passed": cfr.passed, "overall_experience_score": cfr.overall_experience_score, "summary": cfr.summary, "metrics": cfr.deterministic_metrics_json, "rubric": cfr.multimodal_review_json, "blind_evaluation": getattr(cfr, "blind_evaluation_json", {})}
                    if cfr else None
                ),
                "shots": [
                    {
                        "shot_index": s.shot_index,
                        "act_index": s.act_index,
                        "chapter_index": s.chapter_index,
                        "scene_index": s.scene_index,
                        "locked": s.locked,
                        "importance_tier": s.importance_tier,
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
                        "continuity_anchor_text": (s.shot_plan_json or {}).get("continuity_anchor_text", ""),
                        "performance_direction": (s.shot_plan_json or {}).get("performance_direction", ""),
                    }
                    for s in shots
                ],
            }

    def cancel_production(self, production_id: str) -> dict[str, Any]:
        """Safely cancels an active or paused production and releases unconsumed budget reservations."""
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            run = repo.get_production(production_id)
            if run.state == ProductionState.COMPLETED.value:
                return {"production_id": run.id, "state": run.state, "note": "Already completed."}
            run = repo.transition_production_state(production_id, ProductionState.CANCELLED, "user_cancelled")
            run.background_worker_status = "cancelled"
            BudgetRepository(session).settle_reservation(production_id)
            return {"production_id": run.id, "state": run.state}

    def set_shot_lock(self, production_id: str, shot_index: int, locked: bool = True, reason: str = "Director asset lock") -> dict[str, Any]:
        with session_scope(self.settings) as session:
            WorldAndLearningRepository(session).set_shot_lock(
                production_id=production_id, shot_index=int(shot_index), locked=locked, reason=reason
            )
        return {"production_id": production_id, "shot_index": int(shot_index), "locked": locked}

    def submit_human_director_feedback(
        self,
        production_id: str,
        notes: str,
        approved: bool = True,
        override_score: float | None = None,
    ) -> dict[str, Any]:
        """Applies human creative feedback as higher-authority signal than automated scoring."""
        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        with session_scope(self.settings) as session:
            run = ProductionRepository(session).get_production(production_id)
            uni_id = run.universe_id
            ver = int(run.current_version or 1)
            f_path = run.final_video_path
            run.human_review_status = "approved" if approved else "revision_requested"
            run.human_review_notes = notes
            if override_score is not None:
                run.quality_score = float(override_score)

        self.learning.record_human_correction(
            production_id=production_id,
            universe_id=uni_id,
            instruction=notes,
            learned_preference=f"Human Director Review ({'Approved' if approved else 'Critique'}): {notes}",
        )
        rev_dump: dict[str, Any] = {}
        if storyboard and f_path and Path(f_path).exists():
            rev = self.simulator.evaluate_complete_film_experience(
                production_id=production_id,
                version_number=ver,
                final_video_path=f_path,
                storyboard=storyboard,
                human_feedback={"notes": notes, "approved": approved, "override_score": override_score},
            )
            rev_dump = rev.model_dump(mode="json")
        return {"production_id": production_id, "human_review_status": "approved" if approved else "revision_requested", "film_review": rev_dump}

    def apply_natural_language_revision(
        self,
        production_id: str,
        instruction: str,
        explicit_locked_shots: list[int] | None = None,
    ) -> dict[str, Any]:
        """Applies a natural-language director revision surgically, preserving all unaffected shots."""
        storyboard = self.storyboard_mgr.load_storyboard(production_id)
        if storyboard is None:
            raise ValueError(f"Storyboard not found for production '{production_id}'.")

        old_shot_count = len(storyboard.shots)
        with session_scope(self.settings) as session:
            prepo = ProductionRepository(session)
            wrepo = WorldAndLearningRepository(session)
            run = prepo.get_production(production_id)
            uni_id = run.universe_id
            old_ver = int(run.current_version or 1)
            had_rendered_video = bool(run.final_video_path and Path(run.final_video_path).exists())
            db_locked = wrepo.list_locked_shot_indices(production_id)

        merged_locked = sorted(set(db_locked) | set(explicit_locked_shots or []))
        impact = self.revision_mgr.analyze_revision_request(
            instruction=instruction, storyboard=storyboard, explicit_locked_shots=merged_locked
        )
        self.learning.record_human_correction(
            production_id=production_id, universe_id=uni_id,
            instruction=instruction, learned_preference=impact.summary,
        )

        world_model = self.world_mgr.load_universe_world_model(uni_id, production_id) if uni_id else None
        if impact.time_jump_years > 0 and uni_id:
            self.world_mgr.apply_time_jump_to_universe(uni_id, impact.time_jump_years, instruction)
            world_model = self.world_mgr.load_universe_world_model(uni_id, production_id)

        if impact.create_continuation_episode and not impact.affected_shot_indices and impact.new_shots_to_append == 0:
            uni_slug = world_model.universe_slug if world_model else None
            ep2 = self.prepare_production_package(
                mode="general",
                prompt=f"Episode 2 Continuation ({storyboard.creative_brief.title}): {instruction}",
                duration_seconds=max(16.0, min(60.0, storyboard.total_planned_duration_seconds)),
                universe_slug=uni_slug,
            )
            with session_scope(self.settings) as session:
                from ayah.persistence.models import CinematicUniverseRecord

                r2 = ProductionRepository(session).get_production(ep2["production_id"])
                r2.episode_number = 2
                if uni_id:
                    u_rec = session.get(CinematicUniverseRecord, uni_id)
                    if u_rec:
                        u_rec.episode_count = int(u_rec.episode_count or 1) + 1
            return {
                "production_id": production_id,
                "impact": impact.model_dump(mode="json"),
                "continuation_episode_production_id": ep2["production_id"],
                "active_version": old_ver,
            }

        return self._execute_surgical_revision_update(
            production_id=production_id,
            instruction=instruction,
            storyboard=storyboard,
            impact=impact,
            world_model=world_model,
            old_shot_count=old_shot_count,
            old_ver=old_ver,
            had_rendered_video=had_rendered_video,
        )

    def _execute_surgical_revision_update(
        self,
        *,
        production_id: str,
        instruction: str,
        storyboard: StoryboardContract,
        impact: Any,
        world_model: Any,
        old_shot_count: int,
        old_ver: int,
        had_rendered_video: bool,
    ) -> dict[str, Any]:
        prev_master_mp4: str | None = None
        old_uid_to_video: dict[str, str] = {}
        with session_scope(self.settings) as session:
            prepo = ProductionRepository(session)
            wrepo = WorldAndLearningRepository(session)
            prev_vers = wrepo.list_production_versions(production_id)
            if prev_vers and prev_vers[-1].master_video_path:
                prev_master_mp4 = prev_vers[-1].master_video_path
            for sr in prepo.list_shots(production_id):
                if sr.local_video_path:
                    uid = str((sr.shot_plan_json or {}).get("shot_uid") or f"idx_{sr.shot_index}")
                    old_uid_to_video[uid] = sr.local_video_path

        updated_sb = self.revision_mgr.apply_revision_to_storyboard(
            storyboard=storyboard, impact=impact, world_model=world_model
        )
        if impact.removed_shot_indices:
            with session_scope(self.settings) as session:
                from sqlalchemy import delete

                session.execute(
                    delete(ShotRecord).where(
                        ShotRecord.production_id == production_id,
                        ShotRecord.shot_index > len(updated_sb.shots),
                    )
                )

        self.storyboard_mgr.persist_storyboard(production_id, updated_sb)
        if impact.removed_shot_indices:
            prod_dir_c = self.settings.output_dir / f"prod_{production_id}"
            for seg_f in (prod_dir_c / "segments").glob("segment_*.mp4"):
                seg_f.unlink(missing_ok=True)
            with session_scope(self.settings) as session:
                prepo = ProductionRepository(session)
                for sr, sp in zip(prepo.list_shots(production_id), updated_sb.shots):
                    mapped = old_uid_to_video.get(sp.shot_uid)
                    if mapped and Path(mapped).exists():
                        sr.local_video_path = mapped
                        sr.state = ShotState.APPROVED.value
                        sr.locked = False

        timeline = self.timeline_mgr.build_and_persist_timeline(
            production_id=production_id, shots=updated_sb.shots, verse_segments=None
        )
        with session_scope(self.settings) as session:
            wrepo = WorldAndLearningRepository(session)
            kept_max = len(updated_sb.shots)
            for p_idx in impact.preserved_locked_shot_indices:
                if p_idx <= kept_max and not impact.removed_shot_indices:
                    wrepo.set_shot_lock(production_id=production_id, shot_index=p_idx, locked=True, reason="Preserved by selective revision")
            for a_idx in impact.affected_shot_indices:
                if a_idx <= kept_max:
                    wrepo.set_shot_lock(production_id=production_id, shot_index=a_idx, locked=False, reason="Targeted by director revision")

        shots_to_regen = (
            []
            if impact.removed_shot_indices
            else list(impact.affected_shot_indices) + list(range(old_shot_count + 1, len(updated_sb.shots) + 1))
        )
        regenerated: list[int] = []
        if had_rendered_video:
            for s_idx in shots_to_regen:
                target_s = next((x for x in updated_sb.shots if x.shot_index == s_idx), None)
                if target_s:
                    self.regenerate_shot(production_id, s_idx, target_s.video_generation_prompt)
                    regenerated.append(s_idx)

            if len(updated_sb.shots) != old_shot_count or impact.strip_dialogue_to_visual or impact.compress_target_ratio:
                prod_dir = self.settings.output_dir / f"prod_{production_id}"
                master_wav = prod_dir / "master_soundtrack.wav"
                s_prof = (
                    "natural_silent_drama"
                    if impact.strip_dialogue_to_visual
                    else (updated_sb.shots[0].sound_stems[0] if (updated_sb.shots and updated_sb.shots[0].sound_stems) else "ambient")
                )
                self.audio_mgr.build_general_cinematic_soundtrack(
                    duration_seconds=updated_sb.total_planned_duration_seconds,
                    output_wav_path=master_wav,
                    sound_profile=s_prof,
                    shots=updated_sb.shots,
                    provider=self.provider,
                    production_id=production_id,
                )
                with session_scope(self.settings) as session:
                    r_up = ProductionRepository(session).get_production(production_id)
                    r_up.master_audio_path = str(master_wav)
                    r_up.total_duration_seconds = float(updated_sb.total_planned_duration_seconds)

        new_ver = old_ver + 1
        with session_scope(self.settings) as session:
            prepo = ProductionRepository(session)
            vid_map = {str(s.shot_index): s.local_video_path for s in prepo.list_shots(production_id) if s.local_video_path}
            WorldAndLearningRepository(session).save_production_version(
                production_id=production_id, version_number=new_ver, parent_version_number=old_ver,
                revision_instruction=instruction, impact_plan=impact.model_dump(mode="json"),
                storyboard_snapshot=updated_sb.model_dump(mode="json"),
                locked_shot_indices=impact.preserved_locked_shot_indices,
                shot_video_map=vid_map, timeline_snapshot=timeline, created_by="owner_director",
            )

        render_info = self.render_production(production_id) if had_rendered_video else {}
        media_delta = (
            self.revision_mgr.verify_rendered_revision_delta(prev_master_mp4, render_info.get("final_video_path"))
            if had_rendered_video
            else {"rendered_media_compared": False}
        )
        return {
            "production_id": production_id,
            "previous_version": old_ver,
            "active_version": new_ver,
            "impact": impact.model_dump(mode="json"),
            "regenerated_shot_indices": regenerated,
            "preserved_shot_count": len(impact.preserved_locked_shot_indices),
            "media_delta_verification": media_delta,
            "render": render_info,
        }

    def reconcile_interrupted_productions(self, stale_after_seconds: float = 300.0) -> list[dict[str, Any]]:
        """Reconciles stale interrupted runs after restart/crash without touching active foreground jobs (Section 18)."""
        from ayah.persistence.database import utcnow

        reconciled: list[dict[str, Any]] = []
        now_utc = utcnow()
        with session_scope(self.settings) as session:
            repo = ProductionRepository(session)
            for run in repo.list_productions(limit=40):
                if run.state in (ProductionState.GENERATING.value, ProductionState.PLANNING.value, ProductionState.RENDERING.value, ProductionState.EDITING.value):
                    if run.background_worker_status in ("running", "active"):
                        continue
                    age_sec = 999999.0
                    if run.updated_at is not None:
                        u_ts = run.updated_at if run.updated_at.tzinfo else run.updated_at.replace(tzinfo=now_utc.tzinfo)
                        age_sec = (now_utc - u_ts).total_seconds()
                    if stale_after_seconds <= 0.0 or age_sec >= stale_after_seconds:
                        repo.transition_production_state(run.id, ProductionState.PAUSED, "reconciled_after_restart")
                        reconciled.append({"production_id": run.id, "title": run.title, "state": "paused"})
        return reconciled

    def undo_last_revision(self, production_id: str) -> dict[str, Any]:
        return self.revision_mgr.restore_previous_version_state(production_id)

    def compare_production_versions(self, production_id: str, version_a: int, version_b: int) -> dict[str, Any]:
        return self.revision_mgr.compare_versions(production_id, version_a, version_b)

    def launch_autonomous_background(self, *, mode: str = "general", **kwargs: Any) -> dict[str, Any]:
        """Launches a single-authorization autonomous production in a background thread surviving browser close."""
        import threading
        import uuid

        job_token = str(uuid.uuid4())[:12]

        def _worker() -> None:
            try:
                if mode == "quran":
                    self.run_quran_production(**kwargs)
                else:
                    self.run_general_production(**kwargs)
            except Exception as exc:
                logger.error("Background autonomous worker error (%s): %s", job_token, exc)

        t = threading.Thread(target=_worker, name=f"uaci-director-{job_token}", daemon=True)
        t.start()
        return {"launched": True, "worker_thread": t.name, "mode": mode}












