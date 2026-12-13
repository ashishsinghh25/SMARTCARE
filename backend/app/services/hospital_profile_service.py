"""Unified hospital profile (Stage 5): one response for the profile page's tabs.

SMARTCARE keeps hospitals in two places that are linked by `Hospital.legacy_hospital_id`:
- the document store (`hospitals/hosp-N`): where appointments, departments and the hospital admin's
  bed status live;
- the SQL registry (`hospitals.hfr-hosp-N` or imported rows): address, identifiers, departments,
  facilities, emergency services, sourced doctors and staff.

`build_hospital_profile(any_id)` accepts either ID and merges both. Rules:
- Nothing is invented. A missing value is null / [] and the page says "Not provided".
- Bed / ICU / ambulance availability is shown only when a row exists, with its origin
  ("SIMULATED DEMO VALUES" for demo hospitals, "Reported by the hospital" otherwise).
- Simulated hospitals carry SIMULATED_DEMO labels everywhere and never report verified.
- A place from the public directory says so, lists its sources, and reports what is not stated as null.
- There are no patient reviews yet, so the Reviews tab says so instead of showing a rating.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from app.services.data_classification import (
    GENUINE_VERIFIED,
    SIMULATED_DEMO,
    classification_fields,
    classify_document,
    classify_sql_hospital,
    is_bookable_doctor,
    is_simulated_document,
    is_simulated_hospital,
    label_doctor_document,
    verification_badge,
)
from app.services.facility_directory import (
    base_category,
    capacity_known,
    directory_info,
    emergency_label,
    emergency_phone,
    emergency_status,
    google_maps_links,
    is_directory_place,
)
from app.services.firebase_service import firebase_gw
from app.services.partner_service import web_link

OPENING_HOURS_KEYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "emergency", "notes")
OPENING_HOURS_VALUE = re.compile(r"^[0-9A-Za-z:.,()\-– ]{0,60}$")

REVIEWS_NOTICE = (
    "Patient reviews are not available yet. SMARTCARE does not show star ratings it cannot back with "
    "real patient reviews."
)


def _iso(value) -> Optional[str]:
    return value.isoformat() if value is not None else None


def resolve_hospital(db, hospital_id: str):
    """(store document or None, SQL Hospital or None) for either kind of hospital ID."""
    from app.db.models import Hospital

    doc = firebase_gw.store.get_doc("hospitals", hospital_id)
    sql_h = None
    if doc:
        sql_h = db.query(Hospital).filter(Hospital.legacy_hospital_id == hospital_id).first()
    else:
        sql_h = db.get(Hospital, hospital_id)
        if sql_h is not None and sql_h.legacy_hospital_id:
            doc = firebase_gw.store.get_doc("hospitals", sql_h.legacy_hospital_id)
    return doc, sql_h


def directions_links(lat: Optional[float], lng: Optional[float]) -> dict[str, Optional[str]]:
    if lat is None or lng is None:
        return {"osm_map_url": None, "osm_directions_url": None, "google_directions_url": None}
    return {
        "osm_map_url": f"https://www.openstreetmap.org/?mlat={lat}&mlon={lng}#map=16/{lat}/{lng}",
        "osm_directions_url": f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=%3B{lat}%2C{lng}",
        "google_directions_url": f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}",
    }


def validate_opening_hours(value: Any) -> tuple[Optional[dict], Optional[str]]:
    """Return (clean dict or None, error). None / {} clears the opening hours."""
    if value is None or value == {}:
        return None, None
    if not isinstance(value, dict):
        return None, "opening_hours must be an object such as {\"monday\": \"09:00-17:00\"}"
    clean: dict[str, str] = {}
    for key, raw in value.items():
        if key not in OPENING_HOURS_KEYS:
            return None, f"Unknown opening_hours key '{key}'. Allowed: {', '.join(OPENING_HOURS_KEYS)}"
        if raw is None or raw == "":
            continue
        if not isinstance(raw, str) or not OPENING_HOURS_VALUE.match(raw.strip()):
            return None, f"opening_hours.{key} must be short text such as '09:00-17:00', 'Closed' or '24x7'"
        clean[key] = raw.strip()
    return (clean or None), None


def _store_doctor(d: dict, scheduled: set) -> dict:
    out = label_doctor_document(d)
    simulated = out["is_simulated"]
    return {
        "id": d.get("id"),
        "source": "smartcare",
        "full_name": d.get("full_name", ""),
        "speciality": d.get("speciality", ""),
        "qualifications": d.get("qualifications", ""),
        "experience_years": d.get("experience_years"),
        "consultation_fee": d.get("consultation_fee"),
        "in_person_enabled": bool(d.get("in_person_enabled", True)),
        "online_enabled": bool(d.get("online_enabled")),
        "languages": d.get("languages") or [],
        # A registration number is shown only when one was genuinely supplied.
        "registration_number": "" if simulated else (d.get("medical_registration_number") or ""),
        "has_active_schedule": d.get("id") in scheduled,
        "is_bookable": out["is_bookable"],
        "is_verified": out["is_verified"],
        "user_id": d.get("user_id"),
        **{k: out[k] for k in ("data_classification_code", "data_classification_label", "is_simulated", "verification_badge")},
    }


def _sql_doctor(doc, simulated_hospital: bool) -> dict:
    fully_verified = (
        doc.staff_verification_status == "verified"
        and doc.professional_credential_status == "verified"
        and doc.affiliation_verification_status == "verified"
    )
    classification = SIMULATED_DEMO if simulated_hospital else (GENUINE_VERIFIED if fully_verified else "GENUINE_UNVERIFIED")
    return {
        "id": doc.id,
        "source": "registry",
        "full_name": doc.full_name,
        "speciality": doc.specialty or "",
        "qualifications": doc.qualification or "",
        "experience_years": doc.experience_years or None,
        "consultation_fee": float(doc.consultation_fee_inr) if doc.consultation_fee_inr is not None else None,
        "in_person_enabled": True,
        "online_enabled": False,
        "languages": [],
        "registration_number": "" if simulated_hospital else (doc.medical_registration_number or ""),
        "has_active_schedule": False,
        # Demo doctors can take (labelled) demo bookings; real directory doctors only once fully verified.
        "is_bookable": simulated_hospital or (fully_verified and bool(doc.is_verified)),
        "is_verified": classification == GENUINE_VERIFIED,
        "user_id": doc.user_id,
        "source_url": doc.source_url or "",
        "professional_credential_status": doc.professional_credential_status,
        "affiliation_verification_status": doc.affiliation_verification_status,
        "last_verified_at": _iso(doc.last_verified_at),
        **classification_fields(classification),
        "verification_badge": verification_badge(classification),
    }


def _staff_member(staff, simulated_hospital: bool) -> dict:
    simulated = simulated_hospital or staff.data_classification == SIMULATED_DEMO or staff.source_key == "smartcare_demo"
    classification = SIMULATED_DEMO if simulated else (
        GENUINE_VERIFIED if staff.staff_verification_status == "verified" else "GENUINE_UNVERIFIED"
    )
    return {
        "id": staff.id,
        "full_name": staff.full_name,
        "role": staff.staff_role or "",
        "designation": staff.designation or "",
        "department": staff.department or "",
        "qualification": staff.qualification or "",
        # Only fictional demo contacts are published; real staff contacts are never exposed here.
        "contact": (staff.contact or "") if simulated else "",
        "employment_status": staff.employment_status or "",
        "hospital_id": staff.hospital_id,
        "staff_verification_status": staff.staff_verification_status,
        "source_url": "" if simulated else (staff.source_url or ""),
        "last_verified_at": _iso(staff.last_verified_at),
        **classification_fields(classification),
    }


def build_hospital_profile(db, hospital_id: str) -> Optional[dict]:
    from app.db.models import HospitalService, HospitalSource, HospitalSourceRecord, HospitalStaff
    from app.routes.hfr_routes import _confirmed_hfr_id, _source_label

    doc, sql_h = resolve_hospital(db, hospital_id)
    if doc is None and sql_h is None:
        return None

    simulated = (sql_h is not None and is_simulated_hospital(sql_h)) or (doc is not None and is_simulated_document(doc))
    if simulated:
        classification = SIMULATED_DEMO
    elif sql_h is not None:
        classification = classify_sql_hospital(sql_h)
    else:
        classification = classify_document(doc)
    is_verified = classification == GENUINE_VERIFIED
    doc = doc or {}

    def pick(sql_value, doc_key: str, default=None):
        if sql_value not in (None, "", [], {}):
            return sql_value
        value = doc.get(doc_key)
        return value if value not in (None, "", [], {}) else default

    lat = sql_h.latitude if sql_h is not None and sql_h.latitude is not None else doc.get("lat")
    lng = sql_h.longitude if sql_h is not None and sql_h.longitude is not None else doc.get("lng")
    emg = sql_h.emergency_service if sql_h is not None else None

    # ---- doctors -----------------------------------------------------------------------------
    scheduled = {s.get("doctor_id") for s in firebase_gw.store.query("doctor_schedules", [("is_active", "==", True)])}
    doctors: list[dict] = []
    store_user_ids: set[str] = set()
    if doc.get("id"):
        for d in firebase_gw.store.query("doctor_profiles", [("hospital_id", "==", doc["id"])]):
            # Unverified self-registered doctors are not listed publicly (their affiliation is unconfirmed).
            if not is_bookable_doctor(d):
                continue
            doctors.append(_store_doctor(d, scheduled))
            if d.get("user_id"):
                store_user_ids.add(d["user_id"])
    if sql_h is not None:
        for sd in sql_h.doctors:
            if sd.user_id and sd.user_id in store_user_ids:
                continue  # the same person already listed from their SMARTCARE account
            public_sourced = sd.source_key and sd.source_record_id and sd.source_url and sd.public_profile_status == "public"
            if simulated or public_sourced:
                doctors.append(_sql_doctor(sd, simulated))

    # ---- departments ---------------------------------------------------------------------------
    departments: list[dict] = []
    seen_departments: set[str] = set()
    if sql_h is not None:
        for d in sql_h.departments:
            seen_departments.add((d.name or "").strip().lower())
            departments.append(
                {
                    "id": d.id,
                    "name": d.name,
                    "head": d.head_doctor_name if simulated else "",
                    "floor_or_wing": d.floor_or_wing or "",
                    "is_24x7": bool(d.is_24x7),
                    "source": d.data_source or "",
                }
            )
    if doc.get("id"):
        for d in firebase_gw.store.query("departments", [("hospital_id", "==", doc["id"])]):
            if (d.get("name") or "").strip().lower() in seen_departments:
                continue
            departments.append(
                {"id": d.get("id"), "name": d.get("name", ""), "head": d.get("head_doctor", ""), "floor_or_wing": "", "is_24x7": False, "source": "hospital_admin"}
            )

    # ---- facilities & services -------------------------------------------------------------------
    facilities: list[dict] = []
    seen_facilities: set[str] = set()
    if sql_h is not None:
        for f in sql_h.facilities:
            seen_facilities.add((f.facility_name or "").strip().lower())
            facilities.append(
                {
                    "id": f.id,
                    "name": f.facility_name,
                    "category": f.category,
                    "count": f.capacity_count if f.capacity_count else None,
                    "is_available": bool(f.is_available),
                    "notes": f.notes or "",
                    "source": f.data_source or "",
                }
            )
    for name in doc.get("facilities") or []:
        if str(name).strip().lower() not in seen_facilities:
            facilities.append({"id": f"doc-fac-{len(facilities)}", "name": name, "category": "listed", "count": None, "is_available": True, "notes": "", "source": "hospital_listing"})
    services = []
    if sql_h is not None:
        services = [
            {
                "name": s.service_name,
                "specialty": s.specialty_category,
                "is_emergency_capable": bool(s.is_emergency_capable),
                "is_verified": bool(s.is_verified) and not simulated,
            }
            for s in db.query(HospitalService).filter(HospitalService.hospital_id == sql_h.id).all()
        ]
    diagnostic_services = list(dict.fromkeys([*((sql_h.diagnostic_services or []) if sql_h is not None else []), *[f["name"] for f in facilities if f["category"] == "diagnostic"]]))

    specialties = list(
        dict.fromkeys(
            [
                *((sql_h.registered_specialties or []) if sql_h is not None else []),
                *((s.specialty_name for s in sql_h.specialties) if sql_h is not None else []),
                *(doc.get("specialties") or []),
            ]
        )
    )
    treatments = []
    if sql_h is not None:
        treatments = [
            {
                "id": t.id,
                "name": t.treatment_name,
                "condition": t.disease.name if t.disease else None,
                "summary": t.procedure_summary or "",
                "estimated_min_cost_inr": float(t.estimated_min_cost_inr or 0),
                "estimated_max_cost_inr": float(t.estimated_max_cost_inr or 0),
                "verification_status": t.verification_status,
                "is_simulated": simulated,
            }
            for t in sql_h.treatments
            if t.verification_status in {"verified", "simulated_demo"}
        ]
    elif doc.get("treatments_offered"):
        treatments = [{"id": f"doc-trt-{i}", "name": n, "condition": None, "summary": "", "estimated_min_cost_inr": None, "estimated_max_cost_inr": None, "verification_status": "listed", "is_simulated": simulated} for i, n in enumerate(doc["treatments_offered"])]

    # ---- emergency, capacity, ambulance -------------------------------------------------------------
    emergency = None
    capacity = None
    if emg is not None:
        beds_known = capacity_known(sql_h, emg)
        emergency = {
            "emergency_24x7": bool(emg.emergency_24x7),
            "trauma_level": "" if is_directory_place(sql_h) and not beds_known else (emg.trauma_level or ""),
            "emergency_phone": emg.emergency_phone or "",
            "blood_bank_available": bool(emg.blood_bank_available) if beds_known else None,
        }
    if emg is not None and capacity_known(sql_h, emg):
        capacity = {
            "icu_beds_total": emg.icu_beds_total,
            "icu_beds_available": emg.icu_beds_available,
            "emergency_beds_total": emg.emergency_beds_total,
            "ventilators_available": emg.ventilators_available,
            "updated_at": _iso(emg.updated_at),
            "label": "SIMULATED DEMO VALUES (not real bed availability)" if simulated else "Reported by the hospital (not a live feed)",
            "is_simulated": simulated,
        }
    if emergency is None and doc.get("emergency_services") is not None:
        emergency = {"emergency_24x7": bool(doc.get("emergency_services")), "trauma_level": "", "emergency_phone": "", "blood_bank_available": None}
    if emergency is None and sql_h is not None and emergency_status(sql_h) == "department":
        # The hospital's website names an emergency department without giving its hours.
        emergency = {"emergency_24x7": None, "trauma_level": "", "emergency_phone": emergency_phone(sql_h) or "", "blood_bank_available": None}
    if emergency is not None:
        emergency["status"] = (emergency_status(sql_h) if sql_h is not None else None) or ("24x7" if emergency["emergency_24x7"] else "none")
        emergency["label"] = emergency_label(emergency["status"], sql_h)
    bed_status = doc.get("live_bed_capacity") or None
    ambulance = {
        "available": bool(emg.ambulance_available) if emg is not None else None,
        "label": (
            "Not reported" if emg is None
            else "SIMULATED DEMO VALUE" if simulated
            else "Reported by the hospital"
        ),
    }

    listed = directory_info(sql_h) if sql_h is not None else {}
    if listed and is_directory_place(sql_h):
        stated = bool(listed.get("ambulance_service"))
        ambulance = {
            "available": True if stated else None,
            "label": "Service stated on the hospital's website, not a live status" if stated else "Not stated in public sources",
            "phone": listed.get("ambulance_phone"),
        }

    # ---- staff -------------------------------------------------------------------------------------
    staff: list[dict] = []
    if sql_h is not None:
        for member in db.query(HospitalStaff).filter(HospitalStaff.hospital_id == sql_h.id).order_by(HospitalStaff.full_name).limit(500):
            member_simulated = simulated or member.data_classification == SIMULATED_DEMO
            public_sourced = member.source_key and member.source_record_id and member.source_url and member.public_profile_status == "public"
            if member_simulated or public_sourced:
                staff.append(_staff_member(member, simulated))

    # ---- actions -------------------------------------------------------------------------------------
    bookable = [d for d in doctors if d["is_bookable"]]
    appointment_action = {
        "available": bool(bookable),
        "is_demo": simulated,
        "note": (
            "Demo booking with a simulated doctor; payments run in TEST MODE (no real money)."
            if simulated and bookable
            else "Online booking is open for the doctors marked Bookable."
            if bookable
            else "Online booking is not available for this hospital yet."
        ),
    }
    ambulance_booking = bool(
        sql_h is not None and not simulated and is_verified and lat is not None and lng is not None
    )
    ambulance_action = {
        "available": ambulance_booking,
        "is_demo": simulated,
        "note": (
            "Ambulance booking is offered only for verified real hospitals. This is a simulated hospital: "
            "the patient dashboard's SOS section has a clearly labelled DEMO ambulance simulation."
            if simulated
            else "Book an ambulance from your patient dashboard."
            if ambulance_booking
            else "Ambulance booking is offered only for verified hospitals with a known location."
        ),
    }

    links = {**directions_links(lat, lng), **google_maps_links(lat, lng)}
    directory = directory_info(sql_h) if sql_h is not None else {}
    sources = []
    if sql_h is not None and not simulated:
        rows = (
            db.query(HospitalSourceRecord, HospitalSource.display_name)
            .outerjoin(HospitalSource, HospitalSource.source_key == HospitalSourceRecord.source_key)
            .filter(HospitalSourceRecord.hospital_id == sql_h.id, HospitalSourceRecord.is_mock_data.is_(False), HospitalSourceRecord.source_url != "")
            .order_by(HospitalSourceRecord.source_key, HospitalSourceRecord.external_record_id)
            .limit(50)
        )
        sources = [
            {
                "source": record.source_key,
                "source_name": (record.raw_payload or {}).get("description") or display_name or record.source_key,
                "listed_name": (record.raw_payload or {}).get("listed_name"),
                "url": record.source_url,
                "record_date": (record.raw_payload or {}).get("record_date"),
                "checked_at": _iso(record.fetched_at),
            }
            for record, display_name in rows
        ]
    latest_verification = None
    if sql_h is not None and sql_h.verifications:
        latest = max(sql_h.verifications, key=lambda v: v.submitted_at.isoformat() if v.submitted_at else "")
        latest_verification = {
            "status": latest.verification_status,
            "review_notes": latest.review_notes or "",
            "submitted_at": _iso(latest.submitted_at),
            "verified_at": _iso(latest.verified_at) if is_verified else None,
        }

    hospital = {
        "id": hospital_id,
        "store_id": doc.get("id"),
        "registry_id": sql_h.id if sql_h is not None else None,
        "name": pick(sql_h.name if sql_h is not None else None, "name", ""),
        "logo_url": pick(sql_h.logo_url if sql_h is not None else None, "logo_url"),
        "facility_type": pick(sql_h.facility_type if sql_h is not None else None, "hospital_type", ""),
        "ownership_type": sql_h.ownership_type if sql_h is not None else "",
        "address": pick(sql_h.address if sql_h is not None else None, "address", ""),
        "city": pick(sql_h.city if sql_h is not None else None, "city", ""),
        "district": sql_h.district if sql_h is not None else "",
        "state": pick(sql_h.state if sql_h is not None else None, "state", ""),
        "pincode": pick(sql_h.pincode if sql_h is not None else None, "pincode", ""),
        "phone": pick(sql_h.phone if sql_h is not None else None, "phone", ""),
        "email": pick(sql_h.email if sql_h is not None else None, "email", ""),
        "website": web_link(pick(sql_h.website if sql_h is not None else None, "website", "")) or "",
        "opening_hours": pick(sql_h.opening_hours if sql_h is not None else None, "opening_hours"),
        "latitude": lat,
        "longitude": lng,
        "hfr_facility_id": _confirmed_hfr_id(sql_h) if sql_h is not None else None,
        "is_verified": is_verified,
        "verification_status": "simulated_demo" if simulated else ("verified" if is_verified else (sql_h.verification_status if sql_h is not None else doc.get("verification_status", "pending_review"))),
        "verification_badge": verification_badge(classification),
        "category": base_category(sql_h.facility_type if sql_h is not None else "Hospital"),
        "former_names": directory.get("former_names") or [],
        "opening_hours_text": directory.get("opening_hours_text"),
        "source_label": _source_label(sql_h) if sql_h is not None else ("SMARTCARE simulated demo data" if simulated else (doc.get("source") or "Hospital admin registration")),
        "source_type": sql_h.source_type if sql_h is not None else (doc.get("source") or ""),
        "verification_evidence_reference": (sql_h.verification_evidence_reference or "") if (sql_h is not None and is_verified) else "",
        "last_verified_at": _iso(sql_h.last_verified_at) if (sql_h is not None and is_verified) else None,
        "last_updated_at": _iso(sql_h.updated_at) if sql_h is not None else doc.get("updated_at"),
        "latest_verification": latest_verification,
        **classification_fields(classification),
    }

    return {
        "hospital": hospital,
        "data_notice": (
            "SIMULATED DEMO DATA: this hospital, its doctors, staff and numbers are fictional and exist only "
            "to demonstrate SMARTCARE. It is not a real or verified facility."
            if simulated
            else "This is a real place listed from public sources. SMARTCARE has not verified it and it has not joined "
            "SMARTCARE. Call before you travel."
            if sql_h is not None and is_directory_place(sql_h) and not is_verified
            else None
        ),
        "sources": sources,
        "directory": (
            {key: directory.get(key) for key in ("separate_sources", "checked_at", "own_website_checked", "specialties_source", "phone_source", "position_source", "emergency_source")}
            if directory
            else None
        ),
        "overview": {
            "specialties": specialties,
            "treatments": treatments,
            "services": services,
            "diagnostic_services": diagnostic_services,
            "emergency": emergency,
            "capacity": capacity,
            "bed_status": bed_status,
            "ambulance": ambulance,
        },
        "doctors": doctors,
        "departments": departments,
        "facilities": facilities,
        "staff": staff,
        "location": {
            "latitude": lat,
            "longitude": lng,
            "address": ", ".join(p for p in [hospital["address"], hospital["city"], hospital["district"], hospital["state"], hospital["pincode"]] if p),
            "coordinates_label": (
                "Demo location: a real city area used for a fictional hospital"
                if simulated
                else "Position from OpenStreetMap"
                if "openstreetmap.org" in str(directory.get("position_source") or "")
                else "Position from Overture Maps"
                if "overture" in str(directory.get("position_source") or "").lower()
                else "Coordinates from the hospital's source record"
                if lat is not None
                else "Location not provided"
            ),
            **links,
        },
        "reviews": {"available": False, "items": [], "message": REVIEWS_NOTICE},
        "actions": {"appointment": appointment_action, "ambulance": ambulance_action},
    }
