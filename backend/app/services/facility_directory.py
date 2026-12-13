"""One place that answers "what kind of facility is this, and what do we really know about it?".

The `hospitals` table holds hospitals, nursing homes, clinics, dental clinics, diagnostic centres and
pharmacies. This module decides the category of a row, which rows belong in a general hospital list,
and how unknown details are reported. Rules:

- Unknown is null. "No emergency department" is never claimed just because nobody told us.
- A place found in public directories is "listed", never "verified".
- 24x7 emergency is reported only when the hospital itself (or its own website) says so.
"""
from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote_plus

DIRECTORY_SOURCE_TYPE = "cross_checked_directory"

# key -> (label shown to people, plural label)
CATEGORIES = {
    "hospital": ("Hospital", "Hospitals"),
    "nursing_home": ("Nursing home", "Nursing homes"),
    "government": ("Government health centre", "Government hospitals and health centres"),
    "clinic": ("Clinic", "Clinics"),
    "dental": ("Dental clinic", "Dental clinics"),
    "diagnostic": ("Diagnostic centre", "Diagnostic centres"),
    "pharmacy": ("Pharmacy", "Pharmacies"),
}
# A general "hospitals" search returns care providers; shops and labs are shown when asked for.
NOT_CARE_PROVIDERS = {"pharmacy", "diagnostic"}
# Accepted by the search APIs. "multispecialty" and "emergency" are kept for existing clients.
CATEGORY_FILTERS = {*CATEGORIES, "emergency", "multispecialty", "all"}


def base_category(facility_type: Any) -> str:
    ft = str(facility_type or "").lower()
    if "pharmac" in ft or "chemist" in ft or "medical store" in ft:
        return "pharmacy"
    if "diagnostic" in ft or "laborator" in ft or ft.startswith("lab") or " lab" in ft:
        return "diagnostic"
    if "dental" in ft:
        return "dental"
    if "nursing home" in ft and "clinic" not in ft:
        return "nursing_home"
    if "health centre" in ft or "health center" in ft:
        return "government"
    if "clinic" in ft:
        return "clinic"
    return "hospital"


def directory_info(h: Any) -> dict[str, Any]:
    """What the directory import recorded about this place ({} for every other record)."""
    info = (getattr(h, "field_sources", None) or {}).get("directory_check")
    return info if isinstance(info, dict) else {}


def is_directory_place(h: Any) -> bool:
    """A row created by the directory import (not one a hospital registered itself)."""
    return getattr(h, "source_type", "") == DIRECTORY_SOURCE_TYPE


def is_care_provider(h: Any) -> bool:
    return base_category(h.facility_type) not in NOT_CARE_PROVIDERS


def is_government(h: Any) -> bool:
    return base_category(h.facility_type) == "government" or "government" in (h.ownership_type or "").lower()


def is_multispecialty(h: Any) -> bool:
    text = f"{h.facility_type or ''} {h.name or ''}".lower()
    return any(word in text for word in ("multi", "tertiary", "super speciality hospital", "super specialty hospital"))


def emergency_status(h: Any, emergency_service: Any = None) -> Optional[str]:
    """"24x7", "department" (an emergency department is named, hours not stated), "none" or None (not known)."""
    emg = emergency_service if emergency_service is not None else getattr(h, "emergency_service", None)
    if emg is not None and emg.emergency_24x7:
        return "24x7"
    if directory_info(h).get("emergency_department_named"):
        return "department"
    if emg is not None and not is_directory_place(h):
        return "none"  # the hospital's own record says it is not round the clock
    return None


EMERGENCY_LABELS = {
    "24x7": "24×7 emergency",
    "department": "Emergency department (hours not stated)",
    "none": "No 24×7 emergency listed",
}


def emergency_label(status: Optional[str], h: Any = None) -> str:
    if status == "24x7" and h is not None and is_directory_place(h):
        return "24×7 emergency (stated on the hospital's website)"
    return EMERGENCY_LABELS.get(status or "", "Emergency service not stated")


def emergency_phone(h: Any, emergency_service: Any = None) -> Optional[str]:
    emg = emergency_service if emergency_service is not None else getattr(h, "emergency_service", None)
    return (emg.emergency_phone if emg is not None else None) or directory_info(h).get("emergency_phone") or None


def capacity_known(h: Any, emergency_service: Any = None) -> bool:
    """Bed numbers exist only when a hospital (or a demo record) supplied them."""
    emg = emergency_service if emergency_service is not None else getattr(h, "emergency_service", None)
    if emg is None:
        return False
    if not is_directory_place(h):
        return True
    return any((emg.icu_beds_total, emg.emergency_beds_total, emg.ventilators_available))


def matches_category(h: Any, category: str) -> bool:
    """True when the row belongs in a list for this category ("" or "all" = general hospital list)."""
    category = (category or "").strip().lower()
    if category in {"", "all"}:
        return is_care_provider(h)
    if category == "emergency":
        return emergency_status(h) in {"24x7", "department"}
    if category == "multispecialty":
        return is_care_provider(h) and is_multispecialty(h)
    if category == "government":
        return is_government(h)
    return base_category(h.facility_type) == category


def google_maps_links(lat: Optional[float], lng: Optional[float], name: str = "") -> dict[str, Optional[str]]:
    """Google Maps pages that need no API key. The pin is our stored position, not a Google listing."""
    if lat is None or lng is None:
        return {"google_maps_url": None, "google_maps_embed_url": None, "google_directions_url": None}
    point = f"{lat},{lng}"
    return {
        "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={quote_plus(point)}",
        "google_maps_embed_url": f"https://www.google.com/maps?q={quote_plus(point)}&z=17&output=embed",
        "google_directions_url": f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(point)}",
    }


def or_null(value: Any) -> Any:
    """Empty text becomes null for API clients."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    return value


def directory_label(h: Any) -> Optional[str]:
    info = directory_info(h)
    if not info:
        return None
    count = int(info.get("separate_sources") or 0)
    return f"Public directory: listed by {count} separate sources, checked {info.get('checked_at') or 'date not recorded'}"


def all_specialties(h: Any) -> list[str]:
    return list(dict.fromkeys([*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)]))


def public_fields(h: Any, emergency_service: Any = None) -> dict[str, Any]:
    """Category, emergency, map and source details added to every hospital API response."""
    category = base_category(h.facility_type)
    status = emergency_status(h, emergency_service)
    info = directory_info(h)
    return {
        "category": category,
        "category_label": CATEGORIES[category][0],
        "emergency_status": status,
        "emergency_status_label": emergency_label(status, h),
        "emergency_phone": emergency_phone(h, emergency_service),
        "ambulance_service": info.get("ambulance_service") if info else None,
        "ambulance_phone": info.get("ambulance_phone") if info else None,
        "directory": (
            {
                "label": directory_label(h),
                "separate_sources": info.get("separate_sources"),
                "checked_at": info.get("checked_at"),
                "former_names": info.get("former_names") or [],
                "own_website_checked": bool(info.get("own_website_checked")),
                "specialties_source": info.get("specialties_source"),
                "opening_hours_text": info.get("opening_hours_text"),
                "position_source": info.get("position_source"),
                "phone_source": info.get("phone_source"),
                "emergency_source": info.get("emergency_source"),
            }
            if info
            else None
        ),
        **{k: v for k, v in google_maps_links(h.latitude, h.longitude, h.name).items() if k != "google_directions_url"},
    }
