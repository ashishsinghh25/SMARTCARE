"""Emergency QR ID: a random code that shows a few details the patient chose to share.

- The code opens a limited card, never health records. The card is built from the patient's profile at
  the moment of the scan, so a change in Settings counts at once.
- The patient can choose the fields, switch the code off, or get a new code (the old one stops working).
- Signed-in medical staff can open it. People without an account can open it only if the patient allows
  that; the switch is off by default.
"""
from __future__ import annotations

import secrets
from typing import Any, Optional

from app.models.schemas import DATA_USER_ENTERED
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.user_service import get_user

PROFILES, TOKENS = "patient_profiles", "emergency_qr_tokens"
SHARE_FIELDS = ("blood_group", "allergies", "conditions", "contacts")
MAX_NOTES_CHARS = 300


def new_token() -> str:
    return f"SC-QR-{secrets.token_urlsafe(16)}"


def ensure_profile(user_id: str) -> dict[str, Any]:
    """The patient's profile with a working code, created when it is missing."""
    store = firebase_gw.store

    def txn(_store):
        profile = store.get_doc(PROFILES, user_id) or store.set_doc(
            PROFILES,
            user_id,
            {"user_id": user_id, "allergies": [], "existing_conditions": [], "emergency_contacts": [], "emergency_qr_enabled": True, "data_classification": DATA_USER_ENTERED},
        )
        token = profile.get("emergency_qr_token")
        if not token:
            token = new_token()
            profile = store.set_doc(PROFILES, user_id, {"emergency_qr_token": token}, merge=True)
        enabled = profile.get("emergency_qr_enabled", True)
        known = store.get_doc(TOKENS, token)
        if not known or known.get("is_active", True) != enabled:
            store.set_doc(TOKENS, token, {"token": token, "patient_user_id": user_id, "is_active": enabled}, merge=True)
        return profile

    return store.run_atomic(txn)


def settings_view(profile: dict[str, Any]) -> dict[str, Any]:
    share = profile.get("emergency_share") or {}
    return {
        "token": profile.get("emergency_qr_token"),
        "enabled": profile.get("emergency_qr_enabled", True),
        "public_access": bool(profile.get("emergency_public_access")),
        "share": {field: share.get(field, True) for field in SHARE_FIELDS},
        "notes": profile.get("emergency_notes") or "",
        "created_at": (firebase_gw.store.get_doc(TOKENS, profile.get("emergency_qr_token") or "") or {}).get("created_at"),
    }


def regenerate(user_id: str) -> dict[str, Any]:
    """A new code; the old one is switched off for good."""
    store = firebase_gw.store
    ensure_profile(user_id)

    def txn(_store):
        old = store.get_doc(PROFILES, user_id)["emergency_qr_token"]
        store.set_doc(TOKENS, old, {"is_active": False, "revoked_at": utc_now_iso()}, merge=True)
        return store.set_doc(PROFILES, user_id, {"emergency_qr_token": new_token(), "emergency_qr_enabled": True}, merge=True)

    store.run_atomic(txn)
    return ensure_profile(user_id)


def lookup(token: str) -> Optional[dict[str, Any]]:
    """{patient_user_id, public_access, card} for a working code, else None."""
    entry = firebase_gw.store.get_doc(TOKENS, token) if token else None
    if not entry or not entry.get("is_active", True):
        return None
    user_id = entry.get("patient_user_id")
    patient, profile = get_user(user_id), firebase_gw.store.get_doc(PROFILES, user_id or "")
    if not patient or not patient.get("is_active", True) or not profile:
        return None
    if profile.get("emergency_qr_token") != token or not profile.get("emergency_qr_enabled", True):
        return None  # an older code, or switched off
    share = settings_view(profile)["share"]
    conditions = [str(c) for c in profile.get("existing_conditions") or []] if share["conditions"] else []
    return {
        "patient_user_id": user_id,
        "public_access": bool(profile.get("emergency_public_access")),
        "card": {
            "name": patient.get("full_name"),
            "blood_group": (profile.get("blood_group") or None) if share["blood_group"] else None,
            "allergies": (profile.get("allergies") or []) if share["allergies"] else [],
            "conditions": conditions,
            "emergency_contacts": (profile.get("emergency_contacts") or []) if share["contacts"] else [],
            "notes": profile.get("emergency_notes") or "",
            "critical_notes": ", ".join(conditions),  # name used by older clients
            "updated_at": profile.get("updated_at"),
            "entered_by": "patient",
            "privacy_notice": "Limited emergency details entered by the patient. They are not checked by SMARTCARE. Health records are not included.",
        },
    }
