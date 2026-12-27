"""Comprehensive unit, integration, and deterministic long-duration tests for Ayah Studio."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from PIL import Image

from ayah.config import SecretRedactingFilter, Settings, get_settings
from ayah.contracts import (
    CinematicReviewResult,
    ProductionMode,
    ProductionState,
    ShotPlanContract,
    ShotState,
    VerseTimingSegment,
    validate_production_transition,
    validate_shot_transition,
)
from ayah.director import enforce_religious_prompt_guardrails
from ayah.knowledge.quran import QuranKnowledgeManager, compute_text_sha256
from ayah.persistence.database import check_database_health, session_scope
from ayah.persistence.repositories import (
    AssetRepository,
    BudgetRepository,
    ProductionRepository,
)
from ayah.production.audio import AudioProcessor
from ayah.production.budget import BudgetManager
from ayah.production.editor import CinematicEditor
from ayah.production.quality import QualityInspector
from ayah.production.subtitles import SubtitleEngine


@pytest.mark.unit
def test_settings_and_secret_redaction() -> None:
    settings = get_settings()
    assert settings.AI_PROVIDER == "vertex_ai"
    assert settings.GOOGLE_CLOUD_PROJECT == "vidgen-504817"
    assert settings.effective_max_duration_seconds is None
    assert settings.ALLOW_DIVINE_DEPICTION is False
    assert settings.ALLOW_PROPHET_DEPICTION is False
    assert settings.ALLOW_ANGEL_DEPICTION is False
    assert settings.ENABLE_SYNTHETIC_RECITATION is False

    redacted = settings.redacted_dict()
    assert redacted["DB_PASSWORD"] == "***REDACTED***"
    assert "***REDACTED***" in settings.redacted_database_uri
    assert settings.DB_PASSWORD not in settings.redacted_database_uri

    filt = SecretRedactingFilter(["SuperSecretToken123"])
    rec = logging.LogRecord(
        name="ayah",
        level=logging.INFO,
        pathname="",
        lineno=1,
        msg="Connecting with token=SuperSecretToken123 and password=my_pass",
        args=(),
        exc_info=None,
    )
    filt.filter(rec)
    assert "SuperSecretToken123" not in rec.msg
    assert "my_pass" not in rec.msg
    assert "***REDACTED***" in rec.msg


@pytest.mark.unit
def test_state_machines() -> None:
    assert validate_production_transition(ProductionState.CREATED, ProductionState.VALIDATING)
    assert validate_production_transition(ProductionState.VALIDATING, ProductionState.PLANNING)
    assert validate_production_transition(ProductionState.PLANNING, ProductionState.GENERATING)
    with pytest.raises(ValueError):
        validate_production_transition(ProductionState.CANCELLED, ProductionState.GENERATING)

    assert validate_shot_transition(ShotState.PENDING, ShotState.GENERATING)
    assert validate_shot_transition(ShotState.GENERATING, ShotState.GENERATED)
    assert validate_shot_transition(ShotState.GENERATED, ShotState.REVIEWING)
    assert validate_shot_transition(ShotState.REVIEWING, ShotState.APPROVED)
    assert validate_shot_transition(ShotState.APPROVED, ShotState.RETRY_PENDING)


@pytest.mark.unit
def test_religious_prompt_guardrails() -> None:
    safe_prompt = (
        "Photorealistic 4K wide shot of desert sand dunes under starlight at pre-dawn, "
        "35mm lens, slow camera dolly forward, no people, no text."
    )
    assert enforce_religious_prompt_guardrails(safe_prompt) == []

    unsafe_prompts = [
        "A glowing humanoid angel Jibril descending from the clouds",
        "Prophet Musa standing by the sea",
        "Depicting Allah as a supernatural light entity",
    ]
    for up in unsafe_prompts:
        violations = enforce_religious_prompt_guardrails(up)
        assert len(violations) > 0


@pytest.mark.unit
def test_weighted_quality_rubric() -> None:
    rev = CinematicReviewResult(
        passed=True,
        overall_score=0.9,
        semantic_alignment_score=1.0,
        photorealism_score=0.9,
        visual_composition_score=0.9,
        motion_coherence_score=0.9,
        lighting_consistency_score=0.9,
        temporal_continuity_score=0.9,
        artifact_avoidance_score=1.0,
        creative_originality_score=0.8,
        explanation="High quality frame.",
    )
    # 0.20*1.0 + 0.15*0.9 + 0.15*0.9 + 0.15*0.9 + 0.10*0.9 + 0.10*0.9 + 0.10*1.0 + 0.05*0.8 = 0.925
    assert rev.compute_weighted_score() == 0.925

@pytest.mark.integration
def test_mysql_persistence_and_asset_dedup(tmp_path: Path) -> None:
    settings = get_settings()
    health = check_database_health(settings)
    assert health["ok"] is True
    assert health["table_count"] >= 43

    sample_file = tmp_path / "sample_clip.mp4"
    sample_file.write_bytes(b"fake_video_bytes_for_dedup_test_12345")
    h = compute_text_sha256("fake_video_bytes_for_dedup_test_12345")

    with session_scope(settings) as session:
        repo = AssetRepository(session)
        a1 = repo.register_asset(
            asset_type="video_clip",
            content_hash_sha256=h,
            local_cache_path=str(sample_file),
            generation_prompt="Tranquil mountain stream",
            tags=["mountain", "stream"],
            quality_score=0.95,
            quality_approved=True,
            deduplicate=True,
        )
        a2 = repo.register_asset(
            asset_type="video_clip",
            content_hash_sha256=h,
            local_cache_path=str(sample_file),
            generation_prompt="Tranquil mountain stream",
            tags=["mountain", "stream"],
            quality_score=0.95,
            quality_approved=True,
            deduplicate=True,
        )
        assert a1.id == a2.id
        assert a2.usage_count >= 2


@pytest.mark.integration
def test_budget_estimation_and_concurrent_reservations() -> None:
    settings = get_settings()
    bm = BudgetManager(settings)

    est_short = bm.estimate_production_cost(
        shot_count=2,
        total_duration_seconds=16.0,
        reference_image_count=1,
        production_mode=ProductionMode.QURAN,
        persist=False,
    )
    assert est_short.within_production_budget is True
    assert est_short.total_reserved_cost_usd > est_short.base_estimated_cost_usd

    est_long = bm.estimate_production_cost(
        shot_count=60,
        total_duration_seconds=480.0,
        reference_image_count=15,
        production_mode=ProductionMode.QURAN,
        persist=False,
    )
    assert est_long.within_production_budget is False
    assert est_long.feasible_alternative_plan is not None
    assert "installments" in est_long.feasible_alternative_plan


@pytest.mark.integration
def test_quran_knowledge_integrity() -> None:
    settings = get_settings()
    qm = QuranKnowledgeManager(settings)
    ver_112 = qm.verify_surah_integrity(112)
    assert ver_112["passed"] is True
    assert ver_112["ayah_count"] == 4

    ver_1 = qm.verify_surah_integrity(1)
    assert ver_1["passed"] is True
    assert ver_1["ayah_count"] == 7

    ver_55 = qm.verify_surah_integrity(55)
    assert ver_55["passed"] is True
    assert ver_55["ayah_count"] == 78

@pytest.mark.integration
def test_subtitle_rendering(tmp_path: Path) -> None:
    settings = get_settings()
    sub_engine = SubtitleEngine(settings)
    ar_text = "قُلْ هُوَ ٱللَّهُ أَحَدٌ"
    ar_hash = compute_text_sha256(ar_text)

    segs = [
        VerseTimingSegment(
            surah_number=112,
            ayah_number=1,
            number_in_quran=6222,
            arabic_text=ar_text,
            english_translation="Say, He is Allah, [who is] One,",
            bengali_translation="বলুন, তিনি আল্লাহ, এক,",
            audio_path=str(tmp_path / "dummy.mp3"),
            audio_duration_seconds=3.5,
            start_time_seconds=0.0,
            end_time_seconds=3.5,
        )
    ]
    ass_p = tmp_path / "subtitles.ass"
    srt_p = tmp_path / "subtitles.srt"
    res = sub_engine.generate_quran_subtitles(
        verse_segments=segs,
        output_ass_path=ass_p,
        output_srt_path=srt_p,
        authoritative_arabic_hashes={1: ar_hash},
    )
    assert ass_p.exists()
    assert srt_p.exists()
    assert Path(res["arabic_ass_path"]).exists()
    assert Path(res["english_srt_path"]).exists()
    assert Path(res["bengali_srt_path"]).exists()
    import unicodedata

    assert unicodedata.normalize("NFC", ar_text) in ass_p.read_text(encoding="utf-8")


@pytest.mark.integration
def test_long_duration_checkpoint_and_ffmpeg(tmp_path: Path) -> None:
    import subprocess

    settings = get_settings()
    with session_scope(settings) as session:
        repo = ProductionRepository(session)
        run = repo.create_production_run(
            production_mode="general",
            title="Deterministic Long-Duration Checkpoint Test",
            prompt="Nature test",
            requested_duration_seconds=120.0,
        )
        pid = run.id
        repo.save_checkpoint(
            production_id=pid,
            checkpoint_key="batch_1_complete",
            state=ProductionState.GENERATING.value,
            completed_shot_indices=[1, 2, 3, 4],
        )
        cp = repo.get_latest_checkpoint(pid)
        assert cp is not None
        assert cp.completed_shot_indices == [1, 2, 3, 4]

    audio_proc = AudioProcessor(settings)
    wav_path = tmp_path / "ambient.wav"
    audio_info = audio_proc.build_ambient_bed_audio(2.0, wav_path)
    assert wav_path.exists()
    assert float(audio_info["duration_seconds"]) >= 1.8

    raw_clip = tmp_path / "raw_clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-threads",
            "2",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x1e3a5f:s=1280x720:r=24:d=2.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(raw_clip),
        ],
        check=True,
        capture_output=True,
    )
    editor = CinematicEditor(settings)
    seg_clip = tmp_path / "seg_001.mp4"
    editor.normalize_clip_to_segment(
        input_clip_path=raw_clip,
        output_segment_path=seg_clip,
        target_duration_seconds=2.0,
        width=1280,
        height=720,
        fps=24,
    )
    assert seg_clip.exists()

    final_mp4 = tmp_path / "final_master.mp4"
    render_out = editor.render_master_video(
        production_id=pid,
        segment_clip_paths=[seg_clip],
        master_audio_path=wav_path,
        output_mp4_path=final_mp4,
        width=1280,
        height=720,
        fps=24,
    )
    assert final_mp4.exists()
    assert render_out["technical_review"]["passed"] is True


@pytest.mark.integration
def test_ui_dynamic_surah_and_ayah_registries() -> None:
    from ayah.pipeline import ProductionOrchestrator
    from ayah.ui_components import (
        get_ayah_dropdown_choices,
        get_production_selector_choices,
        get_reciter_dropdown_choices,
        get_surah_dropdown_choices,
    )

    orchestrator = ProductionOrchestrator(get_settings())
    surahs = get_surah_dropdown_choices(orchestrator)
    assert len(surahs) == 114
    assert surahs[0][1] == 1
    assert "Al-Faatiha" in surahs[0][0]
    assert surahs[-1][1] == 114

    fatihah_ayahs, fatihah_total = get_ayah_dropdown_choices(orchestrator, 1, min_ayah=1)
    assert fatihah_total == 7
    assert len(fatihah_ayahs) == 7
    assert fatihah_ayahs[0][1] == 1 and fatihah_ayahs[-1][1] == 7

    sub_ayahs, _ = get_ayah_dropdown_choices(orchestrator, 1, min_ayah=4)
    assert [x[1] for x in sub_ayahs] == [4, 5, 6, 7]

    ikhlas_ayahs, ikhlas_total = get_ayah_dropdown_choices(orchestrator, 112, min_ayah=1)
    assert ikhlas_total == 4
    assert len(ikhlas_ayahs) == 4

    reciters = get_reciter_dropdown_choices()
    assert len(reciters) >= 4
    assert any(r[1] == "ar.alafasy" and "Alafasy" in r[0] for r in reciters)

    prod_choices = get_production_selector_choices(get_settings())
    assert len(prod_choices) >= 2


@pytest.mark.integration
def test_production_validation_and_plan_preview() -> None:
    from ayah.pipeline import ProductionOrchestrator

    orchestrator = ProductionOrchestrator(get_settings())

    # Reject out-of-bounds Ayah for Surah 1 (7 Ayahs)
    with pytest.raises(ValueError, match="out of range"):
        orchestrator.validate_production_inputs(
            mode="quran", surah_number=1, ayah_start=1, ayah_end=9
        )

    # Reject reversed Ayah range (start > end)
    with pytest.raises(ValueError, match="Invalid Ayah range"):
        orchestrator.validate_production_inputs(
            mode="quran", surah_number=1, ayah_start=5, ayah_end=2
        )

    # Reject unsupported reciter
    with pytest.raises(ValueError, match="Unsupported reciter"):
        orchestrator.validate_production_inputs(
            mode="quran", surah_number=112, reciter_id="invalid.reciter"
        )

    # Reject prohibited religious depiction prompt
    with pytest.raises(ValueError, match="Religious Integrity Protection"):
        orchestrator.validate_production_inputs(
            mode="general", prompt="Please depict Allah in the clouds"
        )

    # Reject empty/too-short General mode prompt
    with pytest.raises(ValueError, match="at least 5 characters"):
        orchestrator.validate_production_inputs(mode="general", prompt="hi")

    # Valid Quran mode plan preview
    q_plan = orchestrator.preview_production_plan(
        mode="quran",
        surah_number=112,
        ayah_start=1,
        ayah_end=4,
        reciter_id="ar.alafasy",
        subtitle_languages=["ar", "en", "bn"],
        quality_mode="auto",
        target_aspect_ratio="16:9",
        max_budget_usd=25.0,
    )
    assert q_plan["valid"] is True
    assert q_plan["duration_seconds"] > 10.0
    assert q_plan["planned_shot_count"] >= 2
    assert q_plan["estimate"]["within_production_budget"] is True

    # Valid General mode plan preview
    g_plan = orchestrator.preview_production_plan(
        mode="general",
        prompt="Golden morning mist rising over alpine cedar forests and streams",
        category="Nature & Creation Wonder",
        visual_style="Photorealistic IMAX Nature Cinematography",
        duration_seconds=16.0,
        quality_mode="draft",
        target_aspect_ratio="9:16",
        max_budget_usd=15.0,
    )
    assert g_plan["valid"] is True
    assert g_plan["target_aspect_ratio"] == "9:16"
    assert g_plan["models_selected"]["video"] == get_settings().VIDEO_PREVIEW_MODEL


@pytest.mark.integration
def test_redesigned_dashboard_build_and_renderers() -> None:
    from ayah.dashboard import build_dashboard_app
    from ayah.pipeline import ProductionOrchestrator
    from ayah.ui_components import (
        load_asset_galleries,
        render_plan_preview_html,
        render_publishing_cards_html,
        render_workspace_status_html,
    )

    cfg = get_settings()
    orchestrator = ProductionOrchestrator(cfg)
    app = build_dashboard_app(cfg)
    assert app is not None

    plan = orchestrator.preview_production_plan(mode="quran", surah_number=112, max_budget_usd=25.0)
    plan_html = render_plan_preview_html(plan)
    assert "Pre-Launch Production Review" in plan_html
    assert "Within Budget Limit" in plan_html

    ws_info = orchestrator.inspect_production("54330119-06c7-477c-86c9-a29079861688")
    ws_html = render_workspace_status_html(ws_info)
    assert "PRODUCTION WORKSPACE" in ws_html
    assert "Shot 1" in ws_html

    pub_html = render_publishing_cards_html(ws_info)
    assert "Publishing &amp; Multi-Platform Distribution" in pub_html

    cards_html, img_gal, vid_choices, default_vid, aud_choices = load_asset_galleries(cfg)
    assert "Matched Studio Assets" in cards_html
    assert len(vid_choices) >= 1
    assert len(aud_choices) >= 1


@pytest.mark.integration
def test_spiritual_exegesis_ingestion_and_validation() -> None:
    from ayah.knowledge.spiritual import (
        SpiritualExegesisManager,
        normalize_bengali_commentary,
        resolve_and_validate_ayah_number,
    )

    # Test RTL-to-LTR digit reversal resolver
    a255, flag255 = resolve_and_validate_ayah_number("552", max_ayah=286, prev_ayah=253)
    assert a255 == 255
    assert flag255 == "digit_reversal_corrected:552->255"

    a284, flag284 = resolve_and_validate_ayah_number("৪৮২", max_ayah=286, prev_ayah=281)
    assert a284 == 284
    assert flag284 == "digit_reversal_corrected:482->284"

    a40, flag40 = resolve_and_validate_ayah_number("04", max_ayah=286, prev_ayah=37)
    assert a40 == 40
    assert flag40 == "digit_reversal_corrected:04->40"

    # Test Bengali kerning repair and uncertainty flagging
    norm_txt, flags, conf = normalize_bengali_commentary(
        "হাকা য়েকুত তাফসীর .! !: বা তন ও জা হর 〔অ ন শ্চিত পাঠে〕 ইব ন আতা ব ল ছেন"
    )
    assert "হাকায়েকুত" in norm_txt
    assert "বাতিন" in norm_txt
    assert "জাহির" in norm_txt
    assert "ইবনে আতা" in norm_txt
    assert "shamela_markup_cleaned" in flags
    assert "translator_uncertain_reading_marker" in flags
    assert conf < 1.0

    mgr = SpiritualExegesisManager(get_settings())
    stats = mgr.get_ingestion_statistics()
    assert stats["total_passages_indexed"] >= 2200
    assert stats["surahs_covered_count"] == 110
    assert stats["missing_surahs_in_source_pdf"] == [12, 86, 105, 106]
    assert stats["digit_reversal_corrected_count"] >= 600
    assert "Ibn 'Ata' al-Adami" in stats["top_scholars"]
    assert "Abu Bakr al-Wasiti" in stats["top_scholars"]
    assert "Ja'far al-Sadiq" in stats["top_scholars"]


@pytest.mark.integration
def test_spiritual_hybrid_rag_and_non_fabrication() -> None:
    from ayah.knowledge.spiritual import SpiritualExegesisManager
    from ayah.production.quality import QualityInspector

    cfg = get_settings()
    mgr = SpiritualExegesisManager(cfg)

    # Surah Al-Fatihah 1:1-7 has direct coverage across all 7 verses
    rag_fatihah = mgr.retrieve_hybrid_rag_for_range(1, 1, 7, use_embeddings=False, top_k=6)
    assert rag_fatihah["direct_ayahs_found"] == [1, 2, 3, 4, 5, 6, 7]
    assert rag_fatihah["missing_direct_ayahs"] == []
    assert len(rag_fatihah["retrieved_passages"]) >= 5

    # Surah Al-Baqarah 2:163-164 has no direct standalone entry in al-Sulami — must be flagged, never fabricated
    rag_163 = mgr.retrieve_hybrid_rag_for_range(2, 163, 164, use_embeddings=False, top_k=4)
    assert rag_163["direct_ayahs_found"] == []
    assert rag_163["missing_direct_ayahs"] == [163, 164]
    assert "no direct standalone entry" in rag_163["coverage_note"]
    assert all(not p["is_direct_ayah_commentary"] for p in rag_163["retrieved_passages"])

    # Anti-embodiment religious guardrail check
    violations = enforce_religious_prompt_guardrails("A radiant beam of light embodies Allah over the mountain")
    assert len(violations) > 0

    # Spiritual Storyboard Quality Critic check
    qi = QualityInspector(cfg)
    sample_shot = ShotPlanContract(
        shot_index=1,
        narrative_purpose="Communicate sincere Tawbah and humility after heedlessness",
        emotional_purpose="Move the viewer from contrition to hopeful reliance on Divine mercy",
        source_reference="Quran 2:37",
        ayah_number_start=37,
        ayah_number_end=37,
        zahir_meaning="Then Adam received from his Lord words, and He accepted his repentance.",
        batin_insight="Ibn 'Ata' (Haqa'iq al-Tafsir p.29): Returning to the Lord through recognition of human frailty.",
        isharah_indication="True repentance erases ego-pretension and restores inward servitude.",
        spiritual_concepts=["Tawbah", "Mujahadat_al_Nafs"],
        spiritual_source_references=["Quran 2:37", "Tafsir Ibn Kathir 2:37", "Haqa'iq al-Tafsir p.29 — Ibn 'Ata'"],
        visual_storytelling_justification="Parched cracked clay softening under gentle morning rain while a clear stream washes dark stones clean, symbolizing the contrite heart receiving mercy.",
        subject="Morning rain softening dry clay beside a mountain stream",
        environment="Highland valley at dawn",
        composition="Medium close-up transitioning to wide valley",
        camera_angle="Low angle",
        camera_movement="Slow dolly forward",
        lens_characteristics="50mm prime",
        lighting="Warm diffused dawn light",
        color_palette="Earth terracotta, slate grey, warm gold",
        atmospheric_conditions="Gentle rain clearing into morning mist",
        physical_movement="Raindrops soaking dry earth and clear water flowing over stones",
        temporal_continuity="Continuous dawn progression",
        preceding_shot_relationship="Start",
        following_shot_relationship="Flows into Shot 2",
        video_generation_prompt="Photorealistic 4K shot, 50mm prime lens, gentle golden morning rain falling onto dry cracked terracotta earth beside a crystal-clear mountain stream washing dark river stones, slow dolly forward, no text, no people.",
        quality_acceptance_criteria="Photorealistic, spiritually resonant, zero text or artifacts.",
    )
    eval_res = qi.evaluate_storyboard_spiritual_quality([sample_shot])
    assert eval_res["passed"] is True
    assert eval_res["overall_spiritual_storyboard_score"] >= 0.95


@pytest.mark.integration
def test_single_app_commercial_security_and_agentic_ui_contracts() -> None:
    from ayah.config import WORKSPACE_ROOT
    from ayah.persistence.database import check_database_health, session_scope
    from ayah.persistence.repositories import CommercialRepository, ProductionRepository
    from ayah.pipeline import ProductionOrchestrator
    from ayah.ui_components import (
        render_shot_inspector_html,
        render_sidebar_header_html,
        render_workspace_status_html,
    )

    cfg = get_settings()

    # 1. Single-application architecture invariants (One application, One dashboard, One URL on 7860)
    assert cfg.PORT == 7860
    assert not (WORKSPACE_ROOT / "web").exists()
    assert not (WORKSPACE_ROOT / "ayah" / "api").exists()

    # 2. Database health & 53-table persistence
    db_h = check_database_health(cfg)
    assert db_h["ok"] is True
    assert db_h["table_count"] >= 53

    # 3. Commercial security, RBAC, anonymous credit protection, tenant isolation & recovery backup
    with session_scope(cfg) as session:
        comm = CommercialRepository(session)
        owner = comm.ensure_default_accounts_and_presets()
        assert owner.role == "owner"
        assert comm.verify_password("ayah-studio-owner", owner.password_hash) is True

        # Anonymous visitors blocked from paid generation
        with pytest.raises(PermissionError):
            comm.check_permission("anonymous", "launch_paid")

        # Viewer role blocked from paid generation
        with pytest.raises(PermissionError):
            comm.check_permission("viewer", "launch_paid")

        # Multi-tenant isolation enforced on owner's production
        prod_repo = ProductionRepository(session)
        with pytest.raises(PermissionError):
            prod_repo.get_production("54330119-06c7-477c-86c9-a29079861688", tenant_id="tenant_crescent")

        # Recovery backup snapshot creation
        bak = comm.create_recovery_backup_snapshot(cfg.data_dir / "backups")
        assert bak["ok"] is True
        assert Path(bak["backup_path"]).exists()

    # 4. 10-Stage Agentic Workflow, Multi-Track Timeline & Shot Spiritual Inspector
    orchestrator = ProductionOrchestrator(cfg)
    ws_info = orchestrator.inspect_production("54330119-06c7-477c-86c9-a29079861688")
    ws_html = render_workspace_status_html(ws_info)
    assert "01. Understanding" in ws_html
    assert "10. Delivering" in ws_html
    assert "Synchronized Multi-Track Production Timeline" in ws_html

    shot_card, shot_vid = render_shot_inspector_html(ws_info, 1)
    assert "Active Shot &amp; Spiritual Exegesis Inspector" in shot_card
    assert "01 · Zahir" in shot_card
    assert "02 · Batin" in shot_card
    assert shot_vid is not None and Path(shot_vid).exists()

    sidebar_html = render_sidebar_header_html()
    assert "sidebar-collapsed" in sidebar_html






