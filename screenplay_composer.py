"""Source-grounded dynamic creative reasoning, beat-driven screenwriting, performance & 180-degree cinematography."""

from __future__ import annotations

import math
import re
from typing import Any

from ayah.contracts import (
    AlternativeTreatmentContract,
    AutonomousCreativeReasoningContract,
    CreativeBriefContract,
    DepartmentCapabilitiesContract,
    DialogueCueSpec,
    PerformanceDirectionSpec,
    ProductionMode,
    RightsClearanceContract,
    ShotAudioSpec,
    ShotPlanContract,
    SpatialCinematographySpec,
    StoryboardContract,
    VisualIdentityContract,
)
from ayah.knowledge.cinema_grounding import CinemaKnowledgeGroundingEngine
from ayah.knowledge.spiritual import SPIRITUAL_CONCEPT_LEXICON


def compute_dynamic_shot_schedule(
    *,
    target_duration_seconds: float,
    domain: str = "dramatic_narrative",
    treatment_id: str = "",
) -> list[float]:
    """Computes variable, content-motivated shot durations rather than uniform mechanical slices (Section 10)."""
    total = max(4.0, float(target_duration_seconds))
    if total <= 8.0:
        return [round(total, 2)]

    if domain == "product_concept_commercial" or "kinetic" in treatment_id:
        pattern = [5.2, 3.8, 4.6, 3.8, 5.0, 4.0, 4.6, 5.4, 5.8]
    elif domain == "silent_visual_drama" or "restraint" in treatment_id:
        pattern = [7.2, 6.4, 7.5, 5.8, 7.4, 6.6, 7.2]
    elif domain == "dialogue_drama":
        pattern = [5.8, 4.6, 4.4, 5.2, 4.2, 5.0, 5.8]
    elif domain == "scientific_or_historical_documentary":
        pattern = [6.8, 5.8, 7.4, 5.5, 7.0, 6.2, 7.4]
    else:
        pattern = [7.2, 6.2, 5.0, 7.0, 4.6, 5.8, 7.4, 6.8]

    raw: list[float] = []
    acc = 0.0
    idx = 0
    while acc < total - 2.2:
        nxt = pattern[idx % len(pattern)]
        if acc + nxt > total:
            rem = total - acc
            if rem >= 3.0:
                raw.append(rem)
            elif raw:
                raw[-1] += rem
            else:
                raw.append(total)
            acc = total
            break
        raw.append(nxt)
        acc += nxt
        idx += 1
    if acc < total and raw:
        raw[-1] += total - acc

    # Normalize exact sum to target_duration_seconds while keeping every shot <= 7.8s (Veo 3.1 8.0s clip limit)
    s_sum = sum(raw) or total
    scaled = [round((d / s_sum) * total, 2) for d in raw]
    bounded: list[float] = []
    for d_val in scaled:
        while d_val > 7.85:
            half = round(d_val / 2.0, 2)
            bounded.append(half)
            d_val = round(d_val - half, 2)
        bounded.append(d_val)
    diff = round(total - sum(bounded), 2)
    if bounded and abs(diff) > 0:
        if bounded[-1] + diff <= 7.85:
            bounded[-1] = round(max(1.5, bounded[-1] + diff), 2)
        else:
            bounded[0] = round(max(1.5, bounded[0] + diff), 2)
    return bounded


def assign_hierarchy_to_shot(
    shot: ShotPlanContract,
    s_idx: int,
    shot_count: int,
    per_shot_dur: float,
    color_prof: str,
    sound_prof: str,
) -> None:
    act_count = 1 if shot_count <= 2 else (3 if shot_count <= 30 else 5)
    act_idx = min(act_count, int(((s_idx - 1) / max(1, shot_count)) * act_count) + 1)
    act_titles = {
        1: "Act I — World & Inciting Intention",
        2: "Act II — Rising Tension & Trial",
        3: "Act III — Crucible & Catharsis",
        4: "Act IV — Consequence & Reckoning",
        5: "Act V — Resolution & Horizon",
    }
    shot.shot_index = s_idx
    shot.act_index = act_idx
    shot.act_title = act_titles.get(act_idx, f"Act {act_idx}")
    shot.chapter_index = max(1, (s_idx - 1) // 8 + 1)
    shot.chapter_title = f"Chapter {shot.chapter_index}"
    shot.sequence_index = max(1, (s_idx - 1) // 4 + 1)
    shot.sequence_title = f"Sequence {shot.sequence_index}"
    shot.scene_index = max(1, (s_idx - 1) // 2 + 1) if shot_count > 6 else s_idx
    shot.scene_title = f"Scene {shot.scene_index}"
    shot.expected_duration_seconds = per_shot_dur
    shot.color_grade_profile = color_prof
    shot.sound_stems = [sound_prof]


def compose_offline_quran_batch(
    *,
    surah_number: int,
    surah_name_english: str,
    batch: list[dict[str, Any]],
    overall_rag: dict[str, Any],
    total_audio_duration: float,
) -> StoryboardContract:
    vis = VisualIdentityContract(
        overall_visual_language="Reverent photorealistic cinema grounded in Zahir & Batin wisdom",
        photorealism_requirements="24fps natural optics, organic water/stone/light textures, zero text",
        color_palette=["#050608", "#D4A853", "#10B981", "#1E293B"],
        lighting_philosophy="Natural pre-dawn to warm golden morning rays as created signs",
        camera_movement_philosophy="Measured 35mm/50mm dolly glides and tranquil macro transitions",
        environmental_continuity="Cohesive highland valley, spring water, and desert-to-oasis renewal",
        visual_motifs=["Clear spring water", "Olive sapling", "Breaking dawn"],
        emotional_progression="Awe -> Humility -> Tawakkul -> Tranquility",
        scene_transition_strategy="Verse-boundary locked cuts",
        subject_consistency="Zero depiction of Allah, Prophets, Angels, or unseen realms",
        reference_image_strategy="Selective natural horizon keyframes",
    )
    brief = CreativeBriefContract(
        title=f"Surah {surah_number} ({surah_name_english}) — Contemplative Reflection",
        logline=f"Source-grounded visual Tadabbur for Surah {surah_name_english}.",
        production_mode=ProductionMode.QURAN,
        subject_understanding=f"Verified Uthmani verses and classical Tafsir of Surah {surah_name_english}.",
        source_interpretation=overall_rag.get("coverage_note", "Classical Tafsir + Haqa'iq al-Tafsir"),
        zahir_established_meaning=batch[0]["english_meaning"][:200] if batch else "",
        batin_spiritual_insights=batch[0]["spiritual_rag_context"][:200] if batch else "",
        isharah_subtle_indications="Awakening the heart toward gratitude and Tawhid.",
        spiritual_concepts_applied=overall_rag.get("spiritual_concepts", ["Tawhid"]),
        human_transformation_arc="From distraction to tranquil remembrance of Allah.",
        audience_understanding="Viewers seeking authentic recitation and reverent contemplation.",
        emotional_arc="Reverent stillness deepening into gratitude.",
        narrative_structure="Verse-synchronized progression.",
        sound_design_direction="Unaltered human Quranic recitation master (-16 LUFS), zero music.",
        religious_compliance_notes="Immutable Uthmani text, authentic audio, zero prohibited depictions.",
        visual_identity=vis,
    )
    lenses = ["35mm prime lens", "50mm prime lens", "28mm wide cinema lens", "85mm macro lens"]
    moves = ["slow smooth dolly forward", "gentle lateral tracking glide", "subtle crane rise", "steady hold"]
    shots: list[ShotPlanContract] = []
    for k, w in enumerate(batch):
        c_key = (w["spiritual_concepts"] or ["Tawhid"])[0]
        theme = SPIRITUAL_CONCEPT_LEXICON.get(c_key, SPIRITUAL_CONCEPT_LEXICON["Tawhid"])["cinematic_theme"]
        lens, mv = lenses[k % len(lenses)], moves[k % len(moves)]
        shots.append(
            ShotPlanContract(
                shot_index=w["shot_index"],
                narrative_purpose=f"Reflect {surah_number}:{w['ayah_start']}-{w['ayah_end']} ({c_key})",
                emotional_purpose=f"Awaken {c_key} and reverent Tadabbur",
                source_reference=f"Quran {surah_number}:{w['ayah_start']}-{w['ayah_end']}",
                subject=theme[:120],
                environment="Natural highland valley, clear spring water, and open dawn sky",
                composition="Balanced cinematic rule-of-thirds framing",
                camera_angle="Eye-level contemplative perspective",
                camera_movement=mv,
                lens_characteristics=lens,
                lighting="Diffused golden dawn light over stone and water",
                color_palette="Deep obsidian, emerald botanicals, warm dawn gold",
                atmospheric_conditions="Clear morning mist lifting in gentle breeze",
                physical_movement="Flowing clear water and gentle wind across olive leaves",
                temporal_continuity="Continuous dawn progression",
                expected_duration_seconds=w["duration_seconds"],
                preceding_shot_relationship="Verse-locked continuation",
                following_shot_relationship="Flows into next Ayah window",
                video_generation_prompt=f"Photorealistic 4K 24fps shot, {lens}, {mv}: {theme} Natural golden morning light, no people, no text, no symbols.",
                quality_acceptance_criteria="Photorealistic, reverent, zero text or artifacts.",
            )
        )
    return StoryboardContract(creative_brief=brief, shots=shots, total_planned_duration_seconds=total_audio_duration)


def _score_dynamic_candidates(
    *,
    user_prompt: str,
    grounded: Any,
    target_duration_seconds: float,
    max_budget_usd: float,
    prefs: str,
    defect_warns: list[str],
) -> list[AlternativeTreatmentContract]:
    dom = grounded.source_domain
    chars = [e.name for e in grounded.entities if e.entity_type == "character"]
    objs = [e.name for e in grounded.entities if e.entity_type in ("vehicle", "product", "object")]
    locs = [e.name for e in grounded.entities if e.entity_type == "location"]
    subj = chars[0] if chars else (objs[0] if objs else "central subject")
    loc_nm = locs[0] if locs else "grounded setting"
    has_dlg = any(b.spoken_dialogue for b in grounded.compressed_beats)
    is_silent = dom == "silent_visual_drama"
    is_comm = dom == "product_concept_commercial"
    is_doc = dom == "scientific_or_historical_documentary"
    tight_budget = (max_budget_usd / max(4.0, target_duration_seconds)) < 0.45

    t1 = AlternativeTreatmentContract(
        treatment_id=f"restraint_subtext_{dom[:12]}",
        title=f"Behavioral Restraint & Intimate Subtext ({subj})",
        creative_angle=f"Anchor '{grounded.central_conflict[:90]}' in close observation of {subj} in {loc_nm}, using silence, props, and eyelines.",
        narrative_approach=f"Cause-and-effect beats driven by {subj}'s unspoken choices and physical state transitions.",
        visual_grammar="50mm & 85mm natural-aperture primes, 180-degree eyeline-matched close-ups, organic chiaroscuro.",
        sound_strategy="Strictly diegetic room-tone, weather, and tactile foley (-16 LUFS); zero music, zero explanatory speech." if is_silent else ("Intimate close-mic dialogue with L-cut reaction overlaps (-16 LUFS)." if has_dlg else "Restrained environmental acoustics with intentional silence windows (-16 LUFS)."),
        pacing_profile="Measured 6.0s–8.5s observational holds punctuated by sharp reaction cuts.",
        narrative_depth_score=0.95 if (is_silent or has_dlg) else 0.88,
        emotional_resonance_score=0.97 if (is_silent or has_dlg or "sacrifice" in user_prompt.lower()) else 0.86,
        visual_originality_score=0.93,
        continuity_feasibility_score=0.96 if not defect_warns else 0.93,
        budget_efficiency_score=0.94 if tight_budget else 0.90,
        tradeoffs="Maximizes emotional truth and identity stability; avoids synthetic crowd spectacle.",
    )
    t2 = AlternativeTreatmentContract(
        treatment_id=f"kinetic_momentum_{dom[:12]}",
        title=f"Spatial Momentum & Precision Choreography ({objs[0] if objs else subj})",
        creative_angle=f"Drive visceral desire and forward momentum across {loc_nm} via motivated tracking and specular light on {objs[0] if objs else subj}.",
        narrative_approach="Escalating kinetic curve from poised stillness to high-velocity command and horizon release.",
        visual_grammar="35mm/40mm anamorphic low-angle tracking rigs, crisp twilight speculars, dynamic 3.5s–6.0s cut density.",
        sound_strategy="Synchronized aerodynamic/mechanical foley transients, sub-bass harmonic pulse, silence drop before apex (-16 LUFS).",
        pacing_profile="Accelerating 3.5s–6.0s rhythmic montage locked to physical motion vectors.",
        narrative_depth_score=0.85 if is_comm else 0.82,
        emotional_resonance_score=0.96 if is_comm else 0.81,
        visual_originality_score=0.95 if is_comm else 0.85,
        continuity_feasibility_score=0.91,
        budget_efficiency_score=0.86 if not tight_budget else 0.78,
        tradeoffs="Higher cut density increases shot count; excels at kinetic energy and product craft.",
    )
    t3 = AlternativeTreatmentContract(
        treatment_id=f"epic_causal_clarity_{dom[:12]}",
        title=f"Source-Grounded Scale & Visual Architecture ({loc_nm})",
        creative_angle=f"Synthesize wide spatial geography of {loc_nm} with {subj}'s causal journey: '{grounded.thematic_thesis[:95]}'.",
        narrative_approach="Empirical visual demonstration with precise narration." if is_doc else "Multi-act odyssey alternating wide geography with 50mm dramatic stakes.",
        visual_grammar="28mm/35mm deep-focus establishing geometry paired with 75mm tactile subject framing.",
        sound_strategy="Authoritative narration with sidechain-ducked environment (-16 LUFS)." if is_doc else "Layered elemental acoustics, stone/timber foley, and modal pedal (-16 LUFS).",
        pacing_profile="Wave-like 5.0s–8.0s sequence pacing balancing spatial orientation with intimate turning points.",
        narrative_depth_score=0.97 if (is_doc or target_duration_seconds >= 120.0 or bool(grounded.verified_facts)) else 0.86,
        emotional_resonance_score=0.93 if (is_doc or target_duration_seconds >= 120.0) else 0.84,
        visual_originality_score=0.94,
        continuity_feasibility_score=0.92,
        budget_efficiency_score=0.91,
        tradeoffs="Balances world scale and source fidelity; requires disciplined continuity anchors.",
    )
    cands = [t1, t2, t3]
    for c in cands:
        if prefs and ("luxur" in prefs.lower() or "kinetic" in prefs.lower()) and "kinetic" in c.treatment_id:
            c.emotional_resonance_score = min(1.0, c.emotional_resonance_score + 0.04)
        c.composite_score = round(0.26 * c.narrative_depth_score + 0.26 * c.emotional_resonance_score + 0.20 * c.visual_originality_score + 0.16 * c.continuity_feasibility_score + 0.12 * c.budget_efficiency_score, 4)
    cands.sort(key=lambda x: x.composite_score, reverse=True)
    return cands


def synthesize_dynamic_creative_reasoning(
    *,
    settings: Any,
    provider: Any,
    user_prompt: str,
    target_duration_seconds: float,
    source_text: str,
    source_document_path: str | None,
    rights: RightsClearanceContract,
    guidance: dict[str, Any],
    max_budget_usd: float = 25.0,
    production_id: str | None = None,
) -> AutonomousCreativeReasoningContract:
    prefs = "; ".join(p["lesson_summary"] for p in guidance.get("user_preferences", [])[:3])
    defect_warns = guidance.get("defect_warnings", [])
    grounded = CinemaKnowledgeGroundingEngine(settings, provider).extract_and_compress(
        user_prompt=user_prompt,
        source_text=source_text,
        source_document_path=source_document_path,
        target_beat_count=max(3, min(16, math.ceil(target_duration_seconds / 7.0))),
        production_id=production_id,
    )
    cands = _score_dynamic_candidates(
        user_prompt=user_prompt, grounded=grounded, target_duration_seconds=target_duration_seconds,
        max_budget_usd=max_budget_usd, prefs=prefs, defect_warns=defect_warns,
    )
    win = cands[0]
    dom = grounded.source_domain
    chars = [e.name for e in grounded.entities if e.entity_type == "character"]
    objs = [e.name for e in grounded.entities if e.entity_type in ("vehicle", "product", "object")]
    locs = [e.name for e in grounded.entities if e.entity_type == "location"]
    has_dlg = any(b.spoken_dialogue for b in grounded.compressed_beats)
    is_silent = dom == "silent_visual_drama"
    is_doc = dom == "scientific_or_historical_documentary"
    is_comm = dom == "product_concept_commercial"

    s_prof = "natural_silent_drama" if is_silent else ("luxury_commercial" if is_comm else ("epic_orchestral_atmosphere" if (target_duration_seconds >= 120 or dom == "literary_adaptation") else "ambient"))
    c_prof = "intimate_monsoon_realism" if is_silent else ("luxury_obsidian_tungsten" if is_comm else ("mythic_bronze_sea" if dom == "literary_adaptation" else "natural_cinema"))

    depts = DepartmentCapabilitiesContract(
        producer_plan=f"Dynamic beat-paced {target_duration_seconds:.0f}s schedule (${max_budget_usd:.2f} cap) with hero-shot conditioning and 20% retry reserve.",
        researcher_grounding=f"Domain={dom} | Source={rights.source_classification} | {len(grounded.verified_facts)} verified facts separated from creative metaphors.",
        screenwriter_structure=f"Conflict: {grounded.central_conflict} | Causal Story Graph across {len(grounded.compressed_beats)} compressed beats.",
        director_vision=f"{win.creative_angle} | Anti-Cliché Mandate: forbid generic drone filler or unmotivated slow-motion." + (f" | Preference: {prefs}" if prefs else ""),
        casting_direction=f"Persistent identity records for {', '.join(chars) or 'subjects'} with invariant bone structure, eyes, and wardrobe.",
        production_design=f"Locations ({', '.join(locs) or 'setting'}) & hero objects ({', '.join(objs) or 'props'}) with consistent materials.",
        cinematography_plan=f"{win.visual_grammar} | Enforce 180-degree spatial axis, eyeline matching, and shot-size progression.",
        performance_direction=f"Objective/subtext-driven physical behavior, posture, gesture, and micro-expressions for {', '.join(chars) or 'subjects'}.",
        vfx_supervision="Believable inertia, contact shadows, fluid/cloth physics, zero unintended text.",
        sound_design_plan=f"Profile={s_prof} | Multitrack shot-synced ambience, foley transients, and sidechain ducking ({win.sound_strategy}).",
        dialogue_voice_direction="Strictly silent visual & diegetic foley storytelling (zero explanatory dialogue)." if is_silent else ("Synchronized two-voice dramatic exchange with J/L-cut overlaps (offscreen/guided sync)." if has_dlg else ("Verified-fact documentary narration with sidechain ducking." if is_doc else "Restrained atmospheric storytelling.")),
        film_editing_plan=f"{win.pacing_profile} | Motivated hard cuts, match-on-action, and J/L audio bridges.",
        colorist_grade_plan=f"Profile={c_prof} | Dynamic shot-matched luminance and chromatic continuity.",
        quality_supervision_plan="Adaptive temporal inspection + perceptual reference comparison + blind whole-film evaluation.",
        selected_techniques=[s_prof, c_prof, win.treatment_id, dom],
    )
    return AutonomousCreativeReasoningContract(
        deep_intention=f"{grounded.thematic_thesis} — Conflict: {grounded.central_conflict}",
        audience_profile=f"Viewers seeking authentic {dom.replace('_', ' ')} with coherent identities, spatial clarity, and earned emotion.",
        intended_emotional_experience=win.creative_angle,
        research_grounding=[rights.attribution_notice] + [f"[{f.source_citation}] {f.statement[:130]}" for f in grounded.verified_facts[:4]] + ([f"Preference: {prefs}"] if prefs else []),
        dramatic_tension_release_curve=[{"act": b.beat_order, "phase": b.narrative_phase, "tension": b.tension_level} for b in grounded.compressed_beats[:8]],
        visual_symbolism=grounded.creative_interpretations,
        candidate_treatments=cands,
        selected_treatment_id=win.treatment_id,
        selection_justification=f"Selected '{win.title}' ({win.composite_score:.3f} vs {cands[1].composite_score:.3f}/{cands[2].composite_score:.3f}) for strongest causal alignment.",
        departments=depts,
        rights_clearance=rights,
    )


def _build_general_brief(
    user_prompt: str,
    reasoning: AutonomousCreativeReasoningContract,
    winner: AlternativeTreatmentContract,
    color_prof: str,
) -> CreativeBriefContract:
    palettes = {
        "intimate_monsoon_realism": ["#0A0F14", "#64748B", "#D97706", "#E2E8F0"],
        "luxury_obsidian_tungsten": ["#05070B", "#38BDF8", "#F59E0B", "#CBD5E1"],
        "mythic_bronze_sea": ["#07131E", "#B45309", "#0EA5E9", "#E5E7EB"],
        "natural_cinema": ["#090D16", "#10B981", "#F59E0B", "#F8FAFC"],
    }
    vis = VisualIdentityContract(
        overall_visual_language=f"{winner.title}: {winner.visual_grammar}",
        photorealism_requirements="24fps theatrical photorealism, practical textures, natural motion blur, zero text",
        color_palette=palettes.get(color_prof, palettes["natural_cinema"]),
        lighting_philosophy=reasoning.departments.colorist_grade_plan,
        camera_movement_philosophy=reasoning.departments.cinematography_plan,
        environmental_continuity=reasoning.departments.production_design,
        visual_motifs=reasoning.visual_symbolism,
        emotional_progression=winner.pacing_profile,
        scene_transition_strategy=reasoning.departments.film_editing_plan,
        subject_consistency=reasoning.departments.casting_direction,
        reference_image_strategy="Selective hero-shot keyframes conditioned on Persistent World Model",
    )
    disc = reasoning.rights_clearance.disclaimer_required
    return CreativeBriefContract(
        title=(user_prompt.splitlines()[0][:88] or "Original Cinematic Production").strip(),
        logline=f"{winner.creative_angle}" + (f" [{disc}]" if disc else ""),
        production_mode=ProductionMode.GENERAL,
        subject_understanding=reasoning.deep_intention,
        source_interpretation=reasoning.rights_clearance.attribution_notice,
        human_transformation_arc=winner.narrative_approach,
        audience_understanding=reasoning.audience_profile,
        emotional_arc=reasoning.intended_emotional_experience,
        narrative_structure=reasoning.departments.screenwriter_structure,
        sound_design_direction=reasoning.departments.sound_design_plan,
        religious_compliance_notes=disc or "Verified safe creative content; zero prohibited depictions.",
        visual_identity=vis,
    )


_COVERAGE_180_GRAMMAR = [
    ("wide_establishing", "28mm wide cinema prime", "wide establishing perspective on 180-degree axis", "motivated slow dolly push", "center-balanced geography", "left_to_right", "scanning horizon camera-right"),
    ("medium_interaction", "40mm anamorphic prime", "eye-level medium two-shot / subject-environment frame", "stabilized lateral tracking glide", "left-third subject, right-third counterweight", "left_to_right", "looking camera-right"),
    ("close_up_a", "50mm natural-aperture prime", "intimate medium close-up (A-camera)", "subtle breathing handheld hold", "left-third rule-of-thirds", "left_to_right", "eyeline vector camera-right (15 deg off-axis)"),
    ("reverse_reaction_b", "85mm portrait telephoto prime", "eyeline-matched reverse close-up / reaction (B-camera)", "locked observational hold", "right-third rule-of-thirds", "left_to_right", "eyeline vector camera-left (matching A-camera)"),
    ("insert_match_action", "50mm macro-capable prime", "tactile detail / match-on-action angle", "motivated tilt following hand/prop/wheel motion", "foreground tactile focus, shallow background", "left_to_right", "directed at active object"),
]

_LIGHTING_PROGRESSION = [
    "cool pre-dawn directional key from camera-left",
    "diffused morning side-light through atmospheric mist",
    "high-contrast wet/specular chiaroscuro key",
    "warm amber low-sun directional shafts",
    "resolved twilight rim glow preserving shadow detail",
]


def _build_shot_specs(
    *,
    idx: int,
    eff_count: int,
    s_dur: float,
    beat: Any,
    chars: list[Any],
    objs: list[Any],
    loc_desc: str,
    domain: str,
    sound_prof: str,
    emotional_exp: str,
) -> tuple[PerformanceDirectionSpec, SpatialCinematographySpec, ShotAudioSpec, str, str, str, str]:
    s_num = idx + 1
    shot_sz, lens, ang, mv, subj_place, axis_dir, eyeline = _COVERAGE_180_GRAMMAR[idx % len(_COVERAGE_180_GRAMMAR)]
    lgt = _LIGHTING_PROGRESSION[min(len(_LIGHTING_PROGRESSION) - 1, int((idx / max(1, eff_count)) * len(_LIGHTING_PROGRESSION)))]
    lead_nm = chars[idx % len(chars)].name if chars else (objs[0].name if objs else "Central Subject")

    perf = PerformanceDirectionSpec(
        character_objective=f"{lead_nm}: {beat.causal_trigger[:90]} -> {beat.narrative_phase.lower()}",
        emotional_motivation=emotional_exp[:120],
        subtext="Restrained internal resolve without melodrama" if domain != "product_concept_commercial" else "Effortless kinetic command and precision",
        physical_behavior=beat.observable_action[:140],
        facial_expression="Subtle micro-tension around eyes and jaw" if chars else "Sculpted specular surface highlights",
        gesture="Deliberate tactile hand/body action anchored to prop or controls" if chars else "Planted suspension and true wheel rotation",
        posture="Grounded weight and forward intent",
        eye_direction=eyeline,
        interaction=f"Interacting with {chars[(idx + 1) % len(chars)].name}" if len(chars) >= 2 else f"Grounded within {loc_desc}",
        emotional_transition=f"Tension {beat.tension_level:.2f} -> {beat.consequence[:85]}",
    )
    spatial = SpatialCinematographySpec(
        shot_size=shot_sz,
        subject_placement=subj_place,
        camera_position=ang,
        camera_movement=mv,
        movement_motivation=f"Reveal {beat.narrative_phase.lower()} and track {lead_nm}",
        screen_direction_axis=axis_dir,
        eyeline_vector=eyeline,
        environmental_layout=f"{loc_desc} with consistent left-to-right spatial geography",
        lighting_continuity_key=lgt,
        depth_layers="Foreground physical texture, sharp midground subject, atmospheric background depth",
        match_on_action_cue=f"Cut on physical motion into Shot {s_num + 1}" if s_num < eff_count else "Hold on final resonant image",
    )
    dlg_cues: list[DialogueCueSpec] = []
    for d_item in beat.spoken_dialogue:
        spk_nm = d_item.get("speaker", lead_nm)
        v_nm = next((c.voice_cue for c in chars if c.name.lower() == spk_nm.lower() and c.voice_cue), "Charon" if idx % 2 == 0 else "Aoede")
        dlg_cues.append(
            DialogueCueSpec(
                speaker_id=re.sub(r"[^a-z0-9]+", "_", spk_nm.lower()).strip("_"),
                speaker_name=spk_nm,
                voice_name=v_nm,
                line_text=d_item.get("line", ""),
                delivery_subtext=perf.subtext[:80],
                start_offset_seconds=0.35,
                duration_seconds=round(max(1.5, s_dur - 0.8), 2),
                sync_mode="offscreen_dialogue",
            )
        )
    foley = (
        ["aerodynamic_wake", "tire_tarmac_grip"]
        if domain == "product_concept_commercial"
        else (["rain_courtyard_droplets", "cloth_rustle", "footsteps_wet_stone"] if domain == "silent_visual_drama" else ["natural_room_tone", "cloth_and_prop_contact"])
    )
    j_lead = 0.45 if (dlg_cues and s_num > 1) else 0.0
    l_trail = 0.65 if (dlg_cues and s_num < eff_count) else 0.0
    aud = ShotAudioSpec(
        dialogue_cues=dlg_cues,
        narration_text=beat.narration_line,
        ambience_cue=f"{loc_desc} diegetic atmosphere ({sound_prof})",
        foley_cues=foley,
        music_cue="" if domain == "silent_visual_drama" else sound_prof,
        allow_silence=(domain == "silent_visual_drama" and idx == eff_count - 2),
        j_cut_lead_seconds=j_lead,
        l_cut_trail_seconds=l_trail,
    )
    return perf, spatial, aud, shot_sz, lens, lgt, lead_nm


def compose_offline_hierarchical_storyboard(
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
    sel = reasoning.departments.selected_techniques or ["ambient", "natural_cinema", winner.treatment_id, "dramatic_narrative"]
    sound_prof, color_prof = sel[0], (sel[1] if len(sel) > 1 else "natural_cinema")
    domain = sel[3] if len(sel) > 3 else "dramatic_narrative"

    sched = shot_durations or compute_dynamic_shot_schedule(
        target_duration_seconds=target_duration_seconds, domain=domain, treatment_id=winner.treatment_id
    )
    eff_count = len(sched)
    brief = _build_general_brief(user_prompt, reasoning, winner, color_prof)
    grounded = CinemaKnowledgeGroundingEngine().extract_and_compress(
        user_prompt=user_prompt, source_text=source_text, source_document_path=source_document_path, target_beat_count=eff_count
    )
    chars = [e for e in grounded.entities if e.entity_type == "character"]
    locs = [e for e in grounded.entities if e.entity_type == "location"]
    objs = [e for e in grounded.entities if e.entity_type in ("vehicle", "product", "object")]
    loc_desc = locs[0].name if locs else reasoning.departments.production_design

    shots: list[ShotPlanContract] = []
    prev_exit = "Initial poised stillness in opening world geography"
    for idx in range(eff_count):
        s_num, s_dur = idx + 1, float(sched[idx])
        beat = grounded.compressed_beats[min(len(grounded.compressed_beats) - 1, idx)]
        perf, spatial, aud, shot_sz, lens, lgt, lead_nm = _build_shot_specs(
            idx=idx, eff_count=eff_count, s_dur=s_dur, beat=beat, chars=chars, objs=objs,
            loc_desc=loc_desc, domain=domain, sound_prof=sound_prof, emotional_exp=reasoning.intended_emotional_experience,
        )
        is_hero = s_num in (1, eff_count, max(1, eff_count // 2))
        gen_strat = "reference_conditioned" if is_hero else ("video_continuation" if shot_sz == "insert_match_action" else "text_to_video")
        edit_trans = "j_cut" if aud.j_cut_lead_seconds > 0 else ("l_cut" if aud.l_cut_trail_seconds > 0 else ("match_cut" if shot_sz == "insert_match_action" else "cut"))
        cur_exit = f"{lead_nm} completes '{beat.summary[:75]}' ({spatial.eyeline_vector})"

        shot = ShotPlanContract(
            shot_uid=f"shot_{s_num:03d}_b{beat.beat_order:02d}",
            shot_index=s_num, beat_index=beat.beat_order, beat_title=beat.narrative_phase,
            dramatic_beat_purpose=beat.consequence, observable_action=beat.observable_action,
            entry_state=prev_exit, exit_state=cur_exit, generation_strategy=gen_strat,
            performance_spec=perf, spatial_camera_spec=spatial, audio_spec=aud,
            dialogue_line=aud.dialogue_cues[0].line_text if aud.dialogue_cues else beat.narration_line,
            speaker_id=aud.dialogue_cues[0].speaker_name if aud.dialogue_cues else ("Narrator" if beat.narration_line else ""),
            editing_transition=edit_trans,
            narrative_purpose=f"[{beat.narrative_phase}] {beat.summary[:140]}",
            emotional_purpose=f"{winner.title} — tension={beat.tension_level:.2f}",
            source_reference=beat.source_citation or f"{reasoning.rights_clearance.source_classification}:beat_{s_num}",
            visual_storytelling_justification=f"{shot_sz} ({lens}) on {spatial.screen_direction_axis} axis ({spatial.eyeline_vector}) for '{beat.summary[:85]}'.",
            subject=beat.observable_action[:130], environment=loc_desc,
            composition=f"{shot_sz}: {spatial.subject_placement}",
            camera_angle=spatial.camera_position, camera_movement=spatial.camera_movement,
            lens_characteristics=lens, lighting=lgt,
            color_palette=", ".join(brief.visual_identity.color_palette),
            atmospheric_conditions="Natural air depth, realistic surface reflections, organic shadow falloff",
            physical_movement=perf.physical_behavior,
            temporal_continuity=f"Chained from Shot {max(1, s_num - 1)} exit state",
            expected_duration_seconds=s_dur,
            preceding_shot_relationship="Opening establishing frame" if s_num == 1 else f"Causal continuation from Shot {s_num - 1} ({edit_trans})",
            following_shot_relationship="Final resonant payoff hold" if s_num == eff_count else beat.consequence[:130],
            performance_direction=f"{perf.character_objective} | {perf.facial_expression} | {perf.gesture}",
            video_generation_prompt=(
                f"Photorealistic 24fps cinema, {lens}, {shot_sz} ({spatial.subject_placement}), {spatial.camera_position}, {spatial.camera_movement}: "
                f"{beat.observable_action}. Performance: {perf.facial_expression}, {perf.gesture}, {spatial.eyeline_vector}. "
                f"Environment: {loc_desc}, {lgt}. Practical physics, natural motion blur, zero text, zero watermarks."
            ),
            quality_acceptance_criteria="Photorealistic, coherent world identity, 180-degree continuity, believable physics, zero text.",
            importance_weight=1.65 if is_hero else 1.0,
            estimated_cost_usd=round(s_dur * 0.35, 3),
            dependencies=[f"shot_{s_num - 1:03d}_b{max(1, beat.beat_order - 1):02d}"] if s_num > 1 else [],
        )
        assign_hierarchy_to_shot(shot, s_num, eff_count, s_dur, color_prof, sound_prof)
        shots.append(shot)
        prev_exit = cur_exit

    return StoryboardContract(
        creative_brief=brief, shots=shots,
        total_planned_duration_seconds=round(sum(s.expected_duration_seconds for s in shots), 2),
    )



