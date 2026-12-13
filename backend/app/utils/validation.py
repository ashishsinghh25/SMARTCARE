"""Shared input checks: every JSON request, page numbers, and patient profile data."""
from __future__ import annotations

from typing import Any, Optional

PROFILE_LIST_FIELDS = {"allergies", "existing_conditions", "emergency_contacts"}
PROFILE_TEXT_FIELDS = {"date_of_birth", "gender", "blood_group", "address", "city", "abha_id"}
CONTACT_FIELDS = {"name", "relation", "phone"}
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")

# Fields that hold text in every request that uses them. The routes clean them with .strip() or compare
# them with a list of words, so a number or a nested value must be refused before it gets there.
JSON_TEXT_FIELDS = frozenset(
    """abha_id action address ambulance_id ambulance_type booking_id city claim_code contact_phone decision department
    destination_hospital_id district doctor_id driver_id email emergency_type file_format full_name gps_source
    grantee_user_id hfr_facility_id hospital_id identifier invite_code language license_number message mode name
    nationwide_status note notes organization_name outcome password payment_id phone pickup_address pincode
    preferred_language provider_id provider_type purpose query raw_content reason record_id registration_number
    report_text reviewer_notes role service_provider_name staff_subrole state station_area status text
    theme_preference transcript travel_mode treatment_name trip_id type user_id vehicle_number verification_aspect""".split()
)


def json_body_problem(body: Any) -> Optional[str]:
    """What is wrong with the shape of a JSON request, or None. Missing fields are reported by the routes."""
    if body is None:
        return None
    if not isinstance(body, dict):
        return "The request must be a JSON object with named fields."
    for key in sorted(JSON_TEXT_FIELDS & body.keys()):
        if body[key] is not None and not isinstance(body[key], str):
            return f"{key} must be text."
    if any(isinstance(value, str) and "\x00" in value for value in body.values()):
        return "The text contains a character that cannot be stored."
    return None


def bounded_int(raw: Any, default: int, low: int, high: int) -> int:
    """A whole number from a web address: anything unreadable gives the default, the rest is limited."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def profile_fields_problem(values: dict[str, Any]) -> Optional[str]:
    """Return a user-readable problem with the given profile values, or None if they are fine."""
    for key in PROFILE_LIST_FIELDS & values.keys():
        value = values[key]
        if value is None:
            continue
        if not isinstance(value, list) or len(value) > 50:
            return f"{key} must be a list (at most 50 items)"
        for item in value:
            if key == "emergency_contacts":
                if isinstance(item, str):
                    if len(item) > 200:
                        return "Each emergency contact must be at most 200 characters"
                elif isinstance(item, dict):
                    unknown = set(item) - CONTACT_FIELDS
                    if unknown:
                        return f"Emergency contacts may only have the fields {sorted(CONTACT_FIELDS)}"
                    if any(not isinstance(v, str) or len(v) > 120 for v in item.values()):
                        return "Emergency contact fields must be text (at most 120 characters)"
                else:
                    return "Each emergency contact must be an object or text"
            elif not isinstance(item, str) or len(item) > 200:
                return f"Each item in {key} must be text (at most 200 characters)"
    for key in PROFILE_TEXT_FIELDS & values.keys():
        value = values[key]
        if value is not None and (not isinstance(value, str) or len(value) > 500):
            return f"{key} must be text (at most 500 characters)"
    if values.get("blood_group") and values["blood_group"] not in BLOOD_GROUPS:
        return "Choose a blood group from the list: " + ", ".join(BLOOD_GROUPS)
    if "medical_history" in values and not isinstance(values["medical_history"], (str, list, type(None))):
        return "medical_history must be text or a list"
    if "emergency_qr_enabled" in values and not isinstance(values["emergency_qr_enabled"], bool):
        return "emergency_qr_enabled must be true or false"
    return None
