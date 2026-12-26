"""Google Cloud Storage integration for durable media asset storage and Veo output retrieval."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import google.auth
from google.cloud import storage

from ayah.config import Settings, get_settings

logger = logging.getLogger("ayah.providers.storage")


class CloudStorageManager:
    """Manages durable media asset uploads, downloads, and health checks on GCS."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: storage.Client | None = None

    def _get_client(self) -> storage.Client:
        if self._client is None:
            if (
                self.settings.GOOGLE_APPLICATION_CREDENTIALS
                and Path(self.settings.GOOGLE_APPLICATION_CREDENTIALS).exists()
            ):
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = (
                    self.settings.GOOGLE_APPLICATION_CREDENTIALS
                )
            else:
                os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
            self._client = storage.Client(project=self.settings.GOOGLE_CLOUD_PROJECT)
        return self._client

    def verify_storage_access(self) -> dict[str, Any]:
        """Verifies ADC/credentials, project access, and configured GCS bucket accessibility."""
        try:
            credentials, adc_project = google.auth.default()
            client = self._get_client()
            bucket_name = self.settings.GCS_BUCKET
            if not bucket_name:
                return {
                    "ok": False,
                    "error": "GCS_BUCKET is not configured in .env.",
                    "project": self.settings.GOOGLE_CLOUD_PROJECT,
                }
            bucket = client.lookup_bucket(bucket_name)
            if bucket is None:
                if self.settings.GCS_AUTO_CREATE_BUCKET:
                    bucket = client.create_bucket(
                        bucket_name,
                        location=self.settings.GOOGLE_CLOUD_LOCATION,
                    )
                else:
                    return {
                        "ok": False,
                        "error": f"GCS bucket '{bucket_name}' not found and GCS_AUTO_CREATE_BUCKET=false.",
                        "project": self.settings.GOOGLE_CLOUD_PROJECT,
                    }
            return {
                "ok": True,
                "project": self.settings.GOOGLE_CLOUD_PROJECT,
                "adc_project": adc_project,
                "credential_type": type(credentials).__name__,
                "bucket": bucket.name,
                "location": bucket.location,
                "storage_class": bucket.storage_class,
                "prefix": self.settings.GCS_PREFIX,
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "project": self.settings.GOOGLE_CLOUD_PROJECT,
                "bucket": self.settings.GCS_BUCKET,
            }

    def build_gcs_uri(self, relative_key: str) -> str:
        clean_prefix = self.settings.GCS_PREFIX.strip("/")
        clean_key = relative_key.lstrip("/")
        path = f"{clean_prefix}/{clean_key}" if clean_prefix else clean_key
        return f"gs://{self.settings.GCS_BUCKET}/{path}"

    def upload_file(self, local_path: str | Path, relative_key: str) -> str:
        """Uploads a local file to GCS and returns its gs:// URI."""
        src = Path(local_path)
        if not src.exists():
            raise FileNotFoundError(f"Cannot upload missing local file: {src}")
        client = self._get_client()
        bucket = client.bucket(self.settings.GCS_BUCKET)
        clean_prefix = self.settings.GCS_PREFIX.strip("/")
        clean_key = relative_key.lstrip("/")
        blob_name = f"{clean_prefix}/{clean_key}" if clean_prefix else clean_key
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(str(src))
        uri = f"gs://{self.settings.GCS_BUCKET}/{blob_name}"
        logger.info("Uploaded %s -> %s", src.name, uri)
        return uri

    def download_gcs_uri(self, gcs_uri: str, dest_path: str | Path) -> Path:
        """Downloads a gs:// URI object (or first MP4 under prefix) to dest_path."""
        if not gcs_uri.startswith("gs://"):
            raise ValueError(f"Invalid GCS URI: {gcs_uri}")
        without_scheme = gcs_uri[len("gs://") :]
        parts = without_scheme.split("/", 1)
        bucket_name = parts[0]
        blob_path = parts[1] if len(parts) > 1 else ""

        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        client = self._get_client()
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_path)
        if blob.exists():
            blob.download_to_filename(str(dest))
            return dest

        blobs = list(client.list_blobs(bucket_name, prefix=blob_path))
        media_blobs = [
            b for b in blobs if b.name.lower().endswith((".mp4", ".png", ".jpg", ".wav", ".mp3"))
        ]
        target_blob = media_blobs[0] if media_blobs else (blobs[0] if blobs else None)
        if target_blob is None:
            raise FileNotFoundError(f"No GCS object found at URI: {gcs_uri}")
        target_blob.download_to_filename(str(dest))
        return dest
