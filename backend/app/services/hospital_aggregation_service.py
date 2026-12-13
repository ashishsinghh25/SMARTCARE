import re
import threading
import time
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Optional

import requests
from sqlalchemy import func

from app.config.settings import settings
from app.db.models import (
    Hospital,
    HospitalDepartment,
    HospitalFacilityIdentifier,
    HospitalSource,
    HospitalSourceRecord,
    HospitalSpecialty,
    HospitalSyncLog,
    HospitalVerification,
)
from app.db.demo_identity import DEMO_HOSPITALS, SIMULATED_STATUS, SIMULATED_VERIFICATION_NOTE
from app.services.data_classification import is_simulated_hospital
from app.db.session import get_db_session
from app.services.abdm_hfr_service import MOCK_HFR_REGISTRY_CATALOG, SlidingWindowRateLimiter, abdm_hfr_client

# Development mock datasets per authorized source.
# All items are tagged `is_mock_data=True` and NEVER displayed as real live imports.
# Every name, address and contact below is FICTIONAL (see app/db/demo_identity.py). Some records are
# deliberate duplicates of the seeded demo hospitals so that duplicate detection can be demonstrated:
#   gp-blr-001 / nabh-cert-2026-11 -> demo hospital 1, web-schema-blr-1 -> demo hospital 3.
_DEMO_1 = DEMO_HOSPITALS[1]
_DEMO_3 = DEMO_HOSPITALS[3]

MOCK_SOURCE_FEEDS: dict[str, list[dict[str, Any]]] = {
    "google_places": [
        {
            "external_id": "gp-blr-001",
            "name": "Aranyaka Heart & Multi-Specialty Care Center",
            "address": _DEMO_1.sql_address,
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560099",
            "phone": _DEMO_1.phone,
            "website": _DEMO_1.website,
            "latitude": 12.9612,
            "longitude": 77.6389,
            "facility_type": "Multi-Specialty Hospital",
            "ownership_type": "Private",
            "specialties": ["Cardiology", "Emergency Medicine"],
        },
        {
            "external_id": "gp-blr-002",
            "name": "Sarovara Acute Care Hospital (MOCK)",
            "address": "Plot 21 (DEMO ADDRESS), Outer Ring Road, Bellandur",
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560103",
            "phone": "+91-00000-02121",
            "website": "https://example.org/smartcare-demo/sarovara",
            "latitude": 12.9279,
            "longitude": 77.6805,
            "facility_type": "Multi-Specialty Hospital",
            "ownership_type": "Private",
            "specialties": ["Orthopaedics", "Neurology", "Emergency Medicine"],
            "departments": ["Spine & Orthopaedics", "Emergency & Trauma"],
        },
    ],
    "nha_pmjay": [
        {
            "external_id": "nha-pmjay-901",
            "name": "Kanakadhara Public Hospital (MOCK NHA)",
            "address": "Plot 22 (DEMO ADDRESS), Shivajinagar",
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560001",
            "phone": "+91-00000-02222",
            "latitude": 12.9822,
            "longitude": 77.6041,
            "facility_type": "Government Medical College Hospital",
            "ownership_type": "Government",
            "specialties": ["General Medicine", "Orthopaedics", "Emergency Medicine"],
        },
    ],
    "ogd_directory": [
        {
            "external_id": "ogd-ind-401",
            "name": "Chiguru Child Health Institute (MOCK OGD)",
            "address": "Plot 23 (DEMO ADDRESS), Jayanagar",
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560011",
            "phone": "+91-00000-02323",
            "latitude": 12.9369,
            "longitude": 77.5912,
            "facility_type": "Government Specialty Hospital",
            "ownership_type": "Government",
            "specialties": ["Paediatrics", "Critical Care"],
        },
    ],
    "nabh_accreditation": [
        {
            "external_id": "nabh-cert-2026-11",
            "name": _DEMO_1.base_name,
            "address": _DEMO_1.sql_address,
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560099",
            "phone": _DEMO_1.phone,
            "facility_type": "Multi-Specialty Hospital",
            "ownership_type": "Private",
        },
        {
            "external_id": "nabh-cert-2026-22",
            "name": "Nakshatra Quaternary Care Hospital (MOCK NABH)",
            "address": "Plot 24 (DEMO ADDRESS), Sahakar Nagar",
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560092",
            "phone": "+91-00000-02424",
            "latitude": 13.0543,
            "longitude": 77.5916,
            "facility_type": "Quaternary Care Hospital",
            "ownership_type": "Private",
            "specialties": ["Cardiology", "Oncology", "Neurology"],
        },
    ],
    "official_website": [
        {
            "external_id": "web-schema-blr-1",
            "name": _DEMO_3.base_name,
            "address": _DEMO_3.sql_address,
            "city": "Bengaluru",
            "district": "Bengaluru Urban",
            "state": "Karnataka",
            "pincode": "560017",
            "phone": _DEMO_3.phone,
            "website": _DEMO_3.website,
            "facility_type": "Tertiary Care Hospital",
            "ownership_type": "Private",
            "departments": ["Stroke & Neuro-ICU", "Heart Failure Clinic"],
            "specialties": ["Cardiology", "Stroke Unit"],
        },
    ],
}


# Sources this service can search. The others (OpenStreetMap, Overture, insurer lists...) only arrive as imported files.
SEARCHABLE_SOURCES = {"abdm_hfr", "google_places", "ogd_directory", "nha_pmjay", *MOCK_SOURCE_FEEDS}


def _norm_name(val: str) -> str:
    s = (val or "").lower()
    s = re.sub(r"\((mock|demo)[^)]*\)", "", s)
    s = re.sub(r"\b(hospital|medical|center|centre|clinic|institute|multispecialty|multi-specialty|care)\b", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _norm_phone(val: str) -> str:
    digits = re.sub(r"\D", "", val or "")
    return digits[-10:] if len(digits) >= 10 else digits


class HospitalAggregationService:
    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, list[dict[str, Any]], str]] = {}
        self._cache_lock = threading.Lock()
        self._limiters: dict[str, SlidingWindowRateLimiter] = {}

    def _get_limiter(self, source_key: str, rate_per_min: int) -> SlidingWindowRateLimiter:
        if source_key not in self._limiters:
            self._limiters[source_key] = SlidingWindowRateLimiter(rate_per_min)
        return self._limiters[source_key]

    def _source_live_configured(self, source_key: str) -> bool:
        if source_key == "abdm_hfr":
            return abdm_hfr_client.effective_mode() in {"sandbox", "production"}
        if settings.AGGREGATION_MODE != "live":
            return False
        if source_key == "google_places":
            return bool(settings.GOOGLE_MAPS_SERVER_KEY)
        if source_key == "ogd_directory":
            return bool(settings.DATA_GOV_IN_API_KEY and settings.DATA_GOV_IN_RESOURCE_ID)
        if source_key == "nha_pmjay":
            return bool(settings.NHA_DIRECTORY_API_URL)
        if source_key == "nabh_accreditation":
            return bool(settings.NABH_DIRECTORY_API_URL)
        return False

    def list_sources(self) -> list[dict[str, Any]]:
        with get_db_session() as db:
            rows = db.query(HospitalSource).order_by(HospitalSource.display_name).all()
            return [
                {
                    "id": s.id,
                    "source_key": s.source_key,
                    "display_name": s.display_name,
                    "source_tier": s.source_tier,
                    "auth_type": s.auth_type,
                    "is_enabled": s.is_enabled,
                    "rate_limit_per_min": s.rate_limit_per_min,
                    "cache_ttl_seconds": s.cache_ttl_seconds,
                    "license_notes": s.license_notes,
                    "effective_mode": (
                        "file"
                        if s.source_key not in SEARCHABLE_SOURCES
                        else "live" if self._source_live_configured(s.source_key) else "mock"
                    ),
                    "last_scheduled_sync_at": s.last_scheduled_sync_at.isoformat() if s.last_scheduled_sync_at else None,
                }
                for s in rows
            ]

    def _fetch_from_source(
        self,
        source: HospitalSource,
        *,
        city: str = "",
        district: str = "",
        state: str = "",
        pincode: str = "",
        query: str = "",
    ) -> tuple[list[dict[str, Any]], str, bool, str]:
        """Returns (raw_items, mode_used, is_mock, error_message)."""
        cache_key = f"{source.source_key}:{city.lower()}:{district.lower()}:{state.lower()}:{pincode}:{query.lower()}"
        now_m = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and now_m < cached[0]:
                return cached[1], cached[2], cached[2] == "mock", ""

        limiter = self._get_limiter(source.source_key, source.rate_limit_per_min)
        if not limiter.allow():
            return [], "mock", True, f"Rate limit exceeded for {source.source_key}"

        live = self._source_live_configured(source.source_key)
        if live and source.source_key == "google_places":
            try:
                text_q = " ".join(filter(None, ["hospital", query, city, district, state, pincode])).strip()
                resp = requests.get(
                    "https://maps.googleapis.com/maps/api/place/textsearch/json",
                    params={"query": text_q, "type": "hospital", "key": settings.GOOGLE_MAPS_SERVER_KEY},
                    timeout=10,
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])[:10]
                normalized = [
                    {
                        "external_id": r.get("place_id"),
                        "name": r.get("name"),
                        "address": r.get("formatted_address", ""),
                        "city": city,
                        "district": district,
                        "state": state,
                        "pincode": pincode,
                        "latitude": (r.get("geometry") or {}).get("location", {}).get("lat"),
                        "longitude": (r.get("geometry") or {}).get("location", {}).get("lng"),
                        "facility_type": "Hospital",
                        "ownership_type": "Private",
                    }
                    for r in results
                ]
                with self._cache_lock:
                    self._cache[cache_key] = (now_m + source.cache_ttl_seconds, normalized, "live")
                return normalized, "live", False, ""
            except Exception as exc:
                return [], "live", False, f"Google Places API error: {exc}"

        if live and source.source_key == "ogd_directory":
            try:
                resp = requests.get(
                    f"https://api.data.gov.in/resource/{settings.DATA_GOV_IN_RESOURCE_ID}",
                    params={"api-key": settings.DATA_GOV_IN_API_KEY, "format": "json", "limit": 20},
                    timeout=10,
                )
                resp.raise_for_status()
                recs = resp.json().get("records", [])
                resource_url = f"https://api.data.gov.in/resource/{settings.DATA_GOV_IN_RESOURCE_ID}"
                normalized = [
                    {
                        "external_id": str(r.get("id") or r.get("record_id") or "").strip(),
                        "source_url": resource_url,
                        "name": r.get("hospital_name") or r.get("facility_name") or "",
                        "address": r.get("address", ""),
                        "city": r.get("city") or r.get("district") or city,
                        "district": r.get("district") or district,
                        "state": r.get("state") or state,
                        "pincode": str(r.get("pincode") or pincode),
                        "phone": r.get("telephone") or r.get("mobile") or "",
                        "facility_type": r.get("hospital_category") or "Hospital",
                        "ownership_type": r.get("hospital_care_type") or "Public Directory",
                    }
                    for r in recs
                    if (r.get("hospital_name") or r.get("facility_name"))
                    and (r.get("id") or r.get("record_id"))
                ]
                with self._cache_lock:
                    self._cache[cache_key] = (now_m + source.cache_ttl_seconds, normalized, "live")
                return normalized, "live", False, ""
            except Exception as exc:
                return [], "live", False, f"OGD Directory API error: {exc}"

        # Mock fallback for development (strictly flagged is_mock_data=True)
        if source.source_key == "abdm_hfr":
            pool = [
                {
                    "external_id": item["facilityId"],
                    "hfr_facility_id": item["facilityId"],
                    "name": item["facilityName"],
                    "address": item["address"],
                    "city": item["city"],
                    "district": item["districtName"],
                    "state": item["stateName"],
                    "pincode": item["pincode"],
                    "phone": item["contactNumber"],
                    "email": item["email"],
                    "latitude": item["latitude"],
                    "longitude": item["longitude"],
                    "facility_type": item["facilityType"],
                    "ownership_type": item["ownershipName"],
                    "specialties": item["specialties"],
                }
                for item in MOCK_HFR_REGISTRY_CATALOG
            ]
        else:
            pool = MOCK_SOURCE_FEEDS.get(source.source_key, [])

        matched = []
        for item in pool:
            if city and city.lower() not in (item.get("city") or "").lower():
                continue
            if district and district.lower() not in (item.get("district") or "").lower():
                continue
            if state and state.lower() not in (item.get("state") or "").lower():
                continue
            if pincode and (item.get("pincode") or "") != pincode:
                continue
            if query and query.lower() not in f"{item.get('name', '')} {' '.join(item.get('specialties', []))}".lower():
                continue
            matched.append(item)

        with self._cache_lock:
            self._cache[cache_key] = (now_m + source.cache_ttl_seconds, matched, "mock")
        return matched, "mock", True, ""

    def _find_duplicate_candidate(self, db, candidate: dict[str, Any]) -> tuple[Optional[Hospital], float, str]:
        hfr_id = (candidate.get("hfr_facility_id") or "").strip().upper()
        if hfr_id:
            match = db.query(Hospital).filter(func.upper(Hospital.hfr_facility_id) == hfr_id).first()
            if match:
                return match, 1.0, f"Exact ABDM HFR ID match ({hfr_id})"

        c_phone = _norm_phone(candidate.get("phone") or "")
        c_pin = (candidate.get("pincode") or "").strip()
        c_name_norm = _norm_name(candidate.get("name") or "")
        c_city = (candidate.get("city") or "").strip().lower()

        hospitals = db.query(Hospital).all()
        best_match: Optional[Hospital] = None
        best_score = 0.0
        best_reason = ""

        for h in hospitals:
            h_phone = _norm_phone(h.phone)
            if c_phone and h_phone and c_phone == h_phone and (not c_pin or c_pin == (h.pincode or "")):
                return h, 0.95, f"Phone & PIN match ({c_phone})"

            h_name_norm = _norm_name(h.name)
            if not c_name_norm or not h_name_norm:
                continue
            sim = SequenceMatcher(None, c_name_norm, h_name_norm).ratio()
            same_area = (c_pin and c_pin == (h.pincode or "")) or (c_city and c_city == (h.city or "").lower())
            if same_area and sim >= 0.68 and sim > best_score:
                best_match = h
                best_score = round(sim, 2)
                best_reason = f"Name & location similarity ({int(sim * 100)}%)"

        return best_match, best_score, best_reason

    def discover_and_stage(
        self,
        *,
        city: str = "",
        district: str = "",
        state: str = "",
        pincode: str = "",
        query: str = "",
        source_keys: Optional[list[str]] = None,
        sync_trigger: str = "manual",
    ) -> dict[str, Any]:
        staged_summary: list[dict[str, Any]] = []
        total_discovered = 0
        total_dups = 0
        total_failed = 0

        with get_db_session() as db:
            q_sources = db.query(HospitalSource).filter(
                HospitalSource.is_enabled.is_(True), HospitalSource.source_key.in_(SEARCHABLE_SOURCES)
            )
            if source_keys:
                q_sources = q_sources.filter(HospitalSource.source_key.in_(source_keys))
            sources = q_sources.all()

            for src in sources:
                t0 = time.monotonic()
                items, mode_used, is_mock, err_msg = self._fetch_from_source(
                    src, city=city, district=district, state=state, pincode=pincode, query=query
                )
                src.last_scheduled_sync_at = datetime.now(timezone.utc)
                s_dups = 0
                s_failed = 0

                for item in items:
                    ext_id = str(item.get("external_id") or item.get("hfr_facility_id") or uuid.uuid4().hex[:10])
                    if not (item.get("name") or "").strip():
                        s_failed += 1
                        total_failed += 1
                        continue

                    dup_hosp, conf, reason = self._find_duplicate_candidate(db, item)
                    status = "duplicate_flagged" if dup_hosp else "pending_import"
                    if dup_hosp:
                        s_dups += 1
                        total_dups += 1

                    existing_rec = (
                        db.query(HospitalSourceRecord)
                        .filter(
                            HospitalSourceRecord.source_key == src.source_key,
                            HospitalSourceRecord.external_record_id == ext_id,
                        )
                        .first()
                    )
                    if existing_rec:
                        existing_rec.raw_payload = item
                        existing_rec.normalized_payload = item
                        existing_rec.match_confidence = conf
                        existing_rec.match_reason = reason
                        existing_rec.duplicate_candidate_hospital_id = dup_hosp.id if dup_hosp else None
                        if existing_rec.import_status not in {"imported", "merged"}:
                            existing_rec.import_status = status
                        existing_rec.is_mock_data = is_mock
                        existing_rec.fetched_at = datetime.now(timezone.utc)
                        rec = existing_rec
                    else:
                        rec = HospitalSourceRecord(
                            id=f"srec-{uuid.uuid4().hex[:10]}",
                            source_key=src.source_key,
                            external_record_id=ext_id,
                            raw_payload=item,
                            normalized_payload=item,
                            match_confidence=conf,
                            match_reason=reason,
                            duplicate_candidate_hospital_id=dup_hosp.id if dup_hosp else None,
                            import_status=status,
                            is_mock_data=is_mock,
                            verification_status="unverified",
                            error_message="",
                        )
                        db.add(rec)
                        db.flush()

                    total_discovered += 1
                    staged_summary.append(
                        {
                            "id": rec.id,
                            "source_key": src.source_key,
                            "name": item.get("name"),
                            "city": item.get("city"),
                            "import_status": rec.import_status,
                            "match_confidence": conf,
                            "match_reason": reason,
                            "is_mock_data": is_mock,
                        }
                    )

                dur = int((time.monotonic() - t0) * 1000)
                db.add(
                    HospitalSyncLog(
                        id=f"aggr-{uuid.uuid4().hex[:10]}",
                        source_key=src.source_key,
                        sync_trigger=sync_trigger,
                        mode_used=mode_used,
                        query_params={"city": city, "district": district, "state": state, "pincode": pincode, "query": query},
                        records_discovered=len(items),
                        records_imported=0,
                        duplicates_flagged=s_dups,
                        records_failed=s_failed,
                        status="error" if err_msg else ("mock_fallback" if is_mock else "success"),
                        error_message=err_msg,
                        duration_ms=dur,
                    )
                )

        return {
            "discovered": total_discovered,
            "duplicates_flagged": total_dups,
            "failed": total_failed,
            "staged_records": staged_summary,
            "mock_notice": "Mock discovery datasets used for unconfigured external APIs (tagged is_mock_data=true).",
        }

    def compare_record(self, record_id: str) -> dict[str, Any]:
        with get_db_session() as db:
            rec = db.get(HospitalSourceRecord, record_id)
            if not rec:
                raise ValueError("Source record not found")
            target_id = rec.duplicate_candidate_hospital_id or rec.hospital_id
            existing = db.get(Hospital, target_id) if target_id else None
            inc = rec.normalized_payload or {}

            fields = [
                ("name", "Hospital Name"),
                ("hfr_facility_id", "HFR Facility ID"),
                ("address", "Address"),
                ("city", "City"),
                ("district", "District"),
                ("state", "State"),
                ("pincode", "PIN Code"),
                ("phone", "Phone"),
                ("website", "Website"),
                ("facility_type", "Facility Type"),
                ("ownership_type", "Ownership"),
            ]
            comparisons = []
            for key, label in fields:
                inc_val = inc.get(key) or ""
                ext_val = getattr(existing, key, "") if existing else ""
                ext_src = (existing.field_sources or {}).get(key, {}).get("source") if existing else None
                comparisons.append(
                    {
                        "field": key,
                        "label": label,
                        "incoming_value": inc_val,
                        "existing_value": ext_val or "",
                        "existing_source": ext_src,
                        "differs": bool(inc_val) and str(inc_val).strip() != str(ext_val or "").strip(),
                    }
                )

            return {
                "record": {
                    "id": rec.id,
                    "source_key": rec.source_key,
                    "import_status": rec.import_status,
                    "match_confidence": rec.match_confidence,
                    "match_reason": rec.match_reason,
                    "is_mock_data": rec.is_mock_data,
                    "incoming_accreditation": inc.get("accreditation"),
                    "incoming_specialties": inc.get("specialties", []),
                    "incoming_departments": inc.get("departments", []),
                },
                "existing_hospital": (
                    {
                        "id": existing.id,
                        "name": existing.name,
                        "verification_status": existing.verification_status,
                        "accreditation_info": existing.accreditation_info,
                    }
                    if existing
                    else None
                ),
                "comparisons": comparisons,
            }

    def import_record(self, record_id: str, *, mode: str = "auto", selected_fields: Optional[list[str]] = None) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with get_db_session() as db:
            rec = db.get(HospitalSourceRecord, record_id)
            if not rec:
                raise ValueError("Source record not found")
            src = db.query(HospitalSource).filter(HospitalSource.source_key == rec.source_key).first()
            tier = src.source_tier if src else "public_directory"
            if rec.is_mock_data:
                tier = f"{tier}_mock"

            inc = rec.normalized_payload or {}
            if not (inc.get("name") or "").strip() or not (inc.get("city") or "").strip():
                rec.import_status = "failed"
                rec.error_message = "Missing mandatory name or city for import."
                return {"status": "failed", "error": rec.error_message, "record_id": rec.id}

            target_hosp: Optional[Hospital] = None
            if mode in {"auto", "merge"} and rec.duplicate_candidate_hospital_id:
                target_hosp = db.get(Hospital, rec.duplicate_candidate_hospital_id)

            if mode == "merge" and not target_hosp:
                raise ValueError("No duplicate candidate hospital to merge into")
            if rec.is_mock_data and target_hosp is not None and not is_simulated_hospital(target_hosp):
                # Stage 5: simulated feed data never changes a genuine hospital record.
                raise ValueError("A simulated (mock) source record cannot be merged into a genuine hospital")

            if target_hosp and mode in {"auto", "merge"}:
                fs = dict(target_hosp.field_sources or {})
                updatable = selected_fields or ["phone", "website", "address", "hfr_facility_id", "latitude", "longitude"]
                if rec.is_mock_data:
                    # Simulated records never carry government identifiers or accreditation claims.
                    updatable = [f for f in updatable if f != "hfr_facility_id"]
                for fld in updatable:
                    val = inc.get(fld)
                    if val not in (None, ""):
                        setattr(target_hosp, fld, val)
                        fs[fld] = {"source": rec.source_key, "tier": tier, "updated_at": now.isoformat()}
                if inc.get("accreditation") and not rec.is_mock_data:
                    acc = dict(target_hosp.accreditation_info or {})
                    acc.update(inc["accreditation"])
                    acc["source"] = rec.source_key
                    target_hosp.accreditation_info = acc
                    fs["accreditation"] = {"source": rec.source_key, "tier": tier, "updated_at": now.isoformat()}

                # Append non-duplicate specialties/departments without overwriting verified treatments
                existing_specs = {s.specialty_name.lower() for s in target_hosp.specialties}
                for sp in inc.get("specialties") or []:
                    if sp.lower() not in existing_specs:
                        db.add(
                            HospitalSpecialty(
                                id=f"spec-{uuid.uuid4().hex[:10]}",
                                hospital_id=target_hosp.id,
                                specialty_name=sp,
                                source_type=rec.source_key,
                                is_verified=False,
                            )
                        )
                existing_depts = {d.name.lower() for d in target_hosp.departments}
                for dp in inc.get("departments") or []:
                    if dp.lower() not in existing_depts:
                        db.add(
                            HospitalDepartment(
                                id=f"dept-{uuid.uuid4().hex[:10]}",
                                hospital_id=target_hosp.id,
                                name=dp,
                                data_source=rec.source_key,
                            )
                        )

                target_hosp.field_sources = fs
                target_hosp.last_sync_at = now
                rec.hospital_id = target_hosp.id
                rec.import_status = "merged"
                rec.imported_at = now
                return {"status": "merged", "hospital_id": target_hosp.id, "record_id": rec.id}

            # Import as new hospital (ALWAYS starts as pending_review, NEVER auto-verified)
            hid = f"aggr-hosp-{uuid.uuid4().hex[:10]}"
            hfr_id = None if rec.is_mock_data else ((inc.get("hfr_facility_id") or "").strip().upper() or None)
            if hfr_id and db.query(Hospital).filter(func.upper(Hospital.hfr_facility_id) == hfr_id).first():
                hfr_id = None  # Keep uniqueness guard safe if forced as new

            fs = {
                "name": {"source": rec.source_key, "tier": tier, "updated_at": now.isoformat()},
                "address": {"source": rec.source_key, "tier": tier, "updated_at": now.isoformat()},
                "phone": {"source": rec.source_key, "tier": tier, "updated_at": now.isoformat()},
            }
            new_hosp = Hospital(
                id=hid,
                hfr_facility_id=hfr_id,
                name=inc.get("name"),
                facility_type=inc.get("facility_type", "Hospital"),
                ownership_type=inc.get("ownership_type", "Private"),
                address=inc.get("address", ""),
                state=inc.get("state", ""),
                district=inc.get("district", inc.get("city", "")),
                city=inc.get("city", ""),
                pincode=inc.get("pincode", ""),
                latitude=inc.get("latitude"),
                longitude=inc.get("longitude"),
                phone=inc.get("phone", ""),
                email=inc.get("email", ""),
                website=inc.get("website", ""),
                registered_specialties=inc.get("specialties", []),
                verification_status=SIMULATED_STATUS if rec.is_mock_data else "pending_review",
                is_verified=False,
                source_type=rec.source_key,
                is_mock_data=rec.is_mock_data,
                nationwide_status="MOCK" if rec.is_mock_data else "Pending verification",
                data_origin_tier=tier,
                accreditation_info={} if rec.is_mock_data else (inc.get("accreditation") or {}),
                field_sources=fs,
                last_sync_at=now,
            )
            db.add(new_hosp)
            db.flush()

            if hfr_id:
                db.add(
                    HospitalFacilityIdentifier(
                        id=f"ident-{uuid.uuid4().hex[:10]}",
                        hospital_id=hid,
                        identifier_type="ABDM_HFR_ID",
                        identifier_value=hfr_id,
                        issuing_authority=rec.source_key,
                        is_primary=True,
                        verified_status="pending_review",
                    )
                )

            for sp in inc.get("specialties") or []:
                db.add(
                    HospitalSpecialty(
                        id=f"spec-{uuid.uuid4().hex[:10]}",
                        hospital_id=hid,
                        specialty_name=sp,
                        source_type=rec.source_key,
                        is_verified=False,
                    )
                )
            for dp in inc.get("departments") or []:
                db.add(
                    HospitalDepartment(
                        id=f"dept-{uuid.uuid4().hex[:10]}",
                        hospital_id=hid,
                        name=dp,
                        data_source=rec.source_key,
                    )
                )

            db.add(
                HospitalVerification(
                    id=f"ver-{uuid.uuid4().hex[:10]}",
                    hospital_id=hid,
                    hfr_facility_id=hfr_id,
                    verification_status=SIMULATED_STATUS if rec.is_mock_data else "pending_review",
                    # A registry match is only recorded by an actual ABDM check, never on import.
                    abdm_registry_match=False,
                    review_notes=(
                        SIMULATED_VERIFICATION_NOTE if rec.is_mock_data
                        else f"Imported via {rec.source_key}; awaiting admin verification."
                    ),
                )
            )

            rec.hospital_id = hid
            rec.import_status = "imported"
            rec.imported_at = now
            return {"status": "imported", "hospital_id": hid, "record_id": rec.id}


aggregation_service = HospitalAggregationService()
