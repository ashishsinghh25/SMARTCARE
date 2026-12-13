"""Checks for uploaded medical documents.

A file is accepted only if its extension is allowed, its size is within limits AND its first bytes
match that type (a renamed .exe or .html file is rejected). The browser's Content-Type header is
never trusted: the type we store and serve is decided here from the extension we verified.
"""
from __future__ import annotations

import os
from typing import Optional

from werkzeug.utils import secure_filename

MAX_UPLOAD_BYTES = 15 * 1024 * 1024

ALLOWED_UPLOAD_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".txt": "text/plain; charset=utf-8",
}

_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}


class UploadRejected(ValueError):
    """The upload is not acceptable; the message is safe to show to the user."""


def file_extension(filename: Optional[str]) -> str:
    return os.path.splitext((filename or "").lower())[1]


def safe_filename(filename: Optional[str], default_stem: str = "document") -> str:
    """A filename safe for storage and for a Content-Disposition header (ASCII, no paths)."""
    base = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]  # drop any folder path
    raw_stem, ext = os.path.splitext(base)
    ext = ext.lower()
    stem = secure_filename(raw_stem)[:100] or default_stem
    return f"{stem}{ext if ext in ALLOWED_UPLOAD_TYPES else ''}"


def mime_type_for(filename: Optional[str]) -> str:
    return ALLOWED_UPLOAD_TYPES.get(file_extension(filename), "application/octet-stream")


def validate_upload(raw: bytes, filename: Optional[str]) -> str:
    """Return the verified MIME type, or raise UploadRejected."""
    ext = file_extension(filename)
    if ext not in ALLOWED_UPLOAD_TYPES:
        raise UploadRejected(f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_UPLOAD_TYPES))}")
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise UploadRejected("File must be between 1 byte and 15 MB")
    if ext == ".txt":
        if b"\x00" in raw:
            raise UploadRejected("Text files must not contain binary data")
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError as err:
            raise UploadRejected("Text files must be UTF-8 encoded") from err
    elif not raw.startswith(_SIGNATURES[ext]):
        raise UploadRejected(f"The file content does not match its {ext} extension")
    return ALLOWED_UPLOAD_TYPES[ext]
