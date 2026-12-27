"""Typer CLI command interface for Ayah Studio."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from ayah.config import WORKSPACE_ROOT, get_settings
from ayah.knowledge.quran import QuranKnowledgeManager
from ayah.knowledge.recitation import RecitationManager
from ayah.knowledge.spiritual import SpiritualExegesisManager
from ayah.knowledge.tafsir import TafsirManager
from ayah.knowledge.translation import TranslationManager
from ayah.persistence.database import check_database_health, session_scope
from ayah.persistence.repositories import (
    AssetRepository,
    BudgetRepository,
    ProductionRepository,
)
from ayah.pipeline import ProductionOrchestrator
from ayah.providers.registry import ModelRegistry
from ayah.providers.storage import CloudStorageManager

app = typer.Typer(
    name="ayah",
    help="Ayah Studio — Autonomous Cinematic Video Production Engine",
    no_args_is_help=True,
)
models_app = typer.Typer(help="Inspect and verify configured Vertex AI models.")
db_app = typer.Typer(help="Manage MySQL database schema migrations and health.")
quran_app = typer.Typer(help="Sync and verify authoritative Quran knowledge datasets.")
assets_app = typer.Typer(help="Inspect and manage the persistent cinematic asset library.")

app.add_typer(models_app, name="models")
app.add_typer(db_app, name="db")
app.add_typer(quran_app, name="quran")
app.add_typer(assets_app, name="assets")

console = Console()


@app.command("doctor")
def doctor() -> None:
    """Run comprehensive configuration, MySQL, FFmpeg/libass, GCS, and Vertex AI diagnostics."""
    settings = get_settings()
    config_errors = settings.validate_operational_readiness()
    db_health = check_database_health(settings)
    gcs_health = CloudStorageManager(settings).verify_storage_access()
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")

    report = {
        "app_name": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "workspace": str(WORKSPACE_ROOT),
        "python_version": sys.version.split()[0],
        "ffmpeg_available": bool(ffmpeg_bin),
        "ffprobe_available": bool(ffprobe_bin),
        "config_valid": len(config_errors) == 0,
        "config_errors": config_errors,
        "mysql": db_health,
        "gcs": gcs_health,
        "configured_models": {
            role: {"model_id": mid, "location": loc, "temperature": temp}
            for role, (mid, loc, temp) in settings.configured_models_by_role().items()
        },
        "budget_limits": {
            "max_production_cost_usd": settings.MAX_PRODUCTION_COST_USD,
            "max_daily_cost_usd": settings.MAX_DAILY_COST_USD,
        },
    }
    console.print_json(json.dumps(report, indent=2, default=str))
    if config_errors or not db_health.get("ok") or not gcs_health.get("ok"):
        raise typer.Exit(code=1)


@models_app.command("list")
def models_list() -> None:
    """List all configured Vertex AI models, locations, modalities, and pricing."""
    settings = get_settings()
    specs = ModelRegistry(settings).list_configured_specs()
    table = Table(title="Ayah Studio — Configured Vertex AI Model Registry")
    table.add_column("Role", style="cyan")
    table.add_column("Model ID", style="green")
    table.add_column("Location")
    table.add_column("Modalities")
    table.add_column("Max Clip (s)")
    table.add_column("Pricing")
    for s in specs:
        table.add_row(
            s.role,
            s.model_id,
            s.configured_location,
            ", ".join(s.modalities),
            str(s.max_clip_duration_seconds or "-"),
            json.dumps(s.pricing_config),
        )
    console.print(table)


@models_app.command("verify")
def models_verify() -> None:
    """Verify live Vertex AI endpoint accessibility for all configured models and persist status."""
    settings = get_settings()
    specs = ModelRegistry(settings).verify_all_configured_models(persist=True)
    out = [s.model_dump(mode="json") for s in specs]
    console.print_json(json.dumps(out, indent=2))
    if any(s.availability_status != "verified" for s in specs):
        raise typer.Exit(code=1)


@db_app.command("migrate")
def db_migrate() -> None:
    """Execute Alembic schema migrations up to head against MySQL ayah_studio."""
    alembic_bin = Path(sys.executable).parent / "alembic"
    cmd = [str(alembic_bin), "upgrade", "head"]
    proc = subprocess.run(
        cmd, cwd=str(WORKSPACE_ROOT), capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        console.print(f"[red]Migration failed:[/red] {proc.stderr}")
        raise typer.Exit(code=1)
    health = check_database_health(get_settings())
    console.print_json(
        json.dumps(
            {"status": "migrated", "table_count": health.get("table_count", 0), "health": health},
            indent=2,
        )
    )


@db_app.command("status")
def db_status() -> None:
    """Inspect MySQL database connection, character set, and migrated tables."""
    health = check_database_health(get_settings())
    console.print_json(json.dumps(health, indent=2))
    if not health.get("ok"):
        raise typer.Exit(code=1)


@quran_app.command("sync")
def quran_sync(
    surah: Optional[int] = typer.Option(
        None, "--surah", help="Specific Surah number (1-114) to sync full text/translations/tafsir."
    ),
) -> None:
    """Sync the 114-Surah index and verified Arabic text, English/Bengali translations, and Tafsir."""
    settings = get_settings()
    qm = QuranKnowledgeManager(settings)
    tm = TranslationManager(settings)
    tfm = TafsirManager(settings)
    spm = SpiritualExegesisManager(settings)
    rm = RecitationManager(settings)

    index_count = qm.sync_all_surah_metadata()
    rm.ensure_reciter_registered(settings.DEFAULT_RECITER)
    sp_stats = spm.ingest_pdf_into_mysql(force_reingest=False)
    target_surahs = [surah] if surah else [1, 112, 55]
    synced_details = []
    for s_num in target_surahs:
        txt_info = qm.sync_surah_text(s_num)
        tr_info = tm.sync_surah_translations(s_num)
        tf_info = tfm.sync_surah_tafsir(s_num)
        synced_details.append(
            {
                "surah": s_num,
                "text": txt_info,
                "translations": tr_info,
                "tafsir": tf_info,
            }
        )
    console.print_json(
        json.dumps(
            {
                "status": "synced",
                "surah_index_count": index_count,
                "spiritual_exegesis_corpus": sp_stats,
                "synced_surahs": synced_details,
            },
            indent=2,
        )
    )


@quran_app.command("verify")
def quran_verify(
    surah: Optional[int] = typer.Option(
        None, "--surah", help="Verify a specific Surah (defaults to all synced Surahs)."
    ),
) -> None:
    """Verify SHA-256 immutability, exact verse count, and consecutive verse ordering."""
    settings = get_settings()
    qm = QuranKnowledgeManager(settings)
    if surah is not None:
        res = qm.verify_surah_integrity(surah)
    else:
        res = qm.verify_all_synced_surahs()
    console.print_json(json.dumps(res, indent=2))
    if not res.get("passed"):
        raise typer.Exit(code=1)


@app.command("estimate")
def estimate(
    surah: int = typer.Option(55, "--surah", help="Surah number (1-114)"),
    ayah_start: Optional[int] = typer.Option(None, "--ayah-start", help="Starting Ayah number"),
    ayah_end: Optional[int] = typer.Option(None, "--ayah-end", help="Ending Ayah number"),
    max_shots: Optional[int] = typer.Option(None, "--max-shots", help="Optional shot count override"),
) -> None:
    """Compute pre-production cost estimate and adaptive budget plan for a Surah or Ayah range."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.estimate_surah(
        surah_number=surah,
        ayah_start=ayah_start,
        ayah_end=ayah_end,
        max_shots_override=max_shots,
    )
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("generate")
def generate(
    surah: Optional[int] = typer.Option(None, "--surah", help="Surah number (1-114) for Quran mode"),
    ayah_start: Optional[int] = typer.Option(None, "--ayah-start", help="Starting Ayah number"),
    ayah_end: Optional[int] = typer.Option(None, "--ayah-end", help="Ending Ayah number"),
    prompt: Optional[str] = typer.Option(None, "--prompt", help="Creative prompt for general mode or Quran instructions"),
    duration: float = typer.Option(8.0, "--duration", help="Target duration in seconds for general mode"),
    quality: Optional[str] = typer.Option(None, "--quality", help="Quality mode (draft, standard, maximum)"),
    reciter: Optional[str] = typer.Option(None, "--reciter", help="Reciter identifier"),
    max_shots: Optional[int] = typer.Option(None, "--max-shots", help="Optional maximum shots to generate"),
    flagship_plan_only: bool = typer.Option(
        False, "--flagship-plan-only", help="Prepare flagship storyboard & package without paid clip generation"
    ),
) -> None:
    """Generate a complete Quranic or general-purpose cinematic production."""
    orchestrator = ProductionOrchestrator(get_settings())
    if surah is not None:
        if flagship_plan_only:
            res = orchestrator.prepare_flagship_package(
                surah_number=surah,
                ayah_start=ayah_start,
                ayah_end=ayah_end,
                max_shots=max_shots or 12,
            )
        else:
            res = orchestrator.run_quran_production(
                surah_number=surah,
                ayah_start=ayah_start,
                ayah_end=ayah_end,
                reciter_id=reciter,
                quality_mode=quality,
                user_instructions=prompt or "",
                max_shots_override=max_shots,
            )
    elif prompt:
        res = orchestrator.run_general_production(
            prompt=prompt,
            duration_seconds=duration,
            quality_mode=quality,
        )
    else:
        console.print("[red]Error:[/red] Provide either --surah <1..114> or --prompt <text>.")
        raise typer.Exit(code=1)

    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("status")
def status(limit: int = typer.Option(20, "--limit", help="Maximum recent productions to list")) -> None:
    """List recent productions, active jobs, states, and expenditure."""
    settings = get_settings()
    with session_scope(settings) as session:
        runs = ProductionRepository(session).list_productions(limit=limit)
        daily_spend = BudgetRepository(session).get_daily_spend_and_active_reservations()
        items = [
            {
                "production_id": r.id,
                "title": r.title,
                "mode": r.production_mode,
                "state": r.state,
                "duration_seconds": r.total_duration_seconds,
                "estimated_cost_usd": r.estimated_cost_usd,
                "actual_cost_usd": r.actual_cost_usd,
                "quality_score": r.quality_score,
                "human_review_status": r.human_review_status,
                "final_video_path": r.final_video_path,
            }
            for r in runs
        ]
    console.print_json(
        json.dumps(
            {
                "daily_spend_usd": daily_spend,
                "max_daily_cost_usd": settings.MAX_DAILY_COST_USD,
                "productions": items,
            },
            indent=2,
            default=str,
        )
    )


@app.command("inspect")
def inspect_cmd(
    production_id: str = typer.Argument(..., help="Production ID to inspect"),
) -> None:
    """Inspect complete storyboard, shots, quality status, checkpoints, and output artifacts."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.inspect_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("resume")
def resume_cmd(
    production_id: str = typer.Argument(..., help="Production ID to resume"),
) -> None:
    """Resume an interrupted or paused production from its last valid checkpoint."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.resume_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("pause")
def pause_cmd(
    production_id: str = typer.Argument(..., help="Production ID to pause"),
) -> None:
    """Safely pause an active production."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.pause_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("cancel")
def cancel_cmd(
    production_id: str = typer.Argument(..., help="Production ID to cancel"),
) -> None:
    """Safely cancel an active or paused production and release unconsumed budget."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.cancel_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("revise")
def revise_cmd(
    production_id: str = typer.Argument(..., help="Production ID to revise"),
    instruction: str = typer.Option(..., "--instruction", "-i", help="Natural-language director instruction"),
) -> None:
    """Apply a surgical natural-language creative revision while preserving approved material."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.apply_natural_language_revision(production_id, instruction)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("undo")
def undo_cmd(
    production_id: str = typer.Argument(..., help="Production ID to undo last revision"),
) -> None:
    """Undo the most recent natural-language revision and restore the prior version."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.undo_last_revision(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("worlds")
def worlds_cmd() -> None:
    """List persistent cinematic universes and their canon entities."""
    from ayah.persistence.repositories import WorldAndLearningRepository

    settings = get_settings()
    with session_scope(settings) as session:
        wrepo = WorldAndLearningRepository(session)
        universes = [
            {
                "universe_id": u.id,
                "slug": u.slug,
                "name": u.name,
                "episode_count": u.episode_count,
                "entities": [
                    {"type": e.entity_type, "name": e.canonical_name, "signature": e.identity_signature[:120]}
                    for e in wrepo.list_world_entities(u.id)
                ],
            }
            for u in wrepo.list_universes()
        ]
    console.print_json(json.dumps({"universe_count": len(universes), "universes": universes}, indent=2))


@app.command("benchmarks")
def benchmarks_cmd() -> None:
    """Prepare and verify all 4 Mandatory UACI Quality Demonstrations offline ($0.00 live spend)."""
    from ayah.benchmarks import run_all_mandatory_benchmarks

    res = run_all_mandatory_benchmarks(get_settings())
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("render")
def render_cmd(
    production_id: str = typer.Argument(..., help="Production ID to render"),
) -> None:
    """Normalize segments and render the final master MP4 with FFmpeg."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.render_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("review")
def review_cmd(
    production_id: str = typer.Argument(..., help="Production ID to review"),
    approve: bool = typer.Option(True, "--approve/--reject", help="Approve or reject for publication"),
    notes: str = typer.Option(
        "Verified religious integrity, recitation accuracy, and visual quality.",
        "--notes",
        help="Review notes",
    ),
) -> None:
    """Record human and religious review approval for a completed production."""
    orchestrator = ProductionOrchestrator(get_settings())
    app_res = orchestrator.publisher.approve_production(
        production_id,
        religious_approved=approve,
        technical_approved=approve,
        publish_approved=approve,
        notes=notes,
    )
    info = orchestrator.inspect_production(production_id)
    console.print_json(
        json.dumps({"review_approval": app_res, "production": info}, indent=2, default=str)
    )


@app.command("export")
def export_cmd(
    production_id: str = typer.Argument(..., help="Production ID to export"),
    format_name: str = typer.Option("all", "--format", help="Target format (all, youtube, youtube_shorts, facebook, instagram_reels, tiktok, square)"),
) -> None:
    """Export platform-specific aspect-ratio videos and publication manifest."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.publisher.export_production(production_id, format_filter=format_name)
    console.print_json(json.dumps(res, indent=2, default=str))


@app.command("publish")
def publish_cmd(
    production_id: str = typer.Argument(..., help="Production ID to publish"),
) -> None:
    """Publish an approved production to configured platforms or generate ready-to-upload packages."""
    orchestrator = ProductionOrchestrator(get_settings())
    res = orchestrator.publisher.publish_production(production_id)
    console.print_json(json.dumps(res, indent=2, default=str))


@assets_app.command("list")
def assets_list(
    asset_type: Optional[str] = typer.Option(None, "--type", help="Filter by asset_type (video_clip, image)"),
    search: str = typer.Option("", "--search", help="Filter by prompt/tag keyword"),
) -> None:
    """List reusable assets in the persistent cinematic asset library."""
    settings = get_settings()
    with session_scope(settings) as session:
        items = AssetRepository(session).list_assets(
            asset_type=asset_type, search_query=search, limit=100
        )
        out = [
            {
                "asset_id": a.id,
                "asset_type": a.asset_type,
                "model_id": a.model_id,
                "sha256": a.content_hash_sha256[:16],
                "duration_seconds": a.duration_seconds,
                "aspect_ratio": a.aspect_ratio,
                "quality_score": a.quality_score,
                "quality_approved": a.quality_approved,
                "usage_count": a.usage_count,
                "tags": a.semantic_tags_text,
                "local_cache_path": a.local_cache_path,
                "gcs_uri": a.gcs_uri,
            }
            for a in items
        ]
    console.print_json(json.dumps({"asset_count": len(out), "assets": out}, indent=2))


@app.command("dashboard")
def dashboard_cmd(
    host: Optional[str] = typer.Option(None, "--host", help="Host interface to bind"),
    port: Optional[int] = typer.Option(None, "--port", help="Port to bind (e.g. 8001)"),
) -> None:
    """Launch the personal Gradio production dashboard on localhost."""
    from ayah.dashboard import launch_dashboard

    launch_dashboard(get_settings(), host=host, port=port)


if __name__ == "__main__":
    app()



