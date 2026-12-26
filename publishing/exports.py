"""Multi-platform export profiles, aspect-ratio-aware rendering, and approval-gated publishing."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ayah.config import Settings, get_settings
from ayah.persistence.database import session_scope, utcnow
from ayah.persistence.models import (
    ExportProfileRecord,
    PlatformAccountRecord,
    ProductionRunRecord,
    PublicationApprovalRecord,
    PublicationDraftRecord,
    PublicationJobRecord,
    PublicationStatusHistoryRecord,
    PublishedVideoReferenceRecord,
)
from ayah.publishing.meta import MetaPublisher
from ayah.publishing.tiktok import TikTokPublisher
from ayah.publishing.youtube import YouTubePublisher

logger = logging.getLogger("ayah.publishing.exports")

PLATFORM_EXPORT_PROFILES: dict[str, dict[str, Any]] = {
    "youtube": {
        "platform": "youtube",
        "aspect_ratio": "16:9",
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "max_duration_seconds": None,
    },
    "youtube_shorts": {
        "platform": "youtube_shorts",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "max_duration_seconds": 180,
    },
    "facebook": {
        "platform": "facebook",
        "aspect_ratio": "16:9",
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "max_duration_seconds": None,
    },
    "facebook_reels": {
        "platform": "facebook_reels",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "max_duration_seconds": 90,
    },
    "instagram_reels": {
        "platform": "instagram_reels",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "max_duration_seconds": 90,
    },
    "tiktok": {
        "platform": "tiktok",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "max_duration_seconds": 600,
    },
    "square": {
        "platform": "archival_square",
        "aspect_ratio": "1:1",
        "width": 1080,
        "height": 1080,
        "fps": 24,
        "max_duration_seconds": None,
    },
    "archival": {
        "platform": "local_archival",
        "aspect_ratio": "16:9",
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "max_duration_seconds": None,
    },
}


class ExportAndPublishManager:
    """Manages multi-platform aspect-ratio exports, human approval gates, and official API publishing."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.youtube = YouTubePublisher(self.settings)
        self.meta = MetaPublisher(self.settings)
        self.tiktok = TikTokPublisher(self.settings)

    def ensure_profiles_seeded(self) -> None:
        with session_scope(self.settings) as session:
            for slug, p in PLATFORM_EXPORT_PROFILES.items():
                stmt = select(ExportProfileRecord).where(ExportProfileRecord.slug == slug)
                if session.execute(stmt).scalar_one_or_none() is None:
                    session.add(
                        ExportProfileRecord(
                            slug=slug,
                            platform=p["platform"],
                            aspect_ratio=p["aspect_ratio"],
                            width=p["width"],
                            height=p["height"],
                            fps=p["fps"],
                            max_duration_seconds=p["max_duration_seconds"],
                        )
                    )
            accounts = [
                ("youtube", self.settings.YOUTUBE_CLIENT_ID, self.settings.YOUTUBE_ENABLED, self.youtube.is_configured()),
                ("facebook", self.settings.FACEBOOK_PAGE_ID, self.settings.FACEBOOK_ENABLED, self.meta.is_facebook_configured()),
                ("instagram", self.settings.INSTAGRAM_ACCOUNT_ID, self.settings.INSTAGRAM_ENABLED, self.meta.is_instagram_configured()),
                ("tiktok", self.settings.TIKTOK_CLIENT_KEY, self.settings.TIKTOK_ENABLED, self.tiktok.is_configured()),
            ]
            for plat, ident, enabled, configured in accounts:
                stmt_a = select(PlatformAccountRecord).where(PlatformAccountRecord.platform == plat)
                acc = session.execute(stmt_a).scalar_one_or_none()
                if acc is None:
                    session.add(
                        PlatformAccountRecord(
                            platform=plat,
                            account_identifier=ident[:128] if ident else "",
                            enabled=enabled,
                            credentials_configured=configured,
                        )
                    )
                else:
                    acc.enabled = enabled
                    acc.credentials_configured = configured

    def export_production(
        self,
        production_id: str,
        format_filter: str = "all",
    ) -> dict[str, Any]:
        """Generates platform-specific exports (16:9, 9:16, 1:1) without cutting Quranic verses mid-ayah."""
        self.ensure_profiles_seeded()
        with session_scope(self.settings) as session:
            run = session.get(ProductionRunRecord, production_id)
            if run is None:
                raise ValueError(f"Production '{production_id}' not found.")
            if not run.final_video_path or not Path(run.final_video_path).exists():
                raise ValueError(f"Production '{production_id}' does not have a rendered master video yet.")

            src_video = Path(run.final_video_path)
            prod_title = run.title
            prod_mode = run.production_mode
            surah_num = run.surah_number
            ayah_start = run.ayah_start
            ayah_end = run.ayah_end
            dur = float(run.total_duration_seconds)
            ass_path = run.subtitle_ass_path
            srt_path = run.subtitle_srt_path
            thumb_path = run.thumbnail_path

        export_dir = src_video.parent / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)

        target_profiles = (
            list(PLATFORM_EXPORT_PROFILES.keys())
            if format_filter == "all"
            else [k for k in PLATFORM_EXPORT_PROFILES if k == format_filter or PLATFORM_EXPORT_PROFILES[k]["aspect_ratio"] == format_filter]
        )
        if not target_profiles:
            target_profiles = ["youtube", "youtube_shorts", "square", "archival"]

        rendered_by_ratio: dict[str, Path] = {"16:9": src_video}
        for ar, (w, h) in [("9:16", (1080, 1920)), ("1:1", (1080, 1080))]:
            if any(PLATFORM_EXPORT_PROFILES[p]["aspect_ratio"] == ar for p in target_profiles):
                ar_out = export_dir / f"master_{ar.replace(':', 'x')}.mp4"
                if not ar_out.exists():
                    # Aspect-ratio-aware center-weighted framing without stretching
                    vf = (
                        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
                        f"crop={w}:{h},format=yuv420p"
                    )
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-i",
                            str(src_video),
                            "-vf",
                            vf,
                            "-c:v",
                            "libx264",
                            "-preset",
                            "fast",
                            "-crf",
                            "19",
                            "-c:a",
                            "copy",
                            "-movflags",
                            "+faststart",
                            str(ar_out),
                        ],
                        check=True,
                        capture_output=True,
                    )
                rendered_by_ratio[ar] = ar_out

        attribution = (
            f"Quranic Text: Tanzil Uthmani ({self.settings.QURAN_TEXT_SOURCE}) | "
            f"Translations: {self.settings.QURAN_TRANSLATION_SOURCE} | "
            f"Tafsir Context: {self.settings.TAFSIR_SOURCE} | "
            f"Recitation: {self.settings.DEFAULT_RECITER} ({self.settings.RECITATION_SOURCE})"
            if prod_mode == "quran"
            else "Produced with Ayah Studio (Google Vertex AI)"
        )
        ai_disclosure = (
            "Visual Disclosure: The nature and atmospheric visuals in this video were generated "
            "using AI (Google Vertex AI Veo/Imagen) as symbolic contemplation aids. In Quran mode, "
            "all Quranic text and audio recitation are 100% authentic, verified, and unaltered human/authoritative sources."
        )
        description = (
            f"{prod_title}\n\n"
            f"A contemplative visual reflection created for Tadabbur.\n\n"
            f"Source Attribution:\n{attribution}\n\n"
            f"{ai_disclosure}"
        )

        exports_manifest: dict[str, Any] = {}
        tags = (
            ["Quran", "Tadabbur", f"Surah{surah_num}", "QuranRecitation", "AyahStudio"]
            if prod_mode == "quran"
            else ["Cinematic", "AyahStudio", "Documentary"]
        )

        with session_scope(self.settings) as session:
            for slug in target_profiles:
                p_cfg = PLATFORM_EXPORT_PROFILES[slug]
                ar = p_cfg["aspect_ratio"]
                max_d = p_cfg["max_duration_seconds"]
                v_file = rendered_by_ratio.get(ar, src_video)
                plat_dir = export_dir / slug
                plat_dir.mkdir(parents=True, exist_ok=True)
                dest_v = plat_dir / f"{slug}_{production_id[:8]}.mp4"
                if not dest_v.exists():
                    shutil.copy2(v_file, dest_v)
                if srt_path and Path(srt_path).exists():
                    shutil.copy2(srt_path, plat_dir / "captions.srt")
                if ass_path and Path(ass_path).exists():
                    shutil.copy2(ass_path, plat_dir / "captions.ass")
                if thumb_path and Path(thumb_path).exists():
                    shutil.copy2(thumb_path, plat_dir / "thumbnail.jpg")

                dur_ok = True if max_d is None else (dur <= max_d)
                note = (
                    "Ready for platform upload."
                    if dur_ok
                    else f"Full recitation preserved ({dur:.1f}s > {max_d}s platform limit); verses are never cut mid-ayah."
                )
                exports_manifest[slug] = {
                    "platform": p_cfg["platform"],
                    "aspect_ratio": ar,
                    "resolution": f"{p_cfg['width']}x{p_cfg['height']}",
                    "video_path": str(dest_v),
                    "duration_seconds": dur,
                    "within_platform_duration_limit": dur_ok,
                    "note": note,
                }

                draft = PublicationDraftRecord(
                    production_id=production_id,
                    platform=p_cfg["platform"],
                    title=prod_title,
                    description=description,
                    tags_json=tags,
                    captions_summary=f"Synchronized subtitles ({self.settings.SUBTITLE_LANGUAGES})",
                    source_attribution=attribution,
                    ai_disclosure=ai_disclosure,
                    export_video_path=str(dest_v),
                    thumbnail_path=thumb_path,
                    status="ready",
                )
                session.add(draft)

        manifest_path = export_dir / "publication_manifest.json"
        manifest_payload = {
            "production_id": production_id,
            "title": prod_title,
            "description": description,
            "tags": tags,
            "source_attribution": attribution,
            "ai_visual_disclosure": ai_disclosure,
            "exports": exports_manifest,
        }
        manifest_path.write_text(
            json.dumps(manifest_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return {
            "manifest_path": str(manifest_path),
            "export_dir": str(export_dir),
            "exports": exports_manifest,
        }

    def approve_production(
        self,
        production_id: str,
        *,
        reviewer: str = "owner",
        religious_approved: bool = True,
        technical_approved: bool = True,
        publish_approved: bool = True,
        notes: str = "Approved after human review.",
    ) -> dict[str, Any]:
        with session_scope(self.settings) as session:
            run = session.get(ProductionRunRecord, production_id)
            if run is None:
                raise ValueError(f"Production '{production_id}' not found.")
            run.religious_review_status = "approved" if religious_approved else "rejected"
            run.human_review_status = "approved" if publish_approved else "rejected"
            run.human_review_notes = notes
            app = PublicationApprovalRecord(
                production_id=production_id,
                reviewer=reviewer,
                religious_review_approved=religious_approved,
                technical_review_approved=technical_approved,
                publish_approved=publish_approved,
                notes=notes,
            )
            session.add(app)
            return {
                "production_id": production_id,
                "religious_review_status": run.religious_review_status,
                "human_review_status": run.human_review_status,
                "publish_approved": publish_approved,
            }

    def publish_production(
        self,
        production_id: str,
        platforms: list[str] | None = None,
    ) -> dict[str, Any]:
        """Executes approval-gated publishing across configured platforms or stages upload packages."""
        with session_scope(self.settings) as session:
            run = session.get(ProductionRunRecord, production_id)
            if run is None:
                raise ValueError(f"Production '{production_id}' not found.")
            if self.settings.REQUIRE_PUBLISH_APPROVAL and run.human_review_status != "approved":
                raise PermissionError(
                    f"Production '{production_id}' cannot be published before human & religious review approval "
                    f"(current status: {run.human_review_status}). Run 'ayah review {production_id} --approve' first."
                )
            prod_title = run.title

        export_res = self.export_production(production_id, format_filter="all")
        exports = export_res["exports"]
        target_platforms = platforms or ["youtube", "facebook", "instagram_reels", "tiktok"]
        results: dict[str, Any] = {}

        for plat in target_platforms:
            exp_info = exports.get(plat) or exports.get("youtube")
            vpath = exp_info["video_path"]
            pkg_dir = Path(vpath).parent
            if plat in ("youtube", "youtube_shorts"):
                res = self.youtube.publish_video(
                    video_path=vpath,
                    title=prod_title,
                    description=f"{prod_title} — Produced with Ayah Studio",
                    tags=["Quran", "AyahStudio"],
                    package_dir=pkg_dir,
                )
            elif plat in ("facebook", "facebook_reels"):
                res = self.meta.publish_facebook_video(
                    video_path=vpath,
                    title=prod_title,
                    description=prod_title,
                    package_dir=pkg_dir,
                )
            elif plat == "instagram_reels":
                res = self.meta.publish_instagram_reel(
                    video_path=vpath,
                    caption=prod_title,
                    package_dir=pkg_dir,
                )
            elif plat == "tiktok":
                res = self.tiktok.publish_video(
                    video_path=vpath,
                    title=prod_title,
                    package_dir=pkg_dir,
                )
            else:
                res = {
                    "status": "package_ready",
                    "platform": plat,
                    "configured": False,
                    "package_path": str(pkg_dir),
                }

            with session_scope(self.settings) as session:
                job = PublicationJobRecord(
                    production_id=production_id,
                    platform=plat,
                    status=res["status"],
                    package_path=res.get("package_path"),
                    external_post_id=res.get("external_id"),
                    external_url=res.get("external_url"),
                    completed_at=utcnow(),
                )
                session.add(job)
                session.flush()
                session.add(
                    PublicationStatusHistoryRecord(
                        job_id=job.id,
                        status=res["status"],
                        message=res.get("message", "Completed"),
                    )
                )
                if res.get("external_id"):
                    session.add(
                        PublishedVideoReferenceRecord(
                            production_id=production_id,
                            platform=plat,
                            external_id=res["external_id"],
                            external_url=res.get("external_url", ""),
                        )
                    )
            results[plat] = res

        return {
            "production_id": production_id,
            "manifest_path": export_res["manifest_path"],
            "platforms": results,
        }



