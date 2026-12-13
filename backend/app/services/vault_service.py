"""Encrypted storage of medical documents (the "health vault").

Used by the patient's own uploads and by reports a diagnostic centre uploads, so encryption, file
naming and the safe download headers are written once.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Optional

from cryptography.fernet import InvalidToken
from flask import Response

from app.services.object_storage import StorageError, get_storage
from app.utils.file_validation import mime_type_for, safe_filename
from app.utils.security import get_fernet


logger = logging.getLogger("smartcare.vault")


def store_encrypted_file(raw: bytes, filename: str, record_id: str) -> dict[str, Any]:
    """Encrypt and store one (already validated) file. Returns the fields saved on its record."""
    storage = get_storage()
    storage_key = f"{record_id}_{filename}.enc"
    storage.put(storage_key, get_fernet().encrypt(raw))
    return {
        "file_name": filename,
        "file_size_bytes": len(raw),
        "checksum_sha256": hashlib.sha256(raw).hexdigest(),
        "storage_key": storage_key,
        "storage_backend": storage.name,
        "is_encrypted": True,
    }


def read_encrypted_file(record: Optional[dict[str, Any]]) -> Optional[bytes]:
    """The decrypted file of a record, or None if its stored file is missing."""
    storage_key = (record or {}).get("storage_key") or ""
    encrypted = get_storage().get(storage_key) if storage_key else None
    if encrypted is None:
        return None
    try:
        return get_fernet().decrypt(encrypted)
    except InvalidToken as err:
        # Wrong VAULT_ENCRYPTION_KEY or a damaged file. Never hand out unreadable data as if it were fine.
        logger.error("A stored file could not be decrypted (record %s)", (record or {}).get("id"))
        raise StorageError("This file cannot be opened: it was stored with a different encryption key") from err


def delete_encrypted_file(record: Optional[dict[str, Any]]) -> None:
    storage_key = (record or {}).get("storage_key") or ""
    if storage_key:
        get_storage().delete(storage_key)


def file_response(raw: bytes, record: dict[str, Any]) -> Response:
    """Always an attachment; the type and name come from the verified extension, never from what the
    uploader's browser claimed, so an uploaded file can never be served as HTML/script."""
    download_name = safe_filename(record.get("file_name"))
    return Response(
        raw,
        content_type=mime_type_for(download_name),
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )
