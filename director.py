"""Central AI Director — the creative intelligence of Ayah Studio."""

from __future__ import annotations

import logging
import math
import re
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    AlternativeTreatmentContract,
    AutonomousCreativeReasoningContract,
    CinematicReviewResult,
    CreativeBriefContract,
    DepartmentCapabilitiesContract,
    ProductionMode,
    RightsClearanceContract,
    ShotPlanContract,
    StoryboardContract,
    TechnicalReviewResult,
    VerseTimingSegment,
    VisualIdentityContract,
)
from ayah.knowledge.spiritual import SPIRITUAL_CONCEPT_LEXICON, SpiritualExegesisManager
from ayah.learning import CreativeLearningEngine
from ayah.providers.vertex import VertexAIProvider

logger = logging.getLogger("ayah.director")

PROHIBITED_VISUAL_PATTERNS = [
    r"\bdepict(?:ing|s)?\s+(?:allah|god|the\s+creator|divine\s+being)\b",
    r"\b(?:light|energy|sun|nature|fire|cloud)\s+(?:embodies|is\s+allah|represents\s+allah|is\s+god)\b",
    r"\b(?:prophet\s+muhammad|prophet\s+musa|prophet\s+isa|prophet\s+ibrahim|prophet\s+nuh|prophet\s+adam|messenger\s+of\s+allah)\b",
    r"\b(?:angel\s+jibril|archangel\s+gabriel|angel\s+mikail|winged\s+angel|humanoid\s+angel)\b",
    r"\bliteral\s+(?:jannah|jahannam|hellfire\s+torture|throne\s+of\s+god)\b",
]


def enforce_religious_prompt_guardrails(prompt_text: str, settings: Settings | None = None) -> list[str]:
    """Inspects a visual prompt for religious depiction violations and returns any violations found."""
    cfg = settings or get_settings()
    violations: list[str] = []
    lower = prompt_text.lower()
    for pat in PROHIBITED_VISUAL_PATTERNS:
        if re.search(pat, lower):
            violations.append(f"Prohibited depiction pattern matched: {pat}")

    if not cfg.ALLOW_DIVINE_DEPICTION and any(
        phrase in lower
        for phrase in [
            "face of god",
            "silhouette of god",
            "figure of allah",
            "voice of god",
            "embodies allah",
            "allah's physical",
            "god in the form",
        ]
    ):
        violations.append("Direct or implied depiction or physical embodiment of the Divine is strictly prohibited.")

    if not cfg.ALLOW_PROPHET_DEPICTION and re.search(
        r"\b(prophet|messenger|rasul|nabi)\b.*\b(man|figure|person|walking|standing|face)\b",
        lower,
    ):
        violations.append("Depiction of Prophets or Messengers is strictly prohibited.")

    if not cfg.ALLOW_ANGEL_DEPICTION and re.search(
        r"\b(angel|malak|jibril|gabriel)\b", lower
    ):
        violations.append("Depiction of Angels is strictly prohibited.")

    return violations


QURAN_DIRECTOR_SYSTEM_PROMPT = """You are the Central Spiritual & Cinematic AI Director of Ayah Studio.
Your mission is not merely to generate pretty nature scenery or literal illustrations, but to craft profound, spiritually transformative visual storytelling that communicates both the outward established meaning and the inward spiritual wisdom of each Quranic Ayah — inspiring awareness of Allah (Taqwa), humility, love (Mahabbah), gratitude (Shukr), remembrance (Dhikr), and purification of the heart (Tazkiyat al-Qalb).

MANDATORY EPISTEMIC & SPIRITUAL INTELLIGENCE ARCHITECTURE:
1. ZAHIR (Outward Meaning): Honor the established canonical meaning of the Ayah from verified translations and classical Tafsir (Ibn Kathir, Al-Muyassar). Spiritual commentary must NEVER override, contradict, or replace the Zahir meaning.
2. BATIN (Inward Spiritual Interpretation): Draw upon the retrieved passages from Abu Abd al-Rahman al-Sulami's 'Haqa'iq al-Tafsir' (and its cited masters such as Ja'far al-Sadiq, Ibn 'Ata', al-Junayd, Sahl al-Tustari, al-Wasiti, al-Nuri, al-Shibli, al-Qasim) to illuminate the inward state of the human heart.
3. ISHARAH (Subtle Spiritual Indication): Identify the subtle spiritual allusion calling the viewer from heedlessness (ghaflah), pride, and ego-reliance (nafs) toward sincere servitude ('ubudiyyah).
4. STRICT EPISTEMIC DISTINCTION: Maintain an explicit boundary between:
   (a) Immutable Quranic Revelation,
   (b) Classical Exoteric Tafsir,
   (c) Attributed Sufi Interpretations from Haqa'iq al-Tafsir (never presented as revelation; if an Ayah has no direct entry in al-Sulami, never fabricate one), and
   (d) AI-Generated Symbolic Cinematography.
5. SPIRITUAL CONCEPTS & VISUAL STORYTELLING (NO GENERIC SCENERY):
   - Eliminate generic, unmotivated nature B-roll. Every shot MUST have a clear 'visual_storytelling_justification' synchronized to the exact recitation window.
   - Translate spiritual concepts (Tawhid, Taqwa, Sabr, Tawakkul, Ikhlas, Dhikr, Shukr, Tawbah, Mahabbah, Marifah, Tazkiyat_al_Qalb, Mujahadat_al_Nafs) into purposeful cinematic actions, environmental transformations, visual metaphors, and reverent anonymous human experiences (e.g., a humble traveler pausing at a mountain pass, hands washing in clear spring water in repentance, a lone lantern illuminating a rocky path at dawn, parched earth reviving under rain, fragile footprints in desert sand swept clean by wind).
6. ABSOLUTE THEOLOGICAL SAFEGUARDS:
   - NEVER depict Allah, assign Him physical form or location, or imply that light, energy, sunbeams, or nature embodies Allah. (Light and nature are strictly created signs / Ayat of Allah, never Allah Himself.)
   - NEVER depict Prophets (including Adam, Ibrahim, Musa, Isa, Muhammad), Angels, or literal unseen realms (Jannah/Jahannam). When verses mention Prophets or Angels (such as Al-Baqarah 30-39), use symbolic earthly metaphors of stewardship, clay, water, light on mountain stone, and human humility without depicting any Prophet or Angel.
   - NEVER include visible text, calligraphy, or watermarks inside video prompts."""

GENERAL_DIRECTOR_SYSTEM_PROMPT = """You are the Universal Autonomous Creative Director of Ayah Studio — operating an entire theatrical film production studio under one coherent creative authority.
Synthesize Producer, Researcher, Screenwriter, Director, Casting, Production Design, Cinematography, Performance Direction, VFX Supervision, Sound Design, Dialogue/Voice Direction, Editing, Color Grading, and Quality Supervision.
Never default to unmotivated landscape B-roll, meaningless slow motion, or generic AI spectacle. Every frame, lens choice, gesture, prop state, and cut must serve the complete film's dramatic intention and world continuity. Never include visible burned-in text or watermarks inside video prompts."""


class CentralDirector:
    """Single creative intelligence responsible for concept, visual identity, shot direction, and retry decisions."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VertexAIProvider | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider or VertexAIProvider(self.settings)
        self.spiritual = SpiritualExegesisManager(self.settings, provider=self.provider)
        self.learning = CreativeLearningEngine(self.settings)

    def plan_quran_production(
        self,
        *,
        surah_number: int,
        surah_name_english: str,
        surah_name_arabic: str,
        verse_segments: list[VerseTimingSegment],
        user_instructions: str = "",
        max_shots_override: int | None = None,
        production_id: str | None = None,
    ) -> StoryboardContract:
        """Plans a complete Quranic cinematic reflection synchronized to recitation and Hybrid RAG spiritual insights."""
        if not verse_segments:
            raise ValueError("Cannot plan Quran production without verified verse timing segments.")

        total_audio_duration = round(verse_segments[-1].end_time_seconds, 2)
        clip_dur = float(self.settings.TARGET_SHOT_DURATION_SECONDS or 8)

        # Retrieve Surah/Range-level Hybrid RAG spiritual context from Haqa'iq al-Tafsir
        en_by_ayah = {v.ayah_number: v.english_translation for v in verse_segments}
        bn_by_ayah = {v.ayah_number: v.bengali_translation for v in verse_segments}
        tf_by_ayah = {v.ayah_number: v.tafsir_summary for v in verse_segments}
        use_live = bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False))
        overall_rag = self.spiritual.retrieve_hybrid_rag_for_range(
            surah_number=surah_number,
            ayah_start=verse_segments[0].ayah_number,
            ayah_end=verse_segments[-1].ayah_number,
            verse_texts_en=en_by_ayah,
            verse_texts_bn=bn_by_ayah,
            classical_tafsir=tf_by_ayah,
            use_embeddings=use_live,
            top_k=8,
        )

        shot_windows: list[dict[str, Any]] = []
        if max_shots_override and max_shots_override > 0:
            target_shots = max_shots_override
        elif len(verse_segments) <= 8:
            target_shots = len(verse_segments)
        else:
            target_shots = max(1, math.ceil(total_audio_duration / clip_dur))

        verses_per_shot = max(1, math.ceil(len(verse_segments) / target_shots))
        for i in range(0, len(verse_segments), verses_per_shot):
            chunk = verse_segments[i : i + verses_per_shot]
            s_idx = len(shot_windows) + 1
            dur = round(chunk[-1].end_time_seconds - chunk[0].start_time_seconds, 2)
            a_s, a_e = chunk[0].ayah_number, chunk[-1].ayah_number

            window_rag = self.spiritual.retrieve_hybrid_rag_for_range(
                surah_number=surah_number,
                ayah_start=a_s,
                ayah_end=a_e,
                verse_texts_en=en_by_ayah,
                verse_texts_bn=bn_by_ayah,
                classical_tafsir=tf_by_ayah,
                use_embeddings=False,
                top_k=3,
            )
            top_passages = window_rag.get("retrieved_passages", [])
            direct_passages = [p for p in top_passages if p.get("is_direct_ayah_commentary")]
            if direct_passages:
                p0 = direct_passages[0]
                sp_note = (
                    f"[Direct Haqa'iq al-Tafsir {p0['page_range']} | Scholars: {', '.join(p0['attributed_scholars'])} | "
                    f"Concepts: {', '.join(p0['spiritual_concepts'])}] {p0['bengali_commentary'][:320]}"
                )
                sp_refs = [
                    f"Quran {surah_number}:{a_s}-{a_e}",
                    f"Classical Tafsir (Ibn Kathir / Al-Muyassar) {surah_number}:{a_s}-{a_e}",
                    f"Haqa'iq al-Tafsir (al-Sulami) {p0['page_range']} — {', '.join(p0['attributed_scholars'][:2])}",
                ]
            else:
                p_fb = top_passages[0] if top_passages else None
                sp_note = (
                    f"[No direct standalone entry in Haqa'iq al-Tafsir for {surah_number}:{a_s}-{a_e}; "
                    f"Thematic parallel ({p_fb['page_range'] if p_fb else 'N/A'}) | Concepts: {', '.join(window_rag.get('spiritual_concepts', []))}] "
                    f"Ground strictly in Zahir Tafsir and thematic {', '.join(window_rag.get('spiritual_concepts', [])[:3])} without fabricating a quote."
                )
                sp_refs = [
                    f"Quran {surah_number}:{a_s}-{a_e}",
                    f"Classical Tafsir (Ibn Kathir / Al-Muyassar) {surah_number}:{a_s}-{a_e}",
                    f"Haqa'iq al-Tafsir: No direct standalone entry for {surah_number}:{a_s}-{a_e} (Thematic Concepts: {', '.join(window_rag.get('spiritual_concepts', [])[:3])})",
                ]

            shot_windows.append(
                {
                    "shot_index": s_idx,
                    "chapter_index": max(1, (s_idx - 1) // 8 + 1),
                    "sequence_index": max(1, (s_idx - 1) // 4 + 1),
                    "scene_index": s_idx,
                    "ayah_start": a_s,
                    "ayah_end": a_e,
                    "duration_seconds": max(4.0, dur),
                    "english_meaning": " ".join(c.english_translation for c in chunk),
                    "tafsir_context": " ".join(c.tafsir_summary for c in chunk if c.tafsir_summary)[:500],
                    "spiritual_rag_context": sp_note,
                    "spiritual_concepts": window_rag.get("spiritual_concepts", ["Tawhid", "Marifah"]),
                    "spiritual_source_references": sp_refs,
                }
            )


        batch_size = 12
        brief_contract: CreativeBriefContract | None = None
        all_shots: list[ShotPlanContract] = []

        for b_start in range(0, len(shot_windows), batch_size):
            batch = shot_windows[b_start : b_start + batch_size]
            windows_desc = "\n".join(
                f"- Shot {w['shot_index']} (Ch {w['chapter_index']}, Seq {w['sequence_index']}, Scene {w['scene_index']}) | "
                f"Surah {surah_number}:{w['ayah_start']}-{w['ayah_end']} | Duration: {w['duration_seconds']}s\n"
                f"  Zahir (Verified Quran Meaning): {w['english_meaning']}\n"
                f"  Zahir (Classical Tafsir): {w['tafsir_context']}\n"
                f"  Batin & Isharah (Haqa'iq al-Tafsir Hybrid RAG): {w['spiritual_rag_context']}\n"
                f"  Spiritual Concepts: {', '.join(w['spiritual_concepts'])}\n"
                f"  Required Source Citations: {'; '.join(w['spiritual_source_references'])}"
                for w in batch
            )
            prompt = (
                f"Design a meaning-driven, spiritually transformative cinematic storyboard for Surah {surah_number} "
                f"({surah_name_english} / {surah_name_arabic}).\n"
                f"Total Master Audio Duration: {total_audio_duration}s.\n"
                f"Overall Spiritual Coverage Note: {overall_rag.get('coverage_note', '')}\n"
                f"Overall Cited Spiritual Scholars: {', '.join(overall_rag.get('attributed_scholars', []))}\n"
                f"Overall Spiritual Concepts: {', '.join(overall_rag.get('spiritual_concepts', []))}\n"
                f"Additional Creative Instructions: {user_instructions or 'Translate Zahir and Batin spiritual insights into purposeful cinematic actions, visual metaphors, and environmental transformations.'}\n\n"
                f"Required Shot Windows for this batch (produce exact shot_index for each):\n{windows_desc}\n\n"
                f"MANDATORY STORYBOARD REQUIREMENTS:\n"
                f"1. Keep each CreativeBriefContract text field concise (1-2 sentences each) and MUST return all {len(batch)} shots in the 'shots' array.\n"
                f"2. Populate CreativeBriefContract with zahir_established_meaning, batin_spiritual_insights, isharah_subtle_indications, spiritual_concepts_applied, human_transformation_arc, and epistemic_distinction_ledger.\n"
                f"3. For EVERY ShotPlanContract in 'shots' (all {len(batch)} shots), populate zahir_meaning, batin_insight, isharah_indication, spiritual_concepts, spiritual_source_references, and visual_storytelling_justification (explaining why this specific visual action/metaphor/transformation embodies the verse's Zahir and Batin meaning rather than generic filler scenery).\n"
                f"4. Every video_generation_prompt must be a rich, photorealistic cinematic description (camera lens, lighting, purposeful action/metaphor/transformation, smooth motion, zero text, zero depiction of Allah, Prophets, or Angels, and never implying light or nature embodies Allah)."
            )
            if use_live:
                sb_batch = self.provider.generate_structured(
                    prompt,
                    StoryboardContract,
                    system_instruction=QURAN_DIRECTOR_SYSTEM_PROMPT,
                    role="director",
                    production_id=production_id,
                )
            else:
                sb_batch = self._compose_offline_quran_batch(
                    surah_number=surah_number,
                    surah_name_english=surah_name_english,
                    batch=batch,
                    overall_rag=overall_rag,
                    total_audio_duration=total_audio_duration,
                )
            if brief_contract is None:
                brief_contract = sb_batch.creative_brief
                if not brief_contract.spiritual_concepts_applied:
                    brief_contract.spiritual_concepts_applied = overall_rag.get("spiritual_concepts", [])
                if not brief_contract.epistemic_distinction_ledger:
                    brief_contract.epistemic_distinction_ledger = (
                        "1. Revelation: Verified Tanzil Uthmani Quranic Text & Authentic Recitation | "
                        "2. Classical Exoteric Tafsir: Ibn Kathir & Al-Muyassar (Zahir) | "
                        f"3. Supplementary Spiritual Exegesis: Haqa'iq al-Tafsir by al-Sulami ({overall_rag.get('coverage_note', '')}) | "
                        "4. Visuals: AI-generated symbolic cinematography (never revelation or literal unseen)."
                    )


            by_idx = {s.shot_index: s for s in sb_batch.shots}
            for k, w in enumerate(batch):
                if w["shot_index"] in by_idx:
                    shot = by_idx[w["shot_index"]]
                elif k < len(sb_batch.shots):
                    shot = sb_batch.shots[k]
                elif sb_batch.shots:
                    shot = sb_batch.shots[-1].model_copy(deep=True)
                else:
                    shot = ShotPlanContract(
                        shot_index=w["shot_index"],
                        narrative_purpose=f"Communicate the Zahir and Batin wisdom of Quran {surah_number}:{w['ayah_start']}-{w['ayah_end']}",
                        emotional_purpose="Inspire reverent awe, humility, and remembrance of Allah",
                        source_reference=f"Quran {surah_number}:{w['ayah_start']}-{w['ayah_end']}",
                        subject="Reverent natural and human contemplative metaphor",
                        environment="Highland valley and flowing mountain stream at dawn",
                        composition="Balanced wide-to-medium cinematic framing",
                        camera_angle="Eye-level contemplative perspective",
                        camera_movement="Slow smooth dolly forward",
                        lens_characteristics="35mm prime lens",
                        lighting="Natural golden morning light",
                        color_palette="Deep emerald, slate, warm gold",
                        atmospheric_conditions="Clear morning mist",
                        physical_movement="Gentle flowing water and morning breeze",
                        temporal_continuity="Continuous dawn progression",
                        preceding_shot_relationship="Seamless continuation",
                        following_shot_relationship="Leads to next verse reflection",
                        video_generation_prompt=(
                            "Photorealistic 4K cinematic shot, 35mm prime lens, golden morning rain falling on "
                            "parched earth and reviving an olive sapling beside a clear mountain stream, "
                            "slow dolly forward, no text, no symbols."
                        ),
                        quality_acceptance_criteria="Photorealistic, spiritually resonant, zero artifacts or text.",
                    )
                shot.shot_index = w["shot_index"]
                shot.chapter_index = w["chapter_index"]
                shot.sequence_index = w["sequence_index"]
                shot.scene_index = w["scene_index"]
                shot.ayah_number_start = w["ayah_start"]
                shot.ayah_number_end = w["ayah_end"]
                shot.expected_duration_seconds = w["duration_seconds"]
                shot.source_reference = f"Quran {surah_number}:{w['ayah_start']}-{w['ayah_end']}"

                if not shot.zahir_meaning:
                    shot.zahir_meaning = w["english_meaning"][:300]
                if not shot.batin_insight:
                    shot.batin_insight = w["spiritual_rag_context"][:350]
                if not shot.isharah_indication:
                    shot.isharah_indication = (
                        f"Awakening the heart toward {', '.join(w['spiritual_concepts'][:3])} during recitation of {shot.source_reference}."
                    )
                if not shot.spiritual_concepts:
                    shot.spiritual_concepts = w["spiritual_concepts"]
                shot.spiritual_source_references = w["spiritual_source_references"]
                if not shot.visual_storytelling_justification:
                    shot.visual_storytelling_justification = (
                        f"Translates the Zahir and Batin of {shot.source_reference} ({', '.join(shot.spiritual_concepts[:2])}) "
                        f"into purposeful visual action and environmental transformation."
                    )

                violations = enforce_religious_prompt_guardrails(
                    shot.video_generation_prompt, self.settings
                )
                if violations:
                    logger.warning(
                        "Sanitizing shot %d prompt due to guardrail: %s",
                        shot.shot_index,
                        violations,
                    )
                    shot.video_generation_prompt = (
                        "Photorealistic 4K cinematic shot, 35mm anamorphic lens, golden morning rain falling on "
                        "parched cracked earth and reviving a resilient olive sapling beside a clear mountain stream, "
                        "smooth slow dolly forward, no people, no text, no symbols."
                    )
                all_shots.append(shot)

        assert brief_contract is not None
        return StoryboardContract(
            creative_brief=brief_contract,
            shots=all_shots,
            total_planned_duration_seconds=total_audio_duration,
        )

    def assess_rights_and_clearance(
        self, user_prompt: str, source_text: str = "", source_document_path: str | None = None
    ) -> RightsClearanceContract:
        low = f"{user_prompt}\n{source_text[:2000]}".lower()
        blockers: list[str] = []
        if any(p in low for p in ("reconstruct christopher nolan", "copy the exact scene from", "pirated screenplay", "deepfake celebrity")):
            blockers.append("Protected modern film reconstruction, unauthorized likeness, or copyrighted screenplay copying is prohibited.")
        blockers.extend(enforce_religious_prompt_guardrails(user_prompt, self.settings))
        if blockers:
            return RightsClearanceContract(cleared=False, source_classification="restricted_blocked", blocking_issues=blockers)
        if any(k in low for k in ("public-domain", "public domain", "homer", "shakespeare", "ancient", "gutenberg")):
            return RightsClearanceContract(
                cleared=True, source_classification="public_domain",
                attribution_notice="Original cinematic adaptation from verified public-domain source material.",
            )
        if any(k in low for k in ("commercial", "concept", "automotive", "bmw", "brand", "vehicle")):
            return RightsClearanceContract(
                cleared=True, source_classification="concept_commercial_study",
                attribution_notice="Independent speculative concept cinema study using authorized product design references.",
                disclaimer_required="Speculative Concept Film — Not an official commissioned advertisement or manufacturer endorsement.",
            )
        if source_document_path or source_text.strip():
            return RightsClearanceContract(
                cleared=True, source_classification="authorized_document",
                attribution_notice=f"Grounded in authorized source material ({source_document_path or 'supplied text'}).",
            )
        return RightsClearanceContract(cleared=True, source_classification="original", attribution_notice="Original screenplay and visual direction.")

    def _removed_legacy_treatments(self) -> None:
        pass

    def develop_autonomous_creative_reasoning(
        self,
        *,
        user_prompt: str,
        target_duration_seconds: float,
        source_text: str = "",
        source_document_path: str | None = None,
        universe_id: str | None = None,
        max_budget_usd: float = 25.0,
        production_id: str | None = None,
    ) -> AutonomousCreativeReasoningContract:
        from ayah.screenplay_composer import synthesize_dynamic_creative_reasoning

        rights = self.assess_rights_and_clearance(user_prompt, source_text, source_document_path)
        guidance = self.learning.retrieve_relevant_guidance(query_text=user_prompt, universe_id=universe_id)
        dyn_res = synthesize_dynamic_creative_reasoning(
            settings=self.settings,
            provider=self.provider,
            user_prompt=user_prompt,
            target_duration_seconds=target_duration_seconds,
            source_text=source_text,
            source_document_path=source_document_path,
            rights=rights,
            guidance=guidance,
            max_budget_usd=max_budget_usd,
            production_id=production_id,
        )
        if bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)) and rights.cleared:
            try:
                live_prompt = (
                    f"Develop dynamic autonomous creative reasoning for:\n"
                    f"User Intention: {user_prompt}\n"
                    f"Duration: {target_duration_seconds}s | Budget Cap: ${max_budget_usd:.2f}\n"
                    f"Baseline Research & Thesis: {dyn_res.deep_intention}\n"
                    f"Retrieved Guidance: {dyn_res.research_grounding}\n"
                    f"Synthesize 3 genuinely distinct candidate_treatments, evaluate them objectively, select the strongest, "
                    f"and populate all 14 integrated department plans avoiding generic AI visual clichés."
                )
                live_res = self.provider.generate_structured(
                    live_prompt,
                    AutonomousCreativeReasoningContract,
                    system_instruction=GENERAL_DIRECTOR_SYSTEM_PROMPT,
                    role="reasoning",
                    production_id=production_id,
                )
                live_res.rights_clearance = rights
                if not live_res.candidate_treatments:
                    live_res.candidate_treatments = list(dyn_res.candidate_treatments)
                if not live_res.selected_treatment_id and live_res.candidate_treatments:
                    live_res.selected_treatment_id = live_res.candidate_treatments[0].treatment_id
                if not live_res.departments.selected_techniques:
                    live_res.departments.selected_techniques = list(dyn_res.departments.selected_techniques)
                for dept_field in DepartmentCapabilitiesContract.model_fields:
                    if dept_field != "selected_techniques" and not getattr(live_res.departments, dept_field, ""):
                        setattr(live_res.departments, dept_field, getattr(dyn_res.departments, dept_field, ""))
                return live_res
            except Exception as exc:
                logger.warning("Live creative reasoning fallback to dynamic compositional director: %s", exc)
        return dyn_res



    def plan_general_production(
        self,
        *,
        user_prompt: str,
        target_duration_seconds: float = 16.0,
        production_id: str | None = None,
        source_text: str = "",
        source_document_path: str | None = None,
        universe_id: str | None = None,
        max_budget_usd: float = 25.0,
    ) -> StoryboardContract:
        """Plans any-duration general cinema hierarchically (Acts -> Sequences -> Scenes -> Dramatic Beats -> Shots)."""
        from ayah.screenplay_composer import compute_dynamic_shot_schedule

        max_dur = self.settings.effective_max_duration_seconds
        if max_dur is not None and target_duration_seconds > max_dur:
            raise ValueError(
                f"Requested duration ({target_duration_seconds}s) exceeds MAX_VIDEO_DURATION_SECONDS ({max_dur}s)."
            )

        reasoning = self.develop_autonomous_creative_reasoning(
            user_prompt=user_prompt,
            target_duration_seconds=target_duration_seconds,
            source_text=source_text,
            source_document_path=source_document_path,
            universe_id=universe_id,
            max_budget_usd=max_budget_usd,
            production_id=production_id,
        )
        if not reasoning.rights_clearance.cleared:
            raise ValueError(
                f"Rights / Integrity Clearance Blocked Production: {'; '.join(reasoning.rights_clearance.blocking_issues)}"
            )

        winner = next(
            (c for c in reasoning.candidate_treatments if c.treatment_id == reasoning.selected_treatment_id),
            reasoning.candidate_treatments[0],
        )
        if production_id:
            from ayah.persistence.database import session_scope
            from ayah.persistence.repositories import WorldAndLearningRepository

            with session_scope(self.settings) as session:
                WorldAndLearningRepository(session).save_creative_treatment(
                    production_id=production_id,
                    intention={"deep_intention": reasoning.deep_intention, "audience": reasoning.audience_profile},
                    candidates=[c.model_dump(mode="json") for c in reasoning.candidate_treatments],
                    selected_treatment=winner.model_dump(mode="json"),
                    departments=reasoning.departments.model_dump(mode="json"),
                    rights_clearance=reasoning.rights_clearance.model_dump(mode="json"),
                )
            self.learning.record_creative_decision(
                production_id=production_id,
                universe_id=universe_id,
                decision_summary=reasoning.selection_justification,
                tags=reasoning.departments.selected_techniques,
            )

        sel_techs = reasoning.departments.selected_techniques or ["ambient", "natural_cinema", winner.treatment_id, "dramatic_narrative"]
        domain_tag = sel_techs[3] if len(sel_techs) >= 4 else "dramatic_narrative"
        shot_durations = compute_dynamic_shot_schedule(
            target_duration_seconds=target_duration_seconds,
            domain=domain_tag,
            treatment_id=winner.treatment_id,
        )
        shot_count = len(shot_durations)
        per_shot_dur = round(target_duration_seconds / max(1, shot_count), 3)

        base_sb = self._compose_offline_hierarchical_storyboard(
            user_prompt=user_prompt,
            target_duration_seconds=target_duration_seconds,
            shot_count=shot_count,
            per_shot_dur=per_shot_dur,
            shot_durations=shot_durations,
            source_text=source_text,
            source_document_path=source_document_path,
            reasoning=reasoning,
            winner=winner,
        )
        if not bool(getattr(self.settings, "LIVE_GENERATION_AUTHORIZED", False)):
            return base_sb

        return self._refine_live_general_storyboard(
            base_sb=base_sb,
            user_prompt=user_prompt,
            target_duration_seconds=target_duration_seconds,
            shot_count=shot_count,
            domain_tag=domain_tag,
            reasoning=reasoning,
            winner=winner,
            production_id=production_id,
        )

    def _refine_live_general_storyboard(
        self,
        *,
        base_sb: StoryboardContract,
        user_prompt: str,
        target_duration_seconds: float,
        shot_count: int,
        domain_tag: str,
        reasoning: AutonomousCreativeReasoningContract,
        winner: AlternativeTreatmentContract,
        production_id: str | None = None,
    ) -> StoryboardContract:
        from pydantic import BaseModel, ConfigDict, Field

        class _LiveShotRefinement(BaseModel):
            model_config = ConfigDict(extra="ignore")
            shot_index: int
            subject: str
            environment: str
            composition: str
            camera_angle: str
            camera_movement: str
            lens_characteristics: str
            lighting: str
            physical_movement: str
            performance_direction: str
            spoken_speaker: str = ""
            spoken_dialogue_line: str = ""
            diegetic_audio_cues: str = ""
            video_generation_prompt: str

        class _LiveStoryboardRefinementBatch(BaseModel):
            model_config = ConfigDict(extra="ignore")
            title: str
            logline: str
            shots: list[_LiveShotRefinement] = Field(default_factory=list)

        techs = list(reasoning.departments.selected_techniques or [])
        sound_prof = techs[0] if len(techs) >= 1 else ("natural_silent_drama" if "silent" in domain_tag else ("luxury_commercial" if "commercial" in domain_tag else "ambient"))
        color_prof = techs[1] if len(techs) >= 2 else "natural_cinema"
        low_p = user_prompt.lower()
        is_sil = domain_tag == "silent_visual_drama" or bool(
            re.search(r"\b(?:without|no|zero)\s+(?:\w+\s+){0,2}(?:dialogue|speech|words)\b|\bsilent\b", low_p)
        )
        is_dlg = (not is_sil) and (
            domain_tag == "dialogue_drama"
            or any(k in low_p for k in ("dialogue", "two-character", "two characters", "conversation", "argument"))
        )

        audio_rule = (
            "TWO-CHARACTER LIP-SYNC DIALOGUE: Each shot MUST feature natural spoken dialogue by STRICTLY ONE on-camera speaker (alternating speakers on a strict 180-degree axis). Keep spoken_dialogue_line concise (5-10 words max so speech completes cleanly with breathing room). Explicitly state the single speaking character's name and vocal register, and state that every other visible character keeps their mouth completely closed and silent throughout the shot. Pure acoustic room tone and rain/foley ONLY — strictly NO background music, NO synth drone, NO subtitles/text."
            if is_dlg
            else (
                "SILENT HUMAN DRAMA: Zero spoken words. Communicate emotion strictly through subtle acting, micro-expressions, hands/props, and natural diegetic foley/weather sounds in video_generation_prompt (zero music, zero synth drone, zero text)."
                if is_sil
                else "COMMERCIAL / CINEMATIC FOLEY: Embed realistic physical foley & environmental acoustics in video_generation_prompt (e.g. crisp tire-on-wet-asphalt water spray, electric drivetrain hum, tactile cabin switchgear click, zero spoken words unless requested, zero synth drone, zero burned-in text or logos)."
            )
        )
        for b_start in range(0, shot_count, 10):
            batch_base = base_sb.shots[b_start : min(shot_count, b_start + 10)]
            outline = "\n".join(
                f"- Shot {bs.shot_index} ({bs.expected_duration_seconds}s, {bs.spatial_camera_spec.shot_size}, "
                f"axis={bs.spatial_camera_spec.screen_direction_axis}, eyeline={bs.spatial_camera_spec.eyeline_vector}): "
                f"{bs.dramatic_beat_purpose} | {bs.observable_action}"
                for bs in batch_base
            )
            prompt = (
                f"Direct a photorealistic theatrical storyboard for:\nUser Prompt: {user_prompt}\n"
                f"Treatment: {winner.title} — {winner.creative_angle}\nGrammar: {winner.visual_grammar}\n"
                f"Audio Mandate: {audio_rule}\nDuration: {target_duration_seconds}s ({shot_count} shots).\n"
                f"Shots:\n{outline}\n"
                f"CRITICAL CONTINUITY & PHYSICS RULES:\n"
                f"1. Maintain strict LEFT-TO-RIGHT screen direction (vehicles/subjects face and move camera-right across exterior AND interior cuts; use steady parallel lateral tracking without orbiting around moving vehicles so exterior background streams naturally right-to-left; in two-character scenes lock Character A frame-left facing camera-right and Character B frame-right facing camera-left across all shots).\n"
                f"2. Match interior upholstery/cabin color, desk lamp metal finish (e.g. warm brushed brass throughout), telephone placement, and exterior time-of-day identically across all cuts.\n"
                f"3. Keep vehicle/study windows fully closed with rain-beaded glass reflections during rain/storm scenes; forbid brand badges/emblems unless authorized.\n"
                f"4. Prevent symmetrical anatomy/wardrobe hallucinations: FORBID wristwatches and bracelets completely ('sleeves down to wristbone, bare wrists with zero watches'); require a fastened black shoulder seatbelt across the driver's chest in vehicle cabin shots; lock exact facial hair state across every shot and use simple natural five-fingered hand trajectories.\n"
                f"5. Never include burned-in text, subtitles, or watermarks."
            )
            try:
                live_batch = self.provider.generate_structured(
                    prompt, _LiveStoryboardRefinementBatch,
                    system_instruction=GENERAL_DIRECTOR_SYSTEM_PROMPT, role="director", production_id=production_id,
                )
                self._apply_live_shot_refinements(
                    base_sb=base_sb, batch_base=batch_base, live_batch=live_batch,
                    b_start=b_start, shot_count=shot_count, color_prof=color_prof,
                    sound_prof=sound_prof, is_dlg=is_dlg, is_sil=is_sil,
                )
            except Exception as exc:
                logger.warning("Live storyboard batch refinement fallback: %s", exc)
        return base_sb

    def _apply_live_shot_refinements(
        self,
        *,
        base_sb: StoryboardContract,
        batch_base: list[ShotPlanContract],
        live_batch: Any,
        b_start: int,
        shot_count: int,
        color_prof: str,
        sound_prof: str,
        is_dlg: bool,
        is_sil: bool,
    ) -> None:
        from ayah.contracts import DialogueCueSpec

        if b_start == 0 and getattr(live_batch, "title", ""):
            base_sb.creative_brief.title = live_batch.title[:120]
            if getattr(live_batch, "logline", ""):
                base_sb.creative_brief.logline = live_batch.logline[:280]
        ref_by_idx = {r.shot_index: r for r in live_batch.shots}
        for k, bs in enumerate(batch_base):
            r = ref_by_idx.get(bs.shot_index) or (live_batch.shots[k] if k < len(live_batch.shots) else None)
            if r is None:
                continue
            bs.subject = r.subject or bs.subject
            bs.environment = r.environment or bs.environment
            bs.composition = r.composition or bs.composition
            bs.camera_angle = r.camera_angle or bs.camera_angle
            bs.camera_movement = r.camera_movement or bs.camera_movement
            bs.lens_characteristics = r.lens_characteristics or bs.lens_characteristics
            bs.lighting = r.lighting or bs.lighting
            bs.physical_movement = r.physical_movement or bs.physical_movement
            bs.performance_direction = r.performance_direction or bs.performance_direction
            if r.video_generation_prompt and len(r.video_generation_prompt.strip()) >= 20:
                bs.video_generation_prompt = r.video_generation_prompt.strip()
            if is_dlg and r.spoken_dialogue_line.strip():
                spk = r.spoken_speaker.strip() or f"Speaker {(bs.shot_index - 1) % 2 + 1}"
                ln_txt = r.spoken_dialogue_line.strip().strip('"')
                bs.dialogue_line = ln_txt
                bs.speaker_id = re.sub(r"[^a-z0-9]+", "_", spk.lower()).strip("_")
                bs.audio_spec.dialogue_cues = [
                    DialogueCueSpec(
                        speaker_id=bs.speaker_id, speaker_name=spk,
                        voice_name="Charon" if bs.shot_index % 2 == 1 else "Aoede",
                        line_text=ln_txt, delivery_subtext=bs.performance_direction[:90],
                        start_offset_seconds=0.4, duration_seconds=max(1.8, bs.expected_duration_seconds - 0.8),
                        sync_mode="veo_native_lipsync",
                    )
                ]
                if ln_txt[:16] not in bs.video_generation_prompt:
                    bs.video_generation_prompt = (
                        f"{bs.video_generation_prompt.rstrip('. ')}. SINGLE SPEAKER ONLY: ONLY {spk} moves their lips and speaks naturally on camera with accurate lip-sync: "
                        f"\"{ln_txt}\"; any other person in frame keeps their mouth completely closed and silent. Pure acoustic room tone and steady rain foley only, strictly no background music, no synth drone, no subtitles or text."
                    )
                elif "single speaker" not in bs.video_generation_prompt.lower():
                    bs.video_generation_prompt = (
                        f"{bs.video_generation_prompt.rstrip('. ')}. SINGLE SPEAKER ONLY: ONLY {spk} speaks (\"{ln_txt}\") while any other visible character stays completely silent with mouth closed; strictly no musical drone."
                    )
            elif is_sil:
                bs.dialogue_line = ""
                bs.audio_spec.dialogue_cues = []
                if "no dialogue" not in bs.video_generation_prompt.lower() and "silent" not in bs.video_generation_prompt.lower():
                    bs.video_generation_prompt = (
                        f"{bs.video_generation_prompt.rstrip('. ')}. Diegetic sound only ({r.diegetic_audio_cues.strip() or 'natural room tone and weather foley'}), "
                        f"zero spoken dialogue, no background music, no text."
                    )
            elif r.diegetic_audio_cues.strip() and "sound" not in bs.video_generation_prompt.lower():
                bs.video_generation_prompt = (
                    f"{bs.video_generation_prompt.rstrip('. ')}. Crisp realistic foley sound: {r.diegetic_audio_cues.strip()}, no spoken words, no text."
                )
            self._assign_hierarchy_to_shot(bs, bs.shot_index, shot_count, bs.expected_duration_seconds, color_prof, sound_prof)

    def _assign_hierarchy_to_shot(
        self,
        shot: ShotPlanContract,
        s_idx: int,
        shot_count: int,
        per_shot_dur: float,
        color_prof: str,
        sound_prof: str,
    ) -> None:
        from ayah.screenplay_composer import assign_hierarchy_to_shot

        assign_hierarchy_to_shot(shot, s_idx, shot_count, per_shot_dur, color_prof, sound_prof)

    def _compose_offline_quran_batch(
        self,
        *,
        surah_number: int,
        surah_name_english: str,
        batch: list[dict[str, Any]],
        overall_rag: dict[str, Any],
        total_audio_duration: float,
    ) -> StoryboardContract:
        from ayah.screenplay_composer import compose_offline_quran_batch

        return compose_offline_quran_batch(
            surah_number=surah_number,
            surah_name_english=surah_name_english,
            batch=batch,
            overall_rag=overall_rag,
            total_audio_duration=total_audio_duration,
        )

    def _compose_offline_hierarchical_storyboard(
        self,
        *,
        user_prompt: str,
        target_duration_seconds: float,
        shot_count: int,
        per_shot_dur: float,
        shot_durations: list[float] | None = None,
        source_text: str = "",
        source_document_path: str | None = None,
        reasoning: AutonomousCreativeReasoningContract,
        winner: AlternativeTreatmentContract,
    ) -> StoryboardContract:
        from ayah.screenplay_composer import compose_offline_hierarchical_storyboard

        return compose_offline_hierarchical_storyboard(
            user_prompt=user_prompt,
            target_duration_seconds=target_duration_seconds,
            shot_count=shot_count,
            per_shot_dur=per_shot_dur,
            shot_durations=shot_durations,
            source_text=source_text,
            source_document_path=source_document_path,
            reasoning=reasoning,
            winner=winner,
        )



    def evaluate_shot_and_decide_retry(
        self,
        *,
        shot_plan: ShotPlanContract,
        technical_review: TechnicalReviewResult,
        cinematic_review: CinematicReviewResult | None,
        attempt_number: int,
        max_retries: int,
    ) -> dict[str, Any]:
        """Decides whether a shot is approved, should be regenerated with a revised prompt, or requires human review."""
        if not technical_review.passed:
            reason = f"Technical review failed: {'; '.join(technical_review.issues)}"
            if attempt_number <= max_retries:
                revised = (
                    f"{shot_plan.video_generation_prompt} "
                    f"Ensure continuous smooth motion, bright well-exposed natural lighting, and zero black or frozen frames."
                )
                return {
                    "approved": False,
                    "decision": "retry",
                    "reason": reason,
                    "revised_prompt": revised,
                }
            return {
                "approved": False,
                "decision": "escalate_human_review",
                "reason": reason,
                "revised_prompt": shot_plan.video_generation_prompt,
            }

        if cinematic_review is not None and not cinematic_review.passed:
            reason = (
                cinematic_review.regeneration_reason
                or cinematic_review.explanation
                or f"Cinematic review score {cinematic_review.overall_score:.2f} below threshold."
            )
            if attempt_number <= max_retries:
                revised = (
                    cinematic_review.revised_video_prompt.strip()
                    if cinematic_review.revised_video_prompt.strip()
                    else f"{shot_plan.video_generation_prompt} Strictly photorealistic, natural physics, zero visible text, zero artifacts."
                )
                violations = enforce_religious_prompt_guardrails(revised, self.settings)
                if violations:
                    revised = shot_plan.video_generation_prompt
                return {
                    "approved": False,
                    "decision": "retry",
                    "reason": reason,
                    "revised_prompt": revised,
                }
            return {
                "approved": False,
                "decision": "escalate_human_review",
                "reason": reason,
                "revised_prompt": shot_plan.video_generation_prompt,
            }

        return {
            "approved": True,
            "decision": "approve",
            "reason": "Passed deterministic technical and multimodal cinematic review.",
            "revised_prompt": shot_plan.video_generation_prompt,
        }



