import math
import re
import uuid

from flask import Blueprint, g, jsonify, request
from sqlalchemy.orm import selectinload

from app.db.models import (
    AmbulanceLocation,
    AmbulanceProvider,
    AmbulanceRequest,
    AmbulanceTrackingSession,
    Hospital,
    HospitalFacilityIdentifier,
    HospitalLocation,
    HospitalService,
    HospitalSourceRecord,
    LocationUpdate,
)
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_AMBULANCE_DRIVER,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_SUPER_ADMIN,
    is_super_admin,
    require_auth,
)
from app.services.access_control import can_operate_ambulance, trip_hospital_ids
from app.services.directory_import_service import directory_metadata
from app.services.facility_directory import (
    CATEGORIES,
    CATEGORY_FILTERS,
    DIRECTORY_SOURCE_TYPE,
    base_category,
    capacity_known,
    directory_info,
    directory_label,
    emergency_status,
    is_care_provider,
    is_directory_place,
    is_multispecialty,
    matches_category,
    or_null,
    public_fields,
)
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.osm_service import haversine_km, osm_directions_url, osm_service
from app.services.partner_service import web_link
from app.utils.rate_limit import rate_limit

maps_bp = Blueprint("maps", __name__, url_prefix="/api/maps")

# Public map helpers call external OpenStreetMap services (Nominatim / OSRM), whose fair-use
# policies forbid heavy automated use. Limit each client IP so one visitor cannot exhaust them.
PUBLIC_MAPS_LIMIT = 60
PUBLIC_MAPS_WINDOW_SECONDS = 60

# The label shown next to a position must describe where it came from. Unknown or missing
# sources are labelled as demo data: never claim "live GPS" unless the sender said so.
GPS_SOURCE_LABELS = {
    "real_android_gps": "REAL ANDROID GPS",
    "browser_gps": "BROWSER LIVE GPS",
    "simulated_demo": "DEMO / SIMULATED",
}

EMERGENCY_SPECIALTY_MAP = {
    "cardiac": ["Cardiology", "Critical Care", "Emergency Medicine"],
    "trauma": ["Orthopaedics", "Trauma Surgery", "Emergency Medicine", "General Surgery"],
    "stroke": ["Neurology", "Stroke Unit", "Emergency Medicine", "Critical Care"],
    "respiratory": ["Critical Care", "Pulmonology", "Emergency Medicine"],
    "maternity": ["Obstetrics & Gynaecology", "Critical Care", "Paediatrics"],
    "pediatric": ["Paediatrics", "Critical Care", "Emergency Medicine"],
    "medical_emergency": ["Emergency Medicine", "General Medicine", "Critical Care"],
}


def _validate_coords(lat, lng) -> tuple[float, float] | None:
    try:
        la = float(lat)
        ln = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(la) and math.isfinite(ln)):
        return None
    if not (-90.0 <= la <= 90.0 and -180.0 <= ln <= 180.0):
        return None
    return la, ln


def _norm_facility_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _resolve_source_label(h: Hospital) -> str:
    if h.is_mock_data:
        return "SIMULATED (Development Sample - Not ABDM HFR)"
    if h.nationwide_status == "ABDM registered" and _has_verification_evidence(h):
        return "ABDM HFR Registered"
    if _has_verification_evidence(h) and h.nationwide_status == "Hospital verified":
        return "SMARTCARE Registered"
    if h.source_type == "abdm_hfr_live":
        return "ABDM HFR source-listed (facility verification pending)"
    if h.source_type == "hospital_submitted":
        return "Hospital submitted (verification pending)"
    if is_directory_place(h):
        return directory_label(h)
    return f"Source listed ({h.source_type or 'source not recorded'})"


def _has_verification_evidence(h: Hospital) -> bool:
    return bool(h.is_verified and h.verification_evidence_reference and not h.is_mock_data)


def _confirmed_hfr_id(h: Hospital) -> str | None:
    if h.is_mock_data or not h.hfr_facility_id:
        return None
    if h.source_type == "abdm_hfr_live" or any(
        identifier.identifier_type == "ABDM_HFR_ID"
        and identifier.identifier_value == h.hfr_facility_id
        and identifier.verified_status == "verified"
        for identifier in h.identifiers
    ):
        return h.hfr_facility_id
    return None


def _effective_nationwide_status(h: Hospital) -> str:
    if h.is_mock_data:
        return "SIMULATED"
    if h.nationwide_status in {"Hospital verified", "ABDM registered"} and not _has_verification_evidence(h):
        return "Pending verification"
    return h.nationwide_status or "Pending verification"


def _infer_category(h: Hospital, emg) -> str:
    category = base_category(h.facility_type)
    if category != "hospital":
        return category
    if emg and emg.emergency_24x7:
        return "emergency"
    return "multispecialty" if is_multispecialty(h) else "hospital"


def _same_place_names(h: Hospital) -> set[str]:
    """Names this place is known by, in comparable form (current and former names)."""
    names = [h.name or "", *(directory_info(h).get("former_names") or [])]
    return {n for n in (_norm_facility_name(name.split(",")[0]) for name in names) if n}


@maps_bp.get("/status")
def maps_platform_status():
    return jsonify(osm_service.status_summary()), 200


@maps_bp.get("/directory")
def healthcare_directory_summary():
    """Centre, size and sources of the imported real-facility directory (zero counts when not imported)."""
    meta = directory_metadata()
    counts = {key: 0 for key in CATEGORIES}
    within_3_km = emergency_24x7 = 0
    with get_db_session() as db:
        rows = db.query(Hospital).options(selectinload(Hospital.emergency_service)).filter(Hospital.source_type == DIRECTORY_SOURCE_TYPE).all()
        for h in rows:
            counts[base_category(h.facility_type)] += 1
            emergency_24x7 += emergency_status(h) == "24x7"
            within_3_km += haversine_km(meta["centre"]["latitude"], meta["centre"]["longitude"], h.latitude, h.longitude) <= 3
        operators = db.query(AmbulanceProvider).filter(AmbulanceProvider.listing_source.is_not(None)).count()
        total = len(rows)
    return jsonify(
        {
            **meta,
            "imported": total > 0,
            "total": total,
            "within_3_km": within_3_km,
            "emergency_24x7": emergency_24x7,
            "ambulance_operators": operators,
            "categories": [{"key": key, "label": label, "plural": plural, "count": counts[key]} for key, (label, plural) in CATEGORIES.items()],
            "notice": "Compiled from public sources on the date shown. Listed, not verified by SMARTCARE. Call before you travel.",
        }
    ), 200


@maps_bp.get("/hospitals/nearby")
def nearby_hospitals_maps():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    if lat is None or lng is None:
        return jsonify({"error": "Actual GPS lat and lng query parameters are required"}), 422
    radius_km = request.args.get("radius_km", default=10.0, type=float)
    radius_km = max(1.0, min(50.0, float(radius_km or 10.0)))
    q = (request.args.get("q") or "").strip().lower()
    city = (request.args.get("city") or "").strip().lower()
    pincode = (request.args.get("pincode") or "").strip()
    specialty = (request.args.get("specialty") or "").strip().lower()
    facility_category = (request.args.get("facility_category") or "").strip().lower()
    emergency_only = request.args.get("emergency_only") == "true"
    include_overpass = request.args.get("include_overpass", "true").lower() != "false"
    include_mock = request.args.get("include_mock", "true").lower() != "false"
    if facility_category and facility_category not in CATEGORY_FILTERS:
        return jsonify({"error": f"facility_category must be one of: {', '.join(sorted(CATEGORY_FILTERS))}", "error_code": "INVALID_CATEGORY"}), 422

    coords = _validate_coords(lat, lng)
    if not coords:
        return jsonify({"error": "Valid lat (-90..90) and lng (-180..180) are required"}), 422
    lat, lng = coords

    known_names: dict[str, set[str]] = {}
    with get_db_session() as db:
        # Related rows come in a few batched queries instead of several queries per place.
        hospitals = (
            db.query(Hospital)
            .options(
                selectinload(Hospital.specialties),
                selectinload(Hospital.treatments),
                selectinload(Hospital.emergency_service),
                selectinload(Hospital.identifiers),
            )
            .all()
        )
        services_by_hospital: dict[str, list[HospitalService]] = {}
        for service in db.query(HospitalService).all():
            services_by_hospital.setdefault(service.hospital_id, []).append(service)
        # OpenStreetMap objects that are already part of one of our records.
        known_osm = {
            ext: hospital_id
            for ext, hospital_id in db.query(HospitalSourceRecord.external_record_id, HospitalSourceRecord.hospital_id).filter(
                HospitalSourceRecord.source_key == "openstreetmap", HospitalSourceRecord.hospital_id.is_not(None)
            )
        }
        results = []
        for h in hospitals:
            if not include_mock and h.is_mock_data:
                continue
            h_coords = _validate_coords(h.latitude, h.longitude)
            if not h_coords or (h_coords[0] == 0.0 and h_coords[1] == 0.0):
                continue
            if city and city not in (h.city or "").lower() and city not in (h.district or "").lower():
                continue
            if pincode and (h.pincode or "") != pincode:
                continue
            emg = h.emergency_service
            e_status = emergency_status(h, emg)
            if emergency_only and e_status not in {"24x7", "department"}:
                continue
            # A text search may name a pharmacy or a lab; without one, the plain list is care providers.
            if facility_category or not q:
                if not matches_category(h, facility_category):
                    continue
            cat = _infer_category(h, emg)

            specs = list(dict.fromkeys([*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)]))
            if specialty and not any(specialty in s.lower() for s in specs):
                continue

            if q:
                hay = " ".join([h.name or "", h.address or "", h.city or "", h.pincode or "", *specs]).lower()
                if q not in hay:
                    continue

            dist_km = haversine_km(lat, lng, h_coords[0], h_coords[1])
            if radius_km > 0 and dist_km > radius_km and not (q or city or pincode):
                continue

            road_km = round(dist_km * 1.35, 2)
            eta_mins = max(3, int(round((road_km / 28.0) * 60)))
            services = services_by_hospital.get(h.id, [])
            src_label = _resolve_source_label(h)
            known_names[h.id] = _same_place_names(h)

            results.append(
                {
                    "id": h.id,
                    "name": h.name,
                    "hfr_facility_id": _confirmed_hfr_id(h),
                    "facility_category": cat,
                    "facility_type": h.facility_type,
                    "ownership_type": or_null(h.ownership_type),
                    "address": or_null(h.address),
                    "city": h.city,
                    "state": h.state,
                    "pincode": or_null(h.pincode),
                    "latitude": h_coords[0],
                    "longitude": h_coords[1],
                    "phone": or_null(h.phone),
                    "website": web_link(h.website),
                    "distance_km": dist_km,
                    "road_distance_km": road_km,
                    "eta_minutes": eta_mins,
                    "is_verified": _has_verification_evidence(h),
                    "verification_status": h.verification_status if _has_verification_evidence(h) else "pending_review",
                    "nationwide_status": _effective_nationwide_status(h),
                    "record_classification": "SIMULATED" if h.is_mock_data else ("VERIFIED" if _has_verification_evidence(h) else "UNVERIFIED"),
                    "is_mock_data": h.is_mock_data,
                    "source_type": h.source_type,
                    "source_label": src_label,
                    "sources_merged": [src_label],
                    "specialties": specs,
                    "verified_specialties": specs if (h.is_verified and not h.is_mock_data) else [],
                    "emergency_24x7": {"24x7": True, "none": False}.get(e_status or ""),
                    **public_fields(h, emg),
                    "trauma_level": emg.trauma_level if emg else "Not Specified",
                    "verified_services": [s.service_name for s in services if s.is_verified],
                    "verified_treatments_count": sum(1 for t in h.treatments if t.verification_status == "verified"),
                    "navigation_url": osm_directions_url(lat, lng, h_coords[0], h_coords[1]),
                }
            )

    overpass_status = None
    overpass_error = None
    if include_overpass:
        op = osm_service.search_overpass_facilities(lat=lat, lng=lng, radius_meters=int(radius_km * 1000))
        overpass_status = op.get("mode")
        overpass_error = op.get("error")
        for f in op.get("facilities", []):
            f_coords = _validate_coords(f.get("latitude"), f.get("longitude"))
            if not f_coords:
                continue
            # Already part of one of our records, perhaps under its former name or in another category.
            if f.get("osm_id") in known_osm:
                for r in results:
                    if r["id"] == known_osm[f["osm_id"]] and "OpenStreetMap" not in r["sources_merged"]:
                        r["sources_merged"].append("OpenStreetMap")
                continue
            f_emergency = f.get("emergency_status") in {"24x7", "department"}
            fits = {
                "": True,
                "all": True,
                "emergency": f_emergency,
                "government": bool(f.get("is_government")),
                "multispecialty": "multi" in f["name"].lower(),
            }.get(facility_category, f["facility_category"] == facility_category)
            if not fits or (emergency_only and not f_emergency):
                continue
            if q and q not in f["name"].lower() and q not in (f.get("address") or "").lower():
                continue
            if specialty and not any(specialty in s.lower() for s in (f.get("specialties") or [])):
                continue

            # Carefully deduplicate against existing DB hospitals (name + 0.35 km proximity) and other OSM entries
            f_norm = _norm_facility_name(f["name"])
            matched_existing = None
            for r in results:
                r_norm = _norm_facility_name(r["name"])
                same_name = f_norm in known_names.get(r["id"], set())
                near_km = haversine_km(r["latitude"], r["longitude"], f_coords[0], f_coords[1])
                similar = min(len(f_norm), len(r_norm)) >= 6 and (f_norm in r_norm or r_norm in f_norm)
                if f_norm and r_norm and (same_name or f_norm == r_norm or similar) and near_km <= 0.35:
                    matched_existing = r
                    break
            if matched_existing:
                if "OpenStreetMap" not in matched_existing.get("sources_merged", []):
                    matched_existing["sources_merged"].append("OpenStreetMap")
                if not matched_existing.get("phone") and f.get("phone"):
                    matched_existing["phone"] = f["phone"]
                continue

            f["navigation_url"] = osm_directions_url(lat, lng, f_coords[0], f_coords[1])
            f["sources_merged"] = ["OpenStreetMap"]
            results.append(f)

    results.sort(key=lambda x: x["distance_km"])
    service_degraded = bool(include_overpass and overpass_status == "overpass_unavailable" and len(results) == 0)
    return jsonify(
        {
            "origin": {"lat": lat, "lng": lng},
            "radius_km": radius_km,
            "total_found": len(results),
            "map_provider": "openstreetmap",
            "overpass_status": overpass_status or "local_verified_db",
            "overpass_error": overpass_error,
            "service_degraded": service_degraded,
            "hospitals": results,
        }
    ), 200


@maps_bp.get("/hospitals/<hospital_id>")
def get_maps_hospital_detail(hospital_id: str):
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        loc = db.query(HospitalLocation).filter(HospitalLocation.hospital_id == h.id).first()
        svcs = db.query(HospitalService).filter(HospitalService.hospital_id == h.id).all()
        return jsonify(
            {
                "hospital": {
                    "id": h.id,
                    "name": h.name,
                    "hfr_facility_id": _confirmed_hfr_id(h),
                    "address": or_null(h.address),
                    "city": h.city,
                    "state": h.state,
                    "pincode": or_null(h.pincode),
                    "phone": or_null(h.phone),
                    "website": web_link(h.website),
                    **public_fields(h),
                    "verification_status": h.verification_status if _has_verification_evidence(h) else "pending_review",
                    "is_verified": _has_verification_evidence(h),
                    "nationwide_status": _effective_nationwide_status(h),
                    "record_classification": "SIMULATED" if h.is_mock_data else ("VERIFIED" if _has_verification_evidence(h) else "UNVERIFIED"),
                    "is_mock_data": h.is_mock_data,
                    "source_type": h.source_type,
                },
                "location": (
                    {
                        "formatted_address": loc.formatted_address,
                        "latitude": loc.latitude,
                        "longitude": loc.longitude,
                        "geocoding_source": loc.geocoding_source,
                    }
                    if loc
                    else {"latitude": h.latitude, "longitude": h.longitude, "formatted_address": h.address}
                ),
                "services": [
                    {
                        "service_name": s.service_name,
                        "specialty_category": s.specialty_category,
                        "is_emergency_capable": s.is_emergency_capable,
                        "is_verified": s.is_verified,
                    }
                    for s in svcs
                ],
                "verified_treatments": [
                    {"treatment_name": t.treatment_name, "estimated_min_cost_inr": float(t.estimated_min_cost_inr or 0)}
                    for t in h.treatments
                    if t.verification_status == "verified"
                ],
                "doctors": [
                    {"full_name": d.full_name, "specialty": d.specialty, "qualification": d.qualification}
                    for d in h.doctors
                ],
            }
        ), 200


@maps_bp.post("/geocode")
@rate_limit("maps_geocode", PUBLIC_MAPS_LIMIT, PUBLIC_MAPS_WINDOW_SECONDS, what="map searches")
def geocode_location():
    data = request.get_json(silent=True) or {}
    address = (data.get("address") or "").strip()
    if address:
        return jsonify(osm_service.geocode(address=address)), 200
    coords = _validate_coords(data.get("lat"), data.get("lng"))
    if not coords:
        return jsonify({"error": "Provide address or valid lat/lng"}), 422
    return jsonify(osm_service.geocode(lat=coords[0], lng=coords[1])), 200


@maps_bp.post("/route")
@rate_limit("maps_route", PUBLIC_MAPS_LIMIT, PUBLIC_MAPS_WINDOW_SECONDS, what="route requests")
def calculate_route():
    data = request.get_json(silent=True) or {}
    orig = _validate_coords(data.get("origin_lat"), data.get("origin_lng"))
    dest = _validate_coords(data.get("dest_lat"), data.get("dest_lng"))
    if not orig or not dest:
        return jsonify({"error": "Valid origin_lat, origin_lng, dest_lat, dest_lng are required"}), 422

    route = osm_service.compute_route(
        origin_lat=orig[0],
        origin_lng=orig[1],
        dest_lat=dest[0],
        dest_lng=dest[1],
        travel_mode=data.get("travel_mode", "DRIVE"),
        session_id=data.get("session_id"),
    )
    return jsonify({"route": route}), 200


@maps_bp.post("/emergency-finder")
@rate_limit("maps_emergency_finder", PUBLIC_MAPS_LIMIT, PUBLIC_MAPS_WINDOW_SECONDS, what="hospital searches")
def emergency_hospital_finder():
    data = request.get_json(silent=True) or {}
    emergency_type = (data.get("emergency_type") or "medical_emergency").strip().lower()
    coords = _validate_coords(data.get("lat", 12.9784), data.get("lng", 77.6408))
    if not coords:
        return jsonify({"error": "Valid lat and lng are required"}), 422
    lat, lng = coords
    try:
        radius_km = float(data.get("radius_km") or 50.0)
    except (TypeError, ValueError):
        return jsonify({"error": "radius_km must be a number"}), 422
    if not math.isfinite(radius_km) or radius_km < 0:
        return jsonify({"error": "radius_km must be zero or a positive number"}), 422

    target_specs = EMERGENCY_SPECIALTY_MAP.get(emergency_type, EMERGENCY_SPECIALTY_MAP["medical_emergency"])

    with get_db_session() as db:
        hospitals = (
            db.query(Hospital)
            .join(Hospital.emergency_service)
            .options(selectinload(Hospital.specialties), selectinload(Hospital.emergency_service))
            .all()
        )
        emergency_services: dict[str, list[str]] = {}  # one question for all hospitals, not one for each
        for s in db.query(HospitalService).filter(HospitalService.is_emergency_capable.is_(True), HospitalService.is_verified.is_(True)):
            emergency_services.setdefault(s.hospital_id, []).append(s.service_name)
        candidates = []
        for h in hospitals:
            if h.latitude is None or h.longitude is None or not is_care_provider(h):
                continue
            emg = h.emergency_service
            if not (emg and emg.emergency_24x7):
                continue

            dist_km = haversine_km(lat, lng, h.latitude, h.longitude)
            if radius_km > 0 and dist_km > radius_km:
                continue

            h_specs = {*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)}
            matched_specs = [sp for sp in target_specs if sp in h_specs]
            emg_svcs = emergency_services.get(h.id, [])

            trauma_rank = {"Level-1": 3, "Level-2": 2, "Basic": 1}.get(emg.trauma_level, 0)
            capability_score = (
                (100 if _has_verification_evidence(h) else 0)
                # Every candidate has a 24x7 emergency service, so that match adds nothing.
                + len([sp for sp in matched_specs if sp != "Emergency Medicine"]) * 30
                + trauma_rank * 15
                + (10 if emg.blood_bank_available else 0)
            )

            road_km = round(dist_km * 1.35, 2)
            eta_mins = max(3, int(round((road_km / 28.0) * 60)))

            candidates.append(
                {
                    "id": h.id,
                    "name": h.name,
                    "address": or_null(h.address),
                    "city": h.city,
                    "phone": or_null(emg.emergency_phone or h.phone),
                    **public_fields(h, emg),
                    "latitude": h.latitude,
                    "longitude": h.longitude,
                    "distance_km": dist_km,
                    "road_distance_km": road_km,
                    "eta_minutes": eta_mins,
                    "is_verified": _has_verification_evidence(h),
                    "is_mock_data": h.is_mock_data,
                    "record_classification": "SIMULATED" if h.is_mock_data else ("VERIFIED" if _has_verification_evidence(h) else "UNVERIFIED"),
                    "source_label": _resolve_source_label(h),
                    "trauma_level": emg.trauma_level,
                    "blood_bank_available": emg.blood_bank_available if capacity_known(h, emg) else None,
                    "matched_specialties": matched_specs,
                    "verified_emergency_services": emg_svcs,
                    "capability_score": capability_score,
                    "navigation_url": osm_directions_url(lat, lng, h.latitude, h.longitude),
                }
            )

        # Real hospitals before simulated ones; then capability, where 1 km costs 10 points, so a
        # matching speciality (30 points) never sends someone far past a much closer hospital.
        candidates.sort(key=lambda x: (bool(x["is_mock_data"]), -(x["capability_score"] - 10 * x["distance_km"]), x["distance_km"]))

        return jsonify(
            {
                "emergency_type": emergency_type,
                "required_specialties": target_specs,
                "hospitals": candidates,
                "disclaimer": (
                    "Emergency discovery prioritizes verified emergency capabilities, but does not guarantee that a "
                    "hospital has an available bed or specialist at this exact moment. Dial 108 or 112 in life-threatening emergencies."
                ),
            }
        ), 200


@maps_bp.post("/ambulance/location")
@require_auth(roles={ROLE_AMBULANCE_DRIVER, ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def push_validated_ambulance_gps():
    data = request.get_json(silent=True) or {}
    ambulance_id = str(data.get("ambulance_id") or "").strip()
    if not ambulance_id or len(ambulance_id) > 64:
        return jsonify({"error": "A valid ambulance_id is required", "error_code": "AMBULANCE_ID_REQUIRED"}), 422
    # Only the unit's own driver, an admin of the unit's hospital, or a super admin may move it.
    if not can_operate_ambulance(g.current_user, ambulance_id):
        return jsonify({"error": "You are not allowed to update this ambulance", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    coords = _validate_coords(data.get("lat"), data.get("lng"))
    if not coords:
        return jsonify({"error": "Invalid GPS coordinates"}), 422
    lat, lng = coords
    gps_source = str(data.get("gps_source") or "simulated_demo").strip().lower()
    if gps_source not in GPS_SOURCE_LABELS:
        return jsonify({"error": f"gps_source must be one of: {', '.join(sorted(GPS_SOURCE_LABELS))}"}), 422
    gps_label = GPS_SOURCE_LABELS[gps_source]
    try:
        speed_kmh = float(data.get("speed_kmh") or 0.0)
        heading_deg = int(float(data.get("heading_deg") or 0)) % 360
    except (TypeError, ValueError):
        return jsonify({"error": "speed_kmh and heading_deg must be numbers"}), 422
    if not math.isfinite(speed_kmh) or not 0 <= speed_kmh <= 300:
        return jsonify({"error": "speed_kmh must be between 0 and 300"}), 422

    with get_db_session() as db:
        amb_loc = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == ambulance_id).first()
        if amb_loc:
            amb_loc.latitude = lat
            amb_loc.longitude = lng
            amb_loc.speed_kmh = speed_kmh
            amb_loc.heading_deg = heading_deg
            amb_loc.gps_source = gps_source
            amb_loc.gps_label = gps_label
        else:
            amb_loc = AmbulanceLocation(
                id=f"aloc-{uuid.uuid4().hex[:8]}",
                ambulance_id=ambulance_id,
                vehicle_number=str(data.get("vehicle_number") or ambulance_id.upper())[:40],
                driver_user_id=g.current_user["id"],
                latitude=lat,
                longitude=lng,
                speed_kmh=speed_kmh,
                heading_deg=heading_deg,
                gps_source=gps_source,
                gps_label=gps_label,
            )
            db.add(amb_loc)

        active_sess = (
            db.query(AmbulanceTrackingSession)
            .filter(AmbulanceTrackingSession.ambulance_id == ambulance_id, AmbulanceTrackingSession.tracking_active.is_(True))
            .first()
        )
        if active_sess:
            db.add(
                LocationUpdate(
                    id=f"locu-{uuid.uuid4().hex[:10]}",
                    session_id=active_sess.id,
                    ambulance_id=ambulance_id,
                    latitude=lat,
                    longitude=lng,
                    speed_kmh=speed_kmh,
                    heading_deg=heading_deg,
                    gps_source=gps_source,
                )
            )

    amb_doc = firebase_gw.store.get_doc("ambulances", ambulance_id)
    if amb_doc:
        updated_at = utc_now_iso()
        firebase_gw.store.set_doc(
            "ambulances",
            ambulance_id,
            {"lat": lat, "lng": lng, "speed_kmh": speed_kmh, "heading_deg": heading_deg, "gps_source": gps_source, "gps_label": gps_label, "last_location_update": updated_at},
            merge=True,
        )
        trip_id = amb_doc.get("current_trip_id")
        if trip_id:
            from app import socketio

            socketio.emit(
                "ambulance_location_update",
                {"trip_id": trip_id, "ambulance_id": ambulance_id, "lat": lat, "lng": lng, "speed_kmh": speed_kmh, "heading_deg": heading_deg, "gps_label": gps_label, "updated_at": updated_at},
                to=f"trip:{trip_id}",
            )

    return jsonify({"status": "updated", "ambulance_id": ambulance_id, "lat": lat, "lng": lng, "gps_label": gps_label}), 200


def _can_view_tracking_session(user: dict, sess: AmbulanceTrackingSession) -> bool:
    if is_super_admin(user) or sess.patient_user_id == user["id"]:
        return True
    if sess.hospital_id and sess.hospital_id in trip_hospital_ids(user):
        return True
    return can_operate_ambulance(user, sess.ambulance_id)


@maps_bp.post("/ambulance/sessions")
@require_auth(roles={ROLE_PATIENT})
def create_tracking_session():
    """Open a tracking session for one of the caller's own SOS trips.

    The trip and its ambulance come from the server's records; the client can no longer invent a
    trip ID or attach an arbitrary ambulance (which would have let anyone follow any vehicle).
    """
    data = request.get_json(silent=True) or {}
    trip_id = str(data.get("trip_id") or "").strip()
    if not trip_id:
        return jsonify({"error": "trip_id of your emergency request is required", "error_code": "TRIP_ID_REQUIRED"}), 422
    trip = firebase_gw.store.get_doc("trips", trip_id)
    if not trip:
        return jsonify({"error": "Trip not found"}), 404
    user = g.current_user
    if not is_super_admin(user) and trip.get("patient_user_id") != user["id"]:
        return jsonify({"error": "You can only track your own emergency trips", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    amb_id = trip.get("ambulance_id")
    if not amb_id:
        return jsonify({"error": "No ambulance has been assigned to this trip yet"}), 409
    coords = _validate_coords(
        data.get("pickup_lat", trip.get("patient_lat")), data.get("pickup_lng", trip.get("patient_lng"))
    )
    if not coords:
        return jsonify({"error": "Invalid pickup coordinates"}), 422
    owner_id = trip.get("patient_user_id") or user["id"]

    with get_db_session() as db:
        existing = db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == trip_id).first()
        if existing:
            return jsonify({"session_id": existing.id, "trip_id": existing.trip_id, "status": existing.status}), 200
        # hospital_id is a foreign key: only link hospitals that exist in the SQL directory.
        hospital_id = trip.get("hospital_id")
        if hospital_id and db.get(Hospital, hospital_id) is None:
            hospital_id = None

        req_id = f"areq-{uuid.uuid4().hex[:10]}"
        db.add(
            AmbulanceRequest(
                id=req_id,
                patient_user_id=owner_id,
                category=str(trip.get("category") or data.get("category") or "medical_emergency")[:60],
                pickup_lat=coords[0],
                pickup_lng=coords[1],
                matched_hospital_id=hospital_id,
                status="assigned",
            )
        )
        sess_id = f"asess-{uuid.uuid4().hex[:10]}"
        db.add(
            AmbulanceTrackingSession(
                id=sess_id,
                trip_id=trip_id,
                request_id=req_id,
                ambulance_id=amb_id,
                patient_user_id=owner_id,
                hospital_id=hospital_id,
                status="assigned",
                tracking_active=True,
            )
        )
    return jsonify({"session_id": sess_id, "trip_id": trip_id, "status": "assigned"}), 201


@maps_bp.get("/ambulance/sessions/<trip_id>")
@require_auth()
def get_tracking_session(trip_id: str):
    with get_db_session() as db:
        sess = db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == trip_id).first()
        if not sess:
            return jsonify({"error": "Tracking session not found"}), 404
        if not _can_view_tracking_session(g.current_user, sess):
            return jsonify({"error": "You are not allowed to view this tracking session", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
        amb_loc = db.query(AmbulanceLocation).filter(AmbulanceLocation.ambulance_id == sess.ambulance_id).first()
        updates = (
            db.query(LocationUpdate)
            .filter(LocationUpdate.session_id == sess.id)
            .order_by(LocationUpdate.recorded_at.desc())
            .limit(20)
            .all()
        )
        return jsonify(
            {
                "session": {
                    "id": sess.id,
                    "trip_id": sess.trip_id,
                    "ambulance_id": sess.ambulance_id,
                    "status": sess.status,
                    "tracking_active": sess.tracking_active,
                },
                "ambulance_location": (
                    {
                        "lat": amb_loc.latitude,
                        "lng": amb_loc.longitude,
                        "speed_kmh": amb_loc.speed_kmh,
                        "heading_deg": amb_loc.heading_deg,
                        "gps_label": amb_loc.gps_label,
                    }
                    if amb_loc
                    else None
                ),
                "recent_updates": [
                    {"lat": u.latitude, "lng": u.longitude, "speed_kmh": u.speed_kmh, "recorded_at": u.recorded_at.isoformat()}
                    for u in updates
                ],
            }
        ), 200
