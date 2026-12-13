"""One-time codes (OTP) shared by account verification and ABHA linking.

Rules (master prompt section 24: "Do not expose OTPs outside explicitly controlled demo mode"):
- No SMS, e-mail or ABDM delivery channel is connected, so a code is only issued when
  OTP_DEMO_MODE is on. Then it is returned in the response, clearly labelled DEMO.
- Codes are never stored in plain text: only an HMAC of (binding, code) keyed with SECRET_KEY.
- A code expires after OTP_TTL_SECONDS; OTP_MAX_ATTEMPTS wrong guesses destroy it, and a wrong
  guess never extends its life.
- Codes are held in memory only (single worker process); a restart simply invalidates them.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any, Optional

from flask import jsonify

from app.config.settings import settings
from app.services.firebase_service import firebase_gw

OTP_OK = "ok"
OTP_INVALID = "invalid"
OTP_LOCKED = "locked"


def otp_delivery_available() -> bool:
    return bool(settings.OTP_DEMO_MODE)


def otp_delivery_not_configured_response(channel: str = "SMS or e-mail"):
    response = jsonify(
        {
            "error": f"One-time codes cannot be delivered: no {channel} provider is configured.",
            "error_code": "OTP_DELIVERY_NOT_CONFIGURED",
            "integration_status": "NOT_CONFIGURED",
        }
    )
    response.status_code = 503
    return response


def _digest(binding: str, code: str) -> str:
    message = f"{binding}:{code}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), message, hashlib.sha256).hexdigest()


def issue_code(key: str, binding: str, extra: Optional[dict[str, Any]] = None) -> str:
    """Create a 6-digit code stored under `key`, valid only together with `binding`."""
    code = f"{secrets.randbelow(900000) + 100000}"
    entry = {
        **(extra or {}),
        "digest": _digest(binding, code),
        "attempts": 0,
        "expires_at": time.time() + settings.OTP_TTL_SECONDS,
    }
    firebase_gw.store.set_ephemeral(key, entry, ttl_seconds=settings.OTP_TTL_SECONDS)
    return code


def check_code(key: str, binding: str, code: str) -> tuple[str, Optional[dict[str, Any]]]:
    """Returns (OTP_OK, entry) once, or (OTP_INVALID|OTP_LOCKED, None)."""
    store = firebase_gw.store
    entry = store.get_ephemeral(key)
    code = str(code or "").strip()
    if not isinstance(entry, dict) or not code:
        return OTP_INVALID, None
    if not hmac.compare_digest(str(entry.get("digest", "")), _digest(binding, code)):
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        if entry["attempts"] >= settings.OTP_MAX_ATTEMPTS:
            store.delete_ephemeral(key)
            return OTP_LOCKED, None
        remaining = int(float(entry.get("expires_at", 0)) - time.time())
        if remaining > 0:
            store.set_ephemeral(key, entry, ttl_seconds=remaining)
        else:
            store.delete_ephemeral(key)
        return OTP_INVALID, None
    store.delete_ephemeral(key)
    return OTP_OK, entry
