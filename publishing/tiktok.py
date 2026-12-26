"""Official TikTok Content Posting API adapter."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx

from ayah.config import Settings, get_settings

logger = logging.getLogger("ayah.publishing.tiktok")


class TikTokPublisher:
    """Publishes approved vertical videos via the official TikTok Content Posting API."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return bool(
            self.settings.TIKTOK_ENABLED
            and self.settings.TIKTOK_CLIENT_KEY
            and self.settings.TIKTOK_CLIENT_SECRET
            and self.settings.TIKTOK_ACCESS_TOKEN
        )

    def publish_video(
        self,
        *,
        video_path: str | Path,
        title: str,
        package_dir: str | Path,
    ) -> dict[str, Any]:
        if not self.is_configured():
            return {
                "status": "package_ready_unconfigured_api",
                "platform": "tiktok",
                "configured": False,
                "package_path": str(package_dir),
                "message": (
                    "TikTok Content Posting API credentials (TIKTOK_ENABLED / TIKTOK_CLIENT_KEY / "
                    "TIKTOK_CLIENT_SECRET / TIKTOK_ACCESS_TOKEN) are not configured in .env. "
                    "Ready-to-upload package generated."
                ),
            }

        vpath = Path(video_path)
        size = vpath.stat().st_size
        with httpx.Client(timeout=120.0) as client:
            init_resp = client.post(
                "https://open.tiktokapis.com/v2/post/publish/video/init/",
                headers={
                    "Authorization": f"Bearer {self.settings.TIKTOK_ACCESS_TOKEN}",
                    "Content-Type": "application/json; charset=UTF-8",
                },
                json={
                    "post_info": {
                        "title": title[:150],
                        "privacy_level": "SELF_ONLY",
                        "is_aigc": True,
                    },
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": size,
                        "total_chunk_count": 1,
                    },
                },
            )
            init_resp.raise_for_status()
            data = init_resp.json().get("data", {})
            upload_url = data.get("upload_url", "")
            publish_id = data.get("publish_id", "")
            if upload_url:
                up = client.put(
                    upload_url,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes 0-{size - 1}/{size}",
                    },
                    content=vpath.read_bytes(),
                )
                up.raise_for_status()
            return {
                "status": "published",
                "platform": "tiktok",
                "configured": True,
                "external_id": publish_id,
                "package_path": str(package_dir),
            }
