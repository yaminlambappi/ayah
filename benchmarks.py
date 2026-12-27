"""Executable Verification Runner for All 8 Required UACI V3 Acceptance Benchmarks (A–H) with Honest Provenance."""

from __future__ import annotations

import json
import time
from typing import Any

from ayah.config import PACKAGE_DIR, Settings, get_settings
from ayah.pipeline import ProductionOrchestrator


def _run_benchmarks_a_and_b(orchestrator: ProductionOrchestrator) -> dict[str, Any]:
    sources_dir = PACKAGE_DIR / "knowledge" / "sources"
    odyssey_src = sources_dir / "homers_odyssey_public_domain_excerpt.txt"
    bmw_src = sources_dir / "automotive_electric_concept_brief.txt"
    out: dict[str, Any] = {}

    pkg_a = orchestrator.prepare_production_package(
        mode="general",
        prompt=(
            "Create a 15-minute original cinematic adaptation of Homer's Odyssey from verified public-domain source material, "
            "demonstrating narrative depth, emotional intensity, practical bronze-age realism, dramatic sea scale, "
            "and persistent Odysseus character continuity across the complete journey."
        ),
        duration_seconds=900.0,
        max_budget_usd=500.0,
        source_document_path=str(odyssey_src),
        universe_slug="odyssey-v3-public-domain",
    )
    info_a = orchestrator.inspect_production(pkg_a["production_id"])
    shot_durs_a = [round(float(s["expected_duration_seconds"]), 2) for s in info_a["shots"]]
    out["A_odyssey_15m_adaptation"] = {
        "production_id": pkg_a["production_id"],
        "media_provenance": "PACKAGE_PREPARED_ZERO_SPEND",
        "planned_duration_seconds": info_a["total_duration_seconds"],
        "shot_count": len(info_a["shots"]),
        "non_uniform_shot_durations_verified": len(set(shot_durs_a[:10])) >= 3,
        "act_count": len(info_a["acts"]),
        "story_graph_nodes": len(info_a["story_graph"]),
        "story_graph_contradictions": sum(len(n["contradictions"]) for n in info_a["story_graph"]),
        "world_entities": [e["canonical_name"] for e in info_a["world_entities"]],
        "selected_treatment": (info_a["creative_reasoning"] or {}).get("selected_treatment", {}).get("title"),
        "estimated_full_live_cost_usd": pkg_a["cost_estimate"]["total_reserved_cost_usd"],
        "package_path": pkg_a["package_path"],
    }

    run_b = orchestrator.run_general_production(
        prompt=(
            "Create a premium 45-second BMW electric vehicle concept commercial that makes the audience desire "
            "the driving experience, with consistent sculpted vehicle identity, physically believable road motion, "
            "and precision twilight cinematography."
        ),
        duration_seconds=45.0,
        max_budget_usd=60.0,
        source_document_path=str(bmw_src),
        universe_slug="bmw-electric-concept-v3",
    )
    rev_b = orchestrator.apply_natural_language_revision(
        run_b["production_id"],
        "Replace the vehicle with a satin-silver electric coupe while preserving the environment and camera direction",
    )
    diff_b = orchestrator.compare_production_versions(run_b["production_id"], 1, 2)
    undo_b = orchestrator.undo_last_revision(run_b["production_id"])
    info_b = orchestrator.inspect_production(run_b["production_id"])
    out["B_bmw_45s_concept_commercial"] = {
        "production_id": run_b["production_id"],
        "state": info_b["state"],
        "media_provenance": info_b["media_provenance"],
        "provenance_report": info_b["provenance_report"],
        "final_video_path": info_b["final_video_path"],
        "shot_count": len(info_b["shots"]),
        "shot_durations": [s["expected_duration_seconds"] for s in info_b["shots"]],
        "visual_identities": info_b["visual_identities"],
        "selective_revision_verified": {
            "changed_shots": diff_b["changed_shot_count"],
            "preserved_camera_all": all(c.get("preserved_camera", True) for c in diff_b["changed_shots"]),
            "preserved_environment_all": all(c.get("preserved_environment", True) for c in diff_b["changed_shots"]),
            "rendered_media_delta": rev_b["media_delta_verification"],
        },
        "undo_restored_version": undo_b["restored_from_version"],
        "complete_film_review": info_b["complete_film_review"],
    }
    return out


def _run_benchmarks_c_to_e(orchestrator: ProductionOrchestrator) -> dict[str, Any]:
    sources_dir = PACKAGE_DIR / "knowledge" / "sources"
    quantum_src = sources_dir / "quantum_entanglement_scientific_source.txt"
    out: dict[str, Any] = {}

    run_c = orchestrator.run_general_production(
        prompt=(
            "Create an original emotional Bangladeshi short film ('The Last Uniform') about a father's silent sacrifice "
            "for his daughter's school uniform during monsoon season, communicated strictly through acting, environmental "
            "courtyard detail, visual relationships, and natural sound without explanatory dialogue."
        ),
        duration_seconds=48.0,
        max_budget_usd=60.0,
        universe_slug="the-last-uniform-v3",
    )
    rev_c1 = orchestrator.apply_natural_language_revision(run_c["production_id"], "Change the ending without changing the first 32 seconds")
    rev_c2 = orchestrator.apply_natural_language_revision(run_c["production_id"], "Create a shorter version without losing the central meaning")
    info_c = orchestrator.inspect_production(run_c["production_id"])
    out["C_the_last_uniform_silent_drama"] = {
        "production_id": run_c["production_id"],
        "media_provenance": info_c["media_provenance"],
        "provenance_report": info_c["provenance_report"],
        "final_video_path": info_c["final_video_path"],
        "compressed_duration_seconds": info_c["total_duration_seconds"],
        "ending_revision_preserved_shots": rev_c1["preserved_shot_count"],
        "compression_zero_regeneration": (rev_c2["regenerated_shot_indices"] == []),
        "compression_media_delta": rev_c2["media_delta_verification"],
    }

    run_d = orchestrator.run_general_production(
        prompt=(
            "Create a tense two-character dialogue-driven dramatic confrontation inside a rain-lit harbor chamber:\n"
            "ELENA: \"You hid the navigation ledger before the tribunal arrived.\"\n"
            "MARCUS: \"If they had read those coordinates, neither of us would have left the pier alive.\"\n"
            "ELENA: \"Then show me where the vessel is anchored before dawn breaks.\""
        ),
        duration_seconds=26.0,
        max_budget_usd=50.0,
        universe_slug="harbor-ledger-dialogue-v3",
    )
    rev_d = orchestrator.apply_natural_language_revision(run_d["production_id"], "Remove the dialogue and communicate through visual action")
    info_d = orchestrator.inspect_production(run_d["production_id"])
    out["D_two_character_dialogue_sequence"] = {
        "production_id": run_d["production_id"],
        "media_provenance": info_d["media_provenance"],
        "provenance_report": info_d["provenance_report"],
        "characters": [e["canonical_name"] for e in info_d["world_entities"] if e["entity_type"] == "character"],
        "silent_revision_delta": rev_d["media_delta_verification"],
        "final_video_path": info_d["final_video_path"],
    }

    run_e = orchestrator.run_general_production(
        prompt="Explain quantum entanglement, EPR correlation, and Bell's theorem through cinematic scientific storytelling.",
        duration_seconds=34.0,
        max_budget_usd=50.0,
        source_document_path=str(quantum_src),
        universe_slug="quantum-cinema-doc-v3",
    )
    info_e = orchestrator.inspect_production(run_e["production_id"])
    out["E_scientific_documentary_quantum"] = {
        "production_id": run_e["production_id"],
        "media_provenance": info_e["media_provenance"],
        "provenance_report": info_e["provenance_report"],
        "final_video_path": info_e["final_video_path"],
        "shot_count": len(info_e["shots"]),
        "research_grounding": ((info_e["creative_reasoning"] or {}).get("departments") or {}).get("researcher_grounding"),
    }
    return out

def run_all_mandatory_benchmarks(settings: Settings | None = None) -> dict[str, Any]:
    """Executes all 8 Required UACI V3 Acceptance Benchmarks (A–H) with $0.00 paid spend and explicit media provenance."""
    cfg = settings or get_settings()
    if bool(getattr(cfg, "LIVE_GENERATION_AUTHORIZED", False)):
        raise RuntimeError("Benchmark verification must run with LIVE_GENERATION_AUTHORIZED=false to spend $0.00.")

    orchestrator = ProductionOrchestrator(cfg)
    benches: dict[str, Any] = {
        **_run_benchmarks_a_and_b(orchestrator),
        **_run_benchmarks_c_to_e(orchestrator),
    }

    # Benchmark F — Continuing Fictional Series Across Multiple Episodes (+20y Continuation)
    pkg_f1 = orchestrator.prepare_production_package(
        mode="general",
        prompt="Create Episode 1 of an original historical-science series following Master Cartographer Tariq atop a stone observatory in Samarkand.",
        duration_seconds=48.0,
        max_budget_usd=50.0,
        universe_slug="samarkand-meridian-v3",
    )
    ep2_res = orchestrator.apply_natural_language_revision(pkg_f1["production_id"], "Turn this film into a continuing series")
    ep2_id = str(ep2_res["continuation_episode_production_id"])
    age_res = orchestrator.apply_natural_language_revision(ep2_id, "Keep the same character and continue his story twenty years later")
    info_f2 = orchestrator.inspect_production(ep2_id)
    benches["F_continuing_fictional_series"] = {
        "episode_1_id": pkg_f1["production_id"],
        "episode_2_id": ep2_id,
        "episode_2_version_after_20y_jump": age_res["active_version"],
        "aged_world_entities": info_f2["world_entities"],
    }

    # Benchmark G — Existing Quranic Cinematic Generation (Surah Al-Ikhlas 112:1-4)
    run_g = orchestrator.run_quran_production(
        surah_number=112, ayah_start=1, ayah_end=4, reciter_id="ar.alafasy",
        subtitle_languages=["ar", "en", "bn"], max_budget_usd=25.0,
    )
    info_g = orchestrator.inspect_production(run_g["production_id"])
    benches["G_quranic_cinematic_generation"] = {
        "production_id": run_g["production_id"],
        "state": info_g["state"],
        "media_provenance": info_g["media_provenance"],
        "provenance_report": info_g["provenance_report"],
        "final_video_path": info_g["final_video_path"],
        "subtitle_ass_path": info_g["subtitle_ass_path"],
        "total_duration_seconds": info_g["total_duration_seconds"],
    }

    # Benchmark H — Unfamiliar Creative Request Selected After Implementation
    pkg_h = orchestrator.prepare_production_package(
        mode="general",
        prompt="Create a suspenseful 40-second short film about Chef Kenji discovering a century-old cedar fermentation ledger inside a floating wooden lantern boat kitchen during a midnight typhoon.",
        duration_seconds=40.0,
        max_budget_usd=50.0,
        universe_slug="lantern-boat-ledger-unfamiliar",
    )
    info_h = orchestrator.inspect_production(pkg_h["production_id"])
    benches["H_unfamiliar_creative_generalization"] = {
        "production_id": pkg_h["production_id"],
        "shot_count": len(info_h["shots"]),
        "shot_durations": [s["expected_duration_seconds"] for s in info_h["shots"]],
        "world_entities": [e["canonical_name"] for e in info_h["world_entities"]],
        "story_graph_contradictions": sum(len(n["contradictions"]) for n in info_h["story_graph"]),
        "selected_treatment": (info_h["creative_reasoning"] or {}).get("selected_treatment", {}).get("title"),
    }

    report = {
        "uaci_version": "3.0",
        "executed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "live_generation_authorized": False,
        "total_paid_provider_spend_usd": 0.0,
        "learning_metrics": orchestrator.learning.measure_learning_improvement(),
        "benchmarks": benches,
    }
    out_report = cfg.output_dir / "uaci_v3_benchmark_verification_report.json"
    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_report.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    report["report_path"] = str(out_report)
    return report

