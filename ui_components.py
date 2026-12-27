"""Futuristic Agentic AI Design System, Presets, and Telemetry Renderers for Ayah Studio."""

from __future__ import annotations

import hashlib
import html
import math
import shutil
from pathlib import Path
from typing import Any

from ayah.config import Settings, get_settings
from ayah.knowledge.recitation import RECITER_CATALOG
from ayah.knowledge.translation import EDITION_METADATA
from ayah.persistence.database import session_scope
from ayah.persistence.models import (
    QuranAyahRecord,
    RecitationTimingRecord,
)
from ayah.persistence.repositories import (
    AssetRepository,
    CommercialRepository,
    ProductionRepository,
)
from ayah.pipeline import ProductionOrchestrator

STUDIO_HEAD_HTML = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Amiri:ital,wght@0,400;0,700;1,400&family=JetBrains+Mono:wght@400;500;600;700&family=Noto+Sans+Bengali:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet">
"""

STUDIO_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Amiri:wght@400;700&family=JetBrains+Mono:wght@400;500;600;700&family=Noto+Sans+Bengali:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Space+Grotesk:wght@500;600;700&display=swap');

:root, body, .gradio-container, .dark {
    --studio-bg: #050608;
    --studio-obsidian: #07090e;
    --studio-graphite: #0a0d14;
    --studio-card: #0e131d;
    --studio-card-elevated: #131a28;
    --studio-border: rgba(255, 255, 255, 0.08);
    --studio-border-strong: rgba(212, 168, 83, 0.34);
    --studio-gold: #d4a853;
    --studio-gold-bright: #f3d078;
    --studio-emerald: #10b981;
    --studio-cyan: #38bdf8;
    --studio-amber: #f59e0b;
    --studio-danger: #ef4444;
    --studio-text: #f8fafc;
    --studio-muted: #94a3b8;
    --font-display: 'Space Grotesk', -apple-system, BlinkMacSystemFont, sans-serif;
    --font-sans: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    --font-mono: 'JetBrains Mono', monospace;
    --font-arabic: 'Amiri', serif;
    --font-bengali: 'Noto Sans Bengali', sans-serif;
    --body-background-fill: #050608 !important;
    --body-text-color: #f8fafc !important;
    --body-text-color-subdued: #94a3b8 !important;
    --background-fill-primary: #0a0d14 !important;
    --background-fill-secondary: #0e131d !important;
    --border-color-primary: rgba(255, 255, 255, 0.09) !important;
    --block-background-fill: #0e131d !important;
    --block-label-text-color: #94a3b8 !important;
    --Block-title-text-color: #cbd5e1 !important;
    --input-background-fill: #080b11 !important;
    --table-even-background-fill: #0b0f18 !important;
    --table-odd-background-fill: #0e1420 !important;
}

html, body {
    overflow-x: hidden !important;
    background: #050608 !important;
    color: #f8fafc !important;
}

body, .gradio-container {
    background:
        radial-gradient(ellipse 80% 50% at 15% -5%, rgba(212, 168, 83, 0.09), transparent 55%),
        radial-gradient(ellipse 70% 45% at 88% 4%, rgba(16, 185, 129, 0.07), transparent 50%),
        radial-gradient(ellipse 60% 40% at 50% 100%, rgba(56, 189, 248, 0.05), transparent 55%),
        #050608 !important;
    color: var(--studio-text) !important;
    font-family: var(--font-sans) !important;
    max-width: 100% !important;
    width: 100% !important;
    box-sizing: border-box !important;
    margin: 0 auto !important;
    padding: 10px 14px 24px 14px !important;
}

.prose, .html-container, .markdown-text, .prose * {
    color: inherit;
}
.prose h1, .prose h2, .prose h3, .prose h4 {
    color: #f8fafc !important;
    font-family: var(--font-display) !important;
}
.prose p {
    color: #cbd5e1 !important;
}

footer { display: none !important; }
.gradio-container .contain { max-width: 100% !important; }

/* Remove conventional Gradio boxiness */
.block, .form, .gr-box, .gr-form, .gr-panel {
    background: rgba(14, 19, 29, 0.82) !important;
    border: 1px solid rgba(255, 255, 255, 0.075) !important;
    border-radius: 14px !important;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.04) !important;
}

label span, .block label > span {
    font-family: var(--font-sans) !important;
    font-size: 0.74rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.06em !important;
    text-transform: uppercase !important;
    color: #94a3b8 !important;
}

input, textarea, select, .wrap-inner, .secondary-wrap {
    background: #080b11 !important;
    color: #f8fafc !important;
    border: 1px solid rgba(255, 255, 255, 0.1) !important;
    border-radius: 10px !important;
    font-family: var(--font-sans) !important;
    transition: all 0.18s cubic-bezier(0.16, 1, 0.3, 1) !important;
}

input:focus, textarea:focus, .wrap.focus {
    border-color: rgba(212, 168, 83, 0.6) !important;
    box-shadow: 0 0 0 3px rgba(212, 168, 83, 0.14) !important;
    outline: none !important;
}

/* Precision Studio Buttons */
button.primary {
    background: linear-gradient(135deg, #e5c158 0%, #c8963e 55%, #a87624 100%) !important;
    color: #050608 !important;
    border: 1px solid rgba(255, 232, 163, 0.5) !important;
    border-radius: 11px !important;
    font-family: var(--font-display) !important;
    font-weight: 700 !important;
    letter-spacing: 0.02em !important;
    box-shadow: 0 6px 20px rgba(212, 168, 83, 0.25), inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
    transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
}
button.primary:hover {
    transform: translateY(-1px) !important;
    box-shadow: 0 10px 26px rgba(212, 168, 83, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.45) !important;
    filter: brightness(1.05) !important;
}

button.secondary {
    background: rgba(17, 23, 35, 0.92) !important;
    color: #e2e8f0 !important;
    border: 1px solid rgba(255, 255, 255, 0.11) !important;
    border-radius: 11px !important;
    font-family: var(--font-sans) !important;
    font-weight: 600 !important;
    transition: all 0.18s ease !important;
}
button.secondary:hover {
    background: rgba(24, 33, 50, 0.96) !important;
    border-color: rgba(212, 168, 83, 0.45) !important;
    color: #f8fafc !important;
    transform: translateY(-1px) !important;
}

/* Collapsible Sidebar & Studio Shell */
div:has(> #studio_sidebar_col) {
    display: grid !important;
    grid-template-columns: 250px minmax(0, 1fr) !important;
    gap: 14px !important;
    align-items: start !important;
    width: 100% !important;
    max-width: 100% !important;
}
div:has(> #studio_sidebar_col) > * {
    min-width: 0 !important;
}
div:has(> #studio_sidebar_col) > #studio_top_hero {
    grid-column: 1 / -1 !important;
    margin-bottom: 0 !important;
}
#studio_sidebar_col {
    background: linear-gradient(180deg, rgba(10, 13, 20, 0.96) 0%, rgba(7, 9, 14, 0.98) 100%) !important;
    border: 1px solid rgba(255, 255, 255, 0.085) !important;
    border-radius: 18px !important;
    padding: 14px 12px !important;
    min-width: 245px !important;
    max-width: 250px !important;
    position: sticky !important;
    top: 12px !important;
    box-shadow: 0 18px 45px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.05) !important;
    transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1) !important;
}
body.sidebar-collapsed div:has(> #studio_sidebar_col) {
    grid-template-columns: 68px minmax(0, 1fr) !important;
}
body.sidebar-collapsed #studio_sidebar_col {
    min-width: 68px !important;
    max-width: 68px !important;
    padding: 14px 8px !important;
}
body.sidebar-collapsed .sidebar-hide-on-collapse { display: none !important; }
body.sidebar-collapsed #studio_sidebar_col button {
    width: 50px !important;
    min-width: 50px !important;
    max-width: 50px !important;
    padding: 10px 15px !important;
    overflow: hidden !important;
    white-space: nowrap !important;
    text-overflow: clip !important;
    justify-content: flex-start !important;
    color: #f3d078 !important;
    font-size: 0.95rem !important;
}
#studio_sidebar_col button {
    width: 100% !important;
    justify-content: flex-start !important;
    text-align: left !important;
    padding: 10px 13px !important;
    margin-bottom: 4px !important;
    border-radius: 11px !important;
    font-size: 0.83rem !important;
    font-weight: 600 !important;
    color: #e2e8f0 !important;
}

/* Hide duplicate top tab bar in Gradio 5 & 6 — single clean left navigation rail only (Section 20) */
#studio_tabs [role="tablist"], #studio_tabs .tab-nav, #studio_tabs .tab-wrapper {
    display: none !important;
}

/* Hero Command Header */
.studio-hero {
    background:
        radial-gradient(circle at 85% 20%, rgba(212, 168, 83, 0.16), transparent 45%),
        radial-gradient(circle at 15% 80%, rgba(16, 185, 129, 0.12), transparent 45%),
        linear-gradient(135deg, #090c14 0%, #0e1525 55%, #0a101d 100%) !important;
    border: 1px solid rgba(212, 168, 83, 0.36) !important;
    border-radius: 18px;
    padding: 18px 24px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.5), inset 0 1px 0 rgba(255, 255, 255, 0.07);
}
.studio-hero h1 { margin: 0 !important; font-family: var(--font-display) !important; font-size: 1.48rem !important; font-weight: 700 !important; letter-spacing: -0.02em !important; color: #f8fafc !important; }
.studio-hero p { margin: 5px 0 0 0 !important; color: #cbd5e1 !important; font-size: 0.88rem !important; line-height: 1.45 !important; }
.studio-badge-gold {
    background: rgba(212, 168, 83, 0.18) !important;
    color: #f3d078 !important;
    border: 1px solid rgba(212, 168, 83, 0.48) !important;
    padding: 6px 13px;
    border-radius: 999px;
    font-family: var(--font-mono);
    font-size: 0.73rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    white-space: nowrap;
}
/* Bento KPI & Telemetry Cards */
.studio-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr)); gap: 12px; margin: 10px 0 16px 0; }
.studio-kpi-card {
    background: linear-gradient(180deg, rgba(16, 22, 34, 0.95) 0%, rgba(11, 15, 24, 0.98) 100%) !important;
    border: 1px solid rgba(255, 255, 255, 0.09) !important;
    border-radius: 15px;
    padding: 16px 18px;
    position: relative;
    overflow: hidden;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.05);
    transition: transform 0.2s ease, border-color 0.2s ease;
}
.studio-kpi-card:hover { transform: translateY(-2px); border-color: rgba(212, 168, 83, 0.35) !important; }
.studio-kpi-label { color: #cbd5e1 !important; font-size: 0.72rem !important; font-weight: 700 !important; text-transform: uppercase !important; letter-spacing: 0.07em !important; display: flex; align-items: center; gap: 6px; }
.studio-kpi-value { font-family: var(--font-display) !important; color: #f8fafc !important; font-size: 1.6rem !important; font-weight: 700 !important; margin-top: 6px !important; letter-spacing: -0.02em !important; }
.studio-kpi-sub { color: #94a3b8 !important; font-size: 0.78rem !important; margin-top: 5px !important; }

/* Studio Cards & Shots */
.studio-card {
    background: linear-gradient(180deg, rgba(14, 19, 29, 0.94) 0%, rgba(9, 13, 20, 0.98) 100%);
    border: 1px solid rgba(255, 255, 255, 0.085);
    border-radius: 16px;
    padding: 18px 20px;
    margin-bottom: 14px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.04);
}
.studio-card-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid rgba(255, 255, 255, 0.07); gap: 12px; flex-wrap: wrap; }
.studio-card-title { font-family: var(--font-display); font-size: 1.08rem; font-weight: 700; color: #f8fafc; margin: 0; }
.studio-status-pill { display: inline-flex; align-items: center; gap: 5px; padding: 4px 11px; border-radius: 999px; font-family: var(--font-mono); font-size: 0.71rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }
.pill-completed, .pill-approved, .pill-ok { background: rgba(16, 185, 129, 0.14); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.42); }
.pill-generating, .pill-planning, .pill-rendering { background: rgba(56, 189, 248, 0.16); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.45); }
.pill-review, .pill-paused { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.45); }
.pill-failed, .pill-rejected { background: rgba(239, 68, 68, 0.16); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.45); }

/* 10-Stage Agentic Intelligence Workflow Visualizer */
.studio-pipeline-track { display: grid; grid-template-columns: repeat(10, minmax(95px, 1fr)); gap: 7px; margin: 14px 0; overflow-x: auto; padding-bottom: 4px; }
.studio-pipeline-node { padding: 10px 8px; border-radius: 12px; text-align: left; font-size: 0.73rem; font-weight: 600; background: rgba(8, 11, 18, 0.9); border: 1px solid rgba(255, 255, 255, 0.07); color: #64748b; position: relative; transition: all 0.22s ease; }
.studio-pipeline-node.done { background: linear-gradient(180deg, rgba(16, 185, 129, 0.13), rgba(8, 13, 20, 0.95)); border-color: rgba(16, 185, 129, 0.42); color: #34d399; }
.studio-pipeline-node.current { background: linear-gradient(180deg, rgba(212, 168, 83, 0.22), rgba(14, 19, 29, 0.96)); border-color: #d4a853; color: #f3d078; box-shadow: 0 0 20px rgba(212, 168, 83, 0.22); animation: studioPulseBorder 2.4s infinite ease-in-out; }
@keyframes studioPulseBorder { 0%, 100% { box-shadow: 0 0 12px rgba(212, 168, 83, 0.16); } 50% { box-shadow: 0 0 24px rgba(212, 168, 83, 0.36); } }
.studio-step-bar { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 6px 0 14px 0; }
.studio-step-item { background: rgba(12, 17, 26, 0.92); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 12px; padding: 11px 13px; display: flex; align-items: center; gap: 10px; }
.studio-step-item.active { border-color: rgba(212, 168, 83, 0.4); background: linear-gradient(135deg, rgba(212, 168, 83, 0.1), rgba(12, 17, 26, 0.95)); }
.studio-step-num { width: 26px; height: 26px; border-radius: 8px; background: rgba(212, 168, 83, 0.2); color: #f3d078; font-family: var(--font-mono); font-weight: 700; font-size: 0.78rem; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }

.studio-shot-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(265px, 1fr)); gap: 12px; margin-top: 10px; }
.studio-shot-card { background: rgba(9, 13, 21, 0.92); border: 1px solid rgba(255, 255, 255, 0.075); border-radius: 13px; padding: 13px 15px; transition: transform 0.18s ease, border-color 0.18s ease; }
.studio-shot-card:hover { border-color: rgba(212, 168, 83, 0.34); transform: translateY(-1px); }

/* Interactive Multi-Track Timeline */
.studio-timeline-shell { background: #070a10; border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 14px; padding: 14px 16px; margin-top: 12px; }
.studio-timeline-row { display: grid; grid-template-columns: 150px 1fr; gap: 12px; align-items: center; padding: 7px 0; border-bottom: 1px solid rgba(255, 255, 255, 0.045); }
.studio-timeline-row:last-child { border-bottom: none; }
.studio-timeline-label { font-family: var(--font-mono); font-size: 0.71rem; font-weight: 600; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.05em; }
.studio-timeline-lane { display: flex; gap: 3px; width: 100%; min-height: 34px; align-items: stretch; background: rgba(15, 23, 42, 0.55); border-radius: 8px; padding: 3px; overflow: hidden; }
.studio-timeline-clip { border-radius: 6px; padding: 4px 7px; font-size: 0.7rem; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: flex; flex-direction: column; justify-content: center; transition: filter 0.15s ease; }
.studio-timeline-clip:hover { filter: brightness(1.18); }

@media (max-width: 960px) {
    div:has(> #studio_sidebar_col) { grid-template-columns: 1fr !important; }
    #studio_sidebar_col { min-width: 100% !important; max-width: 100% !important; position: static !important; margin-bottom: 10px !important; }
    .studio-hero { flex-direction: column; align-items: flex-start; padding: 14px 16px; }
    .studio-badge-gold { white-space: normal !important; font-size: 0.68rem !important; }
    .studio-step-bar { grid-template-columns: repeat(2, 1fr); }
    .studio-timeline-row { grid-template-columns: 1fr; gap: 6px; }
    .studio-pipeline-track { grid-template-columns: repeat(5, minmax(110px, 1fr)); }
}
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation: none !important; transition: none !important; }
}
"""


def _svg_icon(name: str, color: str = "currentColor", size: int = 15) -> str:
    paths: dict[str, str] = {
        "sparkles": '<path d="M12 2L14.4 9.6L22 12L14.4 14.4L12 22L9.6 14.4L2 12L9.6 9.6L12 2Z" stroke-width="1.8" stroke-linejoin="round"/>',
        "film": '<rect x="2" y="4" width="20" height="16" rx="2.5" stroke-width="1.8"/><path d="M7 4v16M17 4v16M2 9h5M17 9h5M2 15h5M17 15h5" stroke-width="1.6"/>',
        "crescent": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
        "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2" stroke-width="1.8"/><polyline points="2 17 12 22 22 17" stroke-width="1.8"/><polyline points="2 12 12 17 22 12" stroke-width="1.8"/>',
        "waveform": '<path d="M2 12h2M6 8v8M10 4v16M14 7v10M18 9v6M22 12h-2" stroke-width="2" stroke-linecap="round"/>',
        "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" stroke-width="1.8"/><path d="m9 12 2 2 4-4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
        "cpu": '<rect x="4" y="4" width="16" height="16" rx="2" stroke-width="1.8"/><rect x="9" y="9" width="6" height="6" stroke-width="1.8"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3" stroke-width="1.8"/>',
        "check": '<circle cx="12" cy="12" r="9" stroke-width="1.8"/><path d="m8.5 12.5 2.3 2.3 4.7-4.8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
        "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" stroke-width="1.8"/><path d="M12 9v4M12 17h.01" stroke-width="2" stroke-linecap="round"/>',
        "clock": '<circle cx="12" cy="12" r="9" stroke-width="1.8"/><polyline points="12 7 12 12 15.5 14" stroke-width="1.8" stroke-linecap="round"/>',
        "dollar": '<line x1="12" y1="2" x2="12" y2="22" stroke-width="1.8"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" stroke-width="1.8" stroke-linecap="round"/>',
        "database": '<ellipse cx="12" cy="5" rx="8" ry="3" stroke-width="1.8"/><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5" stroke-width="1.8"/><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3" stroke-width="1.8"/>',
        "globe": '<circle cx="12" cy="12" r="9" stroke-width="1.8"/><path d="M3.6 9h16.8M3.6 15h16.8M11.5 3a17 17 0 0 0 0 18M12.5 3a17 17 0 0 1 0 18" stroke-width="1.6"/>',
        "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" stroke-width="1.8"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" stroke-width="1.8"/>',
        "eye": '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z" stroke-width="1.8"/><circle cx="12" cy="12" r="3" stroke-width="1.8"/>',
    }
    inner = paths.get(name, paths["sparkles"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" style="display:inline-block;vertical-align:-2px;flex-shrink:0;">{inner}</svg>'
    )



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
    ("Automatic Director Pacing (16s · 2 Shots)", 16.0),
    ("15 Seconds — Commercial Teaser", 15.0),
    ("45 Seconds — Premium Commercial (6 Shots)", 45.0),
    ("90 Seconds — Narrative Short Film", 90.0),
    ("3 Minutes (180s) — Dramatic Short", 180.0),
    ("15 Minutes (900s) — Theatrical Adaptation", 900.0),
    ("60 Minutes (3600s) — Feature Documentary", 3600.0),
    ("120 Minutes (7200s) — Two-Hour Feature / Documentary", 7200.0),
    ("Custom Practical Duration (Use Custom Seconds Input)", -1.0),
]

GENERAL_AUDIO_CHOICES: list[tuple[str, str]] = [
    ("Autonomous Sound Director (Adapts Foley, Atmosphere or Score to Film)", "auto"),
    ("Natural Silent-Drama Foley & Room Tone (Zero Dialogue, Zero Music)", "natural_silent_drama"),
    ("Luxury Precision Acoustic & Harmonic Pulse (-16 LUFS)", "luxury_commercial"),
    ("Epic Elemental & Orchestral Pedal Atmosphere (-16 LUFS)", "epic_orchestral_atmosphere"),
    ("Warm Natural Ambient Soundscape (-16 LUFS)", "ambient"),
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
    """Returns human-readable (label, production_id) choices from MySQL, prioritizing completed Quran films."""
    cfg = settings or get_settings()
    choices: list[tuple[str, str]] = []
    try:
        with session_scope(cfg) as session:
            runs = ProductionRepository(session).list_productions(limit=50)
            sorted_runs = sorted(
                runs,
                key=lambda r: (
                    0 if (r.state == "completed" and r.final_video_path and Path(r.final_video_path).exists()) else 1,
                    0 if r.production_mode == "general" else 1,
                    -(r.created_at.timestamp() if r.created_at else 0.0),
                ),
            )
            for r in sorted_runs:
                if only_with_video and (not r.final_video_path or not Path(r.final_video_path).exists()):
                    continue
                icon = "✦" if r.production_mode == "quran" else "◈"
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


def render_sidebar_header_html() -> str:
    return f"""
    <div style="display:flex;align-items:center;justify-content:space-between;padding:4px 4px 12px 4px;border-bottom:1px solid rgba(255,255,255,0.08);margin-bottom:10px;">
      <div style="display:flex;align-items:center;gap:10px;overflow:hidden;">
        <div style="width:34px;height:34px;border-radius:10px;background:linear-gradient(135deg,#d4a853,#38bdf8);display:flex;align-items:center;justify-content:center;color:#050608;font-weight:900;flex-shrink:0;">
          {_svg_icon("film", "#050608", 18)}
        </div>
        <div class="sidebar-hide-on-collapse">
          <div style="font-family:var(--font-display);font-weight:700;font-size:0.95rem;color:#f8fafc;letter-spacing:-0.01em;line-height:1.1;">AYAH STUDIO</div>
          <div style="font-size:0.68rem;color:#94a3b8;margin-top:2px;">Autonomous Cinema</div>
        </div>
      </div>
      <button type="button" title="Collapse / Expand Navigation"
        onclick="document.body.classList.toggle('sidebar-collapsed');"
        style="width:28px !important;height:28px !important;min-width:28px !important;padding:0 !important;margin:0 !important;border-radius:8px !important;background:rgba(255,255,255,0.05) !important;border:1px solid rgba(255,255,255,0.12) !important;color:#cbd5e1 !important;display:flex !important;align-items:center !important;justify-content:center !important;cursor:pointer !important;font-size:0.85rem !important;">
        ⇄
      </button>
    </div>
    """


def render_sidebar_footer_html(cfg: Settings | None = None) -> str:
    s = cfg or get_settings()
    live_lbl = "Live Generation Authorized" if bool(getattr(s, "LIVE_GENERATION_AUTHORIZED", False)) else "Zero-Spend Studio Mode"
    return f"""
    <div class="sidebar-hide-on-collapse" style="margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,0.08);font-size:0.74rem;color:#94a3b8;">
      <div style="background:rgba(5,6,8,0.65);border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:9px 11px;">
        <div style="font-size:0.72rem;color:#e2e8f0;font-weight:600;">Creative Director Ready</div>
        <div style="margin-top:3px;font-size:0.68rem;color:#94a3b8;">{live_lbl} · Budget Cap ${s.MAX_PRODUCTION_COST_USD:.0f}</div>
      </div>
    </div>
    """


def render_hero_banner_html() -> str:
    return f"""
    <div class="studio-hero">
      <div style="display:flex;align-items:center;gap:16px;">
        <div style="width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,rgba(212,168,83,0.22),rgba(56,189,248,0.18));border:1px solid rgba(212,168,83,0.4);display:flex;align-items:center;justify-content:center;flex-shrink:0;">
          {_svg_icon("film", "#f3d078", 21)}
        </div>
        <div>
          <h1>Universal Autonomous Filmmaking Studio</h1>
          <p>Describe your imagination in plain language — your Creative Director develops the story, persistent characters &amp; worlds, cinematography, sound, and finished film.</p>
        </div>
      </div>
    </div>
    """


def render_step_banner_html(mode: str = "general") -> str:
    if mode == "quran":
        steps = [
            ("01", "Select Surah", "All 114 Surahs & Ayah Range"),
            ("02", "Reciter & Script", "Authentic Recitation & Subtitles"),
            ("03", "Quality & Budget", "Resolution & Spending Cap"),
            ("04", "Generate Reflection", "Single Upfront Authorization"),
        ]
    else:
        steps = [
            ("01", "Describe Your Film", "Plain-language creative intention"),
            ("02", "Optional References", "Books, briefs, character or voice files"),
            ("03", "Duration & Budget", "Any length, quality & hard cost cap"),
            ("04", "Generate Film", "Autonomous end-to-end direction"),
        ]
    cards = "".join(
        f'<div class="studio-step-item active"><div class="studio-step-num">{num}</div>'
        f'<div><div style="font-family:var(--font-display);font-weight:700;font-size:0.84rem;color:#f8fafc;">{title}</div>'
        f'<div style="font-size:0.73rem;color:#94a3b8;">{sub}</div></div></div>'
        for num, title, sub in steps
    )
    return f'<div class="studio-step-bar" style="grid-template-columns:repeat(4,1fr);">{cards}</div>'


def render_status_banner_html(
    title: str,
    message: str,
    kind: str = "info",
    highlights: list[tuple[str, str]] | None = None,
) -> str:
    palette = {
        "success": ("#10b981", "rgba(16, 185, 129, 0.11)", _svg_icon("check", "#34d399", 17)),
        "warning": ("#f59e0b", "rgba(245, 158, 11, 0.11)", _svg_icon("alert", "#fbbf24", 17)),
        "error": ("#ef4444", "rgba(239, 68, 68, 0.13)", _svg_icon("alert", "#f87171", 17)),
        "info": ("#d4a853", "rgba(212, 168, 83, 0.11)", _svg_icon("sparkles", "#f3d078", 17)),
    }
    border_c, bg_c, icon_svg = palette.get(kind, palette["info"])
    chips_html = ""
    if highlights:
        chips = "".join(
            f'<div style="background:rgba(7,10,16,0.85);border:1px solid rgba(255,255,255,0.09);border-radius:10px;padding:9px 13px;">'
            f'<div style="font-family:var(--font-mono);font-size:0.69rem;color:#94a3b8;text-transform:uppercase;letter-spacing:0.05em;">{html.escape(str(k))}</div>'
            f'<div style="font-family:var(--font-display);font-size:0.94rem;font-weight:700;color:#f8fafc;margin-top:3px;">{html.escape(str(v))}</div></div>'
            for k, v in highlights
        )
        chips_html = f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-top:12px;">{chips}</div>'
    return (
        f'<div style="background:{bg_c};border:1px solid {border_c};border-radius:15px;padding:16px 20px;margin:10px 0;backdrop-filter:blur(12px);">'
        f'<div style="font-family:var(--font-display);font-size:1.0rem;font-weight:700;color:#f8fafc;display:flex;align-items:center;gap:8px;">{icon_svg} <span>{html.escape(title)}</span></div>'
        f'<div style="font-size:0.88rem;color:#cbd5e1;margin-top:6px;line-height:1.5;">{html.escape(message)}</div>'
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
    unfinished = [r for r in runs if r.state in ("paused", "awaiting_review", "generating", "planning")]
    remaining_daily = max(0.0, max_daily - daily_spend)

    sorted_runs = sorted(
        runs,
        key=lambda r: (
            0 if (r.state == "completed" and r.final_video_path and Path(r.final_video_path).exists()) else 1,
            0 if r.production_mode == "general" else 1,
            -(r.total_duration_seconds or 0.0),
        ),
    )
    cards_list: list[str] = []
    for r in sorted_runs[:8]:
        pill_cls = _state_pill_class(r.state)
        is_q = r.production_mode == "quran"
        mode_badge = "Sacred Quran" if is_q else "General Cinema"
        prov = str(getattr(r, "media_provenance", "EXISTING_MEDIA_ASSEMBLY" if is_q else "OFFLINE_FIXTURE")).replace("_", " ")
        cost_val = r.actual_cost_usd if r.actual_cost_usd > 0 else r.estimated_cost_usd
        dur_str = f"{r.total_duration_seconds:.1f}s" if r.total_duration_seconds else "Storyboard Plan"
        has_vid = bool(r.final_video_path and Path(r.final_video_path).exists())
        vid_badge = f'<span style="color:#34d399;font-size:0.72rem;">● Playable Master ({html.escape(prov)})</span>' if has_vid else f'<span style="color:#fbbf24;font-size:0.72rem;">◐ Ready to Continue ({html.escape(r.state.replace("_", " "))})</span>'
        cards_list.append(
            f'<div class="studio-shot-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">'
            f'<span style="font-size:0.72rem;font-weight:700;color:{"#f3d078" if is_q else "#38bdf8"};">{mode_badge}</span>'
            f'<span class="studio-status-pill {pill_cls}">{html.escape(r.state.replace("_", " "))}</span></div>'
            f'<div style="font-family:var(--font-display);font-weight:700;font-size:0.95rem;color:#f8fafc;margin-top:8px;line-height:1.35;">{html.escape(r.title[:78])}</div>'
            f'<div style="margin-top:6px;">{vid_badge}</div>'
            f'<div style="display:flex;justify-content:space-between;font-size:0.76rem;color:#94a3b8;margin-top:10px;padding-top:8px;border-top:1px solid rgba(255,255,255,0.06);">'
            f'<span>{dur_str}</span>'
            f'<span>${cost_val:.2f}</span></div></div>'
        )
    if not cards_list:
        return ""
    return (
        f'<div class="studio-card"><div class="studio-card-header">'
        f'<div><h3 class="studio-card-title">Recent Projects</h3>'
        f'<div style="font-size:0.78rem;color:#94a3b8;margin-top:2px;">{completed_cnt} completed films · {len(unfinished)} unfinished projects · Daily budget available: ${remaining_daily:.2f}</div></div>'
        f'</div><div class="studio-shot-grid">{"".join(cards_list)}</div></div>'
    )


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
            f'<div style="background:linear-gradient(135deg,rgba(212,168,83,0.09),rgba(16,185,129,0.05));border:1px solid rgba(212,168,83,0.34);border-radius:12px;padding:13px 16px;margin-top:12px;font-size:0.83rem;color:#e2e8f0;">'
            f'<div style="font-family:var(--font-mono);color:#f3d078;font-weight:700;text-transform:uppercase;font-size:0.72rem;letter-spacing:0.05em;display:flex;align-items:center;gap:6px;">{_svg_icon("book", "#f3d078", 14)} Automatic Spiritual Intelligence &amp; Source Attribution (Zahir · Batin · Isharah)</div>'
            f'<div style="margin-top:6px;"><strong>Spiritual Concepts:</strong> <span style="color:#34d399;">{html.escape(concepts)}</span> &nbsp;|&nbsp; <strong>Cited Masters:</strong> <span style="color:#f3d078;">{html.escape(scholars)}</span></div>'
            f'<div style="margin-top:4px;color:#cbd5e1;"><strong>Source Coverage:</strong> {html.escape(cov_note)}</div>'
            f'<div style="margin-top:5px;color:#94a3b8;font-family:var(--font-bengali);">{p_snip}</div></div>'
        )

    tot_c = float(est.get("total_reserved_cost_usd", 0.0))
    cap_c = max(1.0, float(est.get("max_production_budget_usd", 25.0)))
    c_pct = min(100.0, (tot_c / cap_c) * 100.0)

    return f"""
    <div class="studio-card" style="border-color:rgba(212,168,83,0.42);">
      <div class="studio-card-header">
        <div>
          <span style="font-family:var(--font-mono);font-size:0.72rem;color:#f3d078;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;">Pre-Launch Production Review &amp; Cost Estimate</span>
          <h3 class="studio-card-title" style="margin-top:3px;">{html.escape(str(plan.get('title', '')))}</h3>
        </div>
        {budget_pill}
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;">
        <div class="studio-shot-card">
          <div class="studio-kpi-label">{_svg_icon("crescent", "#f3d078", 13)} Selected Content</div>
          <div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:5px;font-size:0.93rem;">{html.escape(str(plan.get('content_summary', '')))}</div>
          <div class="studio-kpi-sub" style="margin-top:5px;">Reciter / Audio: {html.escape(str(audio_str))}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">{_svg_icon("clock", "#38bdf8", 13)} Duration &amp; Shot Plan</div>
          <div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:5px;font-size:1.15rem;">{plan.get('duration_seconds', 0):.1f}s · {plan.get('planned_shot_count', 1)} Shots</div>
          <div class="studio-kpi-sub">{html.escape(str(plan.get('duration_source', '')))}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">{_svg_icon("film", "#34d399", 13)} Output &amp; Subtitles</div>
          <div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:5px;font-size:0.93rem;">{html.escape(str(plan.get('resolution', '')))} ({html.escape(str(plan.get('target_aspect_ratio', '16:9')))})</div>
          <div class="studio-kpi-sub">Subtitles: {html.escape(sub_str)}</div>
        </div>
        <div class="studio-shot-card">
          <div class="studio-kpi-label">{_svg_icon("dollar", "#34d399", 13)} Estimated Cost (+20% Reserve)</div>
          <div style="font-family:var(--font-display);font-weight:700;color:#34d399;margin-top:5px;font-size:1.22rem;">${tot_c:.2f} <span style="font-size:0.8rem;color:#94a3b8;">/ ${cap_c:.2f} cap</span></div>
          <div style="width:100%;height:4px;background:rgba(255,255,255,0.08);border-radius:999px;margin:5px 0;overflow:hidden;">
            <div style="width:{c_pct:.1f}%;height:100%;background:linear-gradient(90deg,#10b981,#d4a853);"></div>
          </div>
          <div class="studio-kpi-sub">Veo: ${float(est.get('video_generation_cost_usd', 0.0)):.2f} · Imagen: ${float(est.get('reference_image_cost_usd', 0.0)):.2f} · Gemini: ${float(est.get('director_text_cost_usd', 0.0)) + float(est.get('vision_review_cost_usd', 0.0)):.2f}</div>
        </div>
      </div>
      <div style="margin-top:11px;font-family:var(--font-mono);font-size:0.74rem;color:#94a3b8;display:flex;flex-wrap:wrap;gap:14px;padding-top:9px;border-top:1px solid rgba(255,255,255,0.06);">
        <span>AI Director: <strong style="color:#e2e8f0;">{html.escape(str(models.get('director', '')))}</strong></span>
        <span>Video Engine: <strong style="color:#38bdf8;">{html.escape(str(models.get('video', '')))}</strong></span>
        <span>Keyframes: <strong style="color:#f3d078;">{html.escape(str(models.get('reference_image', '')))}</strong></span>
        <span>Quality Critic: <strong style="color:#34d399;">{html.escape(str(models.get('quality_critic', '')))}</strong></span>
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
    is_q_ws = str(info.get("production_mode", "quran")) == "quran"
    stages_10 = [
        ("created", "01. Understanding", "Intent & Ayah Scope" if is_q_ws else "Intent & Audience"),
        ("validating", "02. Researching", "Uthmani & Tafsir" if is_q_ws else "Source & World Canon"),
        ("interpreting", "03. Interpreting", "Zahir · Batin · Isharah" if is_q_ws else "Conflict & Story Graph"),
        ("planning", "04. Directing", "Visual Identity"),
        ("storyboarding", "05. Storyboarding", "180° Camera & Beats"),
        ("generating", "06. Generating", "Conditioned Footage"),
        ("quality_review", "07. Inspecting", "Temporal & Identity QA"),
        ("refining", "08. Refining", "Self-Correction Loop"),
        ("rendering", "09. Editing", "Timeline · J/L Cuts · LUFS"),
        ("completed", "10. Delivering", "Master & Blind Review"),
    ]
    state_to_idx = {
        "created": 0,
        "validating": 1,
        "planning": 4,
        "generating": 5,
        "quality_review": 6,
        "awaiting_review": 6,
        "paused": 5,
        "editing": 8,
        "rendering": 8,
        "completed": 9,
    }
    cur_idx = state_to_idx.get(state, 0)

    nodes_html = ""
    for idx, (_, label, sub) in enumerate(stages_10):
        cls = "done" if (state == "completed" or idx < cur_idx) else ("current" if idx == cur_idx else "")
        dot = "●" if cls == "done" else ("◉" if cls == "current" else "○")
        nodes_html += (
            f'<div class="studio-pipeline-node {cls}">'
            f'<div style="font-family:var(--font-mono);font-size:0.68rem;font-weight:700;">{dot} {label}</div>'
            f'<div style="font-size:0.65rem;opacity:0.78;margin-top:3px;">{sub}</div></div>'
        )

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
    total_dur = max(1.0, float(info.get("total_duration_seconds") or sum(float(s.get("expected_duration_seconds") or 8.0) for s in shots) or 8.0))

    # Build Multi-Track Timeline HTML
    pid_seed = str(info.get("production_id", "ayah"))
    wave_bars = []
    for b_idx in range(48):
        h_val = int(hashlib.md5(f"{pid_seed}:{b_idx}".encode()).hexdigest()[:2], 16)
        bar_h = 24 + int((h_val / 255.0) * 72)
        bar_col = "#d4a853" if b_idx % 3 != 0 else "#10b981"
        wave_bars.append(
            f'<div style="flex:1;height:{bar_h}%;background:{bar_col};opacity:0.78;border-radius:2px;align-self:center;"></div>'
        )

    shot_clips_lane = []
    for s in shots:
        dur = max(1.0, float(s.get("expected_duration_seconds") or 8.0))
        w_pct = max(6.0, (dur / total_dur) * 100.0)
        is_app = s.get("state") == "approved"
        bg = "rgba(16,185,129,0.22)" if is_app else "rgba(212,168,83,0.2)"
        bd = "rgba(16,185,129,0.55)" if is_app else "rgba(212,168,83,0.5)"
        ay = f"Ayah {s['ayah_range']}" if s.get("ayah_range") else "Cinema"
        shot_clips_lane.append(
            f'<div class="studio-timeline-clip" style="width:{w_pct:.1f}%;background:{bg};border:1px solid {bd};color:#f8fafc;" '
            f'title="Shot {s["shot_index"]} ({dur:.1f}s) · {html.escape(ay)}">'
            f'<span style="color:#f3d078;font-family:var(--font-mono);font-size:0.66rem;">S{s["shot_index"]} · {html.escape(ay)}</span>'
            f'<span style="font-size:0.64rem;color:#cbd5e1;">{dur:.1f}s</span></div>'
        )

    timeline_html = f"""
    <div class="studio-timeline-shell">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <span style="font-family:var(--font-mono);font-size:0.72rem;color:#f3d078;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;">
          {_svg_icon("waveform", "#f3d078", 14)} Synchronized Multi-Track Production Timeline (0.0s — {total_dur:.2f}s)
        </span>
        <span style="font-family:var(--font-mono);font-size:0.68rem;color:#94a3b8;">24fps CFR · -16 LUFS Master · Verse-Boundary Locked</span>
      </div>
      <div class="studio-timeline-row">
        <div class="studio-timeline-label">01 · Audio Master</div>
        <div class="studio-timeline-lane" style="height:36px;padding:4px 8px;gap:2px;">{"".join(wave_bars)}</div>
      </div>
      <div class="studio-timeline-row">
        <div class="studio-timeline-label">02 · Veo 3.1 Shots</div>
        <div class="studio-timeline-lane">{"".join(shot_clips_lane) if shot_clips_lane else '<div style="font-size:0.74rem;color:#64748b;padding:6px;">No shots scheduled</div>'}</div>
      </div>
      <div class="studio-timeline-row">
        <div class="studio-timeline-label">03 · Sound &amp; Text</div>
        <div class="studio-timeline-lane">
          <div class="studio-timeline-clip" style="width:100%;background:rgba(56,189,248,0.14);border:1px solid rgba(56,189,248,0.4);color:#e2e8f0;flex-direction:row;justify-content:space-between;align-items:center;">
            <span>{'Deterministic libass Subtitle Track (Uthmani Arabic · English · Bengali)' if str(info.get('production_mode', 'quran')) == 'quran' else 'Autonomous Multi-Stem Soundscape &amp; Colorist Grade Master'}</span>
            <span style="font-family:var(--font-mono);font-size:0.66rem;color:#38bdf8;">{'Subordinate Natural Atmosphere (-16 LUFS Ducked)' if str(info.get('production_mode', 'quran')) == 'quran' else 'EBU R128 -16 LUFS Mastered'}</span>
          </div>
        </div>
      </div>
    </div>
    """
    shot_cards = []
    for s in shots:
        s_pill = _state_pill_class(s.get("state", ""))
        s_score = f"{float(s['quality_score']) * 100:.1f}%" if s.get("quality_score") else "-"
        ayah_lbl = f"Ayah {s['ayah_range']}" if s.get("ayah_range") else "Cinematic Shot"
        sp_concepts = ", ".join(s.get("spiritual_concepts") or [])
        sp_refs = " · ".join(s.get("spiritual_source_references") or [])
        sp_block = ""
        if s.get("zahir_meaning") or s.get("batin_insight") or s.get("visual_storytelling_justification") or sp_concepts:
            sp_block = (
                f'<div style="background:rgba(212,168,83,0.07);border-left:2px solid #d4a853;border-radius:0 8px 8px 0;padding:7px 10px;margin-top:8px;font-size:0.74rem;color:#cbd5e1;">'
                + (f'<div><strong style="color:#f3d078;">Concepts:</strong> <span style="color:#34d399;">{html.escape(sp_concepts)}</span></div>' if sp_concepts else "")
                + (f'<div style="margin-top:3px;"><strong style="color:#e2e8f0;">Zahir:</strong> {html.escape(str(s.get("zahir_meaning", ""))[:130])}</div>' if s.get("zahir_meaning") else "")
                + (f'<div style="margin-top:3px;font-family:var(--font-bengali);"><strong style="color:#f3d078;">Batin:</strong> {html.escape(str(s.get("batin_insight", ""))[:140])}</div>' if s.get("batin_insight") else "")
                + (f'<div style="margin-top:3px;"><strong>Storytelling:</strong> {html.escape(str(s.get("visual_storytelling_justification", ""))[:145])}</div>' if s.get("visual_storytelling_justification") else "")
                + (f'<div style="margin-top:3px;color:#94a3b8;font-family:var(--font-mono);font-size:0.68rem;">{html.escape(sp_refs[:150])}</div>' if sp_refs else "")
                + "</div>"
            )
        rej_html = (
            f'<div style="color:#fbbf24;font-size:0.74rem;margin-top:5px;">Notice: {html.escape(str(s["rejection_reason"])[:110])}</div>'
            if s.get("rejection_reason") and s.get("state") != "approved"
            else ""
        )
        shot_cards.append(
            f'<div class="studio-shot-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'<span style="font-family:var(--font-display);font-weight:700;color:#f3d078;font-size:0.86rem;">Shot {s["shot_index"]} · {html.escape(ayah_lbl)}</span>'
            f'<span class="studio-status-pill {s_pill}">{html.escape(str(s.get("state", "")))}</span></div>'
            f'<div style="font-size:0.79rem;color:#cbd5e1;margin-top:7px;line-height:1.45;">{html.escape(str(s.get("prompt", "")))}</div>'
            f"{sp_block}"
            f'<div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:0.72rem;color:#94a3b8;margin-top:9px;padding-top:7px;border-top:1px solid rgba(255,255,255,0.06);">'
            f'<span>{_svg_icon("clock", "#94a3b8", 12)} {float(s.get("expected_duration_seconds") or 0):.1f}s</span>'
            f'<span>QA: <strong style="color:#34d399;">{s_score}</strong></span>'
            f'<span>Retries: {s.get("retry_count", 0)}</span></div>{rej_html}</div>'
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
          <span style="font-family:var(--font-mono);font-size:0.72rem;color:#f3d078;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;">{html.escape(str(info.get('production_mode', 'quran')).upper())} PRODUCTION WORKSPACE · 10-STAGE AGENTIC PIPELINE</span>
          <h3 class="studio-card-title" style="margin-top:3px;">{html.escape(str(info.get('title', '')))}</h3>
        </div>
        <span class="studio-status-pill {pill_cls}">{html.escape(state.replace('_', ' '))}</span>
      </div>
      <div class="studio-pipeline-track">{nodes_html}</div>
      <div class="studio-kpi-grid" style="margin-bottom:8px;">
        <div class="studio-shot-card"><div class="studio-kpi-label">{_svg_icon("clock", "#f3d078", 13)} Master Duration</div><div style="font-family:var(--font-display);font-size:1.18rem;font-weight:700;color:#f8fafc;margin-top:4px;">{float(info.get('total_duration_seconds') or 0):.2f}s</div><div class="studio-kpi-sub">Stage: {html.escape(str(info.get('current_stage', '')))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">{_svg_icon("layers", "#38bdf8", 13)} Storyboard Shots</div><div style="font-family:var(--font-display);font-size:1.18rem;font-weight:700;color:#f8fafc;margin-top:4px;">{approved_cnt} / {len(shots)} Approved</div><div class="studio-kpi-sub">Checkpoint: {html.escape(str(info.get('latest_checkpoint') or 'Initial'))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">{_svg_icon("check", "#34d399", 13)} Quality Score</div><div style="font-family:var(--font-display);font-size:1.18rem;font-weight:700;color:#34d399;margin-top:4px;">{q_val}</div><div class="studio-kpi-sub">Review: {html.escape(str(info.get('human_review_status', 'pending')))}</div></div>
        <div class="studio-shot-card"><div class="studio-kpi-label">{_svg_icon("dollar", "#f3d078", 13)} Production Cost</div><div style="font-family:var(--font-display);font-size:1.18rem;font-weight:700;color:#f8fafc;margin-top:4px;">${actual_c:.2f} <span style="font-size:0.78rem;color:#94a3b8;">actual</span></div><div class="studio-kpi-sub">Estimated Reserve: ${est_c:.2f}</div></div>
      </div>
      {timeline_html}
      {err_banner}
      <div style="margin-top:14px;"><strong style="font-family:var(--font-display);color:#f8fafc;font-size:0.95rem;">Shot-by-Shot Storyboard, Spiritual Exegesis &amp; Quality Telemetry</strong>{shots_grid_html}</div>
    </div>
    """
def render_shot_inspector_html(info: dict[str, Any] | None, shot_idx: int | None = 1) -> tuple[str, str | None]:
    """Returns (shot_inspector_card_html, shot_video_path_or_none) — mode-adaptive between General Cinema and Quran Mode."""
    if not info or not info.get("shots"):
        return "", None
    shots = info.get("shots", [])
    target = next((s for s in shots if int(s.get("shot_index", 0)) == int(shot_idx or 1)), shots[0])
    vpath = target.get("local_video_path")
    vid_out = vpath if (vpath and Path(vpath).exists()) else None
    s_pill = _state_pill_class(target.get("state", ""))
    lock_badge = "🔒 LOCKED" if target.get("locked") else "🔓 UNLOCKED"

    if str(info.get("production_mode", "quran")) == "general":
        act_lbl = f"Act {target.get('act_index', 1)} · Ch {target.get('chapter_index', 1)} · Scene {target.get('scene_index', 1)}"
        anchor = str(target.get("continuity_anchor_text") or "Persistent World Continuity Active")
        perf = str(target.get("performance_direction") or "Naturalistic physical behavior & motivated camera blocking")
        justif = str(target.get("visual_storytelling_justification") or target.get("full_prompt", ""))
        card = f"""
        <div class="studio-card" style="border-color:rgba(56,189,248,0.38);margin-top:6px;">
          <div class="studio-card-header">
            <div>
              <span style="font-family:var(--font-mono);font-size:0.7rem;color:#38bdf8;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;">{_svg_icon("eye", "#38bdf8", 13)} Active Shot · World Continuity &amp; Direction Inspector</span>
              <h4 class="studio-card-title" style="margin-top:2px;">Shot {target['shot_index']} · {html.escape(act_lbl)} ({float(target.get('expected_duration_seconds') or 8.0):.1f}s · {html.escape(str(target.get('importance_tier', 'standard')).upper())})</h4>
            </div>
            <div style="display:flex;gap:8px;align-items:center;">
              <span class="studio-status-pill pill-review">{lock_badge}</span>
              <span class="studio-status-pill {s_pill}">{html.escape(str(target.get('state', '')))}</span>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;font-size:0.8rem;">
            <div class="studio-shot-card">
              <div style="font-family:var(--font-mono);font-size:0.68rem;color:#38bdf8;text-transform:uppercase;font-weight:700;">01 · Persistent World Continuity Lock</div>
              <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;">{html.escape(anchor[:280])}</div>
            </div>
            <div class="studio-shot-card">
              <div style="font-family:var(--font-mono);font-size:0.68rem;color:#f3d078;text-transform:uppercase;font-weight:700;">02 · Performance &amp; Blocking Direction</div>
              <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;">{html.escape(perf[:260])}</div>
            </div>
            <div class="studio-shot-card">
              <div style="font-family:var(--font-mono);font-size:0.68rem;color:#34d399;text-transform:uppercase;font-weight:700;">03 · Visual Storytelling Justification</div>
              <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;">{html.escape(justif[:260])}</div>
            </div>
          </div>
        </div>
        """
        return card, vid_out
    ay_lbl = f"Ayah {target['ayah_range']}" if target.get("ayah_range") else "Cinematic Scene"
    concepts = ", ".join(target.get("spiritual_concepts") or []) or "Contemplative Visual Metaphor"
    refs = " · ".join(target.get("spiritual_source_references") or []) or "Verified Quran & Classical Tafsir"
    zahir = str(target.get("zahir_meaning") or "Established outward meaning synchronized with timeline.")
    batin = str(target.get("batin_insight") or "Contemplative inward reflection awakening gratitude and humility.")
    isharah = str(target.get("isharah_indication") or "Subtle spiritual indication pointing the heart toward Divine wisdom.")
    justif = str(target.get("visual_storytelling_justification") or target.get("prompt", ""))

    card = f"""
    <div class="studio-card" style="border-color:rgba(56,189,248,0.32);margin-top:6px;">
      <div class="studio-card-header">
        <div>
          <span style="font-family:var(--font-mono);font-size:0.7rem;color:#38bdf8;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;">{_svg_icon("eye", "#38bdf8", 13)} Active Shot &amp; Spiritual Exegesis Inspector</span>
          <h4 class="studio-card-title" style="margin-top:2px;">Shot {target['shot_index']} · {html.escape(ay_lbl)} ({float(target.get('expected_duration_seconds') or 8.0):.1f}s)</h4>
        </div>
        <span class="studio-status-pill {s_pill}">{html.escape(str(target.get('state', '')))}</span>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;font-size:0.8rem;">
        <div class="studio-shot-card">
          <div style="font-family:var(--font-mono);font-size:0.68rem;color:#34d399;text-transform:uppercase;font-weight:700;">01 · Zahir (Outward Meaning)</div>
          <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;">{html.escape(zahir[:260])}</div>
        </div>
        <div class="studio-shot-card">
          <div style="font-family:var(--font-mono);font-size:0.68rem;color:#f3d078;text-transform:uppercase;font-weight:700;">02 · Batin (Haqa'iq al-Tafsir)</div>
          <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;font-family:var(--font-bengali);">{html.escape(batin[:260])}</div>
        </div>
        <div class="studio-shot-card">
          <div style="font-family:var(--font-mono);font-size:0.68rem;color:#38bdf8;text-transform:uppercase;font-weight:700;">03 · Isharah &amp; Visual Justification</div>
          <div style="color:#e2e8f0;margin-top:4px;line-height:1.45;">{html.escape(isharah[:140])} — <em>{html.escape(justif[:160])}</em></div>
        </div>
      </div>
      <div style="margin-top:9px;font-family:var(--font-mono);font-size:0.72rem;color:#94a3b8;display:flex;flex-wrap:wrap;gap:14px;">
        <span>Concepts: <strong style="color:#34d399;">{html.escape(concepts)}</strong></span>
        <span>Sources: <strong style="color:#f3d078;">{html.escape(refs[:140])}</strong></span>
      </div>
    </div>
    """
    return card, vid_out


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
        f'<span style="font-family:var(--font-mono);font-weight:700;color:#f3d078;font-size:0.75rem;text-transform:uppercase;">{html.escape(str(s.role).replace("_", " "))}</span>'
        f'<span class="studio-status-pill pill-completed">{html.escape(str(s.configured_location))}</span></div>'
        f'<div style="font-family:var(--font-display);font-weight:700;font-size:0.95rem;color:#f8fafc;margin-top:6px;">{html.escape(str(s.model_id))}</div>'
        f'<div style="font-family:var(--font-mono);font-size:0.72rem;color:#94a3b8;margin-top:4px;">Modalities: {html.escape(", ".join(s.modalities))}</div></div>'
        for s in model_specs
    )

    sec_html = ""
    try:
        with session_scope(cfg) as session:
            comm = CommercialRepository(session)
            accts = comm.list_accounts()
            audits = comm.list_audit_logs(limit=6)
            acct_cards = "".join(
                f'<div class="studio-shot-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="font-family:var(--font-mono);font-size:0.72rem;color:#34d399;font-weight:700;">ROLE: {html.escape(a.role.upper())}</span>'
                f'<span class="studio-status-pill pill-completed">{html.escape(a.tenant_id)}</span></div>'
                f'<div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:5px;font-size:0.9rem;">{html.escape(a.display_name)}</div>'
                f'<div style="font-family:var(--font-mono);font-size:0.72rem;color:#94a3b8;margin-top:4px;">{html.escape(a.email)} · Cap: ${a.production_budget_limit_usd:.0f}/film</div></div>'
                for a in accts
            )
            audit_rows = "".join(
                f'<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid rgba(255,255,255,0.05);font-family:var(--font-mono);font-size:0.72rem;color:#cbd5e1;">'
                f'<span><strong style="color:#f3d078;">{html.escape(log.action)}</strong> · {html.escape(log.resource_type)}</span>'
                f'<span>Tenant: {html.escape(log.tenant_id)} · <strong style="color:{"#34d399" if log.status == "allowed" else "#f87171"};">{html.escape(log.status)}</strong></span></div>'
                for log in audits
            )
            sec_html = f"""
            <div class="studio-card">
              <div class="studio-card-header">
                <div>
                  <span style="font-family:var(--font-mono);font-size:0.7rem;color:#34d399;text-transform:uppercase;letter-spacing:0.06em;">Commercial Security, RBAC &amp; Multi-Tenant Governance</span>
                  <h3 class="studio-card-title">Active Studio Accounts &amp; Security Audit Ledger</h3>
                </div>
                <span class="studio-status-pill pill-completed">PBKDF2-SHA256 · Tenant Isolation Active</span>
              </div>
              <div class="studio-shot-grid">{acct_cards}</div>
              <div style="margin-top:12px;background:rgba(7,10,16,0.8);border:1px solid rgba(255,255,255,0.07);border-radius:10px;padding:10px 14px;">
                <div style="font-family:var(--font-mono);font-size:0.69rem;color:#94a3b8;text-transform:uppercase;margin-bottom:4px;">Recent Immutable Security Audit Events</div>
                {audit_rows or '<div style="font-size:0.75rem;color:#64748b;">No audit events recorded yet.</div>'}
              </div>
            </div>
            """
    except Exception:
        pass

    return f"""
    <div class="studio-kpi-grid">
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">{_svg_icon("database", "#34d399", 14)} MySQL 8 Persistence</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if db_ok else '#f87171'};">{'Connected · UTF8MB4' if db_ok else 'Offline'}</div>
        <div class="studio-kpi-sub">{db_h.get('table_count', 0)} authoritative tables active</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">{_svg_icon("globe", "#38bdf8", 14)} Google Cloud Storage</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if gcs_ok else '#f87171'};">{'Connected · Durable Backup' if gcs_ok else 'Offline'}</div>
        <div class="studio-kpi-sub">Bucket: gs://{html.escape(str(cfg.GCS_BUCKET))}/{html.escape(str(cfg.GCS_PREFIX))}</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">{_svg_icon("waveform", "#f3d078", 14)} FFmpeg &amp; libass Engine</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:{'#34d399' if ffmpeg_ok else '#f87171'};">{'Verified · 24fps & -16 LUFS' if ffmpeg_ok else 'Missing'}</div>
        <div class="studio-kpi-sub">Deterministic Arabic/English/Bengali shaping</div>
      </div>
      <div class="studio-kpi-card">
        <div class="studio-kpi-label">{_svg_icon("shield", "#34d399", 14)} Religious Integrity Guard</div>
        <div class="studio-kpi-value" style="font-size:1.2rem;color:#34d399;">Enforced · Immutable</div>
        <div class="studio-kpi-sub">Zero divine/prophet/angel depiction · Authentic audio</div>
      </div>
    </div>
    <div class="studio-card">
      <div class="studio-card-header"><h3 class="studio-card-title">Active Vertex AI Model Registry (Automatic Routing Enabled)</h3></div>
      <div class="studio-shot-grid">{model_cards}</div>
    </div>
    {sec_html}
    """


def load_asset_galleries(
    cfg: Settings,
    query: str = "",
    asset_type: str = "all",
    approved_only: bool = True,
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]], str | None, list[tuple[str, str]]]:
    """Returns (cards_html, image_gallery_items, video_dropdown_choices, default_video_path, audio_choices)."""
    atype = None if asset_type == "all" else asset_type
    presets_html = ""
    with session_scope(cfg) as session:
        items = AssetRepository(session).list_assets(
            asset_type=atype,
            approved_only=approved_only,
            search_query=query,
            limit=60,
        )
        try:
            presets = CommercialRepository(session).list_style_presets()
            if presets:
                p_cards = []
                for pr in presets:
                    swatches = "".join(
                        f'<span style="display:inline-block;width:13px;height:13px;border-radius:4px;background:{html.escape(c)};border:1px solid rgba(255,255,255,0.2);"></span>'
                        for c in (pr.color_palette_json or [])[:4]
                    )
                    p_cards.append(
                        f'<div class="studio-shot-card">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                        f'<span style="font-family:var(--font-mono);font-size:0.7rem;color:#f3d078;font-weight:700;text-transform:uppercase;">{html.escape(pr.production_mode)} STYLE PRESET</span>'
                        f'<div style="display:flex;gap:4px;">{swatches}</div></div>'
                        f'<div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:6px;font-size:0.9rem;">{html.escape(pr.name)}</div>'
                        f'<div style="font-size:0.76rem;color:#94a3b8;margin-top:4px;line-height:1.4;">{html.escape(pr.description[:120])}</div>'
                        f'<div style="font-family:var(--font-mono);font-size:0.68rem;color:#34d399;margin-top:6px;">Camera: {html.escape(pr.camera_language[:70])}</div></div>'
                    )
                presets_html = (
                    f'<div class="studio-card"><div class="studio-card-header">'
                    f'<div><span style="font-family:var(--font-mono);font-size:0.69rem;color:#d4a853;text-transform:uppercase;letter-spacing:0.06em;">Creative Memory &amp; Visual Identity</span>'
                    f'<h3 class="studio-card-title">Saved Studio Visual &amp; Spiritual Style Presets ({len(presets)})</h3></div></div>'
                    f'<div class="studio-shot-grid">{"".join(p_cards)}</div></div>'
                )
        except Exception:
            pass
        cards: list[str] = []
        img_gallery: list[tuple[str, str]] = []
        vid_choices: list[tuple[str, str]] = []
        for a in items:
            p = Path(a.local_cache_path) if a.local_cache_path else None
            exists = bool(p and p.exists())
            pill = "pill-completed" if a.quality_approved else "pill-review"
            q_pct = f"{float(a.quality_score or 0.0) * 100:.0f}%"
            icon_lbl = (
                f'{_svg_icon("film", "#38bdf8", 13)} VEO 3.1 VIDEO CLIP'
                if a.asset_type == "video_clip"
                else f'{_svg_icon("layers", "#f3d078", 13)} IMAGEN KEYFRAME'
            )
            tags_str = (a.semantic_tags_text or a.generation_prompt or "")[:95]
            sha_short = (a.content_hash_sha256 or "")[:10]
            cards.append(
                f'<div class="studio-shot-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<span style="font-family:var(--font-mono);font-size:0.71rem;font-weight:700;color:#f3d078;">{icon_lbl}</span>'
                f'<span class="studio-status-pill {pill}">QA {q_pct}</span></div>'
                f'<div style="font-size:0.81rem;color:#f8fafc;font-weight:600;margin-top:7px;line-height:1.4;">{html.escape(tags_str)}</div>'
                f'<div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:0.71rem;color:#94a3b8;margin-top:9px;padding-top:7px;border-top:1px solid rgba(255,255,255,0.06);">'
                f'<span>{html.escape(str(a.aspect_ratio))} · {float(a.duration_seconds or 0):.1f}s</span>'
                f'<span>SHA:{html.escape(sha_short)}</span>'
                f'<span style="color:#34d399;">Reused {a.usage_count}×</span></div></div>'
            )
            if exists and p is not None:
                if a.asset_type == "image":
                    img_gallery.append((str(p), f"QA {q_pct} · {tags_str[:45]}"))
                elif a.asset_type == "video_clip":
                    vid_choices.append((f"QA {q_pct} ({a.duration_seconds:.1f}s) — {tags_str[:65]}", str(p)))

    audio_choices: list[tuple[str, str]] = []
    rec_root = cfg.data_dir / "recitations"
    if rec_root.exists():
        for mp3 in sorted(rec_root.glob("*/*/*.mp3"))[:40]:
            surah_folder = mp3.parent.name
            rec_id = mp3.parent.parent.name
            rec_name = RECITER_CATALOG.get(rec_id, {}).get("name_english", rec_id)
            audio_choices.append((f"{rec_name} · {surah_folder} · {mp3.stem}", str(mp3)))

    cards_html = (
        f'{presets_html}<div class="studio-card"><div class="studio-card-header">'
        f'<div><span style="font-family:var(--font-mono);font-size:0.69rem;color:#38bdf8;text-transform:uppercase;letter-spacing:0.06em;">SHA-256 Deduplicated Media Vault</span>'
        f'<h3 class="studio-card-title">Matched Studio Assets ({len(cards)})</h3></div>'
        f'<span class="studio-status-pill pill-completed">{len(vid_choices)} Clips · {len(img_gallery)} Keyframes</span></div>'
        f'<div class="studio-shot-grid">{"".join(cards[:16])}</div></div>'
        if cards
        else render_status_banner_html("No Matching Assets", "Try broadening your search keyword or unchecking 'Approved Only'.", kind="info")
    )
    default_vid = vid_choices[0][1] if vid_choices else None
    return cards_html, img_gallery, vid_choices, default_vid, audio_choices


def get_universe_selector_choices(settings: Settings | None = None) -> list[tuple[str, str]]:
    """Returns persistent cinematic universes from MySQL for continuing stories and series."""
    from ayah.persistence.repositories import WorldAndLearningRepository

    cfg = settings or get_settings()
    out: list[tuple[str, str]] = [("✨ Create New Persistent Cinematic Universe Automatically", "")]
    try:
        with session_scope(cfg) as session:
            for u in WorldAndLearningRepository(session).list_universes(limit=40):
                out.append((f"🌌 {u.name} · [{u.episode_count} Ep · {u.slug}]", u.slug))
    except Exception:
        pass
    return out


def render_world_and_reasoning_html(info: dict[str, Any] | None) -> str:
    """Renders Persistent World Model, Story Graph Causality, Media Provenance, Blind Review & Version History."""
    if not info or not info.get("production_id"):
        return ""
    ver = int(info.get("current_version") or 1)
    prov = str(info.get("media_provenance") or "OFFLINE_FIXTURE")
    cr = info.get("creative_reasoning") or {}
    sel = cr.get("selected_treatment") or {}
    cands = cr.get("candidates") or []
    ents = info.get("world_entities") or []
    sg = info.get("story_graph") or []
    acts = info.get("acts") or []
    versions = info.get("versions") or []
    cfr = info.get("complete_film_review") or {}

    if not (sel or ents or versions or cfr or sg):
        return ""

    cand_chips = "".join(
        f'<span class="studio-status-pill {"pill-completed" if c.get("treatment_id") == sel.get("treatment_id") else "pill-generating"}" style="margin-right:6px;">'
        f'{html.escape(str(c.get("title", ""))[:30])}: {float(c.get("composite_score", 0)):.3f}</span>'
        for c in cands[:3]
    )
    ent_cards = "".join(
        f'<div class="studio-shot-card">'
        f'<div style="font-size:0.7rem;color:#38bdf8;text-transform:uppercase;font-weight:700;">{html.escape(str(e.get("entity_type", "")))}</div>'
        f'<div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:3px;">{html.escape(str(e.get("canonical_name", "")))}</div>'
        f'<div style="font-size:0.74rem;color:#94a3b8;margin-top:4px;line-height:1.4;">{html.escape(str(e.get("identity_signature", ""))[:140])}</div></div>'
        for e in ents[:6]
    )
    sg_contras = [c for n in sg for c in (n.get("contradictions") or [])]
    sg_banner = (
        f'<div style="margin-top:8px;font-size:0.78rem;color:{"#34d399" if not sg_contras else "#fbbf24"};">'
        f'<strong>Story Graph Causality:</strong> {len(sg)} causal beats · '
        f'{"0 contradictions" if not sg_contras else f"{len(sg_contras)} contradiction(s)"}</div>'
        if sg else ""
    )
    blind = (cfr.get("blind_evaluation") or {}) if cfr else {}
    blind_html = (
        f'<div style="margin-top:8px;background:rgba(56,189,248,0.08);border:1px solid rgba(56,189,248,0.3);border-radius:10px;padding:9px 13px;font-size:0.79rem;color:#e2e8f0;">'
        f'<strong style="color:#38bdf8;">Blind Interpretation ({html.escape(str(blind.get("evaluator_mode", "")))}):</strong> '
        f'{html.escape(str(blind.get("observed_events_summary", "")))}</div>'
        if blind and blind.get("observed_events_summary") else ""
    )
    ver_badges = " → ".join(f"v{v['version_number']} ({html.escape(str(v.get('instruction', ''))[:28])})" for v in versions[-5:])
    cfr_html = (
        f'<div style="margin-top:10px;background:rgba(16,185,129,0.09);border:1px solid rgba(16,185,129,0.35);border-radius:11px;padding:10px 14px;font-size:0.81rem;color:#e2e8f0;">'
        f'<strong style="color:#34d399;">Whole-Film Review ({float(cfr.get("overall_experience_score") or 0.0) * 100.0:.1f}% · {html.escape(prov)}):</strong> '
        f'{html.escape(str(cfr.get("summary", "")))}</div>'
        if cfr else ""
    )
    acts_str = " · ".join(f"{a['title']} ({a['planned_duration_seconds']:.0f}s)" for a in acts[:5])

    return f"""
    <div class="studio-card" style="border-color:rgba(56,189,248,0.35);">
      <div class="studio-card-header">
        <div>
          <span style="font-size:0.72rem;color:#38bdf8;font-weight:700;text-transform:uppercase;">World, Story Graph &amp; Version Inspector · v{ver} · {html.escape(prov)}</span>
          <h3 class="studio-card-title">Characters, World Continuity &amp; Creative Direction</h3>
        </div>
        <div>{cand_chips}</div>
      </div>
      {f'<div style="font-size:0.83rem;color:#cbd5e1;margin-bottom:8px;"><strong>Selected Treatment ({html.escape(str(sel.get("title", "")))}):</strong> {html.escape(str(sel.get("creative_angle", "")))}</div>' if sel else ''}
      {f'<div style="font-size:0.76rem;color:#f3d078;margin-bottom:6px;">Acts: {html.escape(acts_str)}</div>' if acts_str else ''}
      {sg_banner}
      {f'<div class="studio-shot-grid">{ent_cards}</div>' if ent_cards else ''}
      {blind_html}
      {cfr_html}
      {f'<div style="margin-top:9px;font-size:0.74rem;color:#94a3b8;">Version History: {ver_badges}</div>' if ver_badges else ''}
    </div>
    """


def get_unfinished_production_choices(settings: Settings | None = None) -> list[tuple[str, str]]:
    """Returns unfinished (paused / awaiting_review) productions for one-click continuation on HOME."""
    cfg = settings or get_settings()
    out: list[tuple[str, str]] = []
    try:
        with session_scope(cfg) as session:
            for r in ProductionRepository(session).list_productions(limit=40):
                if r.state in ("paused", "awaiting_review", "planning", "generating"):
                    dur_s = f"{r.total_duration_seconds:.0f}s" if r.total_duration_seconds else "Plan"
                    out.append((f"{r.title[:65]} · [{r.state.replace('_', ' ').title()} · {dur_s}]", r.id))
    except Exception:
        pass
    return out


def render_library_worlds_html(settings: Settings | None = None) -> str:
    """Renders Persistent Characters, Vehicles/Objects, Locations & Universes for the LIBRARY view."""
    from ayah.persistence.repositories import WorldAndLearningRepository

    cfg = settings or get_settings()
    cards: list[str] = []
    try:
        with session_scope(cfg) as session:
            wrepo = WorldAndLearningRepository(session)
            for vi in wrepo.list_visual_identity_records(limit=24):
                sig_tag = "Perceptual Ref Verified" if vi.perceptual_signature_json else "Identity Spec Active"
                cards.append(
                    f'<div class="studio-shot-card">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                    f'<span style="font-size:0.71rem;font-weight:700;color:#38bdf8;text-transform:uppercase;">{html.escape(vi.category)}</span>'
                    f'<span class="studio-status-pill pill-completed">{sig_tag}</span></div>'
                    f'<div style="font-family:var(--font-display);font-weight:700;color:#f8fafc;margin-top:6px;font-size:0.92rem;">{html.escape(vi.canonical_name)}</div>'
                    f'<div style="font-size:0.76rem;color:#cbd5e1;margin-top:4px;line-height:1.4;">{html.escape(vi.physical_geometry_spec[:120])}</div>'
                    f'<div style="font-size:0.72rem;color:#94a3b8;margin-top:4px;">{html.escape(vi.surface_and_wardrobe_spec[:100])}</div></div>'
                )
    except Exception:
        pass
    if not cards:
        return ""
    return (
        f'<div class="studio-card"><div class="studio-card-header">'
        f'<div><h3 class="studio-card-title">Persistent Characters, Vehicles &amp; World Locations ({len(cards)})</h3></div></div>'
        f'<div class="studio-shot-grid">{"".join(cards[:12])}</div></div>'
    )











