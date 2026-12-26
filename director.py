"""Central AI Director — the creative intelligence of Ayah Studio."""

from __future__ import annotations

import logging
import math
import re
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import (
    CinematicReviewResult,
    CreativeBriefContract,
    ProductionMode,
    ShotPlanContract,
    StoryboardContract,
    TechnicalReviewResult,
    VerseTimingSegment,
    VisualIdentityContract,
)
from ayah.knowledge.spiritual import SPIRITUAL_CONCEPT_LEXICON, SpiritualExegesisManager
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

GENERAL_DIRECTOR_SYSTEM_PROMPT = """You are the Central AI Director of Ayah Studio.
Your mission is to design cohesive, photorealistic, emotionally resonant cinematic productions (documentaries, nature films, educational storytelling, conceptual films).
Maintain a unified visual identity, intentional camera movement, lens continuity, natural lighting, and realistic physical motion across all shots. Never include text or watermarks inside video prompts."""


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
        overall_rag = self.spiritual.retrieve_hybrid_rag_for_range(
            surah_number=surah_number,
            ayah_start=verse_segments[0].ayah_number,
            ayah_end=verse_segments[-1].ayah_number,
            verse_texts_en=en_by_ayah,
            verse_texts_bn=bn_by_ayah,
            classical_tafsir=tf_by_ayah,
            use_embeddings=True,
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
            sb_batch = self.provider.generate_structured(
                prompt,
                StoryboardContract,
                system_instruction=QURAN_DIRECTOR_SYSTEM_PROMPT,
                role="director",
                production_id=production_id,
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

    def plan_general_production(
        self,
        *,
        user_prompt: str,
        target_duration_seconds: float = 16.0,
        production_id: str | None = None,
    ) -> StoryboardContract:
        """Plans a general-purpose cinematic production segmented into hierarchical shots."""
        max_dur = self.settings.effective_max_duration_seconds
        if max_dur is not None and target_duration_seconds > max_dur:
            raise ValueError(
                f"Requested duration ({target_duration_seconds}s) exceeds MAX_VIDEO_DURATION_SECONDS ({max_dur}s)."
            )

        clip_dur = float(self.settings.TARGET_SHOT_DURATION_SECONDS or 8)
        shot_count = max(1, math.ceil(target_duration_seconds / clip_dur))
        batch_size = 12
        brief_contract: CreativeBriefContract | None = None
        all_shots: list[ShotPlanContract] = []

        for b_start in range(0, shot_count, batch_size):
            b_end = min(shot_count, b_start + batch_size)
            indices = list(range(b_start + 1, b_end + 1))
            prompt = (
                f"Design a cohesive cinematic production storyboard for the following request:\n"
                f"User Instruction: {user_prompt}\n"
                f"Total Production Duration: {target_duration_seconds}s ({shot_count} shots total, {clip_dur}s each).\n"
                f"Generate Shots {indices[0]} through {indices[-1]} (shot_index in {indices}).\n"
                f"Organize hierarchically into Chapters (every 8 shots), Sequences (every 4 shots), and Scenes.\n"
                f"Ensure every video_generation_prompt is photorealistic, specifies lens, camera movement, lighting, and atmosphere, and forbids visible text or watermarks."
            )
            sb_batch = self.provider.generate_structured(
                prompt,
                StoryboardContract,
                system_instruction=GENERAL_DIRECTOR_SYSTEM_PROMPT,
                role="director",
                production_id=production_id,
            )
            if brief_contract is None:
                brief_contract = sb_batch.creative_brief
                brief_contract.production_mode = ProductionMode.GENERAL

            by_idx = {s.shot_index: s for s in sb_batch.shots}
            for k, s_idx in enumerate(indices):
                shot = by_idx.get(s_idx) or (
                    sb_batch.shots[k] if k < len(sb_batch.shots) else sb_batch.shots[-1].model_copy(deep=True)
                )
                shot.shot_index = s_idx
                shot.chapter_index = max(1, (s_idx - 1) // 8 + 1)
                shot.sequence_index = max(1, (s_idx - 1) // 4 + 1)
                shot.scene_index = s_idx
                shot.expected_duration_seconds = clip_dur
                all_shots.append(shot)

        assert brief_contract is not None
        return StoryboardContract(
            creative_brief=brief_contract,
            shots=all_shots,
            total_planned_duration_seconds=round(shot_count * clip_dur, 2),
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



