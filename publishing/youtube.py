"""Official YouTube Data API v3 publishing adapter with OAuth2 refresh token support."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx

from ayah.config import Settings, get_settings

logger = logging.getLogger("ayah.publishing.youtube")


class YouTubePublisher:
    """Publishes approved videos to YouTube / YouTube Shorts via the official YouTube Data API v3."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return bool(
            self.settings.YOUTUBE_ENABLED
            and self.settings.YOUTUBE_CLIENT_ID
            and self.settings.YOUTUBE_CLIENT_SECRET
            and self.settings.YOUTUBE_REFRESH_TOKEN
        )

    def _exchange_refresh_token(self) -> str:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": self.settings.YOUTUBE_CLIENT_ID,
                    "client_secret": self.settings.YOUTUBE_CLIENT_SECRET,
                    "refresh_token": self.settings.YOUTUBE_REFRESH_TOKEN,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            return str(resp.json()["access_token"])

    def publish_video(
        self,
        *,
        video_path: str | Path,
        title: str,
        description: str,
        tags: list[str],
        package_dir: str | Path,
    ) -> dict[str, Any]:
        if not self.is_configured():
            return {
                "status": "package_ready_unconfigured_api",
                "platform": "youtube",
                "configured": False,
                "package_path": str(package_dir),
                "message": (
                    "YouTube API credentials (YOUTUBE_ENABLED / YOUTUBE_CLIENT_ID / "
                    "YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN) are not configured in .env. "
                    "Ready-to-upload export package generated."
                ),
            }

        access_token = self._exchange_refresh_token()
        vpath = Path(video_path)
        metadata = {
            "snippet": {
                "title": title[:100],
                "description": description[:4900],
                "tags": tags[:15],
                "categoryId": "27",
            },
            "status": {
                "privacyStatus": "private",
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": True,
            },
        }
        with httpx.Client(timeout=120.0) as client:
            init_resp = client.post(
                "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Length": str(vpath.stat().st_size),
                    "X-Upload-Content-Type": "video/mp4",
                },
                json=metadata,
            )
            init_resp.raise_for_status()
            upload_url = init_resp.headers["Location"]

            up_resp = client.put(
                upload_url,
                headers={"Content-Type": "video/mp4"},
                content=vpath.read_bytes(),
            )
            up_resp.raise_for_status()
            vid_id = up_resp.json().get("id", "")
            return {
                "status": "published",
                "platform": "youtube",
                "configured": True,
                "external_id": vid_id,
                "external_url": f"https://www.youtube.com/watch?v={vid_id}",
                "package_path": str(package_dir),
            }
