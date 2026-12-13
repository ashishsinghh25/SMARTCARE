import math
import re
import uuid

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import (
    ROLE_HOSPITAL_ADMIN,
    ROLE_SUPER_ADMIN,
    is_super_admin,
    log_audit,
    require_auth,
)
from app.db.demo_identity import SIMULATED_STATUS
from app.models.schemas import DATA_SIMULATED, DATA_USER_ENTERED, DATA_VERIFIED_PROVIDER
from app.services.access_control import managed_hospital_ids
from app.services.data_classification import (
    GENUINE_VERIFIED,
    SIMULATED_DEMO,
    SIMULATED_VERIFICATION_ERROR,
    classify_document,
    is_bookable_doctor,
    is_verification_refused,
    label_doctor_document,
    label_document,
)
from app.services.firebase_service import firebase_gw
from app.services.partner_service import InvalidInput, bool_value, invalid_input_response, number_value, text_value
from app.services.user_service import update_user

hospital_bp = Blueprint("hospitals", __name__, url_prefix="/api")
hospital_bp.register_error_handler(InvalidInput, invalid_input_response)

# The staff invite code lets someone join a hospital's team: only its administrators may see it.
PRIVATE_HOSPITAL_FIELDS = ("invite_code", "admin_user_id")


def _entry_label(hospital: dict) -> str:
    """Honesty label of something this hospital's administrator enters: demo hospitals stay demo."""
    return DATA_SIMULATED if classify_document(hospital) == SIMULATED_DEMO else DATA_VERIFIED_PROVIDER


def _public_hospital(doc: dict) -> dict:
    return {k: v for k, v in label_document(doc).items() if k not in PRIVATE_HOSPITAL_FIELDS}


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


@hospital_bp.get("/hospitals/nearby")
def nearby_hospitals():
    q = (request.args.get("q") or "").strip().lower()
    specialty = (request.args.get("specialty") or "").strip().lower()
    emergency_only = request.args.get("emergency_only") == "true"
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)

    hospitals = firebase_gw.store.query("hospitals")
    # Bookable = verified, or simulated demo (labelled). Only genuine verified ones count as verified.
    doctors = [d for d in firebase_gw.store.query("doctor_profiles") if is_bookable_doctor(d)]

    out = []
    for h in hospitals:
        if emergency_only and not h.get("emergency_services"):
            continue
        if specialty and not any(specialty in s.lower() for s in h.get("specialties", [])):
            continue
        if q:
            hay = " ".join(
                [h.get("name", ""), h.get("city", ""), *h.get("specialties", []), *h.get("treatments_offered", []), *h.get("facilities", [])]
            ).lower()
            if q not in hay:
                continue

        dist = _haversine_km(lat, lng, h["lat"], h["lng"]) if (lat is not None and lng is not None and h.get("lat") is not None) else None
        road_eta_mins = max(4, int(round((dist / 26.0) * 60))) if dist is not None else None
        h_docs = [d for d in doctors if d.get("hospital_id") == h["id"]]
        verified_docs = [d for d in h_docs if classify_document(d) == GENUINE_VERIFIED]

        # Strict Section 12F separation: offers treatment vs has facility vs specialist vs capacity
        out.append(
            {
                **_public_hospital(h),
                "distance_km": dist,
                "estimated_travel_minutes": road_eta_mins,
                "verified_specialists_count": len(verified_docs),
                "listed_doctors_count": len(h_docs),
                "capability_breakdown": {
                    "treatments_offered": h.get("treatments_offered", []),
                    "facilities_equipment": h.get("facilities", []),
                    "specialists_registered": len(h_docs),
                    "live_bed_capacity": h.get("live_bed_capacity") or "UNAVAILABLE / NOT CONNECTED",
                },
            }
        )

    if lat is not None and lng is not None:
        out.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 99999)
    return jsonify({"hospitals": out}), 200


@hospital_bp.get("/hospitals/compare")
def compare_hospitals():
    ids = [i.strip() for i in (request.args.get("ids") or "").split(",") if i.strip()]
    if len(ids) < 2:
        return jsonify({"error": "Select at least 2 hospitals to compare"}), 422
    hospitals = [firebase_gw.store.get_doc("hospitals", hid) for hid in ids[:4]]
    return jsonify({"compared": [_public_hospital(h) for h in hospitals if h]}), 200


@hospital_bp.get("/hospitals/<hospital_id>")
def get_hospital(hospital_id: str):
    h = firebase_gw.store.get_doc("hospitals", hospital_id)
    if h:
        docs = [label_doctor_document(d) for d in firebase_gw.store.query("doctor_profiles", [("hospital_id", "==", hospital_id)]) if is_bookable_doctor(d)]
        depts = firebase_gw.store.query("departments", [("hospital_id", "==", hospital_id)])
        return jsonify({"hospital": _public_hospital(h), "doctors": docs, "departments": depts}), 200

    # Unified nationwide SQLAlchemy Hospital registry detail response
    from app.db.models import Hospital
    from app.db.session import get_db_session
    from app.routes.hfr_routes import build_sql_hospital_detail_payload

    with get_db_session() as db:
        sql_h = db.get(Hospital, hospital_id)
        if not sql_h:
            return jsonify({"error": "Hospital not found"}), 404
        return jsonify(build_sql_hospital_detail_payload(db, sql_h)), 200


@hospital_bp.get("/hospitals/<hospital_id>/profile")
def get_hospital_profile(hospital_id: str):
    """Unified profile for the hospital page tabs; accepts a hosp-* or a registry hospital ID."""
    from app.db.session import get_db_session
    from app.services.hospital_profile_service import build_hospital_profile

    with get_db_session() as db:
        profile = build_hospital_profile(db, hospital_id)
    if profile is None:
        return jsonify({"error": "Hospital not found", "error_code": "HOSPITAL_NOT_FOUND"}), 404
    return jsonify(profile), 200


PROFILE_CONTACT_FIELDS = ("phone", "email", "website", "logo_url")
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 \-]{5,24}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,180}\.[A-Za-z]{2,}$")


@hospital_bp.patch("/hospitals/<hospital_id>/profile")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN}, require_verified=True)
def update_hospital_profile(hospital_id: str):
    """A hospital's own administrator (or a Super Admin) edits opening hours and contact details.

    Simulated demo hospitals keep their fictional contact details (the demo admin password is public,
    so free text there would let anyone publish real-looking numbers); only opening hours change.
    """
    from app.db.session import get_db_session
    from app.services.hospital_profile_service import resolve_hospital, validate_opening_hours
    from app.services.nationwide_import_service import sanitize_source_url

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "A JSON object with the fields to change is required", "error_code": "INVALID_REQUEST"}), 422
    unknown = sorted(set(data) - {"opening_hours", *PROFILE_CONTACT_FIELDS})
    if unknown:
        return jsonify({"error": f"These fields cannot be edited here: {', '.join(unknown)}", "error_code": "FIELD_NOT_EDITABLE"}), 422

    updates: dict = {}
    if "opening_hours" in data:
        hours, error = validate_opening_hours(data["opening_hours"])
        if error:
            return jsonify({"error": error, "error_code": "INVALID_OPENING_HOURS"}), 422
        updates["opening_hours"] = hours
    for field in PROFILE_CONTACT_FIELDS:
        if field not in data:
            continue
        value = data[field]
        if value is None:
            value = ""
        if not isinstance(value, str):
            return jsonify({"error": f"{field} must be text", "error_code": "INVALID_FIELD"}), 422
        value = value.strip()
        if value and field == "phone" and not PHONE_PATTERN.match(value):
            return jsonify({"error": "phone must contain digits, spaces or dashes (an optional leading +)", "error_code": "INVALID_FIELD"}), 422
        if value and field == "email" and not EMAIL_PATTERN.match(value):
            return jsonify({"error": "email is not a valid address", "error_code": "INVALID_FIELD"}), 422
        if value and field in {"website", "logo_url"}:
            safe = sanitize_source_url(value)
            if not safe:
                return jsonify({"error": f"{field} must be an https:// address", "error_code": "INVALID_FIELD"}), 422
            value = safe
        updates[field] = value

    with get_db_session() as db:
        doc, sql_h = resolve_hospital(db, hospital_id)
        if doc is None and sql_h is None:
            return jsonify({"error": "Hospital not found", "error_code": "HOSPITAL_NOT_FOUND"}), 404
        own_ids = {i for i in ((doc or {}).get("id"), sql_h.id if sql_h is not None else None) if i}
        if not is_super_admin(g.current_user) and not (own_ids & managed_hospital_ids(g.current_user)):
            return jsonify({"error": "You can only edit the hospital you administer", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        simulated = is_verification_refused(doc, sql_h)
        if simulated and any(f in updates for f in PROFILE_CONTACT_FIELDS):
            return jsonify(
                {"error": "Simulated demo hospitals keep their fictional contact details; only opening hours can be changed.", "error_code": "SIMULATED_CONTACT_LOCKED"}
            ), 422
        if sql_h is not None:
            for field, value in updates.items():
                setattr(sql_h, field, value)
    if doc:
        firebase_gw.store.set_doc("hospitals", doc["id"], dict(updates), merge=True)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="HOSPITAL_PROFILE_UPDATED",
        resource_type="hospitals",
        resource_id=hospital_id,
        metadata={"fields": sorted(updates)},
    )
    return jsonify({"hospital_id": hospital_id, "updated_fields": sorted(updates)}), 200


@hospital_bp.post("/hospitals/<hospital_id>/departments")
@require_auth(roles={ROLE_HOSPITAL_ADMIN}, require_verified=True)
def add_department(hospital_id: str):
    h = firebase_gw.store.get_doc("hospitals", hospital_id)
    if not h or (h.get("admin_user_id") != g.current_user["id"] and g.current_user["role"] != ROLE_SUPER_ADMIN):
        return jsonify({"error": "Not authorized for this hospital"}), 403
    data = request.get_json(silent=True) or {}
    name = text_value(data, "name", 150, required=True, label="Department name")
    head_doctor = text_value(data, "head_doctor", 150, label="Head doctor")
    dept = firebase_gw.store.add_doc(
        "departments",
        {"hospital_id": hospital_id, "name": name, "head_doctor": head_doctor, "data_classification": _entry_label(h)},
        doc_id=f"dept-{uuid.uuid4().hex[:8]}",
    )
    return jsonify({"department": dept}), 201


@hospital_bp.post("/hospitals/<hospital_id>/treatments")
@require_auth(roles={ROLE_HOSPITAL_ADMIN}, require_verified=True)
def add_treatment(hospital_id: str):
    h = firebase_gw.store.get_doc("hospitals", hospital_id)
    if not h or (h.get("admin_user_id") != g.current_user["id"] and g.current_user["role"] != ROLE_SUPER_ADMIN):
        return jsonify({"error": "Not authorized for this hospital"}), 403
    data = request.get_json(silent=True) or {}
    name = text_value(data, "treatment_name", 200, required=True, label="Treatment name")
    costs = {
        key: number_value(data, key, 0, 100_000_000, label=label) if data.get(key) not in (None, "") else 0.0
        for key, label in (("estimated_min_cost", "Lowest cost"), ("estimated_max_cost", "Highest cost"))
    }
    if costs["estimated_max_cost"] and costs["estimated_min_cost"] > costs["estimated_max_cost"]:
        raise InvalidInput("The lowest cost cannot be higher than the highest cost")
    exclusions = text_value(data, "exclusions", 1000, label="Exclusions") or "Complications, extra ICU days, implants"
    label = _entry_label(h)
    offered = list(h.get("treatments_offered") or [])
    if name not in offered:
        offered.append(name)
    firebase_gw.store.set_doc("hospitals", hospital_id, {"treatments_offered": offered}, merge=True)
    tp = firebase_gw.store.add_doc(
        "treatments",
        {
            "hospital_id": hospital_id,
            "hospital_name": h["name"],
            "treatment_name": name,
            **costs,
            "exclusions": exclusions,
            "source": "Hospital Admin Entered",
            "verification_status": SIMULATED_STATUS if label == DATA_SIMULATED else "verified",
            "data_classification": label,
        },
        doc_id=f"trt-{uuid.uuid4().hex[:8]}",
    )
    return jsonify({"treatment": tp}), 201


@hospital_bp.put("/hospitals/<hospital_id>/availability")
@require_auth(roles={ROLE_HOSPITAL_ADMIN}, require_verified=True)
def update_hospital_availability(hospital_id: str):
    h = firebase_gw.store.get_doc("hospitals", hospital_id)
    if not h or (h.get("admin_user_id") != g.current_user["id"] and g.current_user["role"] != ROLE_SUPER_ADMIN):
        return jsonify({"error": "Not authorized for this hospital"}), 403
    data = request.get_json(silent=True) or {}
    changes = {"data_classification": _entry_label(h)}
    if "emergency_services" in data:
        changes["emergency_services"] = bool_value(data, "emergency_services", label="Emergency services")
    if "live_bed_capacity" in data:
        changes["live_bed_capacity"] = text_value(data, "live_bed_capacity", 200, label="Free beds")
    updated = firebase_gw.store.set_doc("hospitals", hospital_id, changes, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="HOSPITAL_AVAILABILITY_UPDATED", resource_type="hospitals", resource_id=hospital_id)
    return jsonify({"hospital": updated}), 200


@hospital_bp.get("/doctors")
def list_doctors():
    """Doctor discovery. Filters: q (name/speciality/hospital), speciality|department, hospital_id,
    city, state, max_fee, mode (online|in_person), available_only, verification (verified|simulated|
    unverified|any). By default only bookable doctors are listed: verified ones and clearly labelled
    simulated demo doctors. include_unverified=true (or verification=any/unverified) adds the rest."""
    args = request.args
    q = (args.get("q") or "").strip().lower()
    speciality = (args.get("speciality") or args.get("department") or "").strip().lower()
    hospital_id = (args.get("hospital_id") or "").strip()
    city = (args.get("city") or "").strip().lower()
    state = (args.get("state") or "").strip().lower()
    mode = (args.get("mode") or "").strip().lower()
    available_only = args.get("available_only") == "true"
    verification = (args.get("verification") or "").strip().lower()
    include_unverified = args.get("include_unverified") == "true" or verification in {"any", "unverified"}
    max_fee = None
    if args.get("max_fee") not in (None, ""):
        try:
            max_fee = float(args.get("max_fee"))
        except ValueError:
            return jsonify({"error": "max_fee must be a number", "error_code": "INVALID_FILTER"}), 422
    if mode and mode not in {"online", "in_person"}:
        return jsonify({"error": "mode must be online or in_person", "error_code": "INVALID_FILTER"}), 422
    wanted_class = {"verified": GENUINE_VERIFIED, "simulated": SIMULATED_DEMO}.get(verification)

    hospitals = {h["id"]: h for h in firebase_gw.store.query("hospitals") if h.get("id")}
    scheduled = {s.get("doctor_id") for s in firebase_gw.store.query("doctor_schedules", [("is_active", "==", True)])}
    out = []
    for d in firebase_gw.store.query("doctor_profiles"):
        if not include_unverified and not is_bookable_doctor(d):
            continue
        if wanted_class and classify_document(d) != wanted_class:
            continue
        if verification == "unverified" and is_bookable_doctor(d):
            continue  # only doctors still waiting for verification
        if hospital_id and d.get("hospital_id") != hospital_id:
            continue
        if speciality and speciality not in (d.get("speciality") or "").lower():
            continue
        if q and q not in f"{d.get('full_name', '')} {d.get('speciality', '')} {d.get('hospital_name', '')}".lower():
            continue
        hosp = hospitals.get(d.get("hospital_id")) or {}
        if city and city != (hosp.get("city") or "").strip().lower():
            continue
        if state and state != (hosp.get("state") or "").strip().lower():
            continue
        fee = d.get("consultation_fee")
        if max_fee is not None and (fee is None or float(fee) > max_fee):
            continue
        if mode == "online" and not d.get("online_enabled"):
            continue
        if mode == "in_person" and not d.get("in_person_enabled", True):
            continue
        has_schedule = d.get("id") in scheduled
        if available_only and not has_schedule:
            continue
        out.append({**label_doctor_document(d), "hospital_city": hosp.get("city", ""), "has_active_schedule": has_schedule})
    return jsonify({"doctors": out, "count": len(out)}), 200


@hospital_bp.get("/doctors/<doctor_id>")
def get_doctor_profile(doctor_id: str):
    doc = firebase_gw.store.get_doc("doctor_profiles", doctor_id)
    if not doc:
        return jsonify({"error": "Doctor not found"}), 404
    scheds = firebase_gw.store.query("doctor_schedules", [("doctor_id", "==", doctor_id), ("is_active", "==", True)])
    return jsonify({"doctor": label_doctor_document(doc), "schedule": scheds[0] if scheds else None}), 200


@hospital_bp.patch("/doctors/<doctor_id>/verify")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN}, require_verified=True)
def verify_doctor(doctor_id: str):
    doc = firebase_gw.store.get_doc("doctor_profiles", doctor_id)
    if not doc:
        return jsonify({"error": "Doctor not found"}), 404
    if not is_super_admin(g.current_user) and doc.get("hospital_id") not in managed_hospital_ids(g.current_user):
        return jsonify(
            {"error": "Hospital administrators can only verify doctors affiliated with their own hospital", "error_code": "FORBIDDEN_OWNERSHIP"}
        ), 403
    if is_verification_refused(doc):
        return jsonify(SIMULATED_VERIFICATION_ERROR), 409
    firebase_gw.store.set_doc("doctor_profiles", doctor_id, {"verification_status": "verified", "is_verified": True}, merge=True)
    if doc.get("user_id"):
        # The SQL account is the source of truth (the old document copy was overwritten at each login).
        update_user(doc["user_id"], {"verification_status": "verified", "is_verified": True})
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="DOCTOR_VERIFIED", resource_type="doctor_profiles", resource_id=doctor_id)
    return jsonify({"doctor_id": doctor_id, "verification_status": "verified"}), 200
