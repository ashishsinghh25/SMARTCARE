"""Nationwide All-India Hospital Search, Locations, Specialties & Treatments APIs."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify, request
from sqlalchemy import or_
from sqlalchemy.orm import selectinload

from app.db.india_locations_data import INDIA_STATES_AND_UTS, resolve_state_entry
from app.db.models import (
    Disease,
    DiseaseSpecialtyMapping,
    Hospital,
    HospitalEmergencyService,
    HospitalFacility,
    HospitalSpecialty,
    HospitalTreatment,
    IndiaLocation,
)
from app.db.session import get_db_session
from app.services.data_classification import SIMULATED_STATUS, is_simulated_hospital
from app.services.facility_directory import (
    CATEGORY_FILTERS,
    NOT_CARE_PROVIDERS,
    all_specialties,
    base_category,
    capacity_known,
    directory_info,
    emergency_status,
    is_directory_place,
    matches_category,
    public_fields,
)
from app.services.nationwide_import_service import na_or
from app.utils.validation import bounded_int

nationwide_bp = Blueprint("nationwide", __name__, url_prefix="/api")


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a))), 2)


def serialize_nationwide_hospital(
    h: Hospital,
    *,
    user_lat: Optional[float] = None,
    user_lng: Optional[float] = None,
    verified_treatments: Optional[List[HospitalTreatment]] = None,
    doctors_count: int = 0,
    emergency: Optional[HospitalEmergencyService] = None,
    facilities: Optional[List[HospitalFacility]] = None,
) -> Dict[str, Any]:
    dist_km = None
    if user_lat is not None and user_lng is not None and h.latitude is not None and h.longitude is not None:
        dist_km = _haversine_km(user_lat, user_lng, h.latitude, h.longitude)

    has_verification_evidence = bool(h.is_verified and h.verification_evidence_reference)
    confirmed_hfr_id = None
    if not h.is_mock_data and h.hfr_facility_id:
        if h.source_type == "abdm_hfr_live" or any(
            identifier.identifier_type == "ABDM_HFR_ID"
            and identifier.identifier_value == h.hfr_facility_id
            and identifier.verified_status == "verified"
            for identifier in h.identifiers
        ):
            confirmed_hfr_id = h.hfr_facility_id
    status = h.nationwide_status or ("MOCK" if h.is_mock_data else "Pending verification")
    if not has_verification_evidence and status in {"Hospital verified", "ABDM registered"}:
        status = "Pending verification"
    treat_list = [
        {
            "id": t.id,
            "treatment_name": t.treatment_name,
            "verified_status": t.verification_status,
            "source_type": t.data_source,
        }
        for t in (verified_treatments or [])
        if t.verification_status == "verified"
    ]

    icu_avail = "Not available"
    blood_avail = "Not available"
    emerg_avail = "Not available"
    amb_avail = "Not available"
    if emergency is not None:
        emerg_avail = "Available (24x7)" if emergency.emergency_24x7 else "Limited / Day hours"
        # A directory listing states the emergency service only: beds and blood bank stay unknown.
        if capacity_known(h, emergency):
            icu_avail = f"Verified ({emergency.icu_beds_total} ICU beds)" if emergency.icu_beds_total else "Available"
            blood_avail = "Available (24x7)" if emergency.blood_bank_available else "Not available"
        amb_avail = "Available" if emergency.ambulance_available else "Not available"
    elif facilities:
        has_icu = any(f.category == "icu" and f.is_available for f in facilities)
        has_bb = any(f.category == "blood_bank" and f.is_available for f in facilities)
        if has_icu:
            icu_avail = "Verified Available"
        if has_bb:
            blood_avail = "Verified Available"

    if is_directory_place(h):
        if emergency_status(h, emergency) == "department":
            emerg_avail = "Emergency department (hours not stated)"
        if directory_info(h).get("ambulance_service"):
            amb_avail = "Stated on the hospital's website"

    return {
        "id": h.id,
        **public_fields(h, emergency),
        "hfr_facility_id": confirmed_hfr_id or "Not available",
        "google_place_id": h.google_place_id or "Not available",
        "name": h.name,
        "ownership_type": h.ownership_type or ("Not stated" if is_directory_place(h) else "Other"),
        "facility_type": h.facility_type or "Hospital",
        "state": na_or(h.state),
        "state_lgd_code": na_or(h.state_lgd_code),
        "district": na_or(h.district),
        "district_lgd_code": na_or(h.district_lgd_code),
        "city": na_or(h.city),
        "pincode": na_or(h.pincode),
        "address": na_or(h.address),
        "latitude": h.latitude,
        "longitude": h.longitude,
        "distance_km": dist_km,
        "phone": na_or(h.phone),
        "email": na_or(h.email),
        "website": na_or(h.website),
        "registered_specialties": h.registered_specialties or [],
        "specialties": all_specialties(h),
        "diagnostic_services": h.diagnostic_services or [],
        "verified_treatments": treat_list,
        "doctors_registered_count": doctors_count,
        "emergency_services": emerg_avail,
        "icu_availability": icu_avail,
        "blood_bank_availability": blood_avail,
        "ambulance_availability": amb_avail,
        "bed_capacity": h.bed_capacity_verified if h.bed_capacity_verified is not None else "Not available",
        "appointment_available": bool(h.appointment_available),
        "data_source": h.source_type or "Not available",
        "data_origin_tier": h.data_origin_tier or "hospital_submitted",
        "verification_status": status,
        "nationwide_status": status,
        "is_verified": has_verification_evidence,
        "is_mock_data": bool(h.is_mock_data),
        "last_verified_at": h.last_verified_at.isoformat() if has_verification_evidence and h.last_verified_at else "Not available",
        "last_sync_at": h.last_sync_at.isoformat() if h.last_sync_at else "Not available",
    }


def _query_nationwide_hospitals() -> Dict[str, Any]:
    state = (request.args.get("state") or "").strip()
    district = (request.args.get("district") or "").strip()
    city = (request.args.get("city") or "").strip()
    pincode = (request.args.get("pincode") or "").strip()
    q = (request.args.get("q") or "").strip()
    ownership = (request.args.get("ownership") or "").strip()
    category = (request.args.get("category") or "").strip()
    specialty = (request.args.get("specialty") or "").strip()
    treatment_q = (request.args.get("treatment") or request.args.get("disease") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    include_mock = request.args.get("include_mock", "true").lower() != "false"
    sort_by = (request.args.get("sort_by") or "relevance").strip().lower()

    try:
        lat = float(request.args.get("lat")) if request.args.get("lat") else None
        lng = float(request.args.get("lng")) if request.args.get("lng") else None
    except ValueError:
        lat, lng = None, None

    page = bounded_int(request.args.get("page"), 1, 1, 100_000)
    per_page = bounded_int(request.args.get("per_page"), 20, 1, 100)

    with get_db_session() as db:
        query = db.query(Hospital)

        if not include_mock:
            query = query.filter(Hospital.is_mock_data == False)  # noqa: E712

        if state:
            st_meta = resolve_state_entry(state)
            st_target = st_meta["state_name"] if st_meta else state
            query = query.filter(Hospital.state.ilike(f"%{st_target}%"))
        if district:
            query = query.filter(Hospital.district.ilike(f"%{district}%"))
        if city:
            query = query.filter(Hospital.city.ilike(f"%{city}%"))
        if pincode:
            query = query.filter(Hospital.pincode == pincode)
        if ownership and ownership.lower() != "all":
            query = query.filter(Hospital.ownership_type.ilike(ownership))
        category_key = category.lower()
        if category and category_key not in CATEGORY_FILTERS:
            query = query.filter(Hospital.facility_type.ilike(f"%{category}%"))  # free text, as before
        if q:
            like_q = f"%{q}%"
            query = query.filter(
                or_(
                    Hospital.name.ilike(like_q),
                    Hospital.address.ilike(like_q),
                    Hospital.city.ilike(like_q),
                    Hospital.district.ilike(like_q),
                    Hospital.pincode.ilike(like_q),
                    Hospital.hfr_facility_id.ilike(like_q),
                )
            )

        candidates = query.options(
            selectinload(Hospital.specialties),
            selectinload(Hospital.emergency_service),
            selectinload(Hospital.identifiers),
            selectinload(Hospital.doctors),
            selectinload(Hospital.facilities),
        ).all()

        filtered_results: List[Dict[str, Any]] = []
        for h in candidates:
            # A plain list shows care providers; a name search or an explicit category can show the rest.
            if category_key in CATEGORY_FILTERS or not (category or q):
                if not matches_category(h, category_key):
                    continue
            specs_lower = [str(s).lower() for s in (h.registered_specialties or [])]
            if specialty:
                spec_rel = (
                    db.query(HospitalSpecialty)
                    .filter(HospitalSpecialty.hospital_id == h.id, HospitalSpecialty.specialty_name.ilike(f"%{specialty}%"))
                    .first()
                )
                if not spec_rel and not any(specialty.lower() in s for s in specs_lower):
                    continue

            treats = db.query(HospitalTreatment).filter(HospitalTreatment.hospital_id == h.id).all()
            if treatment_q:
                # Only match hospitals with CONFIRMED verified treatments matching the requested treatment/disease!
                # Do NOT assume a hospital offers a treatment solely because of its department/specialty!
                tl = treatment_q.lower()
                matched_treat = any(
                    t.verification_status == "verified"
                    and (tl in (t.treatment_name or "").lower() or tl in (t.procedure_summary or "").lower())
                    for t in treats
                )
                if not matched_treat:
                    dis_match = db.query(Disease).filter(Disease.name.ilike(f"%{treatment_q}%")).all()
                    dis_ids = {d.id for d in dis_match}
                    matched_dis_treat = any(t.verification_status == "verified" and t.disease_id in dis_ids for t in treats)
                    if not matched_dis_treat:
                        continue

            serialized = serialize_nationwide_hospital(
                h,
                user_lat=lat,
                user_lng=lng,
                verified_treatments=treats,
                doctors_count=sum(
                    1 for doctor in h.doctors
                    if doctor.source_key
                    and doctor.source_record_id
                    and doctor.source_url
                    and doctor.public_profile_status == "public"
                ),
                emergency=h.emergency_service,
                facilities=list(h.facilities),
            )
            if (
                status_filter
                and status_filter.lower() != "all"
                and serialized["nationwide_status"].lower() != status_filter.lower()
            ):
                continue
            filtered_results.append(serialized)

        if (sort_by == "distance" or (lat is not None and lng is not None)) and lat is not None and lng is not None:
            filtered_results.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] if x["distance_km"] is not None else 999999.0))
        else:
            # Put verified / ABDM registered / Source listed above MOCK when sorting by relevance
            rank_map = {"ABDM registered": 0, "Hospital verified": 1, "Source listed": 2, "Pending verification": 3, "MOCK": 4}
            filtered_results.sort(key=lambda x: (rank_map.get(x["nationwide_status"], 5), x["name"]))

        total = len(filtered_results)
        start = (page - 1) * per_page
        end = start + per_page

        return {
            "hospitals": filtered_results[start:end],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "total_pages": max(1, math.ceil(total / per_page)),
            },
            "filters_applied": {
                "state": state or None,
                "district": district or None,
                "city": city or None,
                "pincode": pincode or None,
                "q": q or None,
                "ownership": ownership or None,
                "category": category or None,
                "specialty": specialty or None,
                "treatment": treatment_q or None,
                "status": status_filter or None,
            },
            "integrity_notice": "Sample MOCK hospitals are labeled 'MOCK'. Missing contact/bed/treatment fields are marked 'Not available'.",
        }


@nationwide_bp.get("/hospitals")
def list_nationwide_hospitals():
    return jsonify(_query_nationwide_hospitals()), 200


@nationwide_bp.get("/hospitals/search")
def search_nationwide_hospitals():
    return jsonify(_query_nationwide_hospitals()), 200


@nationwide_bp.get("/hospitals/states")
def list_india_states():
    with get_db_session() as db:
        counts_by_state: Dict[str, int] = {}
        for state, facility_type in db.query(Hospital.state, Hospital.facility_type).all():
            if state and base_category(facility_type) not in NOT_CARE_PROVIDERS:
                counts_by_state[state] = counts_by_state.get(state, 0) + 1

        states_out = [
            {
                "state_name": s["state_name"],
                "state_lgd_code": s["state_lgd_code"],
                "is_union_territory": s["is_union_territory"],
                "districts_count": len(s["districts"]),
                "hospitals_count": counts_by_state.get(s["state_name"], 0),
            }
            for s in INDIA_STATES_AND_UTS
        ]
    return jsonify(
        {
            "total_states": sum(1 for s in INDIA_STATES_AND_UTS if not s["is_union_territory"]),
            "total_union_territories": sum(1 for s in INDIA_STATES_AND_UTS if s["is_union_territory"]),
            "total_entries": len(states_out),
            "states": states_out,
        }
    ), 200


@nationwide_bp.get("/hospitals/districts")
def list_india_districts():
    state_param = (request.args.get("state") or "").strip()
    state_meta = resolve_state_entry(state_param) if state_param else None

    with get_db_session() as db:
        q = db.query(IndiaLocation)
        if state_meta:
            q = q.filter(IndiaLocation.state_name == state_meta["state_name"])
        rows = q.order_by(IndiaLocation.state_name, IndiaLocation.district_name).all()

        if rows:
            districts = [
                {
                    "state_name": r.state_name,
                    "state_lgd_code": r.state_lgd_code,
                    "is_union_territory": r.is_union_territory,
                    "district_name": r.district_name,
                    "district_lgd_code": r.district_lgd_code,
                }
                for r in rows
            ]
        else:
            # Fallback to static LGD reference if table wasn't seeded yet
            source_states = [state_meta] if state_meta else INDIA_STATES_AND_UTS
            districts = []
            for st in source_states:
                for dc, dn in st["districts"]:
                    districts.append(
                        {
                            "state_name": st["state_name"],
                            "state_lgd_code": st["state_lgd_code"],
                            "is_union_territory": st["is_union_territory"],
                            "district_name": dn,
                            "district_lgd_code": dc,
                        }
                    )

    return jsonify({"state": state_meta["state_name"] if state_meta else "All India", "total": len(districts), "districts": districts}), 200


@nationwide_bp.get("/specialties")
def list_specialties_catalogue():
    q = (request.args.get("q") or "").strip().lower()
    with get_db_session() as db:
        spec_map: Dict[str, Dict[str, Any]] = {}
        for h in db.query(Hospital).options(selectinload(Hospital.specialties)).all():
            for sp in all_specialties(h):
                key = str(sp).strip()
                if not key:
                    continue
                if key not in spec_map:
                    spec_map[key] = {"name": key, "hospitals_count": 0, "verified_hospitals_count": 0}
                spec_map[key]["hospitals_count"] += 1
                if h.is_verified and h.verification_evidence_reference:
                    spec_map[key]["verified_hospitals_count"] += 1

        for dsm in db.query(DiseaseSpecialtyMapping).all():
            key = dsm.specialty_name.strip()
            if key and key not in spec_map:
                spec_map[key] = {"name": key, "hospitals_count": 0, "verified_hospitals_count": 0}

        items = sorted(spec_map.values(), key=lambda x: (-x["hospitals_count"], x["name"]))
        if q:
            items = [i for i in items if q in i["name"].lower()]
    return jsonify({"specialties": items}), 200


@nationwide_bp.get("/treatments")
def list_treatments_catalogue():
    q = (request.args.get("q") or "").strip().lower()
    specialty = (request.args.get("specialty") or "").strip().lower()

    with get_db_session() as db:
        diseases = db.query(Disease).all()
        mappings = db.query(DiseaseSpecialtyMapping).all()
        # Verified treatments, plus demo treatments of simulated hospitals (labelled is_simulated).
        treatments = (
            db.query(HospitalTreatment)
            .filter(HospitalTreatment.verification_status.in_(["verified", SIMULATED_STATUS]))
            .all()
        )

        dis_by_id = {d.id: d for d in diseases}
        specs_by_dis: Dict[str, List[str]] = {}
        for m in mappings:
            specs_by_dis.setdefault(m.disease_id, []).append(m.specialty_name)

        catalogue: List[Dict[str, Any]] = []
        for t in treatments:
            dis = dis_by_id.get(t.disease_id)
            rel_specs = specs_by_dis.get(t.disease_id, [])
            if specialty and not any(specialty in s.lower() for s in rel_specs):
                if dis and specialty not in (dis.category or "").lower():
                    continue
            if q and q not in f"{t.treatment_name} {t.procedure_summary} {dis.name if dis else ''}".lower():
                continue
            hosp = db.get(Hospital, t.hospital_id)
            simulated = hosp is not None and is_simulated_hospital(hosp)
            if t.verification_status == SIMULATED_STATUS and not simulated:
                continue
            catalogue.append(
                {
                    "id": t.id,
                    "treatment_name": t.treatment_name,
                    "description": t.procedure_summary,
                    "disease_name": dis.name if dis else "General",
                    "icd10_code": dis.icd10_code if dis else "",
                    "related_specialties": rel_specs or ([dis.category] if dis else []),
                    "hospital_id": t.hospital_id,
                    "hospital_name": hosp.name if hosp else "Not available",
                    "state": hosp.state if hosp else "Not available",
                    "hospital_status": hosp.nationwide_status if hosp else "Pending verification",
                    "verified_status": t.verification_status,
                    "source_type": t.data_source,
                    "is_mock_data": bool(hosp.is_mock_data) if hosp else False,
                    "is_simulated": simulated,
                    "data_classification_label": "SIMULATED DEMO DATA" if simulated else "Hospital-confirmed treatment",
                }
            )

    return jsonify(
        {
            "treatments": catalogue,
            "policy_note": (
                "Only verified hospital-confirmed treatments are listed, plus clearly labelled simulated demo "
                "treatments (is_simulated). Specialty departments alone do not guarantee treatment availability."
            ),
        }
    ), 200
