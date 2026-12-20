"""Forgot password: one-time links that let a person choose a new password.

- A link carries a random 256-bit token. Only its SHA-256 is stored (document collection
  "password_resets", keyed by that hash), so a copy of the database cannot be used to reset anybody.
- A link works once and for PASSWORD_RESET_TTL_MINUTES. A new link for the same account cancels the older one.
- It reaches the person by e-mail when an e-mail service is set up (email_service), or a Super Admin
  makes it in "Users and roles" and hands it over personally.
- Never for the demo accounts (their password is public and shared by every visitor) or for Super
  Admins (they are managed on the server with scripts/create_super_admin.py).
- After a reset, every session the account had before stops working: each sign-in token carries the
  account's password_version ("pwv"), and the reset raises that number.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import datetime, timezone
from html import escape
from typing import Any, Optional

from app.config.settings import settings
from app.db.demo_identity import DEMO_ACCOUNTS
from app.models.schemas import DATA_SIMULATED
from app.services.email_service import send_email
from app.services.firebase_service import firebase_gw
from app.services.user_service import get_user, update_user
from app.utils.security import hash_password

COLLECTION = "password_resets"
ROLE_SUPER_ADMIN = "super_admin"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{30,100}$")
_DEMO_EMAILS = frozenset(a.email for a in DEMO_ACCOUNTS)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def password_version(user: Optional[dict[str, Any]]) -> int:
    try:
        return int((user or {}).get("password_version") or 0)
    except (TypeError, ValueError):
        return 0


def reset_not_allowed(user: dict[str, Any]) -> Optional[tuple[str, str]]:
    """(error_code, message) if this account must not be reset with a link, else None."""
    if user.get("data_classification") == DATA_SIMULATED or (user.get("email") or "") in _DEMO_EMAILS:
        return "DEMO_ACCOUNT", "Demo accounts share one public password, so it cannot be changed."
    if user.get("role") == ROLE_SUPER_ADMIN:
        return "SUPER_ADMIN_PROTECTED", "Super Admin passwords are set on the server with scripts/create_super_admin.py."
    if not user.get("is_active", True):
        return "ACCOUNT_INACTIVE", "This account is suspended."
    return None


def cancel_links_of(user_id: str) -> None:
    """Delete this account's links (and every expired link)."""
    store = firebase_gw.store
    now = time.time()
    for doc in store.query(COLLECTION):
        if doc.get("user_id") == user_id or float(doc.get("expires_at") or 0) < now:
            store.delete_doc(COLLECTION, doc["id"])


def create_link_token(user: dict[str, Any], *, made_by: str, actor_user_id: Optional[str] = None) -> tuple[str, str]:
    """Store a new one-time link for this account. Returns (token, expiry as ISO time).

    Call reset_not_allowed() first. The token itself is never stored or logged."""
    cancel_links_of(user["id"])
    token = secrets.token_urlsafe(32)
    expires_at = time.time() + settings.PASSWORD_RESET_TTL_MINUTES * 60
    expires_iso = datetime.fromtimestamp(expires_at, timezone.utc).isoformat()
    firebase_gw.store.set_doc(
        COLLECTION,
        _digest(token),
        {"user_id": user["id"], "made_by": made_by, "actor_user_id": actor_user_id, "expires_at": expires_at, "expires_at_iso": expires_iso},
    )
    return token, expires_iso


def website_address() -> str:
    if settings.PUBLIC_WEB_URL:
        return settings.PUBLIC_WEB_URL
    origins = settings.CORS_ORIGINS or ["http://localhost:5173"]
    return next((o for o in origins if o.startswith("https://")), origins[0])


def reset_link(token: str) -> str:
    # The token goes after "#": browsers never send that part to any server, so it stays out of logs.
    return f"{website_address()}/reset-password#token={token}"


def send_reset_email(user: dict[str, Any], token: str) -> None:
    """Raises email_service.EmailNotSent when the e-mail was not accepted."""
    link = reset_link(token)
    minutes = settings.PASSWORD_RESET_TTL_MINUTES
    name = (user.get("full_name") or "").strip() or "there"
    text = (
        f"Hello {name},\n\n"
        f"Someone asked to reset the password of your SMARTCARE account. Open this link to choose a new password:\n\n{link}\n\n"
        f"The link works once and for {minutes} minutes.\n"
        "If you did not ask for this, ignore this e-mail: your password stays the same.\n\n"
        "SMARTCARE is a student project (prototype). In a medical emergency call 112.\n"
    )
    html = (
        f"<p>Hello {escape(name)},</p>"
        "<p>Someone asked to reset the password of your SMARTCARE account. Open this link to choose a new password:</p>"
        f'<p><a href="{escape(link)}">Choose a new password</a></p>'
        f"<p>The link works once and for {minutes} minutes.<br>If you did not ask for this, ignore this e-mail: your password stays the same.</p>"
        "<p style=\"color:#666;font-size:12px\">SMARTCARE is a student project (prototype). In a medical emergency call 112.</p>"
    )
    send_email(user["email"], "Reset your SMARTCARE password", text, html)


def use_link_token(token: str, new_password: str) -> tuple[Optional[dict[str, Any]], Optional[tuple[str, str]]]:
    """Set a new password with a one-time link. Returns (user, None) or (None, (error_code, message))."""
    invalid = ("RESET_LINK_INVALID", "This link is not valid or was already used. Ask for a new one.")
    token = str(token or "").strip()
    if not _TOKEN_RE.match(token):
        return None, invalid
    store = firebase_gw.store
    key = _digest(token)
    doc = store.get_doc(COLLECTION, key)
    if not doc:
        return None, invalid
    if float(doc.get("expires_at") or 0) < time.time():
        store.delete_doc(COLLECTION, key)
        return None, ("RESET_LINK_EXPIRED", "This link has expired. Ask for a new one.")
    user = get_user(doc.get("user_id"))
    if not user:
        store.delete_doc(COLLECTION, key)
        return None, invalid
    blocked = reset_not_allowed(user)
    if blocked:
        store.delete_doc(COLLECTION, key)
        return None, blocked
    # Deleting the link is what uses it up: of two requests at the same moment only one deletes it.
    if not store.delete_doc(COLLECTION, key):
        return None, invalid
    updated = update_user(
        user["id"],
        {
            "password_hash": hash_password(new_password),
            "password_version": password_version(user) + 1,
            "password_changed_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    cancel_links_of(user["id"])
    return updated, None
