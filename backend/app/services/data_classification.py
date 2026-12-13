"""One place that decides how a hospital / doctor record is labelled (master prompt §6).

Three classifications:
- GENUINE_VERIFIED:   a real facility/professional whose verification has evidence on record.
- GENUINE_UNVERIFIED: a real (imported or self-registered) record that is not verified yet.
- SIMULATED_DEMO:     fictional demonstration data. It is NEVER shown as verified.

"Verified" and "usable in the demo" are different questions: a simulated demo doctor can take demo
bookings (clearly labelled), but is never displayed or counted as a verified professional.
"""
from __future__ import annotations

from typing import Any, Mapping

from app.db.demo_identity import SIMULATED_STATUS  # status stored on simulated records instead of "verified"
from app.models.schemas import DATA_SIMULATED

GENUINE_VERIFIED = "GENUINE_VERIFIED"
GENUINE_UNVERIFIED = "GENUINE_UNVERIFIED"
SIMULATED_DEMO = "SIMULATED_DEMO"

# Source types used for generated / seeded fictional hospitals.
SIMULATED_SOURCE_TYPES = {"abdm_hfr_mock", "smartcare_demo_generator"}

LABELS = {
    GENUINE_VERIFIED: "Verified (evidence on record)",
    GENUINE_UNVERIFIED: "Not verified yet",
    SIMULATED_DEMO: "SIMULATED DEMO DATA: fictional, for demonstration only",
}


def is_simulated_document(doc: Mapping[str, Any] | None) -> bool:
    """A store document (hospital, doctor profile, ...) that holds fictional demo data."""
    if not doc:
        return False
    # The status is checked too: until 2026-12-13 publishing free beds overwrote the first field.
    return doc.get("data_classification") == DATA_SIMULATED or bool(doc.get("is_mock_data")) or doc.get("verification_status") == SIMULATED_STATUS


def classify_document(doc: Mapping[str, Any] | None) -> str:
    if is_simulated_document(doc):
        return SIMULATED_DEMO
    if doc and doc.get("is_verified") and doc.get("verification_status") == "verified":
        return GENUINE_VERIFIED
    return GENUINE_UNVERIFIED


def is_simulated_hospital(h: Any) -> bool:
    """SQL Hospital row that holds fictional demo data."""
    return bool(getattr(h, "is_mock_data", False)) or getattr(h, "source_type", "") in SIMULATED_SOURCE_TYPES


def classify_sql_hospital(h: Any) -> str:
    if is_simulated_hospital(h):
        return SIMULATED_DEMO
    if getattr(h, "is_verified", False) and getattr(h, "verification_evidence_reference", ""):
        return GENUINE_VERIFIED
    return GENUINE_UNVERIFIED


def classify_sql_doctor(doctor: Any, hospital: Any | None = None) -> str:
    hospital = hospital if hospital is not None else getattr(doctor, "hospital", None)
    if hospital is not None and is_simulated_hospital(hospital):
        return SIMULATED_DEMO
    fully_verified = (
        getattr(doctor, "staff_verification_status", "") == "verified"
        and getattr(doctor, "professional_credential_status", "") == "verified"
        and getattr(doctor, "affiliation_verification_status", "") == "verified"
    )
    return GENUINE_VERIFIED if fully_verified else GENUINE_UNVERIFIED


def is_bookable_doctor(doc: Mapping[str, Any] | None) -> bool:
    """May take appointments: a verified doctor, or a (clearly labelled) simulated demo doctor."""
    if not doc:
        return False
    return bool(doc.get("is_verified")) or is_simulated_document(doc)


def classification_fields(classification: str) -> dict[str, Any]:
    """Fields added to API responses so every screen can show the same honest label."""
    return {
        "data_classification_code": classification,
        "data_classification_label": LABELS[classification],
        "is_simulated": classification == SIMULATED_DEMO,
    }


def verification_badge(classification: str) -> str:
    return {GENUINE_VERIFIED: "VERIFIED", GENUINE_UNVERIFIED: "UNVERIFIED", SIMULATED_DEMO: "SIMULATED DEMO"}[classification]


def label_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Copy of a store document with the classification fields added.

    A simulated record never reports is_verified=True to a client, whatever the stored flag says.
    """
    classification = classify_document(doc)
    out = {**doc, **classification_fields(classification), "verification_badge": verification_badge(classification)}
    if classification == SIMULATED_DEMO:
        out["is_verified"] = False
    return out


def label_doctor_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    out = label_document(doc)
    out["is_bookable"] = is_bookable_doctor(doc)
    return out


def is_verification_refused(doc: Mapping[str, Any] | None = None, sql_hospital: Any = None) -> bool:
    """Simulated records can never be marked verified."""
    if doc is not None and is_simulated_document(doc):
        return True
    return sql_hospital is not None and is_simulated_hospital(sql_hospital)


SIMULATED_VERIFICATION_ERROR = {
    "error": "This is simulated demo data. Simulated records can never be marked verified.",
    "error_code": "SIMULATED_RECORD_NOT_VERIFIABLE",
}
