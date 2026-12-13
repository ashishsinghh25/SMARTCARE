import math
import re
import uuid
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app.db.models import (
    Disease,
    Doctor,
    Hospital,
    HospitalAdmin,
    HospitalApiSyncLog,
    HospitalDepartment,
    HospitalEmergencyService,
    HospitalFacility,
    HospitalFacilityIdentifier,
    HospitalSpecialty,
    HospitalService,
    HospitalSource,
    HospitalSourceRecord,
    HospitalStaff,
    HospitalTreatment,
    HospitalVerification,
    VerificationHistory,
)
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_HOSPITAL_ADMIN,
    ROLE_SUPER_ADMIN,
    has_role,
    is_super_admin,
    log_audit,
    require_auth,
)
from app.services.abdm_hfr_service import abdm_hfr_client
from app.services.access_control import link_account_hospital
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, invalid_input_response, notify, notify_admins, number_value, part_value, text_value, web_address_value, web_link
from app.services.user_service import get_user
from app.services.data_classification import (
    SIMULATED_STATUS,
    SIMULATED_VERIFICATION_ERROR,
    classification_fields,
    classify_sql_hospital,
    is_simulated_document,
    is_simulated_hospital,
)
from app.services.facility_directory import (
    CATEGORY_FILTERS,
    capacity_known,
    directory_label,
    emergency_status,
    is_directory_place,
    matches_category,
    or_null,
    public_fields,
)
from app.services.nationwide_import_service import sanitize_source_url

hfr_bp = Blueprint("hfr", __name__, url_prefix="/api/hfr")
hfr_bp.register_error_handler(InvalidInput, invalid_input_response)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a))), 2)


def _classify_record(h: Hospital) -> str:
    if h.is_mock_data or h.source_type == "abdm_hfr_mock":
        return "SIMULATED"
    if h.is_verified and h.verification_evidence_reference:
        return "VERIFIED"
    return "UNVERIFIED"


def _confirmed_hfr_id(h: Hospital) -> str | None:
    if h.is_mock_data or not h.hfr_facility_id:
        return None
    if h.source_type == "abdm_hfr_live":
        return h.hfr_facility_id
    if any(
        identifier.identifier_type == "ABDM_HFR_ID"
        and identifier.identifier_value == h.hfr_facility_id
        and identifier.verified_status == "verified"
        for identifier in h.identifiers
    ):
        return h.hfr_facility_id
    return None


def _source_label(h: Hospital) -> str:
    if h.is_mock_data or h.source_type == "abdm_hfr_mock":
        return "SIMULATED DEVELOPMENT SAMPLE (Not Genuine ABDM HFR)"
    if h.source_type == "abdm_hfr_live":
        return "ABDM HEALTH FACILITY REGISTRY (AUTHORIZED LIVE)"
    if h.source_type == "hospital_submitted":
        return "SMARTCARE HOSPITAL-SUBMITTED DATA (PENDING SOURCE REVIEW)"
    if is_directory_place(h):
        return directory_label(h)
    return f"SOURCE-LISTED DIRECTORY ({h.source_type or 'Source not recorded'})"


def _serialize_hospital_card(h: Hospital, lat: float | None = None, lng: float | None = None) -> dict:
    dist = _haversine_km(lat, lng, h.latitude, h.longitude) if (lat is not None and lng is not None and h.latitude is not None and h.longitude is not None) else None
    eta = max(4, int(round((dist / 26.0) * 60))) if dist is not None else None

    emg = h.emergency_service
    beds_known = capacity_known(h, emg)
    all_specs = list(dict.fromkeys([*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)]))
    verified_treatments = [t for t in h.treatments if t.verification_status == "verified"]
    simulated = is_simulated_hospital(h)
    listed_treatments = verified_treatments or ([t for t in h.treatments if t.verification_status == SIMULATED_STATUS] if simulated else [])

    has_evidence = bool(h.is_verified and h.verification_evidence_reference)
    display_verification_status = h.verification_status
    nationwide_status = h.nationwide_status or ("MOCK" if h.is_mock_data else "Pending verification")
    if not has_evidence and nationwide_status in {"Hospital verified", "ABDM registered"}:
        nationwide_status = "Pending verification"
        display_verification_status = "pending_review"

    return {
        "id": h.id,
        "hfr_facility_id": _confirmed_hfr_id(h),
        "name": h.name,
        "facility_type": h.facility_type,
        "ownership_type": or_null(h.ownership_type),
        "address": or_null(h.address),
        "state": h.state,
        "district": h.district,
        "city": h.city,
        "pincode": or_null(h.pincode),
        "latitude": h.latitude,
        "longitude": h.longitude,
        "phone": or_null(h.phone),
        "email": or_null(h.email),
        "website": web_link(h.website),
        **public_fields(h, emg),
        "distance_km": dist,
        "estimated_travel_minutes": eta,
        "record_classification": _classify_record(h),
        **classification_fields(classify_sql_hospital(h)),
        "registry_info": {
            "hfr_facility_id": _confirmed_hfr_id(h),
            "source_type": h.source_type,
            "is_mock_data": h.is_mock_data,
            "source_label": _source_label(h),
            "registered_specialties": h.registered_specialties or [],
            "last_sync_at": h.last_sync_at.isoformat() if h.last_sync_at else None,
        },
        "smartcare_verified_data": {
            "verification_status": display_verification_status,
            "is_verified": has_evidence,
            "all_specialties": all_specs,
            "verified_treatments_count": len(verified_treatments),
            "sample_treatments": [t.treatment_name for t in listed_treatments[:3]],
            "doctors_count": sum(
                1 for doctor in h.doctors
                if doctor.source_key and doctor.source_record_id and doctor.source_url
                and doctor.public_profile_status == "public"
            ),
            "emergency_24x7": bool(emg.emergency_24x7) if emg else False,
            "trauma_level": emg.trauma_level if emg else "Not Specified",
            # Unknown capacity is null (not 0, which would mean "none free").
            "icu_beds_available": emg.icu_beds_available if beds_known else None,
            "icu_beds_total": emg.icu_beds_total if beds_known else None,
            "blood_bank_available": bool(emg.blood_bank_available) if beds_known else None,
            "capacity_label": _capacity_label(h, emg),
        },
    }


BED_FIELDS = ("icu_beds_total", "icu_beds_available", "emergency_beds_total", "ventilators_available", "blood_bank_available")


def _capacity_label(h: Hospital, emg) -> str:
    if not capacity_known(h, emg):
        return "Not reported"
    if is_simulated_hospital(h):
        return "SIMULATED DEMO VALUES (not real bed availability)"
    return "Reported by the hospital (not a live feed)"


def _authorize_hospital_admin(db, hospital_id: str) -> bool:
    if g.current_user["role"] == ROLE_SUPER_ADMIN:
        return True
    admin_link = (
        db.query(HospitalAdmin)
        .filter(
            HospitalAdmin.hospital_id == hospital_id,
            HospitalAdmin.user_id == g.current_user["id"],
            HospitalAdmin.is_active.is_(True),
        )
        .first()
    )
    return admin_link is not None


@hfr_bp.get("/status")
def hfr_integration_status():
    return jsonify(abdm_hfr_client.status_report()), 200


@hfr_bp.post("/connection/test")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def test_hfr_live_connection():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required", "error_code": "INVALID_REQUEST"}), 422
    sample_facility_id = data.get("sample_facility_id", "")
    if not isinstance(sample_facility_id, str):
        return jsonify({"error": "sample_facility_id must be a string", "error_code": "INVALID_FACILITY_ID"}), 422
    res = abdm_hfr_client.test_live_connection(sample_facility_id=sample_facility_id.strip())
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="ABDM_HFR_CONNECTION_TEST",
        resource_type="abdm_hfr",
        resource_id=res.get("connection_state", "UNKNOWN"),
    )
    status_code = 503 if res.get("connection_state") == "UNAVAILABLE" else 200
    if res.get("connection_state") in {"FACILITY_ID_REQUIRED", "INVALID_FACILITY_ID"}:
        status_code = 422
    if status_code >= 400:
        res["error"] = res.get("message", "ABDM HFR connection test failed.")
    return jsonify(res), status_code


@hfr_bp.get("/meta/locations")
def hfr_meta_locations():
    with get_db_session() as db:
        rows = db.query(Hospital.state, Hospital.district, Hospital.city, Hospital.ownership_type).all()
        specs = db.query(HospitalSpecialty.specialty_name).distinct().all()
        diseases = db.query(Disease).order_by(Disease.name).all()
        states = sorted({r[0] for r in rows if r[0]})
        districts = sorted({r[1] for r in rows if r[1]})
        cities = sorted({r[2] for r in rows if r[2]})
        ownerships = sorted({r[3] for r in rows if r[3]})
        return jsonify(
            {
                "states": states,
                "districts": districts,
                "cities": cities,
                "ownership_types": ownerships,
                "specialties": sorted({s[0] for s in specs if s[0]}),
                "diseases": [
                    {"id": d.id, "name": d.name, "icd10_code": d.icd10_code, "category": d.category}
                    for d in diseases
                ],
                "abdm_hfr_mode": abdm_hfr_client.effective_mode(),
            }
        ), 200


@hfr_bp.get("/hospitals/search")
def search_hfr_hospitals():
    q = (request.args.get("q") or "").strip().lower()
    state = (request.args.get("state") or "").strip().lower()
    district = (request.args.get("district") or "").strip().lower()
    city = (request.args.get("city") or "").strip().lower()
    pincode = (request.args.get("pincode") or "").strip()
    ownership = (request.args.get("ownership") or "").strip().lower()
    specialty = (request.args.get("specialty") or "").strip().lower()
    disease_q = (request.args.get("disease") or "").strip().lower()
    emergency_only = request.args.get("emergency_only") == "true"
    category = (request.args.get("category") or "").strip().lower()
    if category and category not in CATEGORY_FILTERS:
        return jsonify({"error": f"category must be one of: {', '.join(sorted(CATEGORY_FILTERS))}", "error_code": "INVALID_CATEGORY"}), 422
    verified_only = request.args.get("verified_only") == "true"
    exclude_simulated = request.args.get("exclude_simulated") == "true"
    classification = (request.args.get("classification") or "").strip().upper()
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    radius_km = request.args.get("radius_km", type=float)
    page = max(1, request.args.get("page", default=1, type=int))
    per_page = min(50, max(1, request.args.get("per_page", default=12, type=int)))

    with get_db_session() as db:
        # Load related rows in a few batched queries instead of several queries per hospital.
        hospitals = (
            db.query(Hospital)
            .options(
                selectinload(Hospital.specialties),
                selectinload(Hospital.treatments).selectinload(HospitalTreatment.disease),
                selectinload(Hospital.doctors),
                selectinload(Hospital.emergency_service),
                selectinload(Hospital.identifiers),
            )
            .all()
        )
        filtered: list[dict] = []
        counts = {"verified": 0, "unverified": 0, "simulated": 0}

        for h in hospitals:
            # A plain list shows care providers; a text search or an explicit category can show the rest.
            if (category or not q) and not matches_category(h, category):
                continue
            rec_cls = _classify_record(h)
            if rec_cls == "SIMULATED":
                counts["simulated"] += 1
            elif rec_cls == "VERIFIED":
                counts["verified"] += 1
            else:
                counts["unverified"] += 1

            if exclude_simulated and rec_cls == "SIMULATED":
                continue
            if classification == "GENUINE" and rec_cls == "SIMULATED":
                continue
            elif classification in {"VERIFIED", "UNVERIFIED", "SIMULATED"} and rec_cls != classification:
                continue
            if state and state not in (h.state or "").lower():
                continue
            if district and district not in (h.district or "").lower():
                continue
            if city and city not in (h.city or "").lower():
                continue
            if pincode and (h.pincode or "") != pincode:
                continue
            if ownership and ownership not in (h.ownership_type or "").lower():
                continue
            if verified_only and rec_cls != "VERIFIED":
                continue
            if emergency_only and emergency_status(h) not in {"24x7", "department"}:
                continue

            all_specs = [*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)]
            if specialty and not any(specialty in s.lower() for s in all_specs):
                continue

            if disease_q:
                tr_hay = " ".join(
                    [t.treatment_name + " " + (t.disease.name if t.disease else "") for t in h.treatments]
                ).lower()
                if disease_q not in tr_hay:
                    continue

            if q:
                hay = " ".join(
                    [
                        h.name or "",
                        *((h.field_sources or {}).get("directory_check", {}).get("former_names") or []),
                        h.hfr_facility_id or "",
                        h.address or "",
                        h.city or "",
                        h.district or "",
                        h.state or "",
                        h.pincode or "",
                        *all_specs,
                        *(t.treatment_name for t in h.treatments),
                    ]
                ).lower()
                if q not in hay:
                    continue

            card = _serialize_hospital_card(h, lat=lat, lng=lng)
            if radius_km is not None and card["distance_km"] is not None and card["distance_km"] > radius_km:
                continue
            filtered.append(card)

        if lat is not None and lng is not None:
            filtered.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 999999)
        else:
            filtered.sort(key=lambda x: (not x["smartcare_verified_data"]["is_verified"], x["name"]))

        total = len(filtered)
        start = (page - 1) * per_page
        end = start + per_page
        items = filtered[start:end]

        status_rep = abdm_hfr_client.status_report()
        return jsonify(
            {
                "hospitals": items,
                "classification_counts": counts,
                "pagination": {
                    "page": page,
                    "per_page": per_page,
                    "total": total,
                    "total_pages": max(1, math.ceil(total / per_page)),
                },
                "abdm_hfr_mode": abdm_hfr_client.effective_mode(),
                "hfr_connection_status": status_rep,
                "mock_data_notice": (
                    None
                    if status_rep["live_verified"]
                    else "SMARTCARE is not connected to the government hospital registry (ABDM). Places marked SIMULATED are fictional samples."
                ),
            }
        ), 200


def build_sql_hospital_detail_payload(db, h: Hospital) -> dict:
    has_verification_evidence = bool(h.is_verified and h.verification_evidence_reference)
    emg = h.emergency_service
    latest_ver = (
        db.query(HospitalVerification)
        .filter(HospitalVerification.hospital_id == h.id)
        .order_by(HospitalVerification.submitted_at.desc())
        .first()
    )
    source_key = {"abdm_hfr_live": "abdm_hfr", "abdm_hfr_mock": "abdm_hfr"}.get(h.source_type, h.source_type)
    source = db.query(HospitalSource).filter(HospitalSource.source_key == source_key).first() if source_key else None
    latest_source_record = (
        db.query(HospitalSourceRecord)
        .filter(
            HospitalSourceRecord.hospital_id == h.id,
            HospitalSourceRecord.is_mock_data.is_(False),
            HospitalSourceRecord.source_url != "",
        )
        .order_by(HospitalSourceRecord.imported_at.desc())
        .first()
    )
    source_records_count = (
        db.query(HospitalSourceRecord)
        .filter(HospitalSourceRecord.hospital_id == h.id, HospitalSourceRecord.is_mock_data.is_(False))
        .count()
    )
    doctors = [
        doc for doc in h.doctors
        if doc.source_key and doc.source_record_id and doc.source_url and doc.public_profile_status == "public"
    ]
    public_staff = []
    if not h.is_mock_data:
        public_staff.extend(
            {
                "id": doc.id,
                "full_name": doc.full_name,
                "designation": "Doctor",
                "department": doc.specialty or "",
                "qualification": doc.qualification or "",
                "staff_verification_status": doc.staff_verification_status,
                "professional_credential_status": doc.professional_credential_status,
                "affiliation_verification_status": doc.affiliation_verification_status,
                "public_profile_status": doc.public_profile_status,
                "source_url": doc.source_url or (source.source_url if source else ""),
                "last_verified_at": doc.last_verified_at.isoformat() if doc.last_verified_at else None,
                "record_type": "doctor",
            }
            for doc in doctors
        )
        public_staff.extend(
            {
                "id": staff.id,
                "full_name": staff.full_name,
                "designation": staff.designation,
                "department": staff.department,
                "qualification": staff.qualification,
                "staff_verification_status": staff.staff_verification_status,
                "professional_credential_status": staff.professional_credential_status,
                "affiliation_verification_status": staff.affiliation_verification_status,
                "public_profile_status": staff.public_profile_status,
                "source_url": staff.source_url,
                "last_verified_at": staff.last_verified_at.isoformat() if staff.last_verified_at else None,
                "record_type": "staff",
            }
            for staff in h.staff_members
            if staff.source_key and staff.source_record_id and staff.source_url and staff.public_profile_status == "public"
        )
    return {
        "hospital": {
            "id": h.id,
            "hfr_facility_id": _confirmed_hfr_id(h),
            "google_place_id": h.google_place_id,
            "name": h.name,
            "facility_type": h.facility_type,
            "ownership_type": or_null(h.ownership_type),
            "address": or_null(h.address),
            "state": h.state,
            "district": h.district,
            "city": h.city,
            "pincode": or_null(h.pincode),
            "latitude": h.latitude,
            "longitude": h.longitude,
            "phone": or_null(h.phone),
            "email": or_null(h.email),
            "website": web_link(h.website),
            **public_fields(h, emg),
            "registered_specialties": h.registered_specialties or [],
            "diagnostic_services": h.diagnostic_services or [],
            "bed_capacity_verified": h.bed_capacity_verified,
            "appointment_available": bool(
                h.appointment_available
                or any(
                    doc.is_verified
                    and doc.staff_verification_status == "verified"
                    and doc.professional_credential_status == "verified"
                    and doc.affiliation_verification_status == "verified"
                    for doc in doctors
                )
            ),
            "verification_status": (
                h.verification_status
                if has_verification_evidence or h.verification_status != "verified"
                else "pending_review"
            ),
            "nationwide_status": (
                h.nationwide_status or ("MOCK" if h.is_mock_data else "Pending verification")
            ) if has_verification_evidence or h.nationwide_status not in {"Hospital verified", "ABDM registered"}
            else "Pending verification",
            "is_verified": has_verification_evidence,
            "record_classification": _classify_record(h),
            **classification_fields(classify_sql_hospital(h)),
            "source_type": h.source_type,
            "source_url": (
                latest_source_record.source_url
                if latest_source_record
                else (source.source_url if source else "")
            ),
            "source_record_id": latest_source_record.external_record_id if latest_source_record else "",
            "source_license_notes": source.license_notes if source else "",
            "source_records_count": source_records_count,
            "is_mock_data": h.is_mock_data,
            "data_origin_tier": h.data_origin_tier,
            # A simulated hospital has no accreditation, whatever an old seed stored.
            "accreditation_info": {} if is_simulated_hospital(h) else (h.accreditation_info or {}),
            "field_sources": h.field_sources or {},
            "source_label": _source_label(h),
            "verification_evidence_reference": h.verification_evidence_reference or "",
            "last_verified_at": h.last_verified_at.isoformat() if h.is_verified and h.verification_evidence_reference and h.last_verified_at else None,
            "last_sync_at": h.last_sync_at.isoformat() if h.last_sync_at else None,
            "updated_at": h.updated_at.isoformat() if h.updated_at else None,
        },
        "identifiers": [
            {
                "id": i.id,
                "identifier_type": i.identifier_type,
                "identifier_value": i.identifier_value,
                "issuing_authority": i.issuing_authority,
                "is_primary": i.is_primary,
                "verified_status": i.verified_status,
            }
            for i in h.identifiers
            # Simulated hospitals never show a government-format identifier.
            if not (is_simulated_hospital(h) and i.identifier_type == "ABDM_HFR_ID")
        ],
        "verification": (
            {
                "verification_status": (
                    latest_ver.verification_status
                    if latest_ver.evidence_reference or latest_ver.verification_status != "verified"
                    else "pending_review"
                ),
                "abdm_registry_match": latest_ver.abdm_registry_match,
                "evidence_reference": latest_ver.evidence_reference,
                "review_notes": latest_ver.review_notes,
                "submitted_at": latest_ver.submitted_at.isoformat() if latest_ver.submitted_at else None,
                "verified_at": latest_ver.verified_at.isoformat() if latest_ver.verified_at else None,
            }
            if latest_ver
            else None
        ),
        "registry_specialties": [
            {"id": s.id, "specialty_name": s.specialty_name, "specialty_code": s.specialty_code, "source_type": s.source_type}
            for s in h.specialties
            if s.source_type == "hfr_registry"
        ],
        "submitted_specialties": [
            {"id": s.id, "specialty_name": s.specialty_name, "specialty_code": s.specialty_code, "source_type": s.source_type}
            for s in h.specialties
            if s.source_type != "hfr_registry"
        ],
        "departments": [
            {
                "id": d.id,
                "name": d.name,
                "head_doctor_name": d.head_doctor_name if h.is_mock_data else "",
                "floor_or_wing": d.floor_or_wing,
                "is_24x7": d.is_24x7,
                "data_source": d.data_source,
                "availability_status": d.availability_status,
                "source_key": d.source_key,
            }
            for d in h.departments
        ],
        "treatments": [
            {
                "id": t.id,
                "treatment_name": t.treatment_name,
                "disease_name": t.disease.name if t.disease else None,
                "icd10_code": t.disease.icd10_code if t.disease else None,
                "disease_category": t.disease.category if t.disease else None,
                "procedure_summary": t.procedure_summary,
                "estimated_min_cost_inr": float(t.estimated_min_cost_inr or 0),
                "estimated_max_cost_inr": float(t.estimated_max_cost_inr or 0),
                "exclusions": t.exclusions,
                "verification_status": t.verification_status,
                "data_source": t.data_source,
            }
            for t in h.treatments
        ],
        "doctors": [
            {
                "id": doc.id,
                "hpr_id": doc.hpr_id,
                "full_name": doc.full_name,
                "qualification": doc.qualification,
                "specialty": doc.specialty,
                "experience_years": doc.experience_years if doc.experience_years else None,
                "consultation_fee_inr": float(doc.consultation_fee_inr) if doc.consultation_fee_inr else None,
                "is_verified": bool(
                    doc.staff_verification_status == "verified"
                    and doc.professional_credential_status == "verified"
                    and doc.affiliation_verification_status == "verified"
                ),
                "professional_credential_status": doc.professional_credential_status,
                "affiliation_verification_status": doc.affiliation_verification_status,
                "public_profile_status": doc.public_profile_status,
                "source_url": doc.source_url,
                "last_verified_at": doc.last_verified_at.isoformat() if doc.last_verified_at else None,
            }
            for doc in doctors
        ],
        "staff": public_staff,
        "services": [
            {
                "id": service.id,
                "service_name": service.service_name,
                "specialty_category": service.specialty_category,
                "is_emergency_capable": service.is_emergency_capable,
                "verification_status": "verified" if service.is_verified else "pending",
                "source_key": service.source_key,
            }
            for service in db.query(HospitalService).filter(HospitalService.hospital_id == h.id).all()
        ],
        "facilities": [
            {
                "id": f.id,
                "facility_name": f.facility_name,
                "category": f.category,
                "capacity_count": f.capacity_count,
                "is_available": f.is_available,
                "notes": f.notes,
                "data_source": f.data_source,
            }
            for f in h.facilities
        ],
        "emergency_services": (
            {
                "emergency_24x7": emg.emergency_24x7,
                "trauma_level": emg.trauma_level,
                **(
                    {k: getattr(emg, k) for k in BED_FIELDS}
                    if capacity_known(h, emg)
                    else {k: None for k in BED_FIELDS}  # not reported, which is different from zero
                ),
                "ambulance_available": emg.ambulance_available,
                "emergency_phone": emg.emergency_phone,
                "capacity_label": _capacity_label(h, emg),
                "is_simulated": is_simulated_hospital(h),
            }
            if emg
            else None
        ),
    }


@hfr_bp.get("/hospitals/<hospital_id>")
def get_hfr_hospital_detail(hospital_id: str):
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital facility not found"}), 404
        return jsonify(build_sql_hospital_detail_payload(db, h)), 200


@hfr_bp.get("/hospitals/<hospital_id>/specialties")
def get_hfr_hospital_specialties(hospital_id: str):
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        return jsonify(
            {
                "hospital_id": h.id,
                "hospital_name": h.name,
                "hfr_registered_specialties": [
                    s.specialty_name for s in h.specialties if s.source_type == "hfr_registry"
                ]
                or (h.registered_specialties or []),
                "hospital_submitted_specialties": [
                    s.specialty_name for s in h.specialties if s.source_type != "hfr_registry"
                ],
                "departments": [d.name for d in h.departments],
            }
        ), 200


@hfr_bp.get("/hospitals/<hospital_id>/treatments")
def get_hfr_hospital_treatments(hospital_id: str):
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        return jsonify(
            {
                "hospital_id": h.id,
                "hospital_name": h.name,
                "data_disclaimer": "Treatments and diseases are maintained in SMARTCARE's hospital-submitted database, independent of ABDM HFR.",
                "treatments": [
                    {
                        "id": t.id,
                        "treatment_name": t.treatment_name,
                        "disease_name": t.disease.name if t.disease else None,
                        "icd10_code": t.disease.icd10_code if t.disease else None,
                        "procedure_summary": t.procedure_summary,
                        "estimated_min_cost_inr": float(t.estimated_min_cost_inr or 0),
                        "estimated_max_cost_inr": float(t.estimated_max_cost_inr or 0),
                        "exclusions": t.exclusions,
                        "verification_status": t.verification_status,
                        "data_source": t.data_source,
                    }
                    for t in h.treatments
                ],
            }
        ), 200


@hfr_bp.get("/my-hospital")
@require_auth(roles={ROLE_HOSPITAL_ADMIN})
def get_my_managed_hospital():
    with get_db_session() as db:
        link = (
            db.query(HospitalAdmin)
            .filter(HospitalAdmin.user_id == g.current_user["id"], HospitalAdmin.is_active.is_(True))
            .first()
        )
        if not link:
            return jsonify({"hospital": None}), 200
        return jsonify({"hospital_id": link.hospital_id}), 200


def _map_position(data: dict) -> tuple[float, float] | None:
    """Latitude and longitude from a form. None when both are left out; ValueError when they make no sense."""
    values = [data.get("latitude"), data.get("longitude")]
    if all(v in (None, "") for v in values):
        return None
    try:
        lat, lng = (float(v) for v in values)
    except (TypeError, ValueError):
        raise ValueError("Enter latitude and longitude as numbers, or leave both empty.")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        raise ValueError("This latitude and longitude are not a place on the map.")
    return lat, lng


# Text fields of a hospital and how long they may be (the same as the database columns).
HOSPITAL_TEXT_FIELDS = {"name": 255, "facility_type": 80, "ownership_type": 60, "address": 1000, "state": 100, "district": 100, "city": 100, "pincode": 12, "phone": 40, "email": 180}
EMERGENCY_COUNT_FIELDS = ("icu_beds_total", "icu_beds_available", "emergency_beds_total", "ventilators_available")
MAX_EMERGENCY_COUNT = 100_000


def _hospital_texts(data: dict) -> dict:
    """The checked text fields that were sent."""
    texts = {key: text_value(data, key, limit, label=key.replace("_", " ")) for key, limit in HOSPITAL_TEXT_FIELDS.items() if data.get(key) is not None}
    if data.get("website") is not None:
        texts["website"] = web_address_value(data, "website", 255, label="Website")
    return texts


def _emergency_counts(data: dict) -> dict:
    """Only the numbers that were filled in: blank means "not reported", not 0."""
    return {key: number_value(data, key, 0, MAX_EMERGENCY_COUNT, integer=True, label=key) for key in EMERGENCY_COUNT_FIELDS if data.get(key) not in (None, "")}


def _amount(data: dict, key: str, high: float, *, integer: bool = False, default: float = 0) -> float:
    return number_value(data, key, 0, high, integer=integer, label=key.replace("_", " ")) if data.get(key) not in (None, "") else default


@hfr_bp.post("/hospitals/register")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def register_hfr_hospital():
    data = request.get_json(silent=True) or {}
    texts = _hospital_texts(data)
    name, pincode, state, district, city = (texts.get(key, "") for key in ("name", "pincode", "state", "district", "city"))
    hfr_id = text_value(data, "hfr_facility_id", 64).upper() or None
    specialties = data.get("specialties") or []
    if not isinstance(specialties, list) or len(specialties) > 60:
        raise InvalidInput("specialties must be a list with at most 60 entries")
    specialties = list(dict.fromkeys(filter(None, (text_value({"speciality": s}, "speciality", 150, label="Speciality") for s in specialties))))
    counts = _emergency_counts(data)
    trauma_level = text_value(data, "trauma_level", 40) or "Basic"
    emergency_phone = text_value(data, "emergency_phone", 40) or texts.get("phone", "")

    if len(name) < 3 or not state or not city or not pincode:
        return jsonify({"error": "name, state, city, and pincode are required"}), 422
    try:
        position = _map_position(data)
    except ValueError as exc:
        return jsonify({"error": str(exc), "error_code": "VALIDATION_ERROR"}), 422

    # A submitted ID remains a claim until a successful live HFR search confirms it.
    abdm_match = False
    registry_request_succeeded = False
    if hfr_id:
        check = abdm_hfr_client.verify_hfr_identifier(hfr_id)
        registry_request_succeeded = bool(check.get("registry_request_succeeded"))
        abdm_match = registry_request_succeeded and bool(check.get("matched"))

    with get_db_session() as db:
        # Prevent duplicate hospitals
        if hfr_id:
            dup_identifier = (
                db.query(HospitalFacilityIdentifier)
                .filter(
                    func.upper(HospitalFacilityIdentifier.identifier_value) == hfr_id,
                    HospitalFacilityIdentifier.identifier_type.in_(("ABDM_HFR_ID", "ABDM_HFR_CLAIM")),
                )
                .first()
            )
            if dup_identifier:
                return jsonify(
                    {
                        "error": "This HFR identifier is already linked or has a pending claim.",
                        "existing_hospital_id": dup_identifier.hospital_id,
                    }
                ), 409
        dup_name = (
            db.query(Hospital)
            .filter(func.lower(Hospital.name) == name.lower(), Hospital.pincode == pincode)
            .first()
        )
        if dup_name:
            can_claim = _can_be_claimed(db, dup_name)
            return jsonify(
                {
                    "error": "This hospital is already in the list. Ask to manage the existing entry instead." if can_claim else "A hospital with this name and PIN code already exists",
                    "error_code": "ALREADY_LISTED",
                    "existing_hospital_id": dup_name.id,
                    "can_claim": can_claim,
                }
            ), 409

        hid = f"hfr-{uuid.uuid4().hex[:10]}"
        hosp = Hospital(
            id=hid,
            hfr_facility_id=hfr_id if abdm_match else None,
            name=name,
            facility_type=texts.get("facility_type") or "Hospital",
            ownership_type=texts.get("ownership_type") or "Private",
            address=texts.get("address", ""),
            state=state,
            district=district or city,
            city=city,
            pincode=pincode,
            latitude=position[0] if position else None,
            longitude=position[1] if position else None,
            phone=texts.get("phone", ""),
            email=texts.get("email", g.current_user.get("email") or ""),
            website=texts.get("website", ""),
            registered_specialties=[],
            # Rule: NEVER automatically mark an unverified hospital as verified
            verification_status="pending_review",
            is_verified=False,
            source_type="hospital_submitted",
            is_mock_data=False,
        )
        db.add(hosp)
        db.flush()
        if has_role(g.current_user, ROLE_HOSPITAL_ADMIN):
            link_account_hospital(db, hosp, g.current_user)

        if hfr_id:
            db.add(
                HospitalFacilityIdentifier(
                    id=f"ident-{uuid.uuid4().hex[:10]}",
                    hospital_id=hid,
                    identifier_type="ABDM_HFR_ID" if abdm_match else "ABDM_HFR_CLAIM",
                    identifier_value=hfr_id,
                    issuing_authority=(
                        "ABDM HFR live registry"
                        if abdm_match
                        else "Hospital submitted; not confirmed by ABDM HFR"
                    ),
                    is_primary=abdm_match,
                    verified_status="verified" if abdm_match else "pending_verification",
                )
            )

        for spec in specialties:
            db.add(
                HospitalSpecialty(
                    id=f"spec-{uuid.uuid4().hex[:10]}",
                    hospital_id=hid,
                    specialty_name=spec,
                    source_type="hospital_submitted",
                    is_verified=False,
                )
            )

        db.add(
            HospitalAdmin(
                id=f"hadm-{uuid.uuid4().hex[:10]}",
                hospital_id=hid,
                user_id=g.current_user["id"],
                full_name=g.current_user["full_name"],
                email=g.current_user.get("email") or "",
                phone=g.current_user.get("phone") or "",
            )
        )

        db.add(
            HospitalEmergencyService(
                id=f"emg-svc-{uuid.uuid4().hex[:10]}",
                hospital_id=hid,
                emergency_24x7=bool(data.get("emergency_24x7", False)),
                trauma_level=trauma_level,
                **{key: counts.get(key, 0) for key in EMERGENCY_COUNT_FIELDS},
                blood_bank_available=bool(data.get("blood_bank_available", False)),
                ambulance_available=bool(data.get("ambulance_available", False)),
                emergency_phone=emergency_phone,
            )
        )

        db.add(
            HospitalVerification(
                id=f"ver-{uuid.uuid4().hex[:10]}",
                hospital_id=hid,
                hfr_facility_id=hfr_id if abdm_match else None,
                verification_status="pending_review",
                abdm_registry_match=abdm_match,
                review_notes="Submitted for administrative verification.",
            )
        )

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="HFR_HOSPITAL_REGISTERED",
        resource_type="hospitals",
        resource_id=hid,
    )
    return jsonify(
        {
            "hospital_id": hid,
            "verification_status": "pending_review",
            "abdm_registry_match": abdm_match,
            "hfr_identifier_status": "verified" if abdm_match else "pending_verification",
            "registry_request_succeeded": registry_request_succeeded,
        }
    ), 201


# What a verification is about; changing one of these asks for a new review.
IDENTITY_FIELDS = ("name", "state", "city", "pincode")


@hfr_bp.put("/hospitals/<hospital_id>")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def update_hfr_hospital(hospital_id: str):
    data = request.get_json(silent=True) or {}
    # Everything is checked before anything is written.
    texts = _hospital_texts(data)
    if len(texts.get("name", "---")) < 3:
        raise InvalidInput("The name must have at least 3 characters")
    em = part_value(data, "emergency_services")
    counts = _emergency_counts(em)
    em_texts = {key: text_value(em, key, 40, label=key.replace("_", " ")) for key in ("trauma_level", "emergency_phone") if key in em}
    dep, tr, doc, fac = (part_value(data, key) for key in ("add_department", "add_treatment", "add_doctor", "add_facility"))
    try:
        position = _map_position(data)
    except ValueError as exc:
        return jsonify({"error": str(exc), "error_code": "VALIDATION_ERROR"}), 422
    new_hfr = str(data.get("hfr_facility_id") or "").strip().upper()
    if "hfr_facility_id" in data and new_hfr:
        with get_db_session() as db:
            current = db.get(Hospital, hospital_id)
            if not current:
                return jsonify({"error": "Hospital not found"}), 404
            if not _authorize_hospital_admin(db, hospital_id):
                return jsonify({"error": "Not authorized to manage this hospital"}), 403
            current_hfr = current.hfr_facility_id or ""
        if new_hfr != current_hfr:
            check = abdm_hfr_client.verify_hfr_identifier(new_hfr)
            if not check.get("registry_request_succeeded") or not check.get("matched"):
                return jsonify(
                    {
                        "error": "HFR Facility ID was not confirmed by a successful authorized ABDM request.",
                        "registry_request_succeeded": bool(check.get("registry_request_succeeded")),
                    }
                ), 422

    review_again = False
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        if not _authorize_hospital_admin(db, hospital_id):
            return jsonify({"error": "Not authorized to manage this hospital"}), 403

        if h.is_verified and not is_super_admin(g.current_user):
            # The review was about this name in this place. After a change somebody has to look again.
            review_again = any(f in texts and texts[f] != (getattr(h, f) or "") for f in IDENTITY_FIELDS)
            if review_again:
                h.is_verified = False
                h.verification_status = "pending_review"
                h.nationwide_status = "Pending verification"
                h.verification_evidence_reference = ""

        for field, value in texts.items():
            setattr(h, field, value)
        if position:
            h.latitude, h.longitude = position
        if "hfr_facility_id" in data:
            if new_hfr and new_hfr != (h.hfr_facility_id or ""):
                conflict = db.query(Hospital).filter(func.upper(Hospital.hfr_facility_id) == new_hfr, Hospital.id != h.id).first()
                if conflict:
                    return jsonify({"error": "HFR Facility ID already linked to another hospital"}), 409
                h.hfr_facility_id = new_hfr

        # Optional additions of departments, specialties, treatments, doctors, facilities, emergency
        if dep:
            db.add(
                HospitalDepartment(
                    id=f"dept-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    name=text_value(dep, "name", 150, required=True, label="Department name"),
                    head_doctor_name=text_value(dep, "head_doctor_name", 150, label="Head doctor"),
                    floor_or_wing=text_value(dep, "floor_or_wing", 80, label="Floor or wing"),
                    is_24x7=bool(dep.get("is_24x7", False)),
                    data_source="hospital_submitted",
                )
            )

        speciality = text_value(data, "add_specialty", 150, label="Speciality")
        if speciality:
            db.add(
                HospitalSpecialty(
                    id=f"spec-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    specialty_name=speciality,
                    source_type="hospital_submitted",
                    is_verified=False,
                )
            )

        if tr:
            treatment_name = text_value(tr, "treatment_name", 200, required=True, label="Treatment name")
            min_cost, max_cost = (_amount(tr, key, 100_000_000) for key in ("estimated_min_cost_inr", "estimated_max_cost_inr"))
            if max_cost and min_cost > max_cost:
                raise InvalidInput("The lowest cost cannot be higher than the highest cost")
            disease_id = text_value(tr, "disease_id", 64) or None
            if disease_id and not db.get(Disease, disease_id):
                raise InvalidInput("This disease is not in the list")
            dname = text_value(tr, "disease_name", 180, label="Disease")
            if not disease_id and dname:
                dis = db.query(Disease).filter(func.lower(Disease.name) == dname.lower()).first()
                if not dis:
                    dis = Disease(
                        id=f"dis-{uuid.uuid4().hex[:8]}",
                        name=dname,
                        icd10_code=text_value(tr, "icd10_code", 32, label="ICD-10 code"),
                        category=text_value(tr, "disease_category", 100, label="Disease category") or "General",
                    )
                    db.add(dis)
                    db.flush()
                disease_id = dis.id

            db.add(
                HospitalTreatment(
                    id=f"trt-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    disease_id=disease_id,
                    treatment_name=treatment_name,
                    procedure_summary=text_value(tr, "procedure_summary", 2000, label="Description"),
                    estimated_min_cost_inr=min_cost,
                    estimated_max_cost_inr=max_cost,
                    exclusions=text_value(tr, "exclusions", 1000, label="Exclusions"),
                    verification_status="pending_review",
                    data_source="hospital_submitted",
                )
            )

        if doc:
            db.add(
                Doctor(
                    id=f"hfr-doc-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    hpr_id=text_value(doc, "hpr_id", 64) or None,
                    full_name=text_value(doc, "full_name", 180, required=True, label="Doctor's name"),
                    medical_registration_number=text_value(doc, "medical_registration_number", 100, label="Registration number"),
                    qualification=text_value(doc, "qualification", 180, label="Qualification"),
                    specialty=text_value(doc, "specialty", 150, label="Speciality"),
                    experience_years=_amount(doc, "experience_years", 80, integer=True),
                    consultation_fee_inr=_amount(doc, "consultation_fee_inr", 1_000_000),
                    is_verified=False,
                )
            )

        if fac:
            db.add(
                HospitalFacility(
                    id=f"fac-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    facility_name=text_value(fac, "facility_name", 150, required=True, label="Facility name"),
                    category=text_value(fac, "category", 60, label="Category") or "equipment",
                    capacity_count=_amount(fac, "capacity_count", MAX_EMERGENCY_COUNT, integer=True, default=1),
                    is_available=bool(fac.get("is_available", True)),
                    notes=text_value(fac, "notes", 1000, label="Notes"),
                    data_source="hospital_submitted",
                )
            )

        if em:
            svc = h.emergency_service
            if not svc:
                svc = HospitalEmergencyService(id=f"emg-svc-{uuid.uuid4().hex[:10]}", hospital_id=h.id)
                db.add(svc)
            for k in ["emergency_24x7", "blood_bank_available", "ambulance_available"]:
                if k in em:
                    setattr(svc, k, bool(em[k]))
            for k, value in {**counts, **em_texts}.items():
                setattr(svc, k, value)

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="HFR_HOSPITAL_UPDATED",
        resource_type="hospitals",
        resource_id=hospital_id,
    )
    if review_again:
        notify_admins("verification", "Hospital needs a new review", "A verified hospital changed its name or place. It is shown as not verified until you check it.", resource_id=hospital_id)
    return jsonify({"status": "updated", "hospital_id": hospital_id, "review_again": review_again}), 200


# --- Claiming an entry that came from public sources ------------------------------------------------
# A genuine hospital finds itself in the directory already. Its administrator asks to manage the entry;
# a Super Admin compares the proof and decides. Managing an entry does not make it "verified".

CLAIMS = "hospital_claims"


def _can_be_claimed(db, h: Hospital) -> bool:
    managed = db.query(HospitalAdmin.id).filter(HospitalAdmin.hospital_id == h.id, HospitalAdmin.is_active.is_(True)).first()
    return not is_simulated_hospital(h) and managed is None


@hfr_bp.get("/hospital-claims/mine")
@require_auth(roles={ROLE_HOSPITAL_ADMIN})
def my_hospital_claims():
    rows = firebase_gw.store.query(CLAIMS, [("user_id", "==", g.current_user["id"])], order_by="created_at", descending=True)
    fields = ("id", "hospital_id", "hospital_name", "status", "decision_reason", "created_at")
    return jsonify({"claims": [{f: r.get(f) for f in fields} for r in rows]}), 200


@hfr_bp.post("/hospitals/<hospital_id>/claim")
@require_auth(roles={ROLE_HOSPITAL_ADMIN})
def claim_hospital(hospital_id: str):
    user = g.current_user
    data = request.get_json(silent=True) or {}
    if is_simulated_document(user):
        return jsonify({"error": "Demo accounts cannot manage a real hospital.", "error_code": "DEMO_ACCOUNT"}), 403
    position = text_value(data, "position", 80, required=True, label="Your position")
    message = text_value(data, "message", 500, label="Message")
    proof = sanitize_source_url(data.get("proof_url"))
    if not proof:
        raise InvalidInput("Give an https link that shows you work for this hospital, for example its official website or registration")
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        if not _can_be_claimed(db, h):
            return jsonify({"error": "This entry is already managed by somebody", "error_code": "ALREADY_MANAGED"}), 409
        if db.query(HospitalAdmin.id).filter(HospitalAdmin.user_id == user["id"], HospitalAdmin.is_active.is_(True)).first():
            return jsonify({"error": "Your account already manages a hospital", "error_code": "ALREADY_ADMIN"}), 409
        name, city = h.name, h.city

    def txn(store):
        if store.query(CLAIMS, [("user_id", "==", user["id"]), ("status", "==", "pending")]):
            return None
        return store.add_doc(
            CLAIMS,
            {"hospital_id": hospital_id, "hospital_name": name, "city": city, "user_id": user["id"], "position": position, "proof_url": proof, "message": message, "status": "pending"},
            doc_id=f"hcl-{uuid.uuid4().hex[:10]}",
        )

    claim = firebase_gw.store.run_atomic(txn)
    if claim is None:
        return jsonify({"error": "One of your requests is still waiting for a decision", "error_code": "CLAIM_PENDING"}), 409
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="HOSPITAL_CLAIM_SENT", resource_type="hospitals", resource_id=hospital_id)
    notify_admins("verification", "Request to manage a hospital", f"Somebody asks to manage the entry of {name}.", resource_id=claim["id"])
    return jsonify({"claim": {"id": claim["id"], "status": "pending", "hospital_name": name}}), 201


@hfr_bp.post("/hospital-claims/<claim_id>/decision")
@require_auth(roles={ROLE_SUPER_ADMIN})
def decide_hospital_claim(claim_id: str):
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    if decision not in {"approve", "reject"}:
        raise InvalidInput("decision must be approve or reject")
    reason = text_value(data, "reason", 300, required=decision == "reject", label="Reason")
    claim = firebase_gw.store.get_doc(CLAIMS, claim_id)
    if not claim:
        return jsonify({"error": "Request not found"}), 404
    if claim.get("status") != "pending":
        return jsonify({"error": "This request was already decided", "error_code": "ALREADY_DECIDED"}), 409
    claimant = get_user(claim["user_id"])
    if decision == "approve":
        if not claimant or not claimant.get("is_active", True) or not has_role(claimant, ROLE_HOSPITAL_ADMIN):
            return jsonify({"error": "The account of this request is no longer a hospital administrator", "error_code": "ACCOUNT_CHANGED"}), 409
        with get_db_session() as db:
            h = db.get(Hospital, claim["hospital_id"])
            if not h or not _can_be_claimed(db, h):
                return jsonify({"error": "This entry is already managed by somebody", "error_code": "ALREADY_MANAGED"}), 409
            db.add(
                HospitalAdmin(
                    id=f"hadm-{uuid.uuid4().hex[:10]}",
                    hospital_id=h.id,
                    user_id=claimant["id"],
                    full_name=claimant["full_name"],
                    email=claimant.get("email") or "",
                    phone=claimant.get("phone") or "",
                )
            )
            link_account_hospital(db, h, claimant)
    status = "approved" if decision == "approve" else "rejected"
    firebase_gw.store.set_doc(CLAIMS, claim_id, {"status": status, "decision_reason": reason, "decided_by_user_id": g.current_user["id"], "decided_at": utc_now_iso()}, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_SUPER_ADMIN, action="HOSPITAL_CLAIM_DECIDED", resource_type="hospitals", resource_id=claim["hospital_id"], metadata={"decision": status})
    notify(
        claim["user_id"],
        "verification",
        "You can manage your hospital now" if status == "approved" else "Request not approved",
        f"You manage the entry of {claim['hospital_name']}. Please check and complete it." if status == "approved" else f"Reason: {reason}",
        resource_id=claim["hospital_id"],
    )
    return jsonify({"claim_id": claim_id, "status": status}), 200


@hfr_bp.post("/hospitals/<hospital_id>/verify")
@require_auth(roles={ROLE_SUPER_ADMIN})
def verify_hfr_hospital(hospital_id: str):
    data = request.get_json(silent=True) or {}
    decision = data.get("decision", "verified")
    evidence_reference = sanitize_source_url(data.get("evidence_reference"))
    if decision not in {"verified", "rejected", "pending_review"}:
        return jsonify({"error": "decision must be verified, rejected, or pending_review"}), 422
    if decision == "verified" and not evidence_reference:
        return jsonify({"error": "A valid HTTPS evidence_reference is required before a hospital can be marked verified."}), 422

    now = datetime.now(timezone.utc)
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        if is_simulated_hospital(h):
            # Any decision would relabel simulated data as a reviewed genuine record.
            return jsonify(SIMULATED_VERIFICATION_ERROR), 422

        abdm_match = False
        if h.hfr_facility_id:
            hfr_check = abdm_hfr_client.verify_hfr_identifier(h.hfr_facility_id)
            abdm_match = bool(hfr_check.get("registry_request_succeeded") and hfr_check.get("matched"))

        previous_status = h.nationwide_status or h.verification_status
        h.verification_status = decision
        h.is_verified = decision == "verified"
        h.verification_evidence_reference = evidence_reference if h.is_verified else ""
        h.nationwide_status = "Hospital verified" if h.is_verified else "Pending verification"
        h.last_verified_at = now if h.is_verified else h.last_verified_at

        db.add(
            HospitalVerification(
                id=f"ver-{uuid.uuid4().hex[:10]}",
                hospital_id=h.id,
                hfr_facility_id=h.hfr_facility_id,
                verification_status=decision,
                abdm_registry_match=abdm_match,
                evidence_reference=evidence_reference or "",
                reviewed_by_user_id=g.current_user["id"],
                review_notes=data.get("review_notes") or (f"Evidence: {evidence_reference}" if evidence_reference else f"Administrative decision: {decision}"),
                verified_at=now if decision == "verified" else None,
            )
        )
        db.add(
            VerificationHistory(
                id=f"vh-{uuid.uuid4().hex[:12]}",
                entity_type="hospital",
                entity_id=h.id,
                verification_aspect="facility",
                previous_status=previous_status,
                new_status=decision,
                evidence_reference=evidence_reference or None,
                checked_by_user_id=g.current_user["id"],
                checked_at=now,
            )
        )

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=ROLE_SUPER_ADMIN,
        action="HFR_HOSPITAL_VERIFIED",
        resource_type="hospitals",
        resource_id=hospital_id,
    )
    return jsonify({"hospital_id": hospital_id, "verification_status": decision, "abdm_registry_match": abdm_match}), 200


@hfr_bp.post("/sync")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def trigger_hfr_sync():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required", "error_code": "INVALID_REQUEST"}), 422
    text_fields = ("facility_id", "facility_name", "state", "district", "pincode", "ownership")
    if any(not isinstance(data.get(field, ""), str) for field in text_fields):
        return jsonify({"error": "HFR search filters must be strings", "error_code": "INVALID_SEARCH_FILTER"}), 422
    page_value = data.get("page", 1)
    if isinstance(page_value, bool) or not (
        isinstance(page_value, int) or (isinstance(page_value, str) and page_value.isdigit())
    ):
        return jsonify({"error": "page must be a positive integer", "error_code": "INVALID_PAGE"}), 422
    page = int(page_value)
    if page < 1:
        return jsonify({"error": "page must be a positive integer", "error_code": "INVALID_PAGE"}), 422
    res = abdm_hfr_client.search_and_sync_facilities(
        facility_id=data.get("facility_id", ""),
        facility_name=data.get("facility_name", ""),
        state=data.get("state", ""),
        district=data.get("district", ""),
        pincode=data.get("pincode", ""),
        ownership=data.get("ownership", ""),
        page=page,
    )
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="ABDM_HFR_SYNC_TRIGGERED",
        resource_type="hospital_api_sync_logs",
        resource_id=res.get("mode", "mock"),
    )
    status_code = 429 if res.get("status") == "rate_limited" else 200
    if res.get("status") == "invalid_request":
        status_code = 422
    elif res.get("status") == "error":
        status_code = 502
    return jsonify(res), status_code


@hfr_bp.get("/sync-logs")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def list_hfr_sync_logs():
    with get_db_session() as db:
        logs = (
            db.query(HospitalApiSyncLog)
            .order_by(HospitalApiSyncLog.synced_at.desc())
            .limit(40)
            .all()
        )
        return jsonify(
            {
                "abdm_hfr_mode": abdm_hfr_client.effective_mode(),
                "logs": [
                    {
                        "id": l.id,
                        "hospital_id": l.hospital_id,
                        "sync_type": l.sync_type,
                        "abdm_mode": l.abdm_mode,
                        "request_id": l.request_id,
                        "endpoint_called": (
                            l.endpoint_called
                            if l.endpoint_called in {
                                "ABDM_HFR_FACILITY_SEARCH",
                                "SIMULATED_CATALOG",
                                "CLIENT_RATE_LIMIT",
                                "local://mock-hfr-directory",
                            }
                            else "ABDM_ENDPOINT"
                        ),
                        "http_status": l.http_status,
                        "records_fetched": l.records_fetched,
                        "status": l.status,
                        "error_message": (
                            l.error_message
                            if l.error_message in {
                                "CREDENTIALS_MISSING",
                                "CONFIGURATION_REQUIRED",
                                "REQUEST_TIMEOUT",
                                "CONNECTION_ERROR",
                                "INVALID_RESPONSE",
                                "REQUEST_FAILED",
                            }
                            or re.fullmatch(r"HTTP_[1-5]\d\d", l.error_message or "")
                            else ("Details withheld" if l.error_message else "")
                        ),
                        "duration_ms": l.duration_ms,
                        "synced_at": l.synced_at.isoformat() if l.synced_at else None,
                    }
                    for l in logs
                ],
            }
        ), 200
