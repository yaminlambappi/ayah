"""Comprehensive Integration & Intelligence Verification Suite for UACI V3."""

from __future__ import annotations

from pathlib import Path
from PIL import Image
import pytest

from ayah.config import PACKAGE_DIR, get_settings
from ayah.contracts import StoryGraphNodeContract
from ayah.director import CentralDirector
from ayah.knowledge.cinema_grounding import CinemaKnowledgeGroundingEngine
from ayah.learning import CreativeLearningEngine
from ayah.pipeline import ProductionOrchestrator
from ayah.world import CinematicWorldEngine, compare_perceptual_signatures, compute_image_perceptual_signature


@pytest.mark.unit
def test_v3_dynamic_creative_reasoning_and_variable_shot_pacing() -> None:
    cfg = get_settings()
    director = CentralDirector(cfg)

    sb_comm = director.plan_general_production(
        user_prompt="Create a 45-second luxury electric coupe concept commercial on an alpine twilight highway.",
        target_duration_seconds=45.0,
        max_budget_usd=60.0,
    )
    sb_silent = director.plan_general_production(
        user_prompt="Create a 45-second silent emotional drama about a mother mending a wool coat in a quiet room without dialogue.",
        target_duration_seconds=45.0,
        max_budget_usd=60.0,
    )
    assert len(sb_comm.shots) != len(sb_silent.shots)
    comm_durs = [s.expected_duration_seconds for s in sb_comm.shots]
    assert len(set(comm_durs)) >= 3
    assert abs(sum(comm_durs) - 45.0) < 0.25

    s0 = sb_comm.shots[0]
    assert s0.spatial_camera_spec.screen_direction_axis == "left_to_right"
    assert len(s0.performance_spec.character_objective) > 10
    assert s0.entry_state and s0.exit_state


@pytest.mark.unit
def test_v3_story_graph_contradiction_detector() -> None:
    nodes_bad = [
        StoryGraphNodeContract(
            node_key="node_s001", shot_index=1, actor_ids=["char_elena"],
            action="Elena enters harbor room", payoff_for_key="secret_cipher",
            object_state_changes={"obj_ledger": "destroyed"},
        ),
        StoryGraphNodeContract(
            node_key="node_s002", shot_index=2, actor_ids=["char_elena"],
            causal_parent_keys=[],
            required_character_knowledge={"char_elena": ["hidden_vault_code"]},
            setup_key="secret_cipher",
            object_state_changes={"obj_ledger": "active_in_scene"},
        ),
    ]
    findings = CinematicWorldEngine.validate_story_graph_causality(nodes=nodes_bad, is_episodic_series=True)
    found_types = {f.contradiction_type for f in findings}
    assert "premature_revelation" in found_types
    assert "impossible_character_knowledge" in found_types
    assert "destroyed_or_lost_object_reuse" in found_types
    assert "causal_orphan_beat" in found_types


@pytest.mark.unit
def test_v3_perceptual_identity_signature_comparison(tmp_path: Path) -> None:
    img_dark_blue = tmp_path / "ref_blue.png"
    img_blue_variant = tmp_path / "frame_blue.png"
    img_bright_orange = tmp_path / "frame_orange.png"

    Image.new("RGB", (320, 180), (18, 36, 82)).save(img_dark_blue)
    Image.new("RGB", (320, 180), (22, 40, 88)).save(img_blue_variant)
    Image.new("RGB", (320, 180), (235, 130, 20)).save(img_bright_orange)

    sig_ref = compute_image_perceptual_signature(img_dark_blue)
    sig_match = compute_image_perceptual_signature(img_blue_variant)
    sig_drift = compute_image_perceptual_signature(img_bright_orange)

    sim_same = compare_perceptual_signatures(sig_ref, sig_match)["overall_similarity"]
    sim_diff = compare_perceptual_signatures(sig_ref, sig_drift)["overall_similarity"]
    assert sim_same > 0.85
    assert sim_diff < sim_same - 0.25


@pytest.mark.integration
def test_v3_cross_project_learning_isolation_and_effectiveness() -> None:
    cfg = get_settings()
    learning = CreativeLearningEngine(cfg)

    learning.record_verified_source_fact(
        production_id=None,
        universe_id="uni_alpha_isolated",
        fact_summary="Alpha Universe Secret Canon: Gravity reverses at noon.",
        source_citation="alpha_canon.txt:L1",
        is_approved_canon=True,
    )
    learning.record_human_correction(
        production_id=None,
        universe_id=None,
        instruction="Prefer natural 50mm chiaroscuro lighting",
        learned_preference="Prefer natural 50mm chiaroscuro lighting",
        project_specific=False,
    )

    beta_guidance = learning.retrieve_relevant_guidance(
        query_text="Gravity reverses at noon with 50mm chiaroscuro lighting",
        universe_id="uni_beta_other",
    )
    canon_texts_beta = [x["lesson_summary"] for x in beta_guidance["project_facts"]]
    pref_texts_beta = [x["lesson_summary"] for x in beta_guidance["user_preferences"]]
    assert not any("Alpha Universe Secret Canon" in t for t in canon_texts_beta)
    assert beta_guidance["blocked_cross_project_count"] >= 1
    assert any("50mm chiaroscuro" in t for t in pref_texts_beta)


@pytest.mark.integration
def test_v3_knowledge_to_cinema_compression_and_dialogue_revision() -> None:
    cfg = get_settings()
    grounding = CinemaKnowledgeGroundingEngine(cfg)
    q_src = PACKAGE_DIR / "knowledge" / "sources" / "quantum_entanglement_scientific_source.txt"
    ext = grounding.extract_and_compress(
        user_prompt="Explain quantum entanglement and Bell's theorem.",
        source_document_path=str(q_src),
        target_beat_count=5,
    )
    assert ext.source_domain == "scientific_or_historical_documentary"
    assert len(ext.verified_facts) >= 3
    assert all("quantum_entanglement_scientific_source.txt" in f.source_citation for f in ext.verified_facts)
    assert len(ext.compressed_beats) == 5

    orch = ProductionOrchestrator(cfg)
    run = orch.run_general_production(
        prompt=(
            "Two-character confrontation in an observatory:\n"
            "TARIQ: \"The astrolabe readings prove the eclipse arrives tonight.\"\n"
            "LAYLA: \"If we warn the court and the clouds hide it, they will burn the tower.\""
        ),
        duration_seconds=18.0,
        max_budget_usd=40.0,
        universe_slug="test-dialogue-to-silent-v3",
    )
    info1 = orch.inspect_production(run["production_id"])
    assert info1["media_provenance"] == "OFFLINE_FIXTURE"
    assert info1["provenance_report"]["technical_verification_only"] is True
    assert info1["provenance_report"]["newly_generated_footage_pct"] == 0.0

    rev_silent = orch.apply_natural_language_revision(
        run["production_id"], "Remove the dialogue and communicate through visual action"
    )
    assert rev_silent["media_delta_verification"]["media_bytes_changed"] is True

    rev_short = orch.apply_natural_language_revision(
        run["production_id"], "Create a shorter version without losing the central meaning"
    )
    info_short = orch.inspect_production(run["production_id"])
    assert info_short["total_duration_seconds"] < info1["total_duration_seconds"]
    assert rev_short["regenerated_shot_indices"] == []


@pytest.mark.integration
def test_v3_checkpoint_crash_recovery_reconciliation() -> None:
    from ayah.contracts import ProductionState
    from ayah.persistence.database import session_scope
    from ayah.persistence.repositories import ProductionRepository

    cfg = get_settings()
    orch = ProductionOrchestrator(cfg)
    with session_scope(cfg) as session:
        repo = ProductionRepository(session)
        run = repo.create_production_run(
            production_mode="general",
            title="Simulated Crash During Generation",
            prompt="Storm sea voyage",
            requested_duration_seconds=24.0,
        )
        pid = run.id
        repo.transition_production_state(pid, ProductionState.VALIDATING, "v")
        repo.transition_production_state(pid, ProductionState.PLANNING, "p")
        repo.transition_production_state(pid, ProductionState.GENERATING, "g")
        repo.save_checkpoint(pid, "after_shot_1", ProductionState.GENERATING.value, [1])

    reconciled = orch.reconcile_interrupted_productions(stale_after_seconds=0.0)
    assert any(r["production_id"] == pid and r["state"] == "paused" for r in reconciled)

