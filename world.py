"""Persistent Cinematic World Model, Reusable Visual Identity Signatures & Causal Story Graph (Sections 06 & 07)."""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ayah.config import Settings, get_settings
from ayah.contracts import (
    CharacterEntityContract,
    LocationEntityContract,
    ObjectEntityContract,
    PersistentWorldModelContract,
    ShotPlanContract,
    StoryContradictionFinding,
    StoryGraphContract,
    StoryGraphNodeContract,
    VisualIdentityRecordContract,
    WorldChronologySnapshotContract,
)
from ayah.knowledge.cinema_grounding import CinemaKnowledgeGroundingEngine
from ayah.learning import CreativeLearningEngine
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import AssetRepository, WorldAndLearningRepository

logger = logging.getLogger("ayah.world")


def slugify_universe(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "universe").lower()).strip("-")
    return s[:80] or "cinematic-universe"


def compute_image_perceptual_signature(
    image_path: str | Path,
    *,
    provider: Any | None = None,
    contextual_text: str = "",
    production_id: str | None = None,
    shot_id: str | None = None,
) -> dict[str, Any]:
    """Computes a semantic 1408-D Vertex multimodal embedding when live, plus low-level visual fallback features."""
    p = Path(image_path)
    if not p.exists() or p.stat().st_size == 0:
        return {}
    sig_out: dict[str, Any] = {"source_file": p.name}
    if provider is not None and bool(getattr(getattr(provider, "settings", None), "LIVE_GENERATION_AUTHORIZED", False)):
        try:
            sem_vec = provider.embed_image_semantic(
                p,
                contextual_text=contextual_text,
                production_id=production_id,
                shot_id=shot_id,
            )
            if sem_vec:
                sig_out["semantic_embedding_1408"] = [round(float(x), 6) for x in sem_vec]
                sig_out["signature_mode"] = "vertex_multimodalembedding_001"
        except Exception as sem_exc:
            logger.warning("Semantic image embedding fallback for %s: %s", p.name, sem_exc)
    try:
        with Image.open(p) as im:
            rgb = im.convert("RGB").resize((128, 72))
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
            hist_vec: list[float] = []
            for ch_idx in range(3):
                h, _ = np.histogram(arr[:, :, ch_idx], bins=8, range=(0.0, 1.0), density=False)
                h_norm = (h / max(1.0, float(arr[:, :, ch_idx].size))).tolist()
                hist_vec.extend(round(float(x), 5) for x in h_norm)

            gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            grid_4x4: list[float] = []
            for gy in range(4):
                for gx in range(4):
                    patch = gray[gy * 18 : (gy + 1) * 18, gx * 32 : (gx + 1) * 32]
                    grid_4x4.append(round(float(np.mean(patch)), 4))

            gx_diff = np.abs(np.diff(gray, axis=1))
            gy_diff = np.abs(np.diff(gray, axis=0))
            edge_density = round(float(0.5 * (np.mean(gx_diff) + np.mean(gy_diff))), 5)
            sig_out.update({
                "rgb_hist_24": hist_vec,
                "luminance_grid_16": grid_4x4,
                "mean_rgb": [round(float(np.mean(arr[:, :, i])), 4) for i in range(3)],
                "contrast_std": round(float(np.std(gray)), 4),
                "edge_density": edge_density,
                "signature_mode": sig_out.get("signature_mode", "offline_low_level_fallback"),
            })
            return sig_out
    except Exception as exc:
        logger.warning("Visual signature computation skipped for %s: %s", p, exc)
        return sig_out if "semantic_embedding_1408" in sig_out else {}


def compare_perceptual_signatures(sig_a: dict[str, Any], sig_b: dict[str, Any]) -> dict[str, float]:
    """Computes semantic visual similarity (1408-D Vertex embedding cosine) when available, else low-level fallback."""
    if not sig_a or not sig_b:
        return {"overall_similarity": 0.0, "semantic_cosine": 0.0, "color_cosine": 0.0, "spatial_correlation": 0.0, "edge_match": 0.0}

    sem_cos: float | None = None
    if sig_a.get("semantic_embedding_1408") and sig_b.get("semantic_embedding_1408"):
        sa = np.asarray(sig_a["semantic_embedding_1408"], dtype=np.float32)
        sb = np.asarray(sig_b["semantic_embedding_1408"], dtype=np.float32)
        if sa.shape == sb.shape and sa.size > 0:
            s_den = float(np.linalg.norm(sa) * np.linalg.norm(sb))
            if s_den > 1e-8:
                sem_cos = max(0.0, min(1.0, float(np.dot(sa, sb) / s_den)))

    if "rgb_hist_24" not in sig_a or "rgb_hist_24" not in sig_b:
        sim_val = round(sem_cos, 4) if sem_cos is not None else 0.0
        return {"overall_similarity": sim_val, "semantic_cosine": sim_val, "color_cosine": 0.0, "spatial_correlation": 0.0, "edge_match": 0.0}

    va = np.asarray(sig_a["rgb_hist_24"], dtype=np.float32)
    vb = np.asarray(sig_b["rgb_hist_24"], dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    color_cos = float(np.dot(va, vb) / denom) if denom > 1e-8 else 0.0

    ga = np.asarray(sig_a.get("luminance_grid_16", [0.5] * 16), dtype=np.float32)
    gb = np.asarray(sig_b.get("luminance_grid_16", [0.5] * 16), dtype=np.float32)
    g_diff = float(np.mean(np.abs(ga - gb)))
    spatial_sim = max(0.0, 1.0 - g_diff * 1.8)

    ea = float(sig_a.get("edge_density", 0.05))
    eb = float(sig_b.get("edge_density", 0.05))
    edge_match = max(0.0, 1.0 - abs(ea - eb) * 6.0)

    low_level = 0.50 * color_cos + 0.30 * spatial_sim + 0.20 * edge_match
    overall = round((0.82 * sem_cos + 0.18 * low_level) if sem_cos is not None else low_level, 4)
    return {
        "overall_similarity": max(0.0, min(1.0, overall)),
        "semantic_cosine": round(sem_cos, 4) if sem_cos is not None else 0.0,
        "color_cosine": round(color_cos, 4),
        "spatial_correlation": round(spatial_sim, 4),
        "edge_match": round(edge_match, 4),
    }


class CinematicWorldEngine:
    """Maintains structured, evolving world state, visual identities, and causal story graphs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.grounding = CinemaKnowledgeGroundingEngine(self.settings)
        self.learning = CreativeLearningEngine(self.settings)

    def build_and_persist_world_model(
        self,
        *,
        production_id: str,
        title: str,
        user_prompt: str,
        source_text: str = "",
        source_document_path: str | None = None,
        universe_slug: str | None = None,
        universe_name: str | None = None,
        reference_asset_paths: list[str] | None = None,
        tenant_id: str = "tenant_owner",
    ) -> PersistentWorldModelContract:
        slug = slugify_universe(universe_slug or universe_name or title[:55])
        uname = (universe_name or title or "Original Cinematic Universe")[:180]
        combined = f"{user_prompt}\n{source_text[:15000]}".strip()

        existing = self.load_universe_world_model(slug)
        ex_chars = {c.entity_id: c for c in (existing.characters if existing else [])}
        ex_locs = {l.entity_id: l for l in (existing.locations if existing else [])}
        ex_objs = {o.entity_id: o for o in (existing.objects if existing else [])}

        grounded = self.grounding.extract_and_compress(
            user_prompt=user_prompt,
            source_text=source_text,
            source_document_path=source_document_path,
            reference_asset_paths=reference_asset_paths,
            target_beat_count=6,
            production_id=production_id,
        )

        canon_rules = self._derive_canon_rules(combined)
        chars, locs, objs = self._entities_from_grounding(grounded.entities, ex_chars, ex_locs, ex_objs)

        valid_ref_paths = [str(Path(p)) for p in (reference_asset_paths or []) if p and Path(p).exists()]
        ref_asset_id = self._find_approved_reference_asset_id(valid_ref_paths)
        if ref_asset_id:
            if objs and grounded.source_domain == "product_concept_commercial":
                objs[0].reference_asset_id = objs[0].reference_asset_id or ref_asset_id
            elif chars:
                chars[0].reference_asset_id = chars[0].reference_asset_id or ref_asset_id

        with session_scope(self.settings) as session:
            wrepo = WorldAndLearningRepository(session)
            uni = wrepo.get_or_create_universe(
                slug=slug,
                name=uname,
                description=user_prompt[:500],
                canon_rules=canon_rules,
                tenant_id=tenant_id,
            )
            uni_id = uni.id
            self._persist_entities(wrepo, uni_id, production_id, chars, locs, objs, valid_ref_paths)

        for fact in grounded.verified_facts[:10]:
            self.learning.record_verified_source_fact(
                production_id=production_id,
                universe_id=uni_id,
                fact_summary=fact.statement,
                source_citation=fact.source_citation,
                is_approved_canon=False,
                tenant_id=tenant_id,
            )

        return PersistentWorldModelContract(
            universe_id=uni_id,
            universe_slug=slug,
            universe_name=uname,
            canon_rules=canon_rules,
            characters=chars,
            locations=locs,
            objects=objs,
            chronology=[],
        )

    def load_universe_world_model(
        self, universe_slug_or_id: str, production_id: str | None = None
    ) -> PersistentWorldModelContract | None:
        if not universe_slug_or_id:
            return None
        with session_scope(self.settings) as session:
            from sqlalchemy import select
            from ayah.persistence.models import CinematicUniverseRecord

            wrepo = WorldAndLearningRepository(session)
            uni = session.get(CinematicUniverseRecord, universe_slug_or_id)
            if uni is None:
                uni = session.execute(
                    select(CinematicUniverseRecord).where(
                        CinematicUniverseRecord.slug == slugify_universe(universe_slug_or_id)
                    )
                ).scalar_one_or_none()
            if uni is None:
                return None

            chars, locs, objs = [], [], []
            for ent in wrepo.list_world_entities(uni.id):
                app = ent.appearance_spec_json or {}
                wp = ent.wardrobe_proportions_json or {}
                hm = ent.history_motivations_json or {}
                if ent.entity_type == "character":
                    chars.append(
                        CharacterEntityContract(
                            entity_id=ent.entity_key,
                            canonical_name=ent.canonical_name,
                            role_archetype=app.get("role_archetype", "protagonist"),
                            age_description=app.get("age_description", ""),
                            facial_characteristics=app.get("facial_characteristics", ""),
                            hair_and_eyes=app.get("hair_and_eyes", ""),
                            skin_and_complexion=app.get("skin_and_complexion", ""),
                            wardrobe_specification=wp.get("wardrobe_specification", ""),
                            physical_proportions=wp.get("physical_proportions", ""),
                            history_and_backstory=hm.get("history_and_backstory", ""),
                            motivations=hm.get("motivations", ""),
                            relationships=ent.relationships_json or {},
                            baseline_knowledge=hm.get("baseline_knowledge", []),
                            voice_profile=app.get("voice_profile", ""),
                            conditioning_anchor_prompt=ent.identity_signature,
                            reference_asset_id=ent.reference_asset_id,
                        )
                    )
                elif ent.entity_type == "location":
                    locs.append(
                        LocationEntityContract(
                            entity_id=ent.entity_key,
                            canonical_name=ent.canonical_name,
                            geography_and_era=app.get("geography_and_era", ""),
                            architectural_details=app.get("architectural_details", ""),
                            materials_and_textures=app.get("materials_and_textures", ""),
                            default_lighting_and_weather=app.get("default_lighting_and_weather", ""),
                            conditioning_anchor_prompt=ent.identity_signature,
                            reference_asset_id=ent.reference_asset_id,
                        )
                    )
                elif ent.entity_type == "object":
                    objs.append(
                        ObjectEntityContract(
                            entity_id=ent.entity_key,
                            canonical_name=ent.canonical_name,
                            category=app.get("category", "prop"),
                            physical_design_spec=app.get("physical_design_spec", ""),
                            surface_materials=app.get("surface_materials", ""),
                            motion_physics_rules=app.get("motion_physics_rules", ""),
                            initial_physical_state=app.get("initial_physical_state", "intact"),
                            conditioning_anchor_prompt=ent.identity_signature,
                            reference_asset_id=ent.reference_asset_id,
                        )
                    )

            chron = [
                WorldChronologySnapshotContract(
                    act_index=r.act_index,
                    chapter_index=r.chapter_index,
                    scene_index=r.scene_index,
                    shot_index=r.shot_index,
                    narrative_timestamp=r.narrative_timestamp,
                    time_of_day=(r.environment_time_weather_json or {}).get("time_of_day", "dawn"),
                    weather_and_atmosphere=(r.environment_time_weather_json or {}).get("weather", "clear"),
                    lighting_state=(r.environment_time_weather_json or {}).get("lighting", "natural"),
                    character_states=r.character_states_json or {},
                    object_states=r.object_states_json or {},
                    audience_knowledge=r.audience_knowledge_json or [],
                    prior_events_summary=r.prior_events_summary or "",
                    future_narrative_hooks=r.future_hooks_json or [],
                )
                for r in wrepo.list_chronology(uni.id, production_id=production_id)
            ]
            return PersistentWorldModelContract(
                universe_id=uni.id,
                universe_slug=uni.slug,
                universe_name=uni.name,
                canon_rules=uni.canon_rules_json or [],
                characters=chars,
                locations=locs,
                objects=objs,
                chronology=chron,
            )

    def evolve_and_condition_shots(
        self,
        *,
        production_id: str,
        shots: list[ShotPlanContract],
        world_model: PersistentWorldModelContract,
        time_jump_years: int = 0,
    ) -> PersistentWorldModelContract:
        total = max(1, len(shots))
        snapshots: list[WorldChronologySnapshotContract] = []
        c_map = {c.entity_id: c for c in world_model.characters}
        l_map = {l.entity_id: l for l in world_model.locations}
        o_map = {o.entity_id: o for o in world_model.objects}
        tods = ["pre-dawn twilight", "golden dawn", "crisp daylight", "amber dusk", "moonlit night"]
        prev_scene = -1

        with session_scope(self.settings) as session:
            from sqlalchemy import delete
            from ayah.persistence.models import WorldChronologyStateRecord

            session.execute(delete(WorldChronologyStateRecord).where(WorldChronologyStateRecord.production_id == production_id))
            wrepo = WorldAndLearningRepository(session)
            for idx, shot in enumerate(shots):
                prog = idx / max(1, total - 1) if total > 1 else 0.0
                env_low = f"{shot.lighting} {shot.environment}".lower()
                if time_jump_years <= 0 and total < 8:
                    if "night" in env_low or "nocturnal" in env_low or "midnight" in env_low:
                        tod = "rain-streaked night" if "rain" in env_low else "night"
                    elif "morning" in env_low or "dawn" in env_low:
                        tod = "early morning"
                    elif "dusk" in env_low or "twilight" in env_low:
                        tod = "monsoon dusk" if "monsoon" in env_low or "rain" in env_low else "amber dusk"
                    else:
                        tod = "consistent scene lighting"
                else:
                    tod = tods[min(len(tods) - 1, int(prog * len(tods)))]
                if not shot.character_ids and world_model.characters:
                    shot.character_ids = [world_model.characters[0].entity_id] + (
                        [world_model.characters[1].entity_id] if len(world_model.characters) > 1 and (idx % 3 == 1 or prog > 0.65) else []
                    )
                if not shot.location_id and world_model.locations:
                    shot.location_id = world_model.locations[min(len(world_model.locations) - 1, int(prog * len(world_model.locations)))].entity_id
                if not shot.object_ids and world_model.objects:
                    shot.object_ids = [world_model.objects[0].entity_id]

                c_states, o_states, anchors = {}, {}, []
                for cid in shot.character_ids:
                    ch = c_map.get(cid)
                    if ch:
                        wear = "determined attire" if prog < 0.25 else ("weathered, damp/dust-worn fabric" if prog < 0.75 else "taxed yet resolved")
                        age_s = f", aged +{time_jump_years}y with silvered temples preserving exact bone structure/eyes" if time_jump_years > 0 else ""
                        c_states[cid] = {
                            "name": ch.canonical_name, "physical_condition": f"{wear}{age_s}",
                            "wardrobe": ch.wardrobe_specification, "emotional_state": shot.emotional_purpose[:90],
                            "knowledge_state": ch.baseline_knowledge + [f"Scene {shot.scene_index}"],
                        }
                        anchors.append(f"[{ch.canonical_name}: {ch.facial_characteristics}, {ch.hair_and_eyes}, {ch.physical_proportions}, {ch.wardrobe_specification} ({wear}{age_s})]")
                for oid in shot.object_ids:
                    ob = o_map.get(oid)
                    if ob:
                        ost = ob.initial_physical_state if prog < 0.4 else f"{ob.initial_physical_state} in {tod}"
                        o_states[oid] = ost
                        anchors.append(f"[{ob.canonical_name}: {ob.physical_design_spec}, {ob.surface_materials}, state={ost}]")
                if shot.location_id in l_map:
                    anchors.append(f"[Location {l_map[shot.location_id].canonical_name}: {l_map[shot.location_id].architectural_details}]")

                anchor_str = " ".join(anchors)
                shot.continuity_anchor_text = anchor_str
                if anchor_str and not shot.locked and "Continuity Lock:" not in shot.video_generation_prompt:
                    shot.video_generation_prompt = f"{shot.video_generation_prompt.rstrip('. ')}. Continuity Lock: {anchor_str}."

                if shot.scene_index != prev_scene or idx == total - 1:
                    prev_scene = shot.scene_index
                    snap = WorldChronologySnapshotContract(
                        act_index=shot.act_index, chapter_index=shot.chapter_index,
                        scene_index=shot.scene_index, shot_index=shot.shot_index,
                        narrative_timestamp=f"Act {shot.act_index} · Scene {shot.scene_index} ({tod})",
                        time_of_day=tod, weather_and_atmosphere=shot.atmospheric_conditions, lighting_state=shot.lighting,
                        character_states=c_states, object_states=o_states,
                        audience_knowledge=[f"Scene {shot.scene_index}: {shot.narrative_purpose[:90]}"],
                        prior_events_summary=shot.preceding_shot_relationship, future_narrative_hooks=[shot.following_shot_relationship],
                    )
                    snapshots.append(snap)
                    if world_model.universe_id:
                        wrepo.record_chronology_snapshot(
                            universe_id=world_model.universe_id, production_id=production_id,
                            act_index=snap.act_index, chapter_index=snap.chapter_index,
                            scene_index=snap.scene_index, shot_index=snap.shot_index,
                            narrative_timestamp=snap.narrative_timestamp,
                            environment_time_weather={"time_of_day": tod, "weather": snap.weather_and_atmosphere, "lighting": snap.lighting_state},
                            character_states=c_states, object_states=o_states,
                            audience_knowledge=snap.audience_knowledge, prior_events_summary=snap.prior_events_summary,
                            future_hooks=snap.future_narrative_hooks,
                        )
        world_model.chronology = snapshots
        return world_model

    def apply_time_jump_to_universe(self, universe_id: str, years_delta: int, note: str = "") -> None:
        """Evolves persistent characters forward in time while preserving core facial bone structure & identity."""
        with session_scope(self.settings) as session:
            wrepo = WorldAndLearningRepository(session)
            for ent in wrepo.list_world_entities(universe_id, entity_type="character"):
                app = dict(ent.appearance_spec_json or {})
                prev_age = app.get("age_description", "adult")
                app["age_description"] = f"{prev_age} (+{years_delta} years later)"
                app["hair_and_eyes"] = f"{app.get('hair_and_eyes', 'expressive eyes')}, temples silvered by {years_delta} years"
                app["skin_and_complexion"] = f"{app.get('skin_and_complexion', 'natural skin')}, matured lines preserving exact facial bone structure"
                ent.appearance_spec_json = app
                ent.identity_signature = (
                    f"{ent.canonical_name}: {app.get('facial_characteristics', '')}, {app['hair_and_eyes']}, "
                    f"{app['skin_and_complexion']} ({note or f'+{years_delta}y continuation'})"
                )

    def _persist_entities(
        self,
        wrepo: WorldAndLearningRepository,
        uni_id: str,
        production_id: str,
        chars: list[CharacterEntityContract],
        locs: list[LocationEntityContract],
        objs: list[ObjectEntityContract],
        ref_paths: list[str] | None = None,
    ) -> None:
        ref_sig = compute_image_perceptual_signature(ref_paths[0]) if (ref_paths and Path(ref_paths[0]).exists()) else {}
        for idx, ch in enumerate(chars):
            wrepo.upsert_world_entity(
                universe_id=uni_id, production_id=production_id, entity_key=ch.entity_id,
                entity_type="character", canonical_name=ch.canonical_name,
                identity_signature=ch.conditioning_anchor_prompt,
                appearance_spec={
                    "role_archetype": ch.role_archetype, "age_description": ch.age_description,
                    "facial_characteristics": ch.facial_characteristics, "hair_and_eyes": ch.hair_and_eyes,
                    "skin_and_complexion": ch.skin_and_complexion, "voice_profile": ch.voice_profile,
                },
                wardrobe_proportions={"wardrobe_specification": ch.wardrobe_specification, "physical_proportions": ch.physical_proportions},
                history_motivations={"history_and_backstory": ch.history_and_backstory, "motivations": ch.motivations, "baseline_knowledge": ch.baseline_knowledge},
                relationships=ch.relationships, reference_asset_id=ch.reference_asset_id,
            )
            wrepo.upsert_visual_identity_record(
                universe_id=uni_id, identity_key=ch.entity_id, category="character",
                canonical_name=ch.canonical_name,
                physical_geometry_spec=f"{ch.facial_characteristics}; {ch.hair_and_eyes}; {ch.physical_proportions}",
                surface_and_wardrobe_spec=f"{ch.skin_and_complexion}; {ch.wardrobe_specification}",
                viewing_angles=["front_three_quarter", "profile_eyeline", "medium_two_shot", "close_up"],
                approved_states={"act_1": "initial attire", "crucible": "weathered/active", "resolution": "resolved"},
                reference_paths=ref_paths if (idx == 0 and ref_paths and not objs) else [],
                perceptual_signature=ref_sig if (idx == 0 and ref_sig and not objs) else {},
                conditioning_prompt=ch.conditioning_anchor_prompt,
            )
        for lc in locs:
            wrepo.upsert_world_entity(
                universe_id=uni_id, production_id=production_id, entity_key=lc.entity_id,
                entity_type="location", canonical_name=lc.canonical_name,
                identity_signature=lc.conditioning_anchor_prompt,
                appearance_spec={
                    "geography_and_era": lc.geography_and_era, "architectural_details": lc.architectural_details,
                    "materials_and_textures": lc.materials_and_textures, "default_lighting_and_weather": lc.default_lighting_and_weather,
                },
                reference_asset_id=lc.reference_asset_id,
            )
            wrepo.upsert_visual_identity_record(
                universe_id=uni_id, identity_key=lc.entity_id, category="location",
                canonical_name=lc.canonical_name,
                physical_geometry_spec=lc.architectural_details,
                surface_and_wardrobe_spec=lc.materials_and_textures,
                viewing_angles=["wide_establishing", "reverse_180_axis", "detail_insert"],
                approved_states={"dawn": lc.default_lighting_and_weather},
                conditioning_prompt=lc.conditioning_anchor_prompt,
            )
        for idx, ob in enumerate(objs):
            wrepo.upsert_world_entity(
                universe_id=uni_id, production_id=production_id, entity_key=ob.entity_id,
                entity_type="object", canonical_name=ob.canonical_name,
                identity_signature=ob.conditioning_anchor_prompt,
                appearance_spec={
                    "category": ob.category, "physical_design_spec": ob.physical_design_spec,
                    "surface_materials": ob.surface_materials, "motion_physics_rules": ob.motion_physics_rules,
                    "initial_physical_state": ob.initial_physical_state,
                },
                reference_asset_id=ob.reference_asset_id,
            )
            wrepo.upsert_visual_identity_record(
                universe_id=uni_id, identity_key=ob.entity_id, category=ob.category,
                canonical_name=ob.canonical_name,
                physical_geometry_spec=ob.physical_design_spec,
                surface_and_wardrobe_spec=ob.surface_materials,
                viewing_angles=["low_three_quarter_hero", "side_tracking_profile", "macro_surface_detail"],
                approved_states={"initial": ob.initial_physical_state},
                reference_paths=ref_paths if (idx == 0 and ref_paths) else [],
                perceptual_signature=ref_sig if (idx == 0 and ref_sig) else {},
                conditioning_prompt=ob.conditioning_anchor_prompt,
            )

    def _derive_canon_rules(self, text: str) -> list[str]:
        low = text.lower()
        rules = [
            "Characters, hero objects, and locations retain invariant physical proportions, materials, and facial geometry across all shots.",
            "Time-of-day, weather, clothing wear, and character knowledge evolve monotonically unless an explicit flashback/epilogue is marked.",
        ]
        if any(w in low for w in ("without dialogue", "no dialogue", "silent", "without explanatory")):
            rules.append("Zero spoken explanatory dialogue; communicate emotion through acting, props, visual relationships, and natural sound.")
        if any(w in low for w in ("commercial", "automotive", "vehicle", "electric", "concept")):
            rules.append("Maintain exact vehicle/product proportions, paint finish, wheel geometry, and believable road physics.")
        return rules

    def _find_approved_reference_asset_id(self, paths: list[str] | None) -> str | None:
        with session_scope(self.settings) as session:
            arepo = AssetRepository(session)
            for p_str in paths or []:
                if Path(p_str).exists():
                    for cand in arepo.list_assets(asset_type="image", approved_only=True, limit=40):
                        if cand.local_cache_path == str(Path(p_str)):
                            return cand.id
            imgs = arepo.list_assets(asset_type="image", approved_only=True, limit=5)
            return imgs[0].id if imgs else None

    def _entities_from_grounding(
        self,
        grounded_entities: list[Any],
        ex_chars: dict[str, CharacterEntityContract],
        ex_locs: dict[str, LocationEntityContract],
        ex_objs: dict[str, ObjectEntityContract],
    ) -> tuple[list[CharacterEntityContract], list[LocationEntityContract], list[ObjectEntityContract]]:
        chars = list(ex_chars.values())
        locs = list(ex_locs.values())
        objs = list(ex_objs.values())
        seen_c = {c.entity_id for c in chars}
        seen_l = {l.entity_id for l in locs}
        seen_o = {o.entity_id for o in objs}

        for ge in grounded_entities:
            slug = slugify_universe(ge.name)[:48]
            if ge.entity_type == "character":
                eid = f"char_{slug}"
                if eid in seen_c:
                    continue
                seen_c.add(eid)
                chars.append(
                    CharacterEntityContract(
                        entity_id=eid, canonical_name=ge.name,
                        role_archetype=ge.role_or_category or ("protagonist" if not chars else "supporting"),
                        age_description="adult",
                        facial_characteristics=ge.physical_description or "consistent facial bone structure, expressive eyes",
                        hair_and_eyes="natural hair and expressive eyes",
                        skin_and_complexion="natural photorealistic skin texture",
                        wardrobe_specification=ge.surface_or_wardrobe or "grounded practical attire",
                        physical_proportions="consistent natural human proportions",
                        history_and_backstory=f"Persistent character ({ge.name})",
                        motivations=ge.motivation_or_function or "Fulfill central dramatic objective",
                        baseline_knowledge=["initial_world_stakes"],
                        voice_profile=ge.voice_cue or "Charon",
                        conditioning_anchor_prompt=f"{ge.name}: {ge.physical_description}, {ge.surface_or_wardrobe}",
                    )
                )
            elif ge.entity_type == "location":
                eid = f"loc_{slug}"
                if eid in seen_l:
                    continue
                seen_l.add(eid)
                locs.append(
                    LocationEntityContract(
                        entity_id=eid, canonical_name=ge.name,
                        geography_and_era="Grounded narrative setting",
                        architectural_details=ge.physical_description,
                        materials_and_textures=ge.surface_or_wardrobe,
                        default_lighting_and_weather="Directional natural cinema lighting",
                        conditioning_anchor_prompt=f"{ge.name}: {ge.physical_description}, {ge.surface_or_wardrobe}",
                    )
                )
            else:
                eid = f"obj_{slug}"
                if eid in seen_o:
                    continue
                seen_o.add(eid)
                objs.append(
                    ObjectEntityContract(
                        entity_id=eid, canonical_name=ge.name,
                        category=ge.entity_type if ge.entity_type in ("vehicle", "product") else (ge.role_or_category or "prop"),
                        physical_design_spec=ge.physical_description,
                        surface_materials=ge.surface_or_wardrobe,
                        motion_physics_rules="Physically accurate inertia, weight, contact shadows, and surface optics",
                        initial_physical_state="intact",
                        conditioning_anchor_prompt=f"{ge.name}: {ge.physical_description}, {ge.surface_or_wardrobe}",
                    )
                )

        if len(chars) >= 2:
            chars[0].relationships[chars[1].canonical_name] = "central dramatic counterpart"
            chars[1].relationships[chars[0].canonical_name] = "central dramatic counterpart"
        return chars, locs, objs

    def build_and_validate_story_graph(
        self,
        *,
        production_id: str,
        world_model: PersistentWorldModelContract,
        shots: list[ShotPlanContract],
        central_conflict: str = "",
        thematic_thesis: str = "",
        world_version: int = 1,
        is_episodic_series: bool = False,
    ) -> StoryGraphContract:
        """Constructs the persistent causal Story Graph across shots and runs automatic contradiction detection."""
        nodes: list[StoryGraphNodeContract] = []
        total = max(1, len(shots))
        setup_anchor_key = "setup_central_stakes"

        for idx, s in enumerate(shots):
            nkey = f"node_s{s.shot_index:03d}"
            parent_keys = [f"node_s{shots[idx - 1].shot_index:03d}"] if idx > 0 else []
            s_key = setup_anchor_key if idx == 0 else (f"setup_midpoint_{s.shot_index}" if idx == total // 2 and total >= 4 else "")
            p_key = setup_anchor_key if (idx == total - 1 and total >= 2 and not is_episodic_series) else ""

            char_gain = {cid: [f"event_s{s.shot_index}"] for cid in s.character_ids}
            req_know = {cid: ["initial_world_stakes"] for cid in s.character_ids} if idx > 0 else {}

            obj_changes: dict[str, str] = {}
            act_only = f"{s.observable_action} {s.physical_movement}".lower()
            act_cleaned = re.sub(r"\bno\s+burned[-\s]?in\b|\bwithout\s+\w+\b", "", act_only)
            for oid in s.object_ids:
                if re.search(r"\b(?:shatters|shattered|destroys|destroyed|incinerates|incinerated|sinks|sank|crushed)\b", act_cleaned):
                    obj_changes[oid] = "destroyed"
                elif re.search(r"\b(?:repairs|repaired|stitches|stitched|forges|forged|restores|restored)\b", act_cleaned):
                    obj_changes[oid] = "restored"
                else:
                    obj_changes[oid] = "active_in_scene"

            nodes.append(
                StoryGraphNodeContract(
                    node_key=nkey,
                    act_index=s.act_index,
                    scene_index=s.scene_index,
                    beat_index=s.beat_index,
                    shot_index=s.shot_index,
                    actor_ids=list(s.character_ids),
                    location_id=s.location_id,
                    objective=s.performance_spec.character_objective or s.narrative_purpose[:140],
                    action=s.observable_action or s.subject[:160],
                    consequence=s.following_shot_relationship[:160],
                    causal_parent_keys=parent_keys,
                    setup_key=s_key,
                    payoff_for_key=p_key,
                    character_knowledge_gain=char_gain,
                    required_character_knowledge=req_know,
                    audience_knowledge_gain=[f"Beat {s.beat_index}: {s.narrative_purpose[:110]}"],
                    object_state_changes=obj_changes,
                    unresolved_conflict=s.following_shot_relationship if (is_episodic_series and idx == total - 1) else "",
                    emotional_transition=s.performance_spec.emotional_transition or s.emotional_purpose[:120],
                    epistemic_status="verified_fact" if "fact" in s.source_reference.lower() else "approved_canon",
                    source_citation=s.source_reference,
                )
            )

        contradictions = self.validate_story_graph_causality(
            nodes=nodes, world_model=world_model, is_episodic_series=is_episodic_series
        )
        unresolved = [n.unresolved_conflict for n in nodes if n.unresolved_conflict]

        with session_scope(self.settings) as session:
            WorldAndLearningRepository(session).save_story_graph_nodes(
                production_id=production_id,
                universe_id=world_model.universe_id or None,
                world_version=world_version,
                nodes=[n.model_dump(mode="json") for n in nodes],
                contradictions=[c.model_dump(mode="json") for c in contradictions],
            )

        return StoryGraphContract(
            universe_id=world_model.universe_id,
            production_id=production_id,
            world_version=world_version,
            central_conflict=central_conflict,
            thematic_thesis=thematic_thesis,
            nodes=nodes,
            contradictions=contradictions,
            unresolved_hooks=unresolved,
            causality_valid=(len(contradictions) == 0),
        )

    @staticmethod
    def validate_story_graph_causality(
        *,
        nodes: list[StoryGraphNodeContract],
        world_model: PersistentWorldModelContract | None = None,
        is_episodic_series: bool = False,
    ) -> list[StoryContradictionFinding]:
        """Automatically detects impossible character knowledge, premature revelations, destroyed-object reuse, and causal orphans."""
        findings: list[StoryContradictionFinding] = []
        known_by_char: dict[str, set[str]] = {
            ch.entity_id: set(ch.baseline_knowledge or ["initial_world_stakes"])
            for ch in (world_model.characters if world_model else [])
        }
        active_setups: set[str] = set()
        paid_setups: set[str] = set()
        object_states: dict[str, str] = {}
        seen_node_keys: set[str] = set()

        for idx, n in enumerate(nodes):
            if idx > 0 and not n.causal_parent_keys:
                findings.append(
                    StoryContradictionFinding(
                        contradiction_type="causal_orphan_beat", severity="medium",
                        node_key=n.node_key, shot_index=n.shot_index,
                        description=f"Shot {n.shot_index} ({n.node_key}) has no causal antecedent.",
                        auto_repair_action=f"Link causal_parent_keys to {nodes[idx - 1].node_key}.",
                    )
                )
            for pk in n.causal_parent_keys:
                if pk not in seen_node_keys:
                    findings.append(
                        StoryContradictionFinding(
                            contradiction_type="invalid_causal_dependency", severity="high",
                            node_key=n.node_key, shot_index=n.shot_index,
                            description=f"Node {n.node_key} depends on future or missing event '{pk}'.",
                            auto_repair_action="Reorder beat or remove future dependency.",
                        )
                    )
            seen_node_keys.add(n.node_key)

            for cid, req_list in n.required_character_knowledge.items():
                cur_k = known_by_char.setdefault(cid, {"initial_world_stakes"})
                for rk in req_list:
                    if rk not in cur_k:
                        findings.append(
                            StoryContradictionFinding(
                                contradiction_type="impossible_character_knowledge", severity="high",
                                node_key=n.node_key, shot_index=n.shot_index,
                                description=f"Character '{cid}' acts on '{rk}' at Shot {n.shot_index} before learning it.",
                                auto_repair_action=f"Insert discovery beat for '{rk}' prior to Shot {n.shot_index}.",
                            )
                        )
            for cid, gain_list in n.character_knowledge_gain.items():
                known_by_char.setdefault(cid, {"initial_world_stakes"}).update(gain_list)

            if n.payoff_for_key:
                if n.payoff_for_key not in active_setups:
                    findings.append(
                        StoryContradictionFinding(
                            contradiction_type="premature_revelation", severity="high",
                            node_key=n.node_key, shot_index=n.shot_index,
                            description=f"Payoff for '{n.payoff_for_key}' occurs at Shot {n.shot_index} before setup.",
                            auto_repair_action=f"Establish setup '{n.payoff_for_key}' before Shot {n.shot_index}.",
                        )
                    )
                else:
                    paid_setups.add(n.payoff_for_key)
            if n.setup_key:
                active_setups.add(n.setup_key)

            for oid, new_st in n.object_state_changes.items():
                if object_states.get(oid) == "destroyed" and new_st not in ("destroyed", "restored"):
                    findings.append(
                        StoryContradictionFinding(
                            contradiction_type="destroyed_or_lost_object_reuse", severity="high",
                            node_key=n.node_key, shot_index=n.shot_index,
                            description=f"Object '{oid}' was destroyed earlier but appears '{new_st}' at Shot {n.shot_index}.",
                            auto_repair_action="Add restoration beat or mark scene as flashback.",
                        )
                    )
                object_states[oid] = new_st

        if not is_episodic_series and len(nodes) >= 2:
            for sk in sorted(active_setups - paid_setups):
                if sk == "setup_central_stakes":
                    findings.append(
                        StoryContradictionFinding(
                            contradiction_type="unpaid_narrative_setup", severity="medium",
                            node_key=nodes[-1].node_key, shot_index=nodes[-1].shot_index,
                            description=f"Central setup '{sk}' was never paid off by the ending.",
                            auto_repair_action="Resolve central setup in finale or mark as continuing series.",
                        )
                    )
        return findings






