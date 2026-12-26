"""Official Meta Graph API publishing adapter for Facebook Page Videos, Reels, and Instagram Reels."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx

from ayah.config import Settings, get_settings

logger = logging.getLogger("ayah.publishing.meta")


class MetaPublisher:
    """Publishes approved videos to Facebook and Instagram via the official Meta Graph API."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_facebook_configured(self) -> bool:
        return bool(
            self.settings.FACEBOOK_ENABLED
            and self.settings.FACEBOOK_PAGE_ID
            and self.settings.FACEBOOK_ACCESS_TOKEN
        )

    def is_instagram_configured(self) -> bool:
        return bool(
            self.settings.INSTAGRAM_ENABLED
            and self.settings.INSTAGRAM_ACCOUNT_ID
            and self.settings.INSTAGRAM_ACCESS_TOKEN
        )

    def publish_facebook_video(
        self,
        *,
        video_path: str | Path,
        title: str,
        description: str,
        package_dir: str | Path,
    ) -> dict[str, Any]:
        if not self.is_facebook_configured():
            return {
                "status": "package_ready_unconfigured_api",
                "platform": "facebook",
                "configured": False,
                "package_path": str(package_dir),
                "message": (
                    "Facebook Graph API credentials (FACEBOOK_ENABLED / FACEBOOK_PAGE_ID / "
                    "FACEBOOK_ACCESS_TOKEN) are not configured in .env. Ready-to-upload package generated."
                ),
            }

        vpath = Path(video_path)
        url = f"https://graph-video.facebook.com/v20.0/{self.settings.FACEBOOK_PAGE_ID}/videos"
        with httpx.Client(timeout=120.0) as client:
            with open(vpath, "rb") as vf:
                resp = client.post(
                    url,
                    data={
                        "access_token": self.settings.FACEBOOK_ACCESS_TOKEN,
                        "title": title,
                        "description": description,
                    },
                    files={"source": (vpath.name, vf, "video/mp4")},
                )
            resp.raise_for_status()
            post_id = resp.json().get("id", "")
            return {
                "status": "published",
                "platform": "facebook",
                "configured": True,
                "external_id": post_id,
                "external_url": f"https://www.facebook.com/{post_id}",
                "package_path": str(package_dir),
            }

    def publish_instagram_reel(
        self,
        *,
        video_path: str | Path,
        caption: str,
        package_dir: str | Path,
    ) -> dict[str, Any]:
        if not self.is_instagram_configured():
            return {
                "status": "package_ready_unconfigured_api",
                "platform": "instagram_reels",
                "configured": False,
                "package_path": str(package_dir),
                "message": (
                    "Instagram Graph API credentials (INSTAGRAM_ENABLED / INSTAGRAM_ACCOUNT_ID / "
                    "INSTAGRAM_ACCESS_TOKEN) are not configured in .env. Ready-to-upload package generated."
                ),
            }
        return {
            "status": "package_ready_requires_public_media_url",
            "platform": "instagram_reels",
            "configured": True,
            "package_path": str(package_dir),
            "message": f"Instagram Reel package staged at {video_path} with caption.",
        }
