"""Shared rules for partner organisations: diagnostic centres (`laboratories`) and `pharmacies`.

- Who is listed publicly: organisations verified by a Super Admin, and clearly labelled demo ones.
- What the public may see of an organisation (never its administrator's account or e-mail).
- What an organisation may see of a patient.
- Input checks and in-app notifications used by both modules.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

from flask import g, jsonify

from app.models.schemas import DATA_SIMULATED, DATA_USER_ENTERED, DATA_VERIFIED_PROVIDER
from app.services.data_classification import is_simulated_document, label_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.user_service import get_user, list_users

# Opening hours, slots and booking dates are Indian local time; the server clock may be UTC (Render).
INDIA_TZ = timezone(timedelta(hours=5, minutes=30))
NAME_HIDDEN = "Patient (name hidden in the demo)"
DEMO_PRIVACY_ERROR = {
    "error": "This is a demonstration organisation whose sign-in details are public, so personal details of "
    "real accounts are never shown to it. Use the demo patient account for this step.",
    "error_code": "DEMO_ORGANISATION_PRIVACY",
}


class InvalidInput(ValueError):
    """A submitted value is not acceptable; the message is safe to show to the user."""


def invalid_input_response(err: InvalidInput):
    return jsonify({"error": str(err), "error_code": "VALIDATION_ERROR"}), 422


def current_user_id() -> str:
    return g.current_user["id"]


# ---------------------------------------------------------------------------------------------
# Input checks
# ---------------------------------------------------------------------------------------------


def text_value(data: dict[str, Any], key: str, max_len: int, *, required: bool = False, label: str = "") -> str:
    raw = data.get(key)
    if raw is not None and not isinstance(raw, (str, int, float)):
        raise InvalidInput(f"{label or key} must be text")
    value = " ".join(str(raw if raw is not None else "").split())
    if required and not value:
        raise InvalidInput(f"{label or key} is required")
    if len(value) > max_len:
        raise InvalidInput(f"{label or key} must be at most {max_len} characters")
    return value


def is_web_address(value: Any) -> bool:
    """Only http(s): anything else, for example javascript:, would run when somebody clicks the link."""
    try:
        parsed = urlparse(str(value or "").strip())
        return parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        return False


def web_link(value: Any) -> Optional[str]:
    """A stored address as it may be given out as a link, or None."""
    return value if is_web_address(value) else None


def web_address_value(data: dict[str, Any], key: str, max_len: int, *, label: str = "") -> str:
    value = text_value(data, key, max_len, label=label)
    if value and not is_web_address(value):
        raise InvalidInput(f"{label or key} must be a web address that starts with https://")
    return value


def part_value(data: dict[str, Any], key: str) -> dict[str, Any]:
    """A nested object of a request, or an empty one when it was left out."""
    part = data.get(key)
    if part in (None, ""):
        return {}
    if not isinstance(part, dict):
        raise InvalidInput(f"{key} must be an object with named fields")
    return part


def number_value(data: dict[str, Any], key: str, low: float, high: float, *, integer: bool = False, label: str = "") -> float:
    raw = data.get(key)
    name = label or key
    try:
        if isinstance(raw, bool):
            raise TypeError
        value = float(raw)
    except (TypeError, ValueError):
        raise InvalidInput(f"{name} must be a number") from None
    if not math.isfinite(value) or not low <= value <= high:
        raise InvalidInput(f"{name} must be between {low:g} and {high:g}")
    if integer:
        if value != int(value):
            raise InvalidInput(f"{name} must be a whole number")
        return int(value)
    return round(value, 2)


def bool_value(data: dict[str, Any], key: str, *, label: str = "") -> bool:
    value = data.get(key)
    if not isinstance(value, bool):
        raise InvalidInput(f"{label or key} must be true or false")
    return value


def time_value(raw: Any, label: str = "time") -> str:
    value = str(raw or "").strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise InvalidInput(f"{label} must look like 09:30 (24-hour clock)")
    return value


def date_value(raw: Any, label: str = "date") -> date:
    try:
        return datetime.strptime(str(raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise InvalidInput(f"{label} must look like 2026-12-31") from None


def india_now() -> datetime:
    return datetime.now(INDIA_TZ)


# ---------------------------------------------------------------------------------------------
# Organisations
# ---------------------------------------------------------------------------------------------


def is_listed(org: Optional[dict[str, Any]]) -> bool:
    """Open to patients: verified by a Super Admin, or clearly labelled simulated demo data.

    Self-registered organisations stay hidden until a Super Admin verifies them.
    """
    if not org:
        return False
    if is_simulated_document(org):
        return True
    return bool(org.get("is_verified")) and org.get("verification_status") == "verified"


PUBLIC_ORG_FIELDS = (
    "id",
    "name",
    "address",
    "city",
    "phone",
    "opening_hours",
    "description",
    "home_collection",
    "is_24x7",
    "lat",
    "lng",
    "verification_status",
    "is_verified",
)


def public_org_view(org: dict[str, Any]) -> dict[str, Any]:
    """Without the administrator's user ID, e-mail, registration number or review notes."""
    labelled = label_document(org)
    keep = set(PUBLIC_ORG_FIELDS) | {"data_classification_code", "data_classification_label", "is_simulated", "verification_badge"}
    return {k: v for k, v in labelled.items() if k in keep}


def item_classification(org: dict[str, Any]) -> str:
    """Catalogue entries, bookings and orders carry the honesty label of their organisation."""
    if is_simulated_document(org):
        return DATA_SIMULATED
    return DATA_VERIFIED_PROVIDER if is_listed(org) else DATA_USER_ENTERED


LOCKED_WHEN_REVIEWED = ("name", "registration_number")
ORG_TEXT_FIELDS = {"name": 160, "registration_number": 80, "address": 300, "city": 80, "phone": 20, "opening_hours": 200, "description": 600}


def org_profile_changes(org: dict[str, Any], data: dict[str, Any], flags: Iterable[str]) -> dict[str, Any]:
    """Checked profile changes for an organisation's own administrator."""
    changes: dict[str, Any] = {}
    for field, max_len in ORG_TEXT_FIELDS.items():
        if field in data:
            changes[field] = text_value(data, field, max_len, required=field == "name", label=field.replace("_", " "))
    for flag in flags:
        if flag in data:
            changes[flag] = bool_value(data, flag, label=flag.replace("_", " "))
    if changes.get("phone") and not re.fullmatch(r"\+?[0-9 ()-]{6,20}", changes["phone"]):
        raise InvalidInput("phone may contain digits, spaces, + and - only")
    changes = {k: v for k, v in changes.items() if v != (org.get(k) if org.get(k) is not None else "")}
    if is_simulated_document(org):
        # The demo sign-in is public: its identity and contact details must stay the fictional ones.
        locked = [f for f in ("name", "registration_number", "address", "city", "phone") if f in changes]
        if locked:
            raise InvalidInput(f"The {', '.join(locked).replace('_', ' ')} of a demonstration organisation cannot be changed")
    elif org.get("is_verified"):
        locked = [f for f in LOCKED_WHEN_REVIEWED if f in changes]
        if locked:
            raise InvalidInput(
                f"The {' and '.join(locked).replace('_', ' ')} was checked during verification. Ask a Super Admin to change it."
            )
    return changes


# ---------------------------------------------------------------------------------------------
# What an organisation may see of a patient
# ---------------------------------------------------------------------------------------------


def hides_patient(org: Optional[dict[str, Any]], patient: Optional[dict[str, Any]]) -> bool:
    """A demo organisation (public password) never sees personal details of a non-demo account."""
    return is_simulated_document(org) and not is_simulated_document(patient)


def patient_display_name(org: Optional[dict[str, Any]], patient_user_id: str) -> str:
    patient = get_user(patient_user_id)
    if not patient:
        return "Patient account not available"
    return NAME_HIDDEN if hides_patient(org, patient) else (patient.get("full_name") or "Patient")


# ---------------------------------------------------------------------------------------------
# Notifications and history
# ---------------------------------------------------------------------------------------------


def notify(user_id: Optional[str], category: str, title: str, body: str, *, resource_id: str = "") -> None:
    """In-app notification. Keep test, medicine and health details out of the text."""
    if not user_id:
        return
    firebase_gw.store.add_doc(
        "notifications",
        {"user_id": user_id, "category": category, "title": title, "body": body, "resource_id": resource_id, "is_read": False},
    )


def notify_admins(category: str, title: str, body: str, *, resource_id: str = "") -> None:
    """Tell every Super Admin that something waits for them. No personal details in the text."""
    for admin in list_users(["super_admin"]):
        if admin.get("is_active", True):
            notify(admin["id"], category, title, body, resource_id=resource_id)


def timeline_entry(status: str, by: str, note: str = "") -> dict[str, Any]:
    entry = {"status": status, "at": utc_now_iso(), "by": by}
    if note:
        entry["note"] = note
    return entry


def daily_counts(items: Iterable[dict[str, Any]], days: int = 30) -> list[dict[str, Any]]:
    """Items created per Indian calendar day for the last `days` days (oldest first, zeros included)."""
    today = india_now().date()
    counts = {today - timedelta(days=n): 0 for n in range(days)}
    for item in items:
        created = parse_iso(item.get("created_at"))
        if created is not None:
            day = created.astimezone(INDIA_TZ).date()
            if day in counts:
                counts[day] += 1
    return [{"date": d.isoformat(), "count": counts[d]} for d in sorted(counts)]


def parse_iso(raw: Any) -> Optional[datetime]:
    try:
        value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
