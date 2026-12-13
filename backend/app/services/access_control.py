"""Central ownership / relationship rules (backend-enforced; the frontend only mirrors them).

Every function takes the authenticated user dict (from require_auth) and a record, and answers one
question. Routes call these instead of writing their own checks, so a rule is fixed in one place.

Hospitals exist in two places during the consolidation: legacy hospital documents (`hosp-*`, with
`admin_user_id`) and SQL hospitals (`hfr-hosp-*`, administrators in `hospital_admins`). Both count,
and a SQL hospital whose `legacy_hospital_id` names a legacy document is the same hospital: the
affiliation sets below always contain both of its IDs.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.models import AmbulanceDriver, AmbulanceUnit, Hospital, HospitalAdmin
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_AMBULANCE_DRIVER,
    ROLE_DIAGNOSTIC_ADMIN,
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PHARMACY_ADMIN,
    ROLE_STAFF,
    has_role,
    is_ambulance_driver,
    is_super_admin,
)
from app.services.firebase_service import firebase_gw
from app.services.partner_service import NAME_HIDDEN, hides_patient
from app.services.user_service import get_user

User = dict[str, Any]
# A cancelled or doctor-rejected appointment never creates a care relationship.
INACTIVE_APPOINTMENT_STATUSES = {"cancelled", "rejected"}


# ---------------------------------------------------------------------------------------------
# Affiliations
# ---------------------------------------------------------------------------------------------


def _with_linked_ids(db: Session, ids: Iterable[str]) -> set[str]:
    """Add the other ID of every hospital that exists both as a legacy document and in SQL."""
    found = {i for i in ids if i}
    if not found:
        return found
    rows = (
        db.query(Hospital.id, Hospital.legacy_hospital_id)
        .filter(or_(Hospital.id.in_(found), Hospital.legacy_hospital_id.in_(found)))
        .all()
    )
    for sql_id, legacy_id in rows:
        found.add(sql_id)
        if legacy_id:
            found.add(legacy_id)
    return found


def resolve_sql_hospital_id(db: Session, hospital_id: Optional[str]) -> Optional[str]:
    """The SQL `hospitals.id` for a hospital given by either of its IDs, or None if unknown.

    Foreign keys (drivers, units, sessions) must point at SQL hospitals; legacy IDs such as `hosp-1`
    are translated through `Hospital.legacy_hospital_id`.
    """
    if not hospital_id:
        return None
    if db.get(Hospital, hospital_id) is not None:
        return hospital_id
    row = db.query(Hospital.id).filter(Hospital.legacy_hospital_id == hospital_id).first()
    return row[0] if row else None


def link_account_hospital(db: Session, hospital: Hospital, user: User) -> Optional[str]:
    """Join a newly registered registry entry with the hospital account that submitted it.

    Without this link the two records look like two hospitals, and drivers who registered with the
    hospital's staff code before the entry existed belong to nobody, so no one could verify them.
    Returns the ID of the linked account document, or None when there is none left to link.
    """
    for doc in firebase_gw.store.query("hospitals", [("admin_user_id", "==", user["id"])]):
        if db.query(Hospital.id).filter(Hospital.legacy_hospital_id == doc["id"]).first():
            continue
        hospital.legacy_hospital_id = doc["id"]
        driver_users = [
            s.get("user_id")
            for s in firebase_gw.store.query("hospital_staff", [("hospital_id", "==", doc["id"])])
            if s.get("staff_subrole") == ROLE_AMBULANCE_DRIVER
        ]
        waiting = (
            db.query(AmbulanceDriver)
            .filter(AmbulanceDriver.user_id.in_(driver_users), AmbulanceDriver.hospital_id.is_(None))
            .all()
        )
        for driver in waiting:
            driver.hospital_id = hospital.id
            for unit in db.query(AmbulanceUnit).filter(AmbulanceUnit.driver_id == driver.id, AmbulanceUnit.hospital_id.is_(None)):
                unit.hospital_id = hospital.id
        return doc["id"]
    return None


def managed_hospital_ids(user: Optional[User]) -> set[str]:
    """Hospitals this user administers (hospital_admin only)."""
    if not user or not has_role(user, ROLE_HOSPITAL_ADMIN):
        return set()
    ids = {h["id"] for h in firebase_gw.store.query("hospitals", [("admin_user_id", "==", user["id"])])}
    with get_db_session() as db:
        rows = (
            db.query(HospitalAdmin.hospital_id)
            .filter(HospitalAdmin.user_id == user["id"], HospitalAdmin.is_active.is_(True))
            .all()
        )
        ids.update(r[0] for r in rows)
        return _with_linked_ids(db, ids)


def staff_hospital_ids(user: Optional[User]) -> set[str]:
    """Hospital a staff member or ambulance driver works for (from their account)."""
    if not user or not (has_role(user, ROLE_STAFF) or is_ambulance_driver(user)) or not user.get("hospital_id"):
        return set()
    with get_db_session() as db:
        return _with_linked_ids(db, {user["hospital_id"]})


def clinical_staff_hospital_ids(user: Optional[User]) -> set[str]:
    """Hospitals whose appointments this user may see: admins + non-driver hospital staff."""
    ids = managed_hospital_ids(user)
    if user and has_role(user, ROLE_STAFF) and user.get("staff_subrole") != "ambulance_driver":
        ids |= staff_hospital_ids(user)
    return ids


def managed_lab_ids(user: Optional[User]) -> set[str]:
    if not user or not has_role(user, ROLE_DIAGNOSTIC_ADMIN):
        return set()
    return {lab["id"] for lab in firebase_gw.store.query("laboratories", [("admin_user_id", "==", user["id"])])}


def managed_pharmacy_ids(user: Optional[User]) -> set[str]:
    if not user or not has_role(user, ROLE_PHARMACY_ADMIN):
        return set()
    return {p["id"] for p in firebase_gw.store.query("pharmacies", [("admin_user_id", "==", user["id"])])}


# ---------------------------------------------------------------------------------------------
# Appointments, consultations, prescriptions
# ---------------------------------------------------------------------------------------------


def can_view_appointment(user: User, appt: dict[str, Any]) -> bool:
    if is_super_admin(user):
        return True
    if appt.get("patient_user_id") == user["id"]:
        return True
    if appt.get("doctor_user_id") and appt.get("doctor_user_id") == user["id"]:
        return True
    return bool(appt.get("hospital_id")) and appt["hospital_id"] in clinical_staff_hospital_ids(user)


def can_manage_appointment(user: User, appt: dict[str, Any]) -> bool:
    """Cancel / reschedule: the patient, the appointment's doctor, the hospital's admin, super admin."""
    if is_super_admin(user):
        return True
    if appt.get("patient_user_id") == user["id"]:
        return True
    if has_role(user, ROLE_DOCTOR) and appt.get("doctor_user_id") == user["id"]:
        return True
    return bool(appt.get("hospital_id")) and appt["hospital_id"] in managed_hospital_ids(user)


def can_respond_to_appointment(user: User, appt: dict[str, Any]) -> bool:
    """Accept / reject / complete: the appointment's own doctor, the hospital's admin, super admin.

    The patient can cancel (can_manage_appointment) but never accept or complete their own booking.
    """
    if is_super_admin(user):
        return True
    if has_role(user, ROLE_DOCTOR) and appt.get("doctor_user_id") and appt["doctor_user_id"] == user["id"]:
        return True
    return bool(appt.get("hospital_id")) and appt["hospital_id"] in managed_hospital_ids(user)


def for_viewer(user: User, item: dict[str, Any]) -> dict[str, Any]:
    """An appointment, SOS request or trip as this user may see it.

    The demo sign-ins are public, so a demo account never sees the name, the notes or the exact
    position of a non-demo patient. Everybody else gets the item unchanged.
    """
    owner_id = (item or {}).get("patient_user_id")
    if not item or owner_id == user["id"] or not hides_patient(user, get_user(owner_id)):
        return item
    view = {**item, "patient_details_hidden": True}
    for field, replacement in {"patient_name": NAME_HIDDEN, "reason": "", "notes": "", "route_to_patient": [], "route_to_hospital": []}.items():
        if field in view:
            view[field] = replacement
    for field in ("lat", "lng", "patient_lat", "patient_lng", "ambulance_lat", "ambulance_lng"):
        if isinstance(view.get(field), (int, float)):
            view[field] = round(view[field], 2)  # about 1 km
    return view


def visible_appointments(user: User) -> list[dict[str, Any]]:
    store = firebase_gw.store
    if is_super_admin(user):
        return store.query("appointments", order_by="appointment_date", descending=True)
    found: dict[str, dict[str, Any]] = {}
    for appt in store.query("appointments", [("patient_user_id", "==", user["id"])]):
        found[appt["id"]] = appt
    if has_role(user, ROLE_DOCTOR):
        for appt in store.query("appointments", [("doctor_user_id", "==", user["id"])]):
            found[appt["id"]] = appt
    hospital_ids = sorted(clinical_staff_hospital_ids(user))
    if hospital_ids:
        for appt in store.query("appointments", [("hospital_id", "in", hospital_ids)]):
            found[appt["id"]] = appt
    rows = sorted(found.values(), key=lambda a: a.get("appointment_date") or "", reverse=True)
    return [for_viewer(user, a) for a in rows]


def has_care_relationship(doctor_user_id: str, patient_user_id: str) -> bool:
    """A doctor may write for a patient only after an appointment/consultation between them."""
    store = firebase_gw.store
    for appt in store.query("appointments", [("doctor_user_id", "==", doctor_user_id), ("patient_user_id", "==", patient_user_id)]):
        if appt.get("status") not in INACTIVE_APPOINTMENT_STATUSES:
            return True
    return bool(
        store.query("consultations", [("doctor_user_id", "==", doctor_user_id), ("patient_user_id", "==", patient_user_id)])
    )


def is_consultation_participant(user: User, consultation: dict[str, Any]) -> bool:
    return user["id"] in {consultation.get("patient_user_id"), consultation.get("doctor_user_id")} - {None}


# ---------------------------------------------------------------------------------------------
# Legacy SOS trips (document store) and ambulances
# ---------------------------------------------------------------------------------------------


def _ambulance_driver_user_id(ambulance_id: Optional[str]) -> Optional[str]:
    if not ambulance_id:
        return None
    amb = firebase_gw.store.get_doc("ambulances", ambulance_id)
    if amb and amb.get("driver_user_id"):
        return amb["driver_user_id"]
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, ambulance_id)
        if unit and unit.driver_id:
            driver = db.get(AmbulanceDriver, unit.driver_id)
            return driver.user_id if driver else None
    return None


def trip_hospital_ids(user: User) -> set[str]:
    """Hospitals whose emergency trips the user may see (admins + their staff)."""
    return managed_hospital_ids(user) | staff_hospital_ids(user)


def can_view_trip(user: User, trip: dict[str, Any]) -> bool:
    if is_super_admin(user) or trip.get("patient_user_id") == user["id"]:
        return True
    if trip.get("hospital_id") and trip["hospital_id"] in trip_hospital_ids(user):
        return True
    return is_ambulance_driver(user) and _ambulance_driver_user_id(trip.get("ambulance_id")) == user["id"]


def can_control_trip(user: User, trip: dict[str, Any]) -> bool:
    """Change a trip's status: the assigned driver, the destination hospital's admin/staff, super admin."""
    if is_super_admin(user):
        return True
    if trip.get("hospital_id") and trip["hospital_id"] in trip_hospital_ids(user):
        return True
    return is_ambulance_driver(user) and _ambulance_driver_user_id(trip.get("ambulance_id")) == user["id"]


def can_run_trip_simulation(user: User, trip: dict[str, Any]) -> bool:
    """DEMO simulation controls: the requesting patient (demo trips only) or anyone who controls the trip."""
    if trip.get("patient_user_id") == user["id"] and trip.get("demo_only", True):
        return True
    return can_control_trip(user, trip)


def can_operate_ambulance(user: User, ambulance_id: str) -> bool:
    """Update location / availability: the unit's driver, its hospital's admin, super admin."""
    if is_super_admin(user):
        return True
    if is_ambulance_driver(user) and _ambulance_driver_user_id(ambulance_id) == user["id"]:
        return True
    managed = managed_hospital_ids(user)
    if not managed:
        return False
    amb = firebase_gw.store.get_doc("ambulances", ambulance_id)
    if amb and amb.get("hospital_id") in managed:
        return True
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, ambulance_id)
        return bool(unit and unit.hospital_id in managed)
