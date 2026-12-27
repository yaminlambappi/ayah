"""Autonomous Cinematic Production Studio UI built with Gradio for Ayah Studio."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import gradio as gr

from ayah.config import WORKSPACE_ROOT, Settings, get_settings
from ayah.persistence.database import check_database_health, session_scope
from ayah.persistence.repositories import (
    AssetRepository,
    BudgetRepository,
    CommercialRepository,
    ProductionRepository,
)
from ayah.pipeline import ProductionOrchestrator
from ayah.providers.registry import ModelRegistry
from ayah.providers.storage import CloudStorageManager
from ayah.ui_components import (
    ARABIC_SCRIPT_CHOICES,
    BUDGET_PRESET_CHOICES,
    DIRECTOR_MODE_CHOICES,
    EXPORT_PLATFORM_CHOICES,
    GENERAL_AUDIO_CHOICES,
    GENERAL_CATEGORY_CHOICES,
    GENERAL_DURATION_CHOICES,
    GENERAL_STYLE_CHOICES,
    OUTPUT_FORMAT_CHOICES,
    PRODUCTION_TYPE_CHOICES,
    QUALITY_PRESET_CHOICES,
    STUDIO_CSS,
    STUDIO_HEAD_HTML,
    TRANSLATION_LANGUAGE_CHOICES,
    VERSE_SCOPE_CHOICES,
    get_ayah_dropdown_choices,
    get_production_selector_choices,
    get_reciter_dropdown_choices,
    get_surah_dropdown_choices,
    get_unfinished_production_choices,
    get_universe_selector_choices,
    load_asset_galleries,
    render_dashboard_overview_html,
    render_hero_banner_html,
    render_library_worlds_html,
    render_plan_preview_html,
    render_publishing_cards_html,
    render_settings_cards_html,
    render_shot_inspector_html,
    render_sidebar_footer_html,
    render_sidebar_header_html,
    render_status_banner_html,
    render_step_banner_html,
    render_world_and_reasoning_html,
    render_workspace_status_html,
)

logger = logging.getLogger("ayah.dashboard")


def _resolve_creation_params(
    mode: str,
    surah_num: int,
    verse_scope: str,
    ayah_start: int,
    ayah_end: int,
    reciter: str,
    arabic_script: str,
    translations: list[str],
    gen_idea: str,
    gen_category: str,
    gen_style: str,
    gen_duration: float,
    gen_audio: str,
    director_mode: str,
    custom_direction: str,
    quality_preset: str,
    output_format: str,
    budget_preset: str,
    custom_budget: float,
    gen_custom_dur: float = 45.0,
    gen_universe: str = "",
    gen_source_doc: Any = None,
    gen_ref_asset: Any = None,
) -> dict[str, Any]:
    sub_langs: list[str] = []
    if arabic_script != "ar_off":
        sub_langs.append("ar")
    for t_code in translations or []:
        if t_code in ("en", "bn") and t_code not in sub_langs:
            sub_langs.append(t_code)
    if not sub_langs:
        sub_langs = ["ar"]

    if verse_scope == "complete":
        a_start, a_end = None, None
    else:
        a_start = int(ayah_start or 1)
        a_end = int(ayah_end or a_start)

    aspect_ratio = "9:16" if output_format == "9:16_master" else "16:9"
    auto_exports = ["all"] if output_format == "multi_bundle" else None
    budget_val = float(custom_budget or 25.0) if budget_preset == "custom" else float(budget_preset or 25.0)
    instructions = (custom_direction or "").strip() if director_mode == "guided" else ""
    eff_dur = float(gen_custom_dur or 45.0) if float(gen_duration or 16.0) < 0 else float(gen_duration or 16.0)

    src_path: str | None = None
    if gen_source_doc:
        src_path = str(gen_source_doc) if isinstance(gen_source_doc, (str, Path)) else getattr(gen_source_doc, "name", None)
    ref_paths: list[str] = []
    if gen_ref_asset:
        if isinstance(gen_ref_asset, list):
            ref_paths = [str(x) if isinstance(x, (str, Path)) else str(getattr(x, "name", "")) for x in gen_ref_asset if x]
        else:
            rp = str(gen_ref_asset) if isinstance(gen_ref_asset, (str, Path)) else str(getattr(gen_ref_asset, "name", ""))
            if rp:
                ref_paths = [rp]

    return {
        "mode": mode or "general",
        "surah_number": int(surah_num or 1),
        "ayah_start": a_start,
        "ayah_end": a_end,
        "reciter_id": reciter or "ar.alafasy",
        "subtitle_languages": sub_langs,
        "prompt": instructions if mode == "quran" else (gen_idea or "").strip(),
        "user_instructions": instructions,
        "category": gen_category or "",
        "visual_style": gen_style or "",
        "duration_seconds": eff_dur,
        "audio_mode": gen_audio or "auto",
        "quality_mode": quality_preset or "auto",
        "target_aspect_ratio": aspect_ratio,
        "max_budget_usd": budget_val,
        "auto_export_formats": auto_exports,
        "universe_slug": (gen_universe or "").strip() or None,
        "source_document_path": src_path,
        "reference_asset_paths": ref_paths or None,
    }



def build_dashboard_app(settings: Settings | None = None) -> gr.Blocks:
    """Creates the 6-module user-friendly autonomous cinematic production studio."""
    cfg = settings or get_settings()
    orchestrator = ProductionOrchestrator(cfg)

    def load_overview() -> tuple[str, list[list[Any]]]:
        db_h = check_database_health(cfg)
        gcs_h = CloudStorageManager(cfg).verify_storage_access()
        rows: list[list[Any]] = []
        runs_list: list[Any] = []
        daily_spend = 0.0
        asset_cnt = 0
        try:
            with session_scope(cfg) as session:
                runs_list = ProductionRepository(session).list_productions(limit=25)
                daily_spend = BudgetRepository(session).get_daily_spend_and_active_reservations()
                asset_cnt = len(AssetRepository(session).list_assets(approved_only=True, limit=500))
                for r in runs_list:
                    mode_lbl = "🕌 Quran Tadabbur" if r.production_mode == "quran" else "🎬 General Cinema"
                    q_lbl = f"{r.quality_score * 100:.1f}%" if r.quality_score else "In Progress"
                    cost_lbl = f"${r.actual_cost_usd:.2f}" if r.actual_cost_usd > 0 else f"${r.estimated_cost_usd:.2f} (Est.)"
                    rows.append(
                        [
                            r.title,
                            mode_lbl,
                            r.state.replace("_", " ").title(),
                            f"{r.total_duration_seconds:.1f}s" if r.total_duration_seconds else "Planned",
                            cost_lbl,
                            q_lbl,
                            r.human_review_status.replace("_", " ").title(),
                        ]
                    )
        except Exception as exc:
            logger.warning("Overview query warning: %s", exc)

        overview_html = render_dashboard_overview_html(
            runs=runs_list,
            daily_spend=daily_spend,
            max_daily=cfg.MAX_DAILY_COST_USD,
            max_prod=cfg.MAX_PRODUCTION_COST_USD,
            asset_count=asset_cnt,
            db_ok=bool(db_h.get("ok")),
            gcs_ok=bool(gcs_h.get("ok")),
        )
        return overview_html, rows

    def on_mode_change(mode: str) -> tuple[Any, Any, Any, str]:
        is_q = mode == "quran"
        return gr.update(visible=is_q), gr.update(visible=(not is_q)), gr.update(visible=is_q), render_step_banner_html(mode)

    def on_duration_preset_change(dur_val: float) -> Any:
        return gr.update(visible=(float(dur_val or 16.0) < 0))

    def on_surah_change(surah_num: int) -> tuple[Any, Any]:
        choices, total = get_ayah_dropdown_choices(orchestrator, int(surah_num or 1), min_ayah=1)
        return (
            gr.update(choices=choices, value=1),
            gr.update(choices=choices, value=total),
        )

    def on_verse_scope_change(scope: str) -> Any:
        return gr.update(visible=(scope == "range"))

    def on_ayah_start_change(surah_num: int, ayah_start: int, ayah_end: int) -> Any:
        s_val = int(ayah_start or 1)
        end_choices, total = get_ayah_dropdown_choices(orchestrator, int(surah_num or 1), min_ayah=s_val)
        clamped_end = max(s_val, min(int(ayah_end or total), total))
        return gr.update(choices=end_choices, value=clamped_end)

    def on_director_mode_change(dir_mode: str) -> Any:
        return gr.update(visible=(dir_mode == "guided"))

    def on_budget_preset_change(preset: str) -> Any:
        return gr.update(visible=(preset == "custom"))


    def handle_preview_plan(
        mode: str, surah_num: int, verse_scope: str, ayah_start: int, ayah_end: int,
        reciter: str, arabic_script: str, translations: list[str], gen_idea: str,
        gen_category: str, gen_style: str, gen_duration: float, gen_audio: str,
        director_mode: str, custom_direction: str, quality_preset: str,
        output_format: str, budget_preset: str, custom_budget: float,
        gen_custom_dur: float = 45.0, gen_universe: str = "", gen_source_doc: Any = None, gen_ref_asset: Any = None,
    ) -> str:
        try:
            p = _resolve_creation_params(
                mode, surah_num, verse_scope, ayah_start, ayah_end, reciter, arabic_script,
                translations, gen_idea, gen_category, gen_style, gen_duration, gen_audio,
                director_mode, custom_direction, quality_preset, output_format, budget_preset,
                custom_budget, gen_custom_dur, gen_universe, gen_source_doc, gen_ref_asset,
            )
            plan = orchestrator.preview_production_plan(
                mode=p["mode"], surah_number=p["surah_number"], ayah_start=p["ayah_start"],
                ayah_end=p["ayah_end"], reciter_id=p["reciter_id"], subtitle_languages=p["subtitle_languages"],
                prompt=p["prompt"], category=p["category"], visual_style=p["visual_style"],
                duration_seconds=p["duration_seconds"], quality_mode=p["quality_mode"],
                target_aspect_ratio=p["target_aspect_ratio"], max_budget_usd=p["max_budget_usd"],
                audio_mode=p["audio_mode"],
            )
            return render_plan_preview_html(plan)
        except Exception as exc:
            return render_status_banner_html("Validation Notice", str(exc), kind="error")

    def handle_prepare_package(
        mode: str, surah_num: int, verse_scope: str, ayah_start: int, ayah_end: int,
        reciter: str, arabic_script: str, translations: list[str], gen_idea: str,
        gen_category: str, gen_style: str, gen_duration: float, gen_audio: str,
        director_mode: str, custom_direction: str, quality_preset: str,
        output_format: str, budget_preset: str, custom_budget: float,
        gen_custom_dur: float = 45.0, gen_universe: str = "", gen_source_doc: Any = None, gen_ref_asset: Any = None,
    ) -> tuple[str, Any, Any, Any]:
        try:
            p = _resolve_creation_params(
                mode, surah_num, verse_scope, ayah_start, ayah_end, reciter, arabic_script,
                translations, gen_idea, gen_category, gen_style, gen_duration, gen_audio,
                director_mode, custom_direction, quality_preset, output_format, budget_preset,
                custom_budget, gen_custom_dur, gen_universe, gen_source_doc, gen_ref_asset,
            )
            res = orchestrator.prepare_production_package(
                mode=p["mode"], surah_number=p["surah_number"], ayah_start=p["ayah_start"],
                ayah_end=p["ayah_end"], reciter_id=p["reciter_id"], subtitle_languages=p["subtitle_languages"],
                prompt=p["prompt"], category=p["category"], visual_style=p["visual_style"],
                duration_seconds=p["duration_seconds"], quality_mode=p["quality_mode"],
                target_aspect_ratio=p["target_aspect_ratio"], max_budget_usd=p["max_budget_usd"],
                source_document_path=p["source_document_path"], universe_slug=p["universe_slug"],
                reference_asset_paths=p["reference_asset_paths"],
            )
            new_pid = res["production_id"]
            p_choices = get_production_selector_choices(cfg)
            u_choices = get_universe_selector_choices(cfg)
            banner = render_status_banner_html(
                "Autonomous Treatment, Persistent World & Storyboard Prepared (Zero Paid Spend)",
                "Creative reasoning, 14-department plan, Persistent World Model, and hierarchical Storyboard saved to MySQL.",
                kind="success",
                highlights=[
                    ("Production Status", "Package Ready"),
                    ("Duration", f"{float(res.get('total_recitation_duration_seconds') or res.get('total_duration_seconds') or 0):.1f}s"),
                    ("Planned Shots", str(len(res.get("detailed_shot_plan", [])) or res.get("shot_count", "-"))),
                    ("Saved Package", str(Path(res.get("package_path", "")).name)),
                ],
            )
            return banner, gr.update(choices=p_choices, value=new_pid), gr.update(choices=p_choices), gr.update(choices=u_choices)
        except Exception as exc:
            return render_status_banner_html("Could Not Prepare Package", str(exc), kind="error"), gr.update(), gr.update(), gr.update()


    def handle_launch_full(
        mode: str, surah_num: int, verse_scope: str, ayah_start: int, ayah_end: int,
        reciter: str, arabic_script: str, translations: list[str], gen_idea: str,
        gen_category: str, gen_style: str, gen_duration: float, gen_audio: str,
        director_mode: str, custom_direction: str, quality_preset: str,
        output_format: str, budget_preset: str, custom_budget: float,
        gen_custom_dur: float, gen_universe: str, gen_source_doc: Any, gen_ref_asset: Any,
        adv_env_audio: bool, confirm_paid: bool, bg_exec: bool = False,
    ) -> tuple[str, Any, Any, Any]:
        if not confirm_paid:
            return (
                render_status_banner_html(
                    "Single Upfront Authorization Required",
                    "Check the single authorization box above to authorize your autonomous Creative Director within your selected budget cap.",
                    kind="warning",
                ),
                gr.update(), gr.update(), gr.update(),
            )
        try:
            p = _resolve_creation_params(
                mode, surah_num, verse_scope, ayah_start, ayah_end, reciter, arabic_script,
                translations, gen_idea, gen_category, gen_style, gen_duration, gen_audio,
                director_mode, custom_direction, quality_preset, output_format, budget_preset,
                custom_budget, gen_custom_dur, gen_universe, gen_source_doc, gen_ref_asset,
            )
            if bg_exec:
                kw = (
                    dict(mode="quran", surah_number=p["surah_number"], ayah_start=p["ayah_start"], ayah_end=p["ayah_end"], reciter_id=p["reciter_id"], subtitle_languages=p["subtitle_languages"], target_aspect_ratio=p["target_aspect_ratio"], enable_environmental_audio=bool(adv_env_audio), quality_mode=p["quality_mode"], user_instructions=p["user_instructions"], max_budget_usd=p["max_budget_usd"])
                    if p["mode"] == "quran"
                    else dict(mode="general", prompt=p["prompt"], category=p["category"], visual_style=p["visual_style"], duration_seconds=p["duration_seconds"], target_aspect_ratio=p["target_aspect_ratio"], audio_mode=p["audio_mode"], user_instructions=p["user_instructions"], quality_mode=p["quality_mode"], max_budget_usd=p["max_budget_usd"], source_document_path=p["source_document_path"], universe_slug=p["universe_slug"], reference_asset_paths=p["reference_asset_paths"])
                )
                bg = orchestrator.launch_autonomous_background(**kw)
                banner = render_status_banner_html(
                    "Autonomous Production Dispatched in Background",
                    f"Worker '{bg['worker_thread']}' is executing autonomously and continues even if this browser closes.",
                    kind="success",
                )
                return banner, gr.update(choices=get_production_selector_choices(cfg)), gr.update(), gr.update(choices=get_universe_selector_choices(cfg))

            res = (
                orchestrator.run_quran_production(
                    surah_number=p["surah_number"], ayah_start=p["ayah_start"], ayah_end=p["ayah_end"],
                    reciter_id=p["reciter_id"], subtitle_languages=p["subtitle_languages"],
                    target_aspect_ratio=p["target_aspect_ratio"], enable_environmental_audio=bool(adv_env_audio),
                    quality_mode=p["quality_mode"], user_instructions=p["user_instructions"],
                    max_budget_usd=p["max_budget_usd"], auto_export_formats=p["auto_export_formats"],
                )
                if p["mode"] == "quran"
                else orchestrator.run_general_production(
                    prompt=p["prompt"], category=p["category"], visual_style=p["visual_style"],
                    duration_seconds=p["duration_seconds"], target_aspect_ratio=p["target_aspect_ratio"],
                    audio_mode=p["audio_mode"], user_instructions=p["user_instructions"],
                    quality_mode=p["quality_mode"], max_budget_usd=p["max_budget_usd"],
                    auto_export_formats=p["auto_export_formats"], source_document_path=p["source_document_path"],
                    universe_slug=p["universe_slug"], reference_asset_paths=p["reference_asset_paths"],
                )
            )
            new_pid = res["production_id"]
            p_choices = get_production_selector_choices(cfg)
            u_choices = get_universe_selector_choices(cfg)
            st = res.get("state", "completed")
            banner = (
                render_status_banner_html(
                    "Master Cinematic Production Completed!",
                    "Your film has been planned, generated, reviewed end-to-end, and rendered.",
                    kind="success",
                    highlights=[
                        ("Final Status", "Completed"),
                        ("Quality Score", f"{float(res.get('quality_score') or 0) * 100:.1f}%"),
                        ("Actual Cost", f"${float(res.get('actual_cost_usd') or 0):.2f}"),
                        ("Master File", str(Path(res.get("final_video_path", "")).name)),
                    ],
                )
                if st == "completed"
                else render_status_banner_html(
                    f"Production Paused ({st.replace('_', ' ').title()})",
                    str(res.get("feasible_alternative_plan") or res.get("error") or "Open Production Workspace to inspect."),
                    kind="warning",
                )
            )
            return banner, gr.update(choices=p_choices, value=new_pid), gr.update(choices=p_choices, value=new_pid), gr.update(choices=u_choices)
        except Exception as exc:
            return render_status_banner_html("Production Launch Prevented", str(exc), kind="error"), gr.update(), gr.update(), gr.update()

    def inspect_workspace(
        prod_id: str,
    ) -> tuple[str, str, str | None, str | None, str | None, Any, str]:
        pid = (prod_id or "").strip()
        if not pid:
            return (
                render_status_banner_html("Select a Production Project", "Choose a project from the dropdown above to inspect its visual pipeline.", kind="info"),
                "",
                None,
                None,
                None,
                gr.update(choices=[], value=None),
                "",
            )
        try:
            info = orchestrator.inspect_production(pid)
            vpath = info.get("final_video_path")
            video_out = vpath if (vpath and Path(vpath).exists()) else None
            cpath = info.get("contact_sheet_path") or info.get("thumbnail_path")
            sheet_out = cpath if (cpath and Path(cpath).exists()) else None
            apath = info.get("master_audio_path")
            audio_out = apath if (apath and Path(apath).exists()) else None

            shot_choices: list[tuple[str, int]] = []
            for s in info.get("shots", []):
                idx = int(s["shot_index"])
                ayah_tag = f"Ayah {s['ayah_range']}" if s.get("ayah_range") else "Scene"
                qa_tag = f"QA {float(s['quality_score']) * 100:.0f}%" if s.get("quality_score") else s.get("state", "")
                shot_choices.append((f"Shot {idx} · {ayah_tag} [{qa_tag}] — {s.get('prompt', '')[:55]}", idx))

            default_shot = shot_choices[0][1] if shot_choices else 1
            return (
                render_workspace_status_html(info),
                render_world_and_reasoning_html(info),
                video_out,
                sheet_out,
                audio_out,
                gr.update(choices=shot_choices, value=default_shot),
                "",
            )
        except Exception as exc:
            return (
                render_status_banner_html("Could Not Inspect Production", str(exc), kind="error"),
                "",
                None,
                None,
                None,
                gr.update(choices=[], value=None),
                "",
            )

    def handle_regen_shot(prod_id: str, shot_idx: int, new_prompt: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        if not pid or not shot_idx:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Select a Shot", "Please select a project and shot.", kind="warning"))
        try:
            res = orchestrator.regenerate_shot(pid, int(shot_idx), (new_prompt or "").strip() or None)
            ws = inspect_workspace(pid)
            msg = render_status_banner_html(
                f"Shot {shot_idx} Selectively Regenerated",
                "Approved neighboring shots were preserved untouched. Click 'Re-Render Master MP4' to stitch.",
                kind="success" if res.get("passed") else "warning",
            )
            return (*ws[:6], msg)
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Shot Regeneration Error", str(exc), kind="error"))

    def handle_pause(prod_id: str) -> tuple[str, str]:
        pid = (prod_id or "").strip()
        try:
            orchestrator.pause_production(pid)
            info = orchestrator.inspect_production(pid)
            return render_workspace_status_html(info), render_status_banner_html("Production Paused", "Safely stopping at shot boundary with checkpoints intact.", kind="info")
        except Exception as exc:
            return render_workspace_status_html(orchestrator.inspect_production(pid)) if pid else "", render_status_banner_html("Pause Notice", str(exc), kind="warning")

    def handle_cancel(prod_id: str) -> tuple[str, str]:
        pid = (prod_id or "").strip()
        try:
            orchestrator.cancel_production(pid)
            info = orchestrator.inspect_production(pid)
            return render_workspace_status_html(info), render_status_banner_html("Production Cancelled", "Production safely cancelled and unconsumed budget released.", kind="warning")
        except Exception as exc:
            return render_workspace_status_html(orchestrator.inspect_production(pid)) if pid else "", render_status_banner_html("Cancel Notice", str(exc), kind="error")

    def handle_resume(prod_id: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        try:
            orchestrator.resume_production(pid)
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Production Resumed from Checkpoint", "Completed shots preserved without re-billing.", kind="success"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Resume Notice", str(exc), kind="error"))

    def handle_render(prod_id: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        try:
            orchestrator.render_production(pid)
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Master Video Re-Rendered", "Incremental timeline stitched and verified.", kind="success"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Render Notice", str(exc), kind="error"))

    def handle_director_revision(prod_id: str, instruction: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        if not pid or not (instruction or "").strip():
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Enter Director Direction", "Describe how you want the film revised (e.g., 'Make scene 2 more emotional' or 'Change the ending without changing the first ten minutes').", kind="warning"))
        try:
            res = orchestrator.apply_natural_language_revision(pid, instruction.strip())
            ws = inspect_workspace(pid)
            imp = res.get("impact", {})
            ep2 = res.get("continuation_episode_production_id")
            extra = f" | Continuation Episode Created: {ep2}" if ep2 else ""
            return (*ws[:6], render_status_banner_html(f"Director Revision Applied (v{res.get('active_version', 2)})", f"{imp.get('summary', 'Surgical revision completed.')}{extra}", kind="success"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Revision Notice", str(exc), kind="error"))

    def handle_toggle_lock(prod_id: str, shot_idx: int) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        try:
            info = orchestrator.inspect_production(pid)
            cur = next((s for s in info.get("shots", []) if int(s["shot_index"]) == int(shot_idx or 1)), None)
            new_lock = not bool(cur.get("locked")) if cur else True
            orchestrator.set_shot_lock(pid, int(shot_idx or 1), locked=new_lock)
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html(f"Shot {shot_idx} {'Locked 🔒' if new_lock else 'Unlocked 🔓'}", "Locked shots are protected from regeneration during conversational edits.", kind="info"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Lock Notice", str(exc), kind="error"))

    def handle_undo_revision(prod_id: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        try:
            res = orchestrator.undo_last_revision(pid)
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html(f"Undo Completed → Restored v{res['restored_from_version']} (Active v{res['active_version']})", "Prior storyboard, shot locks, and media bindings restored.", kind="success"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Undo Notice", str(exc), kind="warning"))

    def handle_compare_versions(prod_id: str) -> str:
        pid = (prod_id or "").strip()
        try:
            info = orchestrator.inspect_production(pid)
            vers = info.get("versions") or []
            if len(vers) < 2:
                return render_status_banner_html("Version Comparison", "Only initial v1 exists so far. Apply a conversational director revision to compare versions.", kind="info")
            va, vb = int(vers[-2]["version_number"]), int(vers[-1]["version_number"])
            diff = orchestrator.compare_production_versions(pid, va, vb)
            return render_status_banner_html(
                f"Version Comparison: v{va} vs v{vb}",
                f"Instruction: '{diff['instruction_b']}' — Modified {diff['changed_shot_count']} shot(s), Preserved {diff['unchanged_preserved_shot_count']} shot(s) untouched.",
                kind="info",
            )
        except Exception as exc:
            return render_status_banner_html("Version Compare Error", str(exc), kind="error")

    def handle_director_feedback(prod_id: str, notes: str) -> tuple[Any, ...]:
        pid = (prod_id or "").strip()
        try:
            orchestrator.submit_human_director_feedback(pid, (notes or "").strip() or "Approved by Creative Director.", approved=True)
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Human Director Authority Recorded", "Creative feedback stored at highest epistemic weight (user_preference) and applied to Whole-Film Review.", kind="success"))
        except Exception as exc:
            ws = inspect_workspace(pid)
            return (*ws[:6], render_status_banner_html("Feedback Notice", str(exc), kind="error"))


    def handle_search_assets(
        query: str, asset_type: str, approved_only: bool
    ) -> tuple[str, str, list[tuple[str, str]], Any, str | None, Any, str | None]:
        worlds_html = render_library_worlds_html(cfg)
        cards_html, img_gal, vid_choices, default_vid, aud_choices = load_asset_galleries(
            cfg, query=query or "", asset_type=asset_type or "all", approved_only=bool(approved_only)
        )
        default_aud = aud_choices[0][1] if aud_choices else None
        return (
            worlds_html,
            cards_html,
            img_gal,
            gr.update(choices=vid_choices, value=default_vid),
            default_vid,
            gr.update(choices=aud_choices, value=default_aud),
            default_aud,
        )

    def inspect_publishing(prod_id: str) -> tuple[str | None, str | None, str, Any, Any]:
        pid = (prod_id or "").strip()
        if not pid:
            return None, None, render_publishing_cards_html(None), gr.update(visible=False), gr.update(visible=True)
        try:
            info = orchestrator.inspect_production(pid)
            vpath = info.get("final_video_path")
            video_out = vpath if (vpath and Path(vpath).exists()) else None
            tpath = info.get("thumbnail_path") or info.get("contact_sheet_path")
            thumb_out = tpath if (tpath and Path(tpath).exists()) else None
            is_q = str(info.get("production_mode", "general")) == "quran"
            return video_out, thumb_out, render_publishing_cards_html(info), gr.update(visible=is_q), gr.update(visible=(not is_q))
        except Exception as exc:
            return None, None, render_status_banner_html("Publishing Selection Notice", str(exc), kind="error"), gr.update(), gr.update()

    def handle_approve_and_export(
        prod_id: str,
        chk_text: bool,
        chk_rec: bool,
        chk_vis: bool,
        chk_gen_rights: bool,
        notes: str,
        platforms: list[str],
    ) -> tuple[str, list[str]]:
        pid = (prod_id or "").strip()
        if not pid:
            return render_status_banner_html("Select a Production", "Please choose a completed production from the dropdown.", kind="warning"), []
        try:
            info_pre = orchestrator.inspect_production(pid)
            is_q = str(info_pre.get("production_mode", "general")) == "quran"
        except Exception:
            is_q = True
        if is_q and not (chk_text and chk_rec and chk_vis):
            return (
                render_status_banner_html(
                    "Sacred Review Checklist Incomplete",
                    "Please verify Sacred Text Accuracy, Recitation Integrity, and Visual Reverence before exporting Quranic productions.",
                    kind="warning",
                ),
                [],
            )
        if not is_q and not chk_gen_rights:
            return (
                render_status_banner_html(
                    "Licensing & Provenance Confirmation Required",
                    "Please confirm source attribution, speculative-concept disclosure (if applicable), and visual review before exporting.",
                    kind="warning",
                ),
                [],
            )
        try:
            app_res = orchestrator.publisher.approve_production(
                pid,
                religious_approved=True,
                technical_approved=True,
                publish_approved=True,
                notes=(notes or "").strip() or "Approved via Studio Review Gate",
            )
            selected_plats = platforms or ["youtube", "youtube_shorts"]
            merged_exports: dict[str, Any] = {}
            download_files: list[str] = []
            for p_slug in selected_plats:
                exp = orchestrator.publisher.export_production(pid, format_filter=p_slug)
                for k, v in exp.get("exports", {}).items():
                    merged_exports[k] = v
                    vp = v.get("video_path")
                    if vp and Path(vp).exists() and vp not in download_files:
                        download_files.append(vp)

            info = orchestrator.inspect_production(pid)
            for sub_key in ("subtitle_ass_path", "subtitle_srt_path"):
                sp = info.get(sub_key)
                if sp and Path(sp).exists() and sp not in download_files:
                    download_files.append(sp)

            return (
                render_publishing_cards_html(info, approval_res=app_res, export_res={"exports": merged_exports}),
                download_files,
            )
        except Exception as exc:
            return render_status_banner_html("Export Error", str(exc), kind="error"), []

    def handle_publish(prod_id: str) -> str:
        pid = (prod_id or "").strip()
        if not pid:
            return render_status_banner_html("Select a Production", "Please choose an approved production first.", kind="warning")
        try:
            pub_res = orchestrator.publisher.publish_production(pid)
            info = orchestrator.inspect_production(pid)
            return render_publishing_cards_html(info, publish_res=pub_res)
        except Exception as exc:
            return render_status_banner_html("Publishing Notice", str(exc), kind="error")

    def load_settings_summary(verify_live: bool = False) -> tuple[str, list[list[Any]], str]:
        db_h = check_database_health(cfg)
        gcs_h = CloudStorageManager(cfg).verify_storage_access()
        reg = ModelRegistry(cfg)
        specs = reg.verify_all_configured_models(persist=True) if verify_live else reg.list_configured_specs()
        cards_html = render_settings_cards_html(db_h, gcs_h, specs, cfg)
        model_rows = [
            [
                s.role.replace("_", " ").title(),
                s.model_id,
                s.configured_location,
                ", ".join(s.modalities),
                str(s.max_clip_duration_seconds or "-"),
            ]
            for s in specs
        ]
        return cards_html, model_rows, json.dumps(cfg.redacted_dict(), indent=2)

    def inspect_selected_shot(prod_id: str, shot_idx: int | None) -> tuple[str, str | None]:
        pid = (prod_id or "").strip()
        if not pid:
            return "", None
        try:
            info = orchestrator.inspect_production(pid)
            return render_shot_inspector_html(info, int(shot_idx or 1))
        except Exception:
            return "", None

    def handle_featured_preview(prod_id: str) -> tuple[str | None, str | None]:
        pid = (prod_id or "").strip()
        if not pid:
            return None, None
        try:
            info = orchestrator.inspect_production(pid)
            vp = info.get("final_video_path")
            cp = info.get("contact_sheet_path") or info.get("thumbnail_path")
            return (
                vp if (vp and Path(vp).exists()) else None,
                cp if (cp and Path(cp).exists()) else None,
            )
        except Exception:
            return None, None

    def handle_create_backup() -> str:
        try:
            with session_scope(cfg) as session:
                res = CommercialRepository(session).create_recovery_backup_snapshot(
                    cfg.data_dir / "backups"
                )
            return render_status_banner_html(
                "Studio Recovery Snapshot Created",
                f"Authoritative MySQL state backed up to {Path(res['backup_path']).name}.",
                kind="success",
                highlights=[
                    ("Productions Saved", str(res["production_count"])),
                    ("Assets Indexed", str(res["asset_count"])),
                    ("Style Presets", str(res["preset_count"])),
                ],
            )
        except Exception as exc:
            return render_status_banner_html("Backup Error", str(exc), kind="error")

    def apply_quick_preset(
        preset_key: str,
    ) -> tuple[str, Any, Any, int, str, Any, Any, Any, str]:
        presets_map: dict[str, tuple[str, int, str, int, int, str]] = {
            "ikhlas": ("quran", 112, "complete", 1, 4, "25"),
            "fatihah": ("quran", 1, "complete", 1, 7, "50"),
            "baqarah_signs": ("quran", 2, "range", 163, 164, "25"),
            "rahman": ("quran", 55, "range", 1, 13, "50"),
            "nature": ("general", 112, "complete", 1, 4, "25"),
        }
        pmode, s_num, v_scope, a_start, a_end, b_cap = presets_map.get(
            preset_key, ("quran", 112, "complete", 1, 4, "25")
        )
        a_choices, _ = get_ayah_dropdown_choices(orchestrator, s_num, min_ayah=1)
        end_choices, _ = get_ayah_dropdown_choices(orchestrator, s_num, min_ayah=a_start)
        return (
            pmode,
            gr.update(visible=(pmode == "quran")),
            gr.update(visible=(pmode == "general")),
            s_num,
            v_scope,
            gr.update(visible=(v_scope == "range")),
            gr.update(choices=a_choices, value=a_start),
            gr.update(choices=end_choices, value=a_end),
            b_cap,
        )

    def apply_general_inspiration(key: str) -> tuple[str, float, float, str]:
        prompts = {
            "odyssey": (
                "Create a 15-minute original cinematic adaptation of Homer's Odyssey from verified public-domain source material, demonstrating narrative depth, emotional intensity, practical bronze-age sea realism, coherent Odysseus identity, and sophisticated theatrical direction.",
                900.0,
                900.0,
                "100",
            ),
            "bmw": (
                "Create a premium 45-second BMW electric vehicle concept commercial study with consistent sculpted vehicle identity, physically believable road motion, precision twilight cinematography, and aspirational driving desire.",
                45.0,
                45.0,
                "50",
            ),
            "uniform": (
                "Create an original emotional Bangladeshi short film ('The Last Uniform') about a father's silent sacrifice for his daughter's school uniform, communicated strictly through acting, props, visual relationships, and natural monsoon/courtyard sound without explanatory dialogue.",
                90.0,
                90.0,
                "50",
            ),
            "scifi": (
                "Create Episode 1 of an original science-fiction series ('Horizon Relay') following Commander Alina Vance aboard a deep-space orbital observatory, establishing recurring characters and an evolving persistent universe.",
                90.0,
                90.0,
                "50",
            ),
        }
        idea, dur_p, c_dur, b_p = prompts.get(key, prompts["bmw"])
        return idea, dur_p, c_dur, b_p

    def handle_save_user_preference(pref_text: str) -> str:
        clean = (pref_text or "").strip()
        if not clean:
            return render_status_banner_html("Enter a Preference", "Describe a creative preference (e.g., 'Prefer natural lighting and restrained 50mm lens movement over drone shots').", kind="warning")
        orchestrator.learning.record_human_correction(
            production_id=None, universe_id=None,
            instruction=clean, learned_preference=clean, project_specific=False,
        )
        return render_status_banner_html("Creative Preference Saved", f"Stored in studio memory (USER_PREFERENCE): {clean}", kind="success")

    def handle_home_start_create(
        prompt_txt: str, home_ref: Any, home_auth: bool
    ) -> tuple[Any, str, str | None, str | None, Any, Any, str, Any, Any, Any, str, Any]:
        clean_p = (prompt_txt or "").strip()
        if not clean_p:
            return (
                gr.Tabs(selected="tab_new"),
                "",
                gr.update(),
                gr.update(),
                gr.update(),
                "general",
                "Create a 24-second emotionally resonant short film communicated through visual action and natural sound.",
                gr.update(visible=False),
                gr.update(visible=True),
                gr.update(visible=False),
                render_step_banner_html("general"),
                home_ref,
            )
        if not home_auth:
            return (
                gr.Tabs(selected="tab_dashboard"),
                render_status_banner_html(
                    "Check Upfront Authorization to Produce Film",
                    "Check the single upfront budget authorization box beside the button so your Creative Director can produce the finished MP4 without interrupting you.",
                    kind="warning",
                ),
                gr.update(),
                gr.update(),
                gr.update(),
                "general",
                clean_p,
                gr.update(visible=False),
                gr.update(visible=True),
                gr.update(visible=False),
                render_step_banner_html("general"),
                home_ref,
            )
        ref_list: list[str] = []
        if home_ref:
            items = home_ref if isinstance(home_ref, list) else [home_ref]
            ref_list = [str(x) if isinstance(x, (str, Path)) else str(getattr(x, "name", "")) for x in items if x]
        try:
            # Infer natural duration from prompt (default 24s cinematic short unless user specifies seconds/minutes)
            import re as _re
            dur_s = 24.0
            m_sec = _re.search(r"(\d+)\s*[-\s]?second", clean_p.lower())
            m_min = _re.search(r"(\d+)\s*[-\s]?minute", clean_p.lower())
            if m_sec:
                dur_s = max(6.0, min(180.0, float(m_sec.group(1))))
            elif m_min:
                dur_s = max(16.0, min(900.0, float(m_min.group(1)) * 60.0))

            res = orchestrator.run_general_production(
                prompt=clean_p,
                duration_seconds=dur_s,
                max_budget_usd=min(8.50, float(cfg.MAX_PRODUCTION_COST_USD)),
                reference_asset_paths=ref_list or None,
            )
            new_pid = res["production_id"]
            vid_choices = get_production_selector_choices(cfg, only_with_video=True) or get_production_selector_choices(cfg)
            all_choices = get_production_selector_choices(cfg)
            vp, cp = handle_featured_preview(new_pid)
            msg = render_status_banner_html(
                "Finished Film Ready to Watch",
                f"Produced '{clean_p[:80]}' end-to-end (${float(res.get('actual_cost_usd') or 0):.2f} spend).",
                kind="success",
            )
            return (
                gr.Tabs(selected="tab_dashboard"),
                msg,
                vp,
                cp,
                gr.update(choices=vid_choices, value=new_pid),
                "general",
                clean_p,
                gr.update(visible=False),
                gr.update(visible=True),
                gr.update(visible=False),
                render_step_banner_html("general"),
                gr.update(choices=all_choices, value=new_pid),
            )
        except Exception as exc:
            return (
                gr.Tabs(selected="tab_dashboard"),
                render_status_banner_html("Production Notice", str(exc), kind="error"),
                gr.update(),
                gr.update(),
                gr.update(),
                "general",
                clean_p,
                gr.update(visible=False),
                gr.update(visible=True),
                gr.update(visible=False),
                render_step_banner_html("general"),
                gr.update(),
            )

    def handle_home_continue_unfinished(unfinished_pid: str) -> tuple[Any, Any]:
        pid = (unfinished_pid or "").strip()
        return gr.Tabs(selected="tab_workspace"), gr.update(value=pid) if pid else gr.update()

    try:
        with session_scope(cfg) as session:
            CommercialRepository(session).ensure_default_accounts_and_presets()
    except Exception:
        pass
    try:
        orchestrator.reconcile_interrupted_productions()
    except Exception:
        pass

    surah_choices = get_surah_dropdown_choices(orchestrator)
    init_ayah_choices, init_ayah_total = get_ayah_dropdown_choices(orchestrator, 112, min_ayah=1)
    reciter_choices = get_reciter_dropdown_choices()
    prod_choices = get_production_selector_choices(cfg)
    unfinished_choices = get_unfinished_production_choices(cfg)
    video_prod_choices = get_production_selector_choices(cfg, only_with_video=True) or prod_choices
    default_prod_id = video_prod_choices[0][1] if video_prod_choices else "54330119-06c7-477c-86c9-a29079861688"
    init_feat_vid, init_feat_sheet = handle_featured_preview(default_prod_id)

    with gr.Blocks(title="Ayah Studio — Universal Autonomous Filmmaking") as demo:
        gr.HTML(f"{STUDIO_HEAD_HTML}<style>{STUDIO_CSS}</style>{render_hero_banner_html()}", elem_id="studio_top_hero")

        with gr.Column(elem_id="studio_sidebar_col"):
            gr.HTML(render_sidebar_header_html())
            nav_dashboard_btn = gr.Button("◈  HOME", variant="secondary")
            nav_new_btn = gr.Button("✦  CREATE", variant="secondary")
            nav_workspace_btn = gr.Button("▣  WORKSPACE", variant="secondary")
            nav_assets_btn = gr.Button("❖  LIBRARY", variant="secondary")
            nav_publishing_btn = gr.Button("◎  PUBLISH", variant="secondary")
            nav_settings_btn = gr.Button("⚙  SETTINGS", variant="secondary")
            gr.HTML(render_sidebar_footer_html(cfg))

        with gr.Tabs(elem_id="studio_tabs") as main_tabs:
            with gr.Tab("HOME", id="tab_dashboard"):
                with gr.Group():
                    gr.Markdown("### What would you like to create?")
                    with gr.Row():
                        home_prompt_in = gr.Textbox(
                            lines=2,
                            label="Describe your film in plain language (General Cinema Default)",
                            placeholder="e.g., Create a 15-minute adaptation of Homer's Odyssey, a 45-second electric vehicle concept commercial, or an emotional silent short film...",
                            scale=4,
                        )
                        home_ref_in = gr.File(
                            label="Optional Creative References",
                            file_count="multiple",
                            scale=1,
                        )
                    with gr.Row():
                        home_auth_chk = gr.Checkbox(
                            value=True,
                            label="Authorize Autonomous End-to-End Production (Within Studio Budget Cap)",
                            scale=2,
                        )
                        qa_new_general_btn = gr.Button("✦ Create Film with Autonomous Director", variant="primary", scale=2)
                        qa_new_quran_btn = gr.Button("🕌 Sacred Quranic Reflection", variant="secondary", scale=1)
                        qa_open_ws_btn = gr.Button("▣ Open Workspace", variant="secondary", scale=1)
                        qa_open_pub_btn = gr.Button("◎ Publish", variant="secondary", scale=1)
                        refresh_btn = gr.Button("↻ Refresh", variant="secondary", scale=1)
                    home_launch_banner = gr.HTML()

                with gr.Group():
                    dash_featured_dropdown = gr.Dropdown(
                        choices=video_prod_choices,
                        value=default_prod_id,
                        filterable=True,
                        label="Cinema Preview — Select Completed Film to Watch",
                    )
                    with gr.Row():
                        dash_featured_video = gr.Video(
                            value=init_feat_vid,
                            label="Master Cinema Player",
                            scale=2,
                        )
                        dash_featured_sheet = gr.Image(
                            value=init_feat_sheet,
                            label="Storyboard Preview Frames",
                            type="filepath",
                            scale=1,
                        )

                with gr.Row():
                    home_unfinished_dropdown = gr.Dropdown(
                        choices=unfinished_choices,
                        value=unfinished_choices[0][1] if unfinished_choices else None,
                        label="Continue Unfinished Productions",
                        scale=3,
                    )
                    home_continue_btn = gr.Button("▶️ Continue Unfinished Production", variant="secondary", scale=1)

                overview_cards_html = gr.HTML()

                with gr.Accordion("📋 All Recent Productions Table", open=False):
                    history_table = gr.Dataframe(
                        headers=["Project Title", "Mode", "Status", "Duration", "Cost / Budget", "Quality Score", "Review Status"],
                        label="Production History",
                        interactive=False,
                    )

            with gr.Tab("CREATE", id="tab_new"):
                step_banner_box = gr.HTML(render_step_banner_html("general"))

                with gr.Group():
                    mode_in = gr.Radio(
                        choices=[
                            ("🎬 General Cinema — Universal Autonomous Creative Director", "general"),
                            ("🕌 Sacred Quranic Tadabbur Mode (Verified Uthmani & Authentic Recitation)", "quran"),
                        ],
                        value="general",
                        label="Production Studio Mode",
                    )

                with gr.Group(visible=True) as general_group:
                    gr.Markdown("## What would you like to create?")
                    gen_idea_in = gr.Textbox(
                        lines=4,
                        label="What would you like to create? (Describe your intention — the Creative Director handles screenplay, world, camera, acting & edit)",
                        placeholder="e.g., Create a 15-minute original adaptation of Homer's Odyssey from public-domain source material, or a 45-second luxury electric vehicle concept commercial, or an emotional Bangladeshi short film about a father's silent sacrifice...",
                        value="Create a premium 45-second electric vehicle concept commercial that makes the audience desire the driving experience.",
                    )
                    with gr.Row():
                        preset_odyssey_btn = gr.Button("◈ Benchmark A · The Odyssey (15m)", variant="secondary")
                        preset_bmw_btn = gr.Button("◈ Benchmark B · Electric Concept (45s)", variant="secondary")
                        preset_uniform_btn = gr.Button("◈ Benchmark C · Silent Sacrifice Short", variant="secondary")
                        preset_nature_btn = gr.Button("◈ Sci-Fi Universe Episode (90s)", variant="secondary")

                    with gr.Row():
                        gen_duration_in = gr.Dropdown(
                            choices=GENERAL_DURATION_CHOICES,
                            value=45.0,
                            label="Film Duration (Any Practical Length)",
                            scale=2,
                        )
                        gen_custom_dur_in = gr.Number(
                            value=45.0,
                            minimum=4.0,
                            visible=False,
                            label="Custom Duration (Seconds — e.g. 45, 900, 7200)",
                            scale=1,
                        )
                        gen_universe_in = gr.Dropdown(
                            choices=get_universe_selector_choices(cfg),
                            value="",
                            allow_custom_value=True,
                            label="Persistent Cinematic Universe / Series Continuity",
                            scale=2,
                        )
                    with gr.Row():
                        gen_source_doc_in = gr.File(
                            label="Optional Cleared Source Document (.txt / .md — Book, Epic, Brief)",
                            file_count="single",
                        )
                        gen_ref_asset_in = gr.File(
                            label="Optional Reference Assets (Character, Vehicle, Location or Authorized Voice)",
                            file_count="multiple",
                        )
                    with gr.Accordion("🎨 Optional Genre, Cinematography & Sound Overrides (Hidden by Default — Director Decides Automatically)", open=False):
                        with gr.Row():
                            gen_category_in = gr.Dropdown(choices=GENERAL_CATEGORY_CHOICES, value="Nature & Creation Wonder", label="Optional Genre Hint")
                            gen_style_in = gr.Dropdown(choices=GENERAL_STYLE_CHOICES, value="Photorealistic IMAX Nature Cinematography", label="Optional Visual Grammar")
                            gen_audio_in = gr.Radio(choices=GENERAL_AUDIO_CHOICES, value="auto", label="Sound Design Strategy")

                with gr.Group(visible=False) as quran_group:
                    gr.Markdown("### Sacred Quranic Tadabbur Mode — Verified Text, Recitation & Spiritual Exegesis")
                    with gr.Row():
                        preset_ikhlas_btn = gr.Button("✦ Surah Al-Ikhlas (112:1–4)", variant="secondary")
                        preset_fatihah_btn = gr.Button("✦ Surah Al-Fatihah (1:1–7)", variant="secondary")
                        preset_baqarah_btn = gr.Button("✦ Al-Baqarah (2:163–164)", variant="secondary")
                        preset_rahman_btn = gr.Button("✦ Ar-Rahman (55:1–13)", variant="secondary")
                    with gr.Row():
                        surah_in = gr.Dropdown(choices=surah_choices, value=112, filterable=True, label="Search & Select Surah (All 114 Surahs)", scale=3)
                        verse_scope_in = gr.Radio(choices=VERSE_SCOPE_CHOICES, value="complete", label="Verse Selection Scope", scale=2)
                    with gr.Row(visible=False) as ayah_range_row:
                        ayah_start_in = gr.Dropdown(choices=init_ayah_choices, value=1, label="Starting Ayah")
                        ayah_end_in = gr.Dropdown(choices=init_ayah_choices, value=init_ayah_total, label="Ending Ayah")
                    with gr.Row():
                        reciter_in = gr.Dropdown(choices=reciter_choices, value="ar.alafasy", label="Verified Quranic Reciter (Master Timeline)", scale=2)
                        arabic_script_in = gr.Radio(choices=ARABIC_SCRIPT_CHOICES, value="ar_on", label="Sacred Uthmani Arabic Display", scale=2)
                        translations_in = gr.CheckboxGroup(choices=TRANSLATION_LANGUAGE_CHOICES, value=["en", "bn"], label="Subtitle Translation Languages", scale=2)


                with gr.Group():
                    gr.Markdown("### Step 3 · Choose Creative Direction, Quality & Budget Preset")
                    director_mode_in = gr.Radio(
                        choices=DIRECTOR_MODE_CHOICES,
                        value="auto",
                        label="AI Director Mode",
                    )
                    custom_direction_in = gr.Textbox(
                        lines=2,
                        visible=False,
                        label="Optional Creative Direction (Visual Mood, Lighting, or Natural Motifs)",
                        placeholder="e.g., Emphasize serene high-altitude sunrise clouds, gentle aerial camera glides, and warm golden-hour light...",
                    )
                    with gr.Row():
                        quality_preset_in = gr.Dropdown(
                            choices=QUALITY_PRESET_CHOICES,
                            value="auto",
                            label="Quality & Inspection Preset",
                        )
                        output_format_in = gr.Dropdown(
                            choices=OUTPUT_FORMAT_CHOICES,
                            value="16:9_master",
                            label="Output Resolution & Aspect Ratio",
                        )
                        budget_preset_in = gr.Dropdown(
                            choices=BUDGET_PRESET_CHOICES,
                            value="25",
                            label="Production Budget Cap Preset",
                        )
                    custom_budget_in = gr.Slider(
                        minimum=3.0,
                        maximum=250.0,
                        step=1.0,
                        value=25.0,
                        visible=False,
                        label="Custom Validated Maximum Budget (USD)",
                    )

                    with gr.Accordion("⚙️ Advanced Studio Settings (Optional — Auto-Configured by Default)", open=False):
                        with gr.Row(visible=False) as adv_quran_row:
                            adv_env_audio_chk = gr.Checkbox(
                                value=True,
                                label="Subordinate Natural Atmosphere Under Recitation (-16 LUFS Ducked, Zero Music)",
                            )
                        with gr.Row():
                            bg_exec_chk = gr.Checkbox(
                                value=False,
                                label="Continue Autonomous Execution in Background Even If Browser Closes",
                            )
                            adv_auto_models_chk = gr.Checkbox(
                                value=True,
                                interactive=False,
                                label="Automatic Vertex AI Model Routing & Retry Reserve (Active)",
                            )

                gr.Markdown("### Review Autonomous Plan, Authorize Budget Once & Produce Film")
                plan_preview_box = gr.HTML()
                confirm_paid_chk = gr.Checkbox(
                    value=False,
                    label="✅ Single Upfront Authorization: I authorize the Creative Director to execute the complete production autonomously within my selected budget cap.",
                )
                with gr.Row():
                    preview_plan_btn = gr.Button("Preview Plan & Cost", variant="secondary")
                    prepare_pkg_btn = gr.Button("Develop Screenplay & Storyboard (Free)", variant="secondary")
                    launch_full_btn = gr.Button("🚀 Generate Film", variant="primary")
                launch_status_box = gr.HTML()

            with gr.Tab("WORKSPACE", id="tab_workspace"):
                ws_live_timer = gr.Timer(value=5.0, active=False)
                with gr.Row():
                    ws_prod_id = gr.Dropdown(
                        choices=prod_choices,
                        value=default_prod_id,
                        filterable=True,
                        label="Select Production Project",
                        scale=3,
                    )
                    ws_load_btn = gr.Button("🔄 Inspect", variant="primary", scale=1)
                    ws_pause_btn = gr.Button("⏸️ Pause", variant="secondary", scale=1)
                    ws_resume_btn = gr.Button("▶️ Resume", variant="secondary", scale=1)
                    ws_cancel_btn = gr.Button("⏹️ Cancel", variant="secondary", scale=1)
                    ws_render_btn = gr.Button("🎞️ Re-Render MP4", variant="secondary", scale=1)
                with gr.Row():
                    ws_live_poll_chk = gr.Checkbox(
                        value=False,
                        label="⏱️ Live Backend Telemetry Stream (Auto-Refresh Every 5s from MySQL)",
                    )

                ws_action_banner = gr.HTML()
                ws_world_reasoning_html = gr.HTML()
                ws_status_cards = gr.HTML()

                with gr.Row():
                    ws_video = gr.Video(label="Master Rendered Video Preview")
                    ws_contact_sheet = gr.Image(label="Visual Inspection Contact Sheet / Thumbnail", type="filepath")

                ws_audio = gr.Audio(label="Master Audio Track (-16 LUFS Mastered)", type="filepath")

                with gr.Group():
                    gr.Markdown("### 🎬 Natural-Language Creative Director Console (Selective Revision, Asset Locking, Diff & Undo)")
                    with gr.Row():
                        director_revision_in = gr.Textbox(
                            lines=2,
                            label="Communicate With Your Creative Director",
                            placeholder="e.g., 'Make scene 2 more emotional', 'Change the ending without changing the first ten minutes', 'Replace the vehicle while preserving the environment and camera direction', 'Keep the same character twenty years later', 'Turn this film into a continuing series'...",
                            scale=4,
                        )
                        director_revise_btn = gr.Button("✦ Apply Surgical Revision", variant="primary", scale=1)
                    with gr.Row():
                        director_undo_btn = gr.Button("↩️ Undo Last Revision", variant="secondary")
                        director_compare_btn = gr.Button("⚖️ Compare Latest Versions", variant="secondary")
                        director_feedback_btn = gr.Button("✅ Record Human Director Authority Approval", variant="secondary")

                with gr.Group():
                    gr.Markdown("### Progressive Shot Inspector, Asset Lock & Single-Shot Override")
                    with gr.Row():
                        regen_shot_dropdown = gr.Dropdown(
                            choices=[],
                            label="Select Shot from Storyboard to Preview, Lock, or Regenerate",
                            scale=2,
                        )
                        regen_prompt_in = gr.Textbox(
                            label="Optional Shot-Specific Prompt Override",
                            placeholder="Describe shot-level adjustment...",
                            scale=2,
                        )
                        director_lock_btn = gr.Button("🔒 Lock / Unlock Shot", variant="secondary", scale=1)
                        regen_btn = gr.Button("↻ Regenerate Shot", variant="secondary", scale=1)
                    with gr.Row():
                        with gr.Column(scale=2):
                            ws_shot_inspector_html = gr.HTML()
                        with gr.Column(scale=1):
                            ws_shot_video = gr.Video(label="Selected Individual Shot Clip (Veo 3.1)")


            with gr.Tab("LIBRARY", id="tab_assets"):
                with gr.Row():
                    asset_q = gr.Textbox(
                        label="Search Assets, Characters, Locations or Styles",
                        placeholder="e.g., vehicle, courtyard, sunrise, mountain...",
                        scale=3,
                    )
                    asset_type_in = gr.Dropdown(
                        choices=[
                            ("All Cinematic Assets", "all"),
                            ("Video Clips", "video_clip"),
                            ("Reference Images", "image"),
                        ],
                        value="all",
                        label="Media Type",
                        scale=2,
                    )
                    asset_app_chk = gr.Checkbox(value=True, label="Approved Only", scale=1)
                    asset_search_btn = gr.Button("🔍 Search Library", variant="primary", scale=1)

                library_worlds_html = gr.HTML()
                asset_cards_html = gr.HTML()

                with gr.Row():
                    with gr.Column(scale=1):
                        asset_vid_dropdown = gr.Dropdown(choices=[], filterable=True, label="Select Video Clip to Preview")
                        asset_vid_player = gr.Video(label="Library Video Player")
                    with gr.Column(scale=1):
                        asset_img_gallery = gr.Gallery(label="Reference Images", columns=2, height=340)

                with gr.Row():
                    asset_audio_dropdown = gr.Dropdown(choices=[], filterable=True, label="Select Audio / Recitation Track", scale=2)
                    asset_audio_player = gr.Audio(label="Audio Player", type="filepath", scale=2)


            with gr.Tab("PUBLISH", id="tab_publishing"):
                with gr.Row():
                    pub_prod_id = gr.Dropdown(
                        choices=prod_choices, value=default_prod_id, filterable=True,
                        label="Select Completed Production", scale=3,
                    )
                    pub_load_btn = gr.Button("🔄 Load Project", variant="secondary", scale=1)

                with gr.Row():
                    pub_video = gr.Video(label="Master Preview")
                    pub_thumb = gr.Image(label="Thumbnail / Contact Sheet", type="filepath")

                with gr.Group():
                    gr.Markdown("### Licensing, Provenance & Review Status")
                    with gr.Row(visible=False) as quran_review_row:
                        chk_sacred_text = gr.Checkbox(value=True, label="✅ Verified Uthmani Arabic script & translation subtitles are accurate")
                        chk_recitation = gr.Checkbox(value=True, label="✅ Authentic human recitation is unaltered with complete verse integrity")
                        chk_visuals = gr.Checkbox(value=True, label="✅ Visuals are reverent & contain zero prohibited depictions")
                    with gr.Row(visible=True) as gen_review_row:
                        chk_gen_rights = gr.Checkbox(
                            value=True,
                            label="✅ Source attribution, speculative-concept disclosure (where applicable), and media provenance verified",
                        )
                    pub_notes = gr.Textbox(value="Reviewed and approved for export.", label="Review & Licensing Notes")
                    pub_platforms_chk = gr.CheckboxGroup(
                        choices=EXPORT_PLATFORM_CHOICES,
                        value=["youtube", "youtube_shorts", "instagram_reels", "tiktok"],
                        label="Platform-Specific Exports",
                    )
                    with gr.Row():
                        approve_export_btn = gr.Button("1. ✅ Approve & Export Selected Formats", variant="primary")
                        publish_btn = gr.Button("2. 🌐 Prepare Distribution Package", variant="secondary")

                pub_out_html = gr.HTML()
                pub_files_out = gr.File(label="Download Exported Masters & Captions", file_count="multiple")

            with gr.Tab("SETTINGS", id="tab_settings"):
                with gr.Group():
                    gr.Markdown("### User Creative Preferences")
                    with gr.Row():
                        user_pref_in = gr.Textbox(
                            lines=2,
                            label="Persistent Creative Preferences (Remembered Across Future Films)",
                            placeholder="e.g., Prefer grounded 50mm natural lighting, restrained acting, and subtle room-tone over dramatic music...",
                            scale=4,
                        )
                        save_pref_btn = gr.Button("✦ Save Creative Preference", variant="primary", scale=1)
                    pref_status_html = gr.HTML()

                with gr.Accordion("🔧 Advanced Configuration & Model Routing", open=False):
                    models_df = gr.Dataframe(
                        headers=["Studio Role", "Active Model ID", "Region", "Capabilities", "Max Clip (s)"],
                        label="Configured Model Routing (.env)",
                        interactive=False,
                    )
                    settings_code = gr.Code(label="Environment Configuration (Secrets Masked)", language="json")

                with gr.Accordion("🛡️ Restricted Developer Administration", open=False):
                    with gr.Row():
                        settings_btn = gr.Button("↻ Refresh System Health", variant="secondary")
                        verify_models_btn = gr.Button("⚡ Verify Live Vertex AI Endpoints", variant="secondary")
                        backup_btn = gr.Button("🛡️ Create Recovery Snapshot", variant="secondary")
                    backup_banner_html = gr.HTML()
                    settings_cards_html = gr.HTML()


        creation_inputs = [
            mode_in, surah_in, verse_scope_in, ayah_start_in, ayah_end_in,
            reciter_in, arabic_script_in, translations_in, gen_idea_in,
            gen_category_in, gen_style_in, gen_duration_in, gen_audio_in,
            director_mode_in, custom_direction_in, quality_preset_in,
            output_format_in, budget_preset_in, custom_budget_in,
            gen_custom_dur_in, gen_universe_in, gen_source_doc_in, gen_ref_asset_in,
        ]

        # Collapsible Sidebar Navigation Wiring
        nav_dashboard_btn.click(fn=lambda: gr.Tabs(selected="tab_dashboard"), inputs=[], outputs=[main_tabs])
        nav_new_btn.click(fn=lambda: gr.Tabs(selected="tab_new"), inputs=[], outputs=[main_tabs])
        nav_workspace_btn.click(fn=lambda: gr.Tabs(selected="tab_workspace"), inputs=[], outputs=[main_tabs])
        nav_assets_btn.click(fn=lambda: gr.Tabs(selected="tab_assets"), inputs=[], outputs=[main_tabs])
        nav_publishing_btn.click(fn=lambda: gr.Tabs(selected="tab_publishing"), inputs=[], outputs=[main_tabs])
        nav_settings_btn.click(fn=lambda: gr.Tabs(selected="tab_settings"), inputs=[], outputs=[main_tabs])

        # Featured Cinema Showcase & Quick Actions Wiring
        dash_featured_dropdown.change(
            fn=handle_featured_preview, inputs=[dash_featured_dropdown], outputs=[dash_featured_video, dash_featured_sheet],
        )
        refresh_btn.click(fn=load_overview, inputs=[], outputs=[overview_cards_html, history_table])
        qa_new_quran_btn.click(
            fn=lambda: (gr.Tabs(selected="tab_new"), "quran", gr.update(visible=True), gr.update(visible=False), gr.update(visible=True), render_step_banner_html("quran")),
            inputs=[], outputs=[main_tabs, mode_in, quran_group, general_group, adv_quran_row, step_banner_box],
        )
        qa_new_general_btn.click(
            fn=handle_home_start_create,
            inputs=[home_prompt_in, home_ref_in, home_auth_chk],
            outputs=[
                main_tabs,
                home_launch_banner,
                dash_featured_video,
                dash_featured_sheet,
                dash_featured_dropdown,
                mode_in,
                gen_idea_in,
                quran_group,
                general_group,
                adv_quran_row,
                step_banner_box,
                ws_prod_id,
            ],
        )
        home_continue_btn.click(
            fn=handle_home_continue_unfinished,
            inputs=[home_unfinished_dropdown],
            outputs=[main_tabs, ws_prod_id],
        )
        qa_open_ws_btn.click(fn=lambda: gr.Tabs(selected="tab_workspace"), inputs=[], outputs=[main_tabs])
        qa_open_pub_btn.click(fn=lambda: gr.Tabs(selected="tab_publishing"), inputs=[], outputs=[main_tabs])

        preset_outputs = [mode_in, quran_group, general_group, surah_in, verse_scope_in, ayah_range_row, ayah_start_in, ayah_end_in, budget_preset_in]
        for p_btn, p_key in [(preset_ikhlas_btn, "ikhlas"), (preset_fatihah_btn, "fatihah"), (preset_baqarah_btn, "baqarah_signs"), (preset_rahman_btn, "rahman")]:
            p_btn.click(fn=lambda k=p_key: apply_quick_preset(k), inputs=[], outputs=preset_outputs).then(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])

        for g_btn, g_key in [(preset_odyssey_btn, "odyssey"), (preset_bmw_btn, "bmw"), (preset_uniform_btn, "uniform"), (preset_nature_btn, "scifi")]:
            g_btn.click(fn=lambda k=g_key: apply_general_inspiration(k), inputs=[], outputs=[gen_idea_in, gen_duration_in, gen_custom_dur_in, budget_preset_in]).then(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])

        mode_in.change(fn=on_mode_change, inputs=[mode_in], outputs=[quran_group, general_group, adv_quran_row, step_banner_box]).then(
            fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box]
        )
        gen_duration_in.change(fn=on_duration_preset_change, inputs=[gen_duration_in], outputs=[gen_custom_dur_in]).then(
            fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box]
        )
        gen_custom_dur_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        surah_in.change(fn=on_surah_change, inputs=[surah_in], outputs=[ayah_start_in, ayah_end_in]).then(
            fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box]
        )
        verse_scope_in.change(fn=on_verse_scope_change, inputs=[verse_scope_in], outputs=[ayah_range_row]).then(
            fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box]
        )
        ayah_start_in.change(
            fn=on_ayah_start_change, inputs=[surah_in, ayah_start_in, ayah_end_in], outputs=[ayah_end_in]
        ).then(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        ayah_end_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        reciter_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        arabic_script_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        translations_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        gen_duration_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        director_mode_in.change(fn=on_director_mode_change, inputs=[director_mode_in], outputs=[custom_direction_in])
        quality_preset_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        output_format_in.change(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        budget_preset_in.change(fn=on_budget_preset_change, inputs=[budget_preset_in], outputs=[custom_budget_in]).then(
            fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box]
        )
        custom_budget_in.release(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])

        preview_plan_btn.click(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        prepare_pkg_btn.click(
            fn=handle_prepare_package, inputs=creation_inputs,
            outputs=[launch_status_box, ws_prod_id, pub_prod_id, gen_universe_in],
        )
        launch_full_btn.click(
            fn=handle_launch_full,
            inputs=creation_inputs + [adv_env_audio_chk, confirm_paid_chk, bg_exec_chk],
            outputs=[launch_status_box, ws_prod_id, pub_prod_id, gen_universe_in],
        )

        ws_outputs = [ws_status_cards, ws_world_reasoning_html, ws_video, ws_contact_sheet, ws_audio, regen_shot_dropdown, ws_action_banner]
        ws_prod_id.change(fn=inspect_workspace, inputs=[ws_prod_id], outputs=ws_outputs).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        ws_load_btn.click(fn=inspect_workspace, inputs=[ws_prod_id], outputs=ws_outputs).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        ws_live_poll_chk.change(fn=lambda on: gr.Timer(active=bool(on)), inputs=[ws_live_poll_chk], outputs=[ws_live_timer])
        ws_live_timer.tick(fn=inspect_workspace, inputs=[ws_prod_id], outputs=ws_outputs)
        regen_shot_dropdown.change(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        ws_pause_btn.click(fn=handle_pause, inputs=[ws_prod_id], outputs=[ws_status_cards, ws_action_banner])
        ws_cancel_btn.click(fn=handle_cancel, inputs=[ws_prod_id], outputs=[ws_status_cards, ws_action_banner])
        ws_resume_btn.click(fn=handle_resume, inputs=[ws_prod_id], outputs=ws_outputs).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        ws_render_btn.click(fn=handle_render, inputs=[ws_prod_id], outputs=ws_outputs).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        regen_btn.click(
            fn=handle_regen_shot, inputs=[ws_prod_id, regen_shot_dropdown, regen_prompt_in], outputs=ws_outputs,
        ).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        director_revise_btn.click(
            fn=handle_director_revision, inputs=[ws_prod_id, director_revision_in], outputs=ws_outputs,
        ).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        director_lock_btn.click(
            fn=handle_toggle_lock, inputs=[ws_prod_id, regen_shot_dropdown], outputs=ws_outputs,
        ).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        director_undo_btn.click(
            fn=handle_undo_revision, inputs=[ws_prod_id], outputs=ws_outputs,
        ).then(
            fn=inspect_selected_shot, inputs=[ws_prod_id, regen_shot_dropdown], outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        director_compare_btn.click(fn=handle_compare_versions, inputs=[ws_prod_id], outputs=[ws_action_banner])
        director_feedback_btn.click(fn=handle_director_feedback, inputs=[ws_prod_id, director_revision_in], outputs=ws_outputs)

        asset_outputs = [
            library_worlds_html,
            asset_cards_html,
            asset_img_gallery,
            asset_vid_dropdown,
            asset_vid_player,
            asset_audio_dropdown,
            asset_audio_player,
        ]
        asset_search_btn.click(
            fn=handle_search_assets,
            inputs=[asset_q, asset_type_in, asset_app_chk],
            outputs=asset_outputs,
        )
        asset_vid_dropdown.change(fn=lambda p: p, inputs=[asset_vid_dropdown], outputs=[asset_vid_player])
        asset_audio_dropdown.change(fn=lambda p: p, inputs=[asset_audio_dropdown], outputs=[asset_audio_player])

        pub_outputs = [pub_video, pub_thumb, pub_out_html, quran_review_row, gen_review_row]
        pub_prod_id.change(fn=inspect_publishing, inputs=[pub_prod_id], outputs=pub_outputs)
        pub_load_btn.click(fn=inspect_publishing, inputs=[pub_prod_id], outputs=pub_outputs)
        approve_export_btn.click(
            fn=handle_approve_and_export,
            inputs=[pub_prod_id, chk_sacred_text, chk_recitation, chk_visuals, chk_gen_rights, pub_notes, pub_platforms_chk],
            outputs=[pub_out_html, pub_files_out],
        )
        publish_btn.click(fn=handle_publish, inputs=[pub_prod_id], outputs=[pub_out_html])

        save_pref_btn.click(fn=handle_save_user_preference, inputs=[user_pref_in], outputs=[pref_status_html])
        settings_btn.click(
            fn=lambda: load_settings_summary(False),
            inputs=[],
            outputs=[settings_cards_html, models_df, settings_code],
        )
        verify_models_btn.click(
            fn=lambda: load_settings_summary(True),
            inputs=[],
            outputs=[settings_cards_html, models_df, settings_code],
        )
        backup_btn.click(
            fn=handle_create_backup,
            inputs=[],
            outputs=[backup_banner_html],
        )

        demo.load(fn=load_overview, inputs=[], outputs=[overview_cards_html, history_table])
        demo.load(fn=handle_preview_plan, inputs=creation_inputs, outputs=[plan_preview_box])
        demo.load(fn=inspect_workspace, inputs=[ws_prod_id], outputs=ws_outputs).then(
            fn=inspect_selected_shot,
            inputs=[ws_prod_id, regen_shot_dropdown],
            outputs=[ws_shot_inspector_html, ws_shot_video],
        )
        demo.load(fn=handle_search_assets, inputs=[asset_q, asset_type_in, asset_app_chk], outputs=asset_outputs)
        demo.load(fn=inspect_publishing, inputs=[pub_prod_id], outputs=pub_outputs)
        demo.load(
            fn=lambda: load_settings_summary(False),
            inputs=[],
            outputs=[settings_cards_html, models_df, settings_code],
        )


    return demo


def launch_dashboard(
    settings: Settings | None = None,
    host: str | None = None,
    port: int | None = None,
) -> None:
    cfg = settings or get_settings()
    app = build_dashboard_app(cfg)
    app.launch(
        server_name=host or cfg.HOST,
        server_port=int(port or cfg.PORT),
        share=bool(cfg.ENABLE_PUBLIC_ACCESS),
        allowed_paths=[
            str(WORKSPACE_ROOT),
            str(WORKSPACE_ROOT.parent),
            str(cfg.output_dir),
            str(cfg.data_dir),
            str(cfg.asset_dir),
        ],
    )



