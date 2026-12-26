"""User-friendly registries, presets, validation helpers, and HTML card renderers for Ayah Studio."""

from __future__ import annotations

import html
import shutil
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.knowledge.recitation import RECITER_CATALOG
from ayah.knowledge.translation import EDITION_METADATA
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import AssetRepository, ProductionRepository
from ayah.pipeline import ProductionOrchestrator

STUDIO_CSS = """
:root {
    --studio-bg: #0b0f19;
    --studio-card: #111827;
    --studio-border: #26324d;
    --studio-gold: #e5a93c;
    --studio-emerald: #10b981;
}
.gradio-container {
    max-width: 1440px !important;
    margin: 0 auto !important;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
}
.studio-hero {
    background: linear-gradient(135deg, #0f172a 0%, #172554 55%, #1e1b4b 100%);
    border: 1px solid rgba(229, 169, 60, 0.35);
    border-radius: 16px;
    padding: 20px 26px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
}
.studio-hero h1 { margin: 0; font-size: 1.6rem; font-weight: 700; color: #ffffff; }
.studio-hero p { margin: 5px 0 0 0; color: #cbd5e1; font-size: 0.94rem; }
.studio-badge-gold {
    background: rgba(229, 169, 60, 0.18);
    color: #fcd34d;
    border: 1px solid rgba(229, 169, 60, 0.45);
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.studio-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
    margin: 10px 0 16px 0;
}
.studio-kpi-card {
    background: #111827;
    border: 1px solid #26324d;
    border-radius: 14px;
    padding: 15px 18px;
}
.studio-kpi-label { color: #9ca3af; font-size: 0.76rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; }
.studio-kpi-value { color: #f9fafb; font-size: 1.5rem; font-weight: 700; margin-top: 5px; }
.studio-kpi-sub { color: #94a3b8; font-size: 0.81rem; margin-top: 4px; }
.studio-step-bar {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 10px;
    margin: 6px 0 16px 0;
}
.studio-step-item {
    background: #111827;
    border: 1px solid #26324d;
    border-radius: 12px;
    padding: 11px 13px;
    display: flex;
    align-items: center;
    gap: 10px;
}
.studio-step-item.active { border-color: #e5a93c; background: rgba(229, 169, 60, 0.1); }
.studio-step-num {
    width: 25px;
    height: 25px;
    border-radius: 50%;
    background: rgba(229, 169, 60, 0.22);
    color: #fcd34d;
    font-weight: 700;
    font-size: 0.8rem;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.studio-card {
    background: #111827;
    border: 1px solid #26324d;
    border-radius: 14px;
    padding: 16px 20px;
    margin-bottom: 12px;
}
.studio-card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
    padding-bottom: 8px;
    border-bottom: 1px solid #1e293b;
}
.studio-card-title { font-size: 1.05rem; font-weight: 700; color: #f8fafc; margin: 0; }
.studio-status-pill {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
}
.pill-completed, .pill-approved, .pill-ok { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); }
.pill-generating, .pill-planning, .pill-rendering { background: rgba(59, 130, 246, 0.18); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.45); }
.pill-review, .pill-paused { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.45); }
.pill-failed, .pill-rejected { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.45); }
.studio-pipeline-track { display: grid; grid-template-columns: repeat(7, 1fr); gap: 8px; margin: 12px 0; }
.studio-pipeline-node { padding: 9px 6px; border-radius: 10px; text-align: center; font-size: 0.76rem; font-weight: 600; background: #0f172a; border: 1px solid #1e293b; color: #64748b; }
.studio-pipeline-node.done { background: rgba(16, 185, 129, 0.12); border-color: rgba(16, 185, 129, 0.45); color: #34d399; }
.studio-pipeline-node.current { background: rgba(229, 169, 60, 0.18); border-color: #e5a93c; color: #fde68a; }
.studio-shot-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 10px; margin-top: 10px; }
.studio-shot-card { background: #0f172a; border: 1px solid #1e293b; border-radius: 12px; padding: 12px 14px; }
"""

PRODUCTION_TYPE_CHOICES: list[tuple[str, str]] = [
    ("🕌 Sacred Quranic Tadabbur Film (Authentic Recitation & Verified Verses)", "quran"),
    ("🎬 General Cinematic Film (Documentary, Nature, Heritage & Conceptual)", "general"),
]

VERSE_SCOPE_CHOICES: list[tuple[str, str]] = [
    ("Complete Surah (All Verses from Beginning to End)", "complete"),
    ("Selected Ayah Range (Choose Starting & Ending Verse)", "range"),
]

ARABIC_SCRIPT_CHOICES: list[tuple[str, str]] = [
    ("Display Verified Uthmani Arabic Script & Verse Markers (Recommended)", "ar_on"),
    ("Translations Only (Hide Arabic Script Line)", "ar_off"),
]

TRANSLATION_LANGUAGE_CHOICES: list[tuple[str, str]] = [
    (f"English — {EDITION_METADATA['en.sahih']['name']}", "en"),
    (f"Bengali — {EDITION_METADATA['bn.bengali']['name']} (বাংলা অনুবাদ)", "bn"),
]

GENERAL_CATEGORY_CHOICES: list[tuple[str, str]] = [
    ("🌿 Nature & Creation Wonder", "Nature & Creation Wonder"),
    ("📽️ Documentary & Educational Film", "Documentary & Educational Film"),
    ("🏛️ Historical & Architectural Heritage", "Historical & Architectural Heritage"),
    ("🌌 Conceptual & Philosophical Visual Essay", "Conceptual & Philosophical Visual Essay"),
    ("🌧️ Atmospheric & Contemplative Cinema", "Atmospheric & Contemplative Cinema"),
]

GENERAL_STYLE_CHOICES: list[tuple[str, str]] = [
    ("Photorealistic IMAX Nature Cinematography", "Photorealistic IMAX Nature Cinematography"),
    ("Golden Hour Anamorphic Documentary", "Golden Hour Anamorphic Documentary"),
    ("Ethereal Atmospheric & Macro Botanical Detail", "Ethereal Atmospheric & Macro Botanical Detail"),
    ("Dramatic Chiaroscuro Natural Light", "Dramatic Chiaroscuro Natural Light"),
    ("Sweeping Aerial Expedition Vista", "Sweeping Aerial Expedition Vista"),
]

GENERAL_DURATION_CHOICES: list[tuple[str, float]] = [
    ("Automatic AI Director Pacing (16 Seconds · 2 Shots)", 16.0),
    ("8 Seconds — Single Shot Cinema (1 Shot)", 8.0),
    ("16 Seconds — Two-Shot Sequence (2 Shots)", 16.0),
    ("24 Seconds — Three-Shot Short Film (3 Shots)", 24.0),
    ("32 Seconds — Four-Shot Narrative (4 Shots)", 32.0),
    ("48 Seconds — Extended Six-Shot Film (6 Shots)", 48.0),
]

GENERAL_AUDIO_CHOICES: list[tuple[str, str]] = [
    ("Natural Ambient Soundscape (Warm Harmonic Bed · -16 LUFS)", "ambient"),
    ("Silent Master Track (Video Only)", "silent"),
]

DIRECTOR_MODE_CHOICES: list[tuple[str, str]] = [
    ("✨ Automatic AI Director (Recommended — Autonomous Visual & Emotional Arc)", "auto"),
    ("🎨 Guided Creative Direction (Add Custom Visual Motifs & Camera Notes)", "guided"),
]

QUALITY_PRESET_CHOICES: list[tuple[str, str]] = [
    ("⚡ Automatic (Recommended — Standard Cinema + Multimodal QA)", "auto"),
    ("💎 Maximum Masterpiece (Reference Keyframes + Full Multimodal QA + Up to 3 Retries)", "maximum"),
    ("🎬 Standard Cinema (Veo 3.1 Native 24fps + Multimodal QA)", "standard"),
    ("🚀 Fast Draft Preview (Rapid Iteration Mode)", "draft"),
]

BUDGET_PRESET_CHOICES: list[tuple[str, str]] = [
    ("$15 — Short Surah or Single Sequence", "15"),
    ("$25 — Standard Studio Production (Default)", "25"),
    ("$50 — Full Multi-Shot Surah (e.g., Al-Fatihah)", "50"),
    ("$100 — Extended Multi-Scene Production", "100"),
    ("Custom Validated Budget Cap", "custom"),
]

OUTPUT_FORMAT_CHOICES: list[tuple[str, str]] = [
    ("📺 1080p Full HD Widescreen (16:9 — YouTube, TV & Landscape)", "16:9_master"),
    ("📱 1080p Vertical Cinema (9:16 — YouTube Shorts, Reels & TikTok)", "9:16_master"),
    ("🌐 Multi-Platform Master Bundle (16:9 + 9:16 + 1:1 Auto-Export)", "multi_bundle"),
]

EXPORT_PLATFORM_CHOICES: list[tuple[str, str]] = [
    ("YouTube Long-Form 1080p (16:9 Landscape)", "youtube"),
    ("YouTube Shorts 1080×1920 (9:16 Vertical)", "youtube_shorts"),
    ("Instagram Reels 1080×1920 (9:16 Vertical)", "instagram_reels"),
    ("TikTok Vertical 1080×1920 (9:16 Vertical)", "tiktok"),
    ("Facebook Video 1080p (16:9 Landscape)", "facebook"),
    ("Facebook Reels 1080×1920 (9:16 Vertical)", "facebook_reels"),
    ("Archival Square 1080×1080 (1:1 Square)", "square"),
]


def get_surah_dropdown_choices(orchestrator: ProductionOrchestrator) -> list[tuple[str, int]]:
    """Returns searchable (display_label, surah_number) choices for all 114 Surahs."""
    surahs = orchestrator.quran.list_all_surahs()
    return [(s["display_label"], int(s["surah_number"])) for s in surahs]


def get_ayah_dropdown_choices(
    orchestrator: ProductionOrchestrator,
    surah_number: int,
    min_ayah: int = 1,
) -> tuple[list[tuple[str, int]], int]:
    """Returns valid Ayah choices bounded to the selected Surah's exact verse count."""
    meta = orchestrator.quran.get_surah_metadata(int(surah_number or 1))
    total = int(meta["ayah_count"])
    start_from = max(1, min(int(min_ayah or 1), total))
    choices = [(f"Ayah {n} (of {total})", n) for n in range(start_from, total + 1)]
    return choices, total


def get_reciter_dropdown_choices() -> list[tuple[str, str]]:
    """Returns human-readable (display_label, reciter_id) pairs."""
    return [(meta["display_label"], rid) for rid, meta in RECITER_CATALOG.items()]


def get_production_selector_choices(
    settings: Settings | None = None,
    only_with_video: bool = False,
) -> list[tuple[str, str]]:
    """Returns human-readable (label, production_id) choices from MySQL."""
    cfg = settings or get_settings()
    choices: list[tuple[str, str]] = []
    try:
        with session_scope(cfg) as session:
            runs = ProductionRepository(session).list_productions(limit=50)
            for r in runs:
                if only_with_video and (not r.final_video_path or not Path(r.final_video_path).exists()):
                    continue
                icon = "🕌" if r.production_mode == "quran" else "🎬"
                state_tag = r.state.upper().replace("_", " ")
                dur_str = f"{r.total_duration_seconds:.1f}s" if r.total_duration_seconds else "Plan"
                cost_val = r.actual_cost_usd if r.actual_cost_usd > 0 else r.estimated_cost_usd
                label = f"{icon} {r.title} · [{state_tag}] · {dur_str} · ${cost_val:.2f}"
                choices.append((label, r.id))
    except Exception:
        pass
    return choices


def _state_pill_class(state: str) -> str:
    s = (state or "").lower()
    if s in ("completed", "approved", "verified", "ok"):
        return "pill-completed"
    if s in ("generating", "planning", "validating", "editing", "rendering"):
        return "pill-generating"
    if s in ("awaiting_review", "paused", "pending_human_review", "pending"):
        return "pill-review"
    return "pill-failed"


def render_hero_banner_html() -> str:
    return """
    <div class="studio-hero">
      <div>
        <h1>Ayah Studio — Autonomous Cinematic Production Studio</h1>
        <p>Create reverent Quranic Tadabbur films with verified Uthmani script &amp; authentic recitations, or general cinematic films powered by Vertex AI.</p>
      </div>
      <div class="studio-badge-gold">Vertex AI · Veo 3.1 · 24fps Cinema</div>
    </div>
    """


def render_step_banner_html() -> str:
    steps = [
        ("1", "Production Type", "Quran Tadabbur or General Film"),
        ("2", "Configure Content", "Surah, Verses & Reciter or Concept"),
        ("3", "Creative Direction", "AI Director, Style & Quality"),
        ("4", "Review Budget", "Duration, Shots & Cost Estimate"),
        ("5", "Launch Production", "Preview, Package or Full Render"),
    ]
    cards = "".join(
        f'<div class="studio-step-item active"><div class="studio-step-num">{num}</div>'
        f'<div><div style="font-weight:700;font-size:0.86rem;color:#f8fafc;">{title}</div>'
        f'<div style="font-size:0.75rem;color:#94a3b8;">{sub}</div></div></div>'
        for num, title, sub in steps
    )
    return f'<div class="studio-step-bar">{cards}</div>'


def render_status_banner_html(
    title: str,
    message: str,
    kind: str = "info",
    highlights: list[tuple[str, str]] | None = None,
) -> str:
    palette = {
        "success": ("#10b981", "rgba(16, 185, 129, 0.12)", "✅"),
        "warning": ("#f59e0b", "rgba(245, 158, 11, 0.12)", "⚠️"),
        "error": ("#ef4444", "rgba(239, 68, 68, 0.14)", "⛔"),
        "info": ("#e5a93c", "rgba(229, 169, 60, 0.12)", "🎬"),
    }
    border_c, bg_c, icon = palette.get(kind, palette["info"])
    chips_html = ""
    if highlights:
        chips = "".join(
            f'<div style="background:#0f172a;border:1px solid #26324d;border-radius:8px;padding:8px 12px;">'
            f'<div style="font-size:0.72rem;color:#94a3b8;text-transform:uppercase;">{html.escape(str(k))}</div>'
            f'<div style="font-size:0.92rem;font-weight:700;color:#f8fafc;margin-top:2px;">{html.escape(str(v))}</div></div>'
            for k, v in highlights
        )
        chips_html = f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-top:12px;">{chips}</div>'
    return (
        f'<div style="background:{bg_c};border:1px solid {border_c};border-radius:14px;padding:16px 20px;margin:10px 0;">'
        f'<div style="font-size:1.02rem;font-weight:700;color:#f8fafc;">{icon} {html.escape(title)}</div>'
        f'<div style="font-size:0.9rem;color:#e2e8f0;margin-top:6px;line-height:1.5;">{html.escape(message)}</div>'
        f"{chips_html}</div>"
    )


def render_dashboard_overview_html(
    runs: list[Any],
    daily_spend: float,
    max_daily: float,
    max_prod: float,
    asset_count: int,
    db_ok: bool,
    gcs_ok: bool,
) -> str:
    completed_cnt = sum(1 for r in runs if r.state == "completed")
    active_cnt = sum(1 for r in runs if r.state in ("generating", "planning", "rendering", "editing"))
    remaining_daily = max(0.0, max_daily - daily_spend)
    infra_label = "All Systems Operational" if (db_ok and gcs_ok) else "Check Settings"

    kpis = f"""
    <div class="studio-kpi-grid">
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Completed Master Films</div>
        <div class="studio-kpi-value">{completed_cnt}</div>
        <div class="studio-kpi-sub">{len(runs)} total productions in studio</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Active Pipeline Jobs</div>
        <div class="studio-kpi-value">{active_cnt}</div>
        <div class="studio-kpi-sub">Autonomous checkpoint recovery enabled</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Daily Studio Budget</div>
        <div class="studio-kpi-value">${remaining_daily:.2f} <span style="font-size:0.85rem;color:#94a3b8;font-weight:500;">available</span></div>
        <div class="studio-kpi-sub">Spent today: ${daily_spend:.2f} / ${max_daily:.2f} (Max per film: ${max_prod:.2f})</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Reusable Asset Library</div>
        <div class="studio-kpi-value">{asset_count}</div>
        <div class="studio-kpi-sub">Approved Veo 3.1 clips &amp; keyframes</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Studio Infrastructure</div>
        <div class="studio-kpi-value" style="font-size:1.15rem;color:{'#34d399' if (db_ok and gcs_ok) else '#fbbf24'};">{infra_label}</div>
        <div class="studio-kpi-sub">MySQL 8 · Cloud Storage · Vertex AI</div>
      </div>
    </div>
    """

    cards_list: list[str] = []
    for r in runs[:8]:
        pill_cls = _state_pill_class(r.state)
        mode_badge = "🕌 QURAN TADABBUR" if r.production_mode == "quran" else "🎬 GENERAL CINEMA"
        q_str = f"{r.quality_score * 100:.1f}%" if r.quality_score else "Pending QA"
        cost_val = r.actual_cost_usd if r.actual_cost_usd > 0 else r.estimated_cost_usd
        dur_str = f"{r.total_duration_seconds:.1f}s" if r.total_duration_seconds else "Planned"
        cards_list.append(
            f'<div class="studio-shot-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">'
            f'<span style="font-size:0.72rem;color:#fcd34d;font-weight:700;">{mode_badge}</span>'
            f'<span class="studio-status-pill {pill_cls}">{html.escape(r.state.replace("_", " "))}</span></div>'
            f'<div style="font-weight:700;font-size:0.96rem;color:#f8fafc;margin-top:8px;">{html.escape(r.title)}</div>'
            f'<div style="display:flex;justify-content:space-between;font-size:0.82rem;color:#94a3b8;margin-top:10px;">'
            f"<span>⏱️ {dur_str}</span><span>⭐ QA: {q_str}</span><span>💳 ${cost_val:.2f}</span></div></div>"
        )
    recent_grid = (
        f'<div class="studio-card"><div class="studio-card-header"><h3 class="studio-card-title">Recent Studio Productions</h3></div>'
        f'<div class="studio-shot-grid">{"".join(cards_list)}</div></div>'
        if cards_list
        else ""
    )
    return kpis + recent_grid


def render_plan_preview_html(plan: dict[str, Any]) -> str:
    if not plan.get("valid"):
        return render_status_banner_html(
            "Invalid Production Configuration",
            str(plan.get("error", "Please check your selections.")),
            kind="error",
        )
    est = plan.get("estimate", {})
    within_budget = bool(est.get("within_production_budget") and est.get("within_daily_budget"))
    budget_pill = (
        '<span class="studio-status-pill pill-completed">Within Budget Limit</span>'
        if within_budget
        else '<span class="studio-status-pill pill-review">Installment Plan Recommended</span>'
    )
    models = plan.get("models_selected", {})
    sub_str = (
        ", ".join(
            {"ar": "Verified Uthmani Arabic", "en": "English (Saheeh International)", "bn": "Bengali (Muhiuddin Khan)"}.get(x, x)
            for x in plan.get("subtitle_languages", [])
        )
        if plan.get("mode") == "quran"
        else "None (General Cinema Mode)"
    )
    audio_str = (
        plan.get("reciter_display", "Sheikh Mishary Rashid Alafasy")
        if plan.get("mode") == "quran"
        else f"Ambient Mode: {plan.get('audio_mode', 'ambient').title()}"
    )
    alt_banner = ""
    if not within_budget and est.get("feasible_alternative_plan"):
        alt_banner = (
            f'<div style="background:rgba(245,158,11,0.14);border:1px solid #f59e0b;border-radius:10px;padding:12px 15px;margin-top:12px;color:#fde68a;font-size:0.86rem;">'
            f"<strong>Adaptive Budget Guard:</strong> {html.escape(str(est['feasible_alternative_plan']))}"
            f"<br/><em>Tip: Click <strong>Prepare Production Package Without Paid Generation</strong> below, or select a shorter Ayah range / higher budget preset.</em></div>"
        )

    sp_html = ""
    sp_prev = plan.get("spiritual_preview")
    if sp_prev and isinstance(sp_prev, dict):
        scholars = ", ".join(sp_prev.get("attributed_scholars", [])[:5]) or "Al-Sulami (Haqa'iq al-Tafsir)"
        concepts = ", ".join(sp_prev.get("spiritual_concepts", [])[:6])
        cov_note = str(sp_prev.get("coverage_note", ""))
        passages = sp_prev.get("retrieved_passages", [])
        top_p = passages[0] if passages else None
        p_snip = (
            f"<strong>Haqa'iq al-Tafsir ({html.escape(str(top_p.get('page_range', '')))} · Ayah {top_p.get('ayah_number')}):</strong> "
            f"{html.escape(str(top_p.get('batin_insight', ''))[:280])}"
            if top_p
            else ""
        )
        sp_html = (
            f'<div style="background:rgba(229,169,60,0.08);border:1px solid rgba(229,169,60,0.35);border-radius:10px;padding:12px 15px;margin-top:12px;font-size:0.83rem;color:#e2e8f0;">'
            f'<div style="color:#fcd34d;font-weight:700;text-transform:uppercase;font-size:0.74rem;">📖 Automatic Spiritual Intelligence &amp; Source Attribution (Zahir · Batin · Isharah)</div>'
            f'<div style="margin-top:5px;"><strong>Spiritual Concepts:</strong> {html.escape(concepts)} &nbsp;|&nbsp; <strong>Cited Masters:</strong> {html.escape(scholars)}</div>'
            f'<div style="margin-top:4px;color:#cbd5e1;"><strong>Source Coverage:</strong> {html.escape(cov_note)}</div>'
            f'<div style="margin-top:5px;color:#94a3b8;">{p_snip}</div></div>'
        )

    return f"""
    <div class="studio-card" style="border-color:#e5a93c;">
      <div class="studio-card-header">
        <div>
          <span style="font-size:0.75rem;color:#fcd34d;font-weight:700;text-transform:uppercase;">Pre-Launch Production Review &amp; Cost Estimate</span>
          <h3 class="studio-card-title" style="margin-top:3px;">{html.escape(str(plan.get('title', '')))}</h3>
        </div>
        {budget_pill}
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;">
        <div class="studio-shot-card">
          <div class="studio-kpi-label">Selected Content</div>
          <div style="font-weight:700;color:#f8fafc;margin-top:4px;font-size:0.92rem;">{html.escape(str(plan.get('content_summary', '')))}</div>
          <div class="studio-kpi-sub" style="margin-top:4px;">🎙️ {html.escape(str(audio_str))}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">Duration &amp; Shot Plan</div>
          <div style="font-weight:700;color:#f8fafc;margin-top:4px;font-size:1.15rem;">{plan.get('duration_seconds', 0):.1f}s · {plan.get('planned_shot_count', 1)} Shots</div>
          <div class="studio-kpi-sub">{html.escape(str(plan.get('duration_source', '')))}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">Output &amp; Subtitles</div>
          <div style="font-weight:700;color:#f8fafc;margin-top:4px;font-size:0.92rem;">{html.escape(str(plan.get('resolution', '')))} ({html.escape(str(plan.get('target_aspect_ratio', '16:9')))})</div>
          <div class="studio-kpi-sub">📝 {html.escape(sub_str)}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">Estimated Total Cost (incl. 20% Reserve)</div>
          <div style="font-weight:700;color:#34d399;margin-top:4px;font-size:1.25rem;">${float(est.get('total_reserved_cost_usd', 0.0)):.2f} <span style="font-size:0.82rem;color:#94a3b8;">/ ${float(est.get('max_production_budget_usd', 25.0)):.2f} cap</span></div>
          <div class="studio-kpi-sub">Video: ${float(est.get('video_generation_cost_usd', 0.0)):.2f} · Keyframes: ${float(est.get('reference_image_cost_usd', 0.0)):.2f} · Director/QA: ${float(est.get('director_text_cost_usd', 0.0)) + float(est.get('vision_review_cost_usd', 0.0)):.2f}</div>
        </div>
      </div>
      <div style="margin-top:10px;font-size:0.8rem;color:#94a3b8;display:flex;flex-wrap:wrap;gap:14px;">
        <span>🧠 <strong>AI Director:</strong> {html.escape(str(models.get('director', '')))}</span>
        <span>🎥 <strong>Video Engine:</strong> {html.escape(str(models.get('video', '')))}</span>
        <span>🖼️ <strong>Keyframes:</strong> {html.escape(str(models.get('reference_image', '')))}</span>
        <span>👁️ <strong>Quality Critic:</strong> {html.escape(str(models.get('quality_critic', '')))}</span>
      </div>
      {sp_html}
      {alt_banner}
    </div>
    """


def render_workspace_status_html(info: dict[str, Any]) -> str:
    if "error" in info and not info.get("production_id"):
        return render_status_banner_html("Workspace Selection", str(info["error"]), kind="warning")

    state = str(info.get("state", "created")).lower()
    pill_cls = _state_pill_class(state)
    stages = [
        ("created", "1. Created"),
        ("validating", "2. Validating"),
        ("planning", "3. AI Director"),
        ("generating", "4. Generating"),
        ("quality_review", "5. Quality QA"),
        ("rendering", "6. Rendering"),
        ("completed", "7. Completed"),
    ]
    stage_order = [s[0] for s in stages]
    mapped_state = "rendering" if state == "editing" else ("quality_review" if state == "awaiting_review" else state)
    cur_idx = stage_order.index(mapped_state) if mapped_state in stage_order else 0

    nodes_html = ""
    for idx, (_, label) in enumerate(stages):
        cls = "done" if (state == "completed" or idx < cur_idx) else ("current" if idx == cur_idx else "")
        nodes_html += f'<div class="studio-pipeline-node {cls}">{label}</div>'

    err_banner = ""
    if info.get("error_message"):
        err_banner = render_status_banner_html(
            "Pipeline Notice / Actionable Guidance",
            str(info["error_message"]),
            kind="warning" if state == "awaiting_review" else "error",
        )

    shots = info.get("shots", [])
    approved_cnt = sum(1 for s in shots if s.get("state") == "approved")
    q_val = f"{float(info['quality_score']) * 100:.1f}%" if info.get("quality_score") else "In Progress"
    actual_c = float(info.get("actual_cost_usd") or 0.0)
    est_c = float(info.get("estimated_cost_usd") or 0.0)

    shot_cards = []
    for s in shots:
        s_pill = _state_pill_class(s.get("state", ""))
        s_score = f"{float(s['quality_score']) * 100:.1f}%" if s.get("quality_score") else "-"
        ayah_lbl = f"Ayah {s['ayah_range']}" if s.get("ayah_range") else "Cinematic Shot"
        sp_concepts = ", ".join(s.get("spiritual_concepts") or [])
        sp_refs = " · ".join(s.get("spiritual_source_references") or [])
        sp_block = ""
        if s.get("batin_insight") or s.get("visual_storytelling_justification") or sp_concepts:
            sp_block = (
                f'<div style="background:rgba(229,169,60,0.07);border-left:2px solid #e5a93c;padding:6px 9px;margin-top:7px;font-size:0.75rem;color:#cbd5e1;">'
                + (f'<div><strong style="color:#fcd34d;">Concepts:</strong> {html.escape(sp_concepts)}</div>' if sp_concepts else "")
                + (f'<div style="margin-top:3px;"><strong>Storytelling:</strong> {html.escape(str(s.get("visual_storytelling_justification", ""))[:150])}</div>' if s.get("visual_storytelling_justification") else "")
                + (f'<div style="margin-top:3px;color:#94a3b8;"><strong>Sources:</strong> {html.escape(sp_refs[:160])}</div>' if sp_refs else "")
                + "</div>"
            )
        rej_html = (
            f'<div style="color:#fbbf24;font-size:0.75rem;margin-top:4px;">Note: {html.escape(str(s["rejection_reason"])[:110])}</div>'
            if s.get("rejection_reason") and s.get("state") != "approved"
            else ""
        )
        shot_cards.append(
            f'<div class="studio-shot-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'<span style="font-weight:700;color:#fcd34d;font-size:0.84rem;">Shot {s["shot_index"]} · {html.escape(ayah_lbl)}</span>'
            f'<span class="studio-status-pill {s_pill}">{html.escape(str(s.get("state", "")))}</span></div>'
            f'<div style="font-size:0.8rem;color:#cbd5e1;margin-top:7px;line-height:1.4;">{html.escape(str(s.get("prompt", "")))}</div>'
            f"{sp_block}"
            f'<div style="display:flex;justify-content:space-between;font-size:0.76rem;color:#94a3b8;margin-top:8px;">'
            f'<span>⏱️ {float(s.get("expected_duration_seconds") or 0):.1f}s</span>'
            f'<span>⭐ QA: {s_score}</span>'
            f'<span>🔄 Retries: {s.get("retry_count", 0)}</span></div>{rej_html}</div>'
        )
    shots_grid_html = (
        f'<div class="studio-shot-grid">{"".join(shot_cards)}</div>'
        if shot_cards
        else '<div style="color:#94a3b8;font-size:0.88rem;">No shot records created yet.</div>'
    )

    return f"""
    <div class="studio-card">
      <div class="studio-card-header">
        <div>
          <span style="font-size:0.75rem;color:#fcd34d;font-weight:700;text-transform:uppercase;">{html.escape(str(info.get('production_mode', 'quran')).upper())} PRODUCTION WORKSPACE</span>
          <h3 class="studio-card-title" style="margin-top:3px;">{html.escape(str(info.get('title', '')))}</h3>
        </div>
        <span class="studio-status-pill {pill_cls}">{html.escape(state.replace('_', ' '))}</span>
      </div>
      <div class="studio-pipeline-track">{nodes_html}</div>
      <div class="studio-kpi-grid" style="margin-bottom:8px;">
        <div class="studio-shot-card"><div class="studio-kpi-label">Master Duration</div><div style="font-size:1.15rem;font-weight:700;color:#f8fafc;margin-top:4px;">{float(info.get('total_duration_seconds') or 0):.2f}s</div><div class="studio-kpi-sub">Stage: {html.escape(str(info.get('current_stage', '')))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">Storyboard Shots</div><div style="font-size:1.15rem;font-weight:700;color:#f8fafc;margin-top:4px;">{approved_cnt} / {len(shots)} Approved</div><div class="studio-kpi-sub">Checkpoint: {html.escape(str(info.get('latest_checkpoint') or 'Initial'))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">Quality Score</div><div style="font-size:1.15rem;font-weight:700;color:#34d399;margin-top:4px;">{q_val}</div><div class="studio-kpi-sub">Review: {html.escape(str(info.get('human_review_status', 'pending')))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">Production Cost</div><div style="font-size:1.15rem;font-weight:700;color:#f8fafc;margin-top:4px;">${actual_c:.2f} <span style="font-size:0.8rem;color:#94a3b8;">actual</span></div><div class="studio-kpi-sub">Estimated: ${est_c:.2f}</div></div>
      </div>
      {err_banner}
      <div style="margin-top:12px;"><strong style="color:#f8fafc;font-size:0.92rem;">Shot-by-Shot Storyboard &amp; Quality Status</strong>{shots_grid_html}</div>
    </div>
    """


def render_publishing_cards_html(
    info: dict[str, Any] | None,
    approval_res: dict[str, Any] | None = None,
    export_res: dict[str, Any] | None = None,
    publish_res: dict[str, Any] | None = None,
) -> str:
    if not info or not info.get("production_id"):
        return render_status_banner_html(
            "Select a Completed Production",
            "Choose a production from the dropdown above to preview the final video, complete the review checklist, and generate platform exports.",
            kind="info",
        )
    rev_status = str(info.get("human_review_status", "pending")).lower()
    pill_cls = _state_pill_class(rev_status)
    cards_html = ""

    if export_res and isinstance(export_res.get("exports"), dict):
        exp_cards = []
        for slug, item in export_res["exports"].items():
            st_pill = _state_pill_class(str(item.get("status", "ready_to_upload")))
            exp_cards.append(
                f'<div class="studio-shot-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="font-weight:700;color:#fcd34d;font-size:0.86rem;">{html.escape(slug.replace("_", " ").upper())}</span>'
                f'<span class="studio-status-pill {st_pill}">{html.escape(str(item.get("aspect_ratio", "")))}</span></div>'
                f'<div style="font-size:0.8rem;color:#e2e8f0;margin-top:6px;">{item.get("width")}×{item.get("height")} · {html.escape(str(item.get("status", "")).replace("_", " "))}</div>'
                f'<div style="font-size:0.75rem;color:#94a3b8;margin-top:6px;word-break:break-all;">📁 {html.escape(str(item.get("video_path", "")))}</div></div>'
            )
        cards_html += (
            f'<div style="margin-top:12px;"><strong style="color:#f8fafc;font-size:0.92rem;">Generated Multi-Platform Export Packages</strong>'
            f'<div class="studio-shot-grid">{"".join(exp_cards)}</div></div>'
        )

    if publish_res and isinstance(publish_res.get("results"), dict):
        pub_cards = []
        for plat, p_item in publish_res["results"].items():
            pub_cards.append(
                f'<div class="studio-shot-card">'
                f'<div style="font-weight:700;color:#34d399;font-size:0.86rem;">🌐 {html.escape(plat.upper())}</div>'
                f'<div style="font-size:0.82rem;color:#e2e8f0;margin-top:5px;">Status: <strong>{html.escape(str(p_item.get("status", "ready_to_upload")))}</strong></div>'
                f'<div style="font-size:0.76rem;color:#94a3b8;margin-top:4px;">{html.escape(str(p_item.get("note") or p_item.get("package_path") or "Package ready for upload"))}</div></div>'
            )
        cards_html += (
            f'<div style="margin-top:12px;"><strong style="color:#f8fafc;font-size:0.92rem;">Platform Distribution Status</strong>'
            f'<div class="studio-shot-grid">{"".join(pub_cards)}</div></div>'
        )

    return f"""
    <div class="studio-card">
      <div class="studio-card-header">
        <div>
          <span style="font-size:0.75rem;color:#fcd34d;font-weight:700;text-transform:uppercase;">Publishing &amp; Multi-Platform Distribution</span>
          <h3 class="studio-card-title" style="margin-top:3px;">{html.escape(str(info.get('title', '')))}</h3>
        </div>
        <span class="studio-status-pill {pill_cls}">Review: {html.escape(rev_status)}</span>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;">
        <div class="studio-shot-card"><div class="studio-kpi-label">Master Duration</div><div style="font-weight:700;color:#f8fafc;margin-top:4px;">{float(info.get('total_duration_seconds') or 0):.2f}s (Full Verse Integrity)</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">Religious Review Gate</div><div style="font-weight:700;color:#34d399;margin-top:4px;">{html.escape(str(info.get('religious_review_status', 'pending')))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">Cloud Master Backup</div><div style="font-size:0.78rem;color:#cbd5e1;margin-top:4px;word-break:break-all;">{html.escape(str(info.get('final_gcs_uri') or 'Local Master Ready'))}</div></div>
      </div>
      {cards_html}
    </div>
    """


def render_settings_cards_html(
    db_h: dict[str, Any],
    gcs_h: dict[str, Any],
    model_specs: list[Any],
    cfg: Settings,
) -> str:
    ffmpeg_ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    db_ok = bool(db_h.get("ok"))
    gcs_ok = bool(gcs_h.get("ok"))

    model_cards = "".join(
        f'<div class="studio-shot-card">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
        f'<span style="font-weight:700;color:#fcd34d;font-size:0.82rem;text-transform:uppercase;">{html.escape(str(s.role).replace("_", " "))}</span>'
        f'<span class="studio-status-pill pill-completed">{html.escape(str(s.configured_location))}</span></div>'
        f'<div style="font-weight:700;font-size:0.95rem;color:#f8fafc;margin-top:6px;">{html.escape(str(s.model_id))}</div>'
        f'<div style="font-size:0.78rem;color:#94a3b8;margin-top:4px;">Modalities: {html.escape(", ".join(s.modalities))}</div></div>'
        for s in model_specs
    )

    return f"""
    <div class="studio-kpi-grid">
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">MySQL 8 Persistence</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if db_ok else '#f87171'};">{'Connected · UTF8MB4' if db_ok else 'Offline'}</div>
        <div class="studio-kpi-sub">{db_h.get('table_count', 0)} authoritative tables active</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Google Cloud Storage</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if gcs_ok else '#f87171'};">{'Connected · Durable Backup' if gcs_ok else 'Offline'}</div>
        <div class="studio-kpi-sub">Bucket: gs://{html.escape(str(cfg.GCS_BUCKET))}/{html.escape(str(cfg.GCS_PREFIX))}</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">FFmpeg &amp; libass Engine</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if ffmpeg_ok else '#f87171'};">{'Verified · 24fps & -16 LUFS' if ffmpeg_ok else 'Missing'}</div>
        <div class="studio-kpi-sub">Deterministic Arabic/English/Bengali shaping</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">Religious Integrity Guard</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:#34d399;">Enforced · Immutable</div>
        <div class="studio-kpi-sub">Zero divine/prophet/angel depiction · Authentic audio</div>
      </div>
    </div>
    <div class="studio-card">
      <div class="studio-card-header"><h3 class="studio-card-title">Active Vertex AI Model Registry (Automatic Routing Enabled)</h3></div>
      <div class="studio-shot-grid">{model_cards}</div>
    </div>
    """


def load_asset_galleries(
    cfg: Settings,
    query: str = "",
    asset_type: str = "all",
    approved_only: bool = True,
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]], str | None, list[tuple[str, str]]]:
    """Returns (cards_html, image_gallery_items, video_dropdown_choices, default_video_path, audio_choices)."""
    atype = None if asset_type == "all" else asset_type
    with session_scope(cfg) as session:
        items = AssetRepository(session).list_assets(
            asset_type=atype,
            approved_only=approved_only,
            search_query=query,
            limit=60,
        )
        cards: list[str] = []
        img_gallery: list[tuple[str, str]] = []
        vid_choices: list[tuple[str, str]] = []
        for a in items:
            p = Path(a.local_cache_path) if a.local_cache_path else None
            exists = bool(p and p.exists())
            pill = "pill-completed" if a.quality_approved else "pill-review"
            q_pct = f"{float(a.quality_score or 0.0) * 100:.0f}%"
            icon = "🎞️ VIDEO CLIP" if a.asset_type == "video_clip" else "🖼️ KEYFRAME IMAGE"
            tags_str = (a.semantic_tags_text or a.generation_prompt or "")[:95]
            cards.append(
                f'<div class="studio-shot-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="font-size:0.74rem;font-weight:700;color:#fcd34d;">{icon}</span>'
                f'<span class="studio-status-pill {pill}">QA {q_pct}</span></div>'
                f'<div style="font-size:0.82rem;color:#f8fafc;font-weight:600;margin-top:6px;">{html.escape(tags_str)}</div>'
                f'<div style="display:flex;justify-content:space-between;font-size:0.75rem;color:#94a3b8;margin-top:8px;">'
                f'<span>📐 {html.escape(str(a.aspect_ratio))}</span>'
                f'<span>⏱️ {float(a.duration_seconds or 0):.1f}s</span>'
                f'<span>♻️ Used {a.usage_count}×</span></div></div>'
            )
            if exists and p is not None:
                if a.asset_type == "image":
                    img_gallery.append((str(p), f"QA {q_pct} · {tags_str[:45]}"))
                elif a.asset_type == "video_clip":
                    vid_choices.append((f"🎞️ QA {q_pct} ({a.duration_seconds:.1f}s) — {tags_str[:65]}", str(p)))

    audio_choices: list[tuple[str, str]] = []
    rec_root = cfg.data_dir / "recitations"
    if rec_root.exists():
        for mp3 in sorted(rec_root.glob("*/*/*.mp3"))[:40]:
            surah_folder = mp3.parent.name
            rec_id = mp3.parent.parent.name
            rec_name = RECITER_CATALOG.get(rec_id, {}).get("name_english", rec_id)
            audio_choices.append((f"🎙️ {rec_name} · {surah_folder} · {mp3.stem}", str(mp3)))

    cards_html = (
        f'<div class="studio-card"><div class="studio-card-header"><h3 class="studio-card-title">Matched Studio Assets ({len(cards)})</h3></div>'
        f'<div class="studio-shot-grid">{"".join(cards[:16])}</div></div>'
        if cards
        else render_status_banner_html("No Matching Assets", "Try broadening your search keyword or unchecking 'Approved Only'.", kind="info")
    )
    default_vid = vid_choices[0][1] if vid_choices else None
    return cards_html, img_gallery, vid_choices, default_vid, audio_choices









