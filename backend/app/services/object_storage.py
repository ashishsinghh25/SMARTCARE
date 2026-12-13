"""Where encrypted files are kept.

  local -> a folder on this computer (development, or a server with a real permanent disk)
  s3    -> any S3-compatible service (Supabase Storage, Cloudflare R2, Backblaze B2, MinIO, AWS S3)

Files are encrypted before they reach this module (see vault_service), so the storage provider
never sees readable health data. Render's free disk is wiped at every restart: that is why the
local folder is refused in production unless the owner states that the disk is permanent.
"""
from __future__ import annotations

import os
import threading
import uuid
from typing import Optional

from app.config.settings import settings


class StorageError(RuntimeError):
    """The storage could not be reached or refused the request."""


class StorageNotConfigured(StorageError):
    """No permanent place for files has been set up."""


def _clean_key(key: str) -> str:
    name = os.path.basename(str(key or ""))
    if not name or name in {".", ".."}:
        raise StorageError("Invalid storage key")
    return name


class LocalStorage:
    name = "local"

    def _path(self, key: str) -> str:
        return os.path.join(settings.LOCAL_VAULT_PATH, _clean_key(key))

    def put(self, key: str, data: bytes) -> None:
        os.makedirs(settings.LOCAL_VAULT_PATH, exist_ok=True)
        path = self._path(key)
        # Written next to the target first, so a crash never leaves half a file behind.
        partial = f"{path}.{uuid.uuid4().hex[:8]}.part"
        with open(partial, "wb") as fh:
            fh.write(data)
        os.replace(partial, path)

    def get(self, key: str) -> Optional[bytes]:
        path = self._path(key)
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as fh:
            return fh.read()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if os.path.isfile(path):
            os.remove(path)


class S3Storage:
    name = "s3"

    def __init__(self, cfg=settings) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = cfg.S3_BUCKET
        self.prefix = cfg.S3_PREFIX.strip("/")
        self._client = boto3.client(
            "s3",
            endpoint_url=cfg.S3_ENDPOINT_URL or None,
            region_name=cfg.S3_REGION or None,
            aws_access_key_id=cfg.S3_ACCESS_KEY_ID,
            aws_secret_access_key=cfg.S3_SECRET_ACCESS_KEY,
            config=Config(
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=30,
                retries={"max_attempts": 2},
                s3={"addressing_style": "path"},
                # Several S3-compatible services reject the newer optional checksums.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def _key(self, key: str) -> str:
        name = _clean_key(key)
        return f"{self.prefix}/{name}" if self.prefix else name

    def _call(self, what: str, fn):
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return fn()
        except ClientError as err:
            code = str(err.response.get("Error", {}).get("Code") or "")
            if what == "read" and code in {"NoSuchKey", "404", "NotFound"}:
                return None
            raise StorageError(f"File storage could not {what} the file ({code or 'error'})") from err
        except BotoCoreError as err:
            raise StorageError(f"File storage could not {what} the file ({type(err).__name__})") from err

    def put(self, key: str, data: bytes) -> None:
        self._call("save", lambda: self._client.put_object(Bucket=self.bucket, Key=self._key(key), Body=data, ContentType="application/octet-stream"))

    def get(self, key: str) -> Optional[bytes]:
        res = self._call("read", lambda: self._client.get_object(Bucket=self.bucket, Key=self._key(key)))
        return self._call("read", res["Body"].read) if res else None

    def delete(self, key: str) -> None:
        self._call("delete", lambda: self._client.delete_object(Bucket=self.bucket, Key=self._key(key)))


def storage_problem(cfg=settings) -> Optional[str]:
    """Why files cannot be stored permanently right now, in plain words, or None."""
    if cfg.STORAGE_BACKEND == "s3":
        missing = [n for n in ("S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY") if not getattr(cfg, n)]
        if missing:
            return f"S3 storage is chosen, but {', '.join(missing)} is not set."
        return None
    if cfg.IS_PRODUCTION and not cfg.ALLOW_LOCAL_FILES_IN_PRODUCTION:
        return "No permanent file storage is set up for this website (STORAGE_BACKEND=s3)."
    return None


_lock = threading.Lock()
_s3: Optional[S3Storage] = None


def get_storage():
    """The configured storage. Raises StorageNotConfigured instead of losing files silently."""
    global _s3
    problem = storage_problem()
    if problem:
        raise StorageNotConfigured(problem)
    if settings.STORAGE_BACKEND != "s3":
        return LocalStorage()
    with _lock:
        if _s3 is None:
            _s3 = S3Storage()
        return _s3


def reset_storage() -> None:
    """Forget the connection, for example after the settings changed."""
    global _s3
    with _lock:
        _s3 = None


def check_storage() -> str:
    """Write, read back and delete a small test file. Returns the storage name or raises StorageError."""
    storage = get_storage()
    key, data = f"check-{uuid.uuid4().hex}.tmp", uuid.uuid4().bytes
    storage.put(key, data)
    try:
        if storage.get(key) != data:
            raise StorageError("The test file came back different")
    finally:
        storage.delete(key)
    return storage.name
