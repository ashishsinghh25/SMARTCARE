"""SMARTCARE Nationwide Hospital Cleaning, Duplicate Detection & CSV/Excel/JSON Import Pipeline.

Enforces strict healthcare data integrity rules:
- Five explicit verification statuses:
  1. "ABDM registered"     (genuine ABDM HFR match confirmed)
  2. "Hospital verified"   (independently verified by SMARTCARE)
  3. "Source listed"       (found in an external directory e.g. data.gov.in / OSM)
  4. "Pending verification"
  5. "MOCK"                (simulated development data only)
- Never merges two hospitals solely because their names are similar.
- Never invents contact details, doctors, treatments, or bed capacity.
- Preserves existing verified hospital fields during directory updates.
"""

from __future__ import annotations

import csv

import io
import json
import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy.orm import Session

from app.db.india_locations_data import INDIA_STATES_AND_UTS, resolve_state_entry
from app.db.models import (
    Doctor,
    Hospital,
    HospitalStaff,
    HospitalFacilityIdentifier,
    HospitalImportBatch,
    HospitalSource,
    HospitalSourceRecord,
    HospitalVerification,
    VerificationHistory,
)

NATIONWIDE_STATUSES = (
    "ABDM registered",
    "Hospital verified",
    "Source listed",
    "Pending verification",
    "MOCK",
)

NOT_AVAILABLE = "Not available"

SOURCE_CATALOG = {
    "abdm_hfr": {
        "display_name": "ABDM Health Facility Registry",
        "source_url": "https://docs.abdm.gov.in/docs/hiecm/v3/registries/nhpr/hfr",
        "source_tier": "official_registry",
        "auth_type": "authorized_abdm_access",
        "license_notes": "Requires approved ABDM Sandbox/Production access and an authorized token. Search is paginated; unrestricted bulk access is not assumed. Registry listing alone does not establish independent facility verification.",
    },
    "ogd_directory": {
        "display_name": "Open Government Data Platform India",
        "source_url": "https://data.gov.in/",
        "source_tier": "public_directory",
        "auth_type": "registered_api_key_or_download",
        "license_notes": "Use a specifically published hospital resource under the Government Open Data License-India. Register for an API key, obey resource pagination/rate limits and retain its resource/record identifiers.",
    },
    "state_health_directory": {
        "display_name": "Official State/UT Health Directory",
        "source_url": "",
        "source_tier": "official_state_directory",
        "auth_type": "official_publication_or_authorized_feed",
        "license_notes": "Import only a published or explicitly authorized state/UT directory. Record the exact source URL and record identifier; comply with its reuse terms.",
    },
    "nha_pmjay": {
        "display_name": "National Health Authority / PM-JAY Directory",
        "source_url": "https://nha.gov.in/",
        "source_tier": "official_directory",
        "auth_type": "authorized_feed_or_publication",
        "license_notes": "Use only an official published or explicitly authorized directory/feed. An empanelment listing is not an ABDM HFR match or a clinical capability verification.",
    },
    "nabh_accreditation": {
        "display_name": "NABH Accreditation Directory",
        "source_url": "https://nabh.co/",
        "source_tier": "accreditation_body",
        "auth_type": "authorized_public_lookup",
        "license_notes": "Use public/authorized accreditation evidence only. Do not scrape restricted content or infer general facility verification from accreditation.",
    },
    "official_website": {
        "display_name": "Official Hospital Website",
        "source_url": "",
        "source_tier": "hospital_website",
        "auth_type": "public_page_or_authorized_submission",
        "license_notes": "Use an official hospital domain or authorized submission; observe its terms and robots policy. Store only public professional profiles and no staff contact details.",
    },
    "hospital_submitted": {
        "display_name": "Hospital-Submitted Information",
        "source_url": "",
        "source_tier": "hospital_submission",
        "auth_type": "authorized_submission",
        "license_notes": "Requires an authorized hospital submission and a record-level evidence URL. Submissions remain pending until independently reviewed.",
    },
    "openstreetmap": {
        "display_name": "OpenStreetMap",
        "source_url": "https://www.openstreetmap.org/copyright",
        "source_tier": "community_map",
        "auth_type": "ODbL_with_attribution",
        "license_notes": "OpenStreetMap data is community contributed under ODbL. Attribute OpenStreetMap and label records source-listed/unverified; comply with ODbL and service usage policies.",
    },
    "overture_places": {
        "display_name": "Overture Maps places",
        "source_url": "https://docs.overturemaps.org/guides/places/",
        "source_tier": "public_directory",
        "auth_type": "open_data_download",
        "license_notes": "Open place listings (CDLA-Permissive-2.0), largely business pages. Attribute Overture Maps Foundation. A listing alone does not prove a place is open or verified.",
    },
    "insurer_network_list": {
        "display_name": "Insurer cashless hospital lists",
        "source_url": "",
        "source_tier": "public_directory",
        "auth_type": "public_page",
        "license_notes": "Names, PIN codes and phone numbers from insurers' published network hospital lists. Being on a list is evidence that the hospital exists, not a verification of its services.",
    },
    "business_directory": {
        "display_name": "Public business directory",
        "source_url": "",
        "source_tier": "public_directory",
        "auth_type": "public_page",
        "license_notes": "A public business listing, used only to confirm a place that another source also lists. Keep the exact page address.",
    },
    "nmc_registry": {
        "display_name": "National Medical Commission / Indian Medical Register",
        "source_url": "https://nmc.org.in/information-desk/indian-medical-register",
        "source_tier": "official_professional_registry",
        "auth_type": "public_lookup_no_bulk_api_assumed",
        "license_notes": "The public register offers manual searches and is updated over time. No unrestricted bulk API is assumed; use permitted public lookup evidence and retain the exact profile/record reference.",
    },
    "state_medical_council": {
        "display_name": "State Medical Council Register",
        "source_url": "",
        "source_tier": "official_professional_registry",
        "auth_type": "public_lookup_or_authorized_feed",
        "license_notes": "Use the relevant State Medical Council's permitted public lookup or authorized feed. No bulk API is assumed; keep credential evidence separate from hospital affiliation evidence.",
    },
}

SOURCE_ALIASES = {
    "data.gov.in": "ogd_directory",
    "ogd": "ogd_directory",
    "hospital_submission": "hospital_submitted",
    "state_directory": "state_health_directory",
    "nmc": "nmc_registry",
}


def na_or(value: Any) -> str:
    if value is None:
        return NOT_AVAILABLE
    s = str(value).strip()
    return s if s else NOT_AVAILABLE


def normalize_source_key(source_name: str) -> str:
    key = (source_name or "").strip().lower()
    return SOURCE_ALIASES.get(key, key)


def sanitize_source_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return ""
    blocked = {"api-key", "apikey", "key", "token", "access_token", "client_secret", "password"}
    safe_query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k.lower() not in blocked]
    return urlunparse(parsed._replace(query=urlencode(safe_query), fragment=""))


def _ensure_import_source(db: Session, source_key: str, source_url: str = "") -> HospitalSource:
    policy = SOURCE_CATALOG[source_key]
    source = db.query(HospitalSource).filter(HospitalSource.source_key == source_key).first()
    if source is None:
        source = HospitalSource(
            id=f"src-{uuid.uuid4().hex[:12]}",
            source_key=source_key,
            display_name=policy["display_name"],
            source_tier=policy["source_tier"],
            auth_type=policy["auth_type"],
            source_url=source_url or policy["source_url"],
            license_notes=policy["license_notes"],
        )
        db.add(source)
        db.flush()
    else:
        if not source.source_url and (source_url or policy["source_url"]):
            source.source_url = source_url or policy["source_url"]
        if not source.license_notes:
            source.license_notes = policy["license_notes"]
    return source


def _source_record_identity(raw: Dict[str, Any], cleaned: Dict[str, Any], source_key: str) -> Tuple[str, str]:
    for field in (
        "source_record_id",
        "external_record_id",
        "external_id",
        "record_id",
        "Facility_ID",
        "facility_id",
        "osm_id",
        "id",
    ):
        value = str(raw.get(field) or "").strip()
        if value and len(value) <= 180:
            return value, "source_record_id"
    return "", ""


def normalize_hospital_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    # Keep distinctive tokens; strip generic filler words only for comparison helpers
    return re.sub(r"\s+", " ", s).strip()


def normalize_address(address: str) -> str:
    s = re.sub(r"[^a-z0-9\s]", " ", (address or "").lower())
    return re.sub(r"\s+", " ", s).strip()


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) > 10:
        digits = digits[-10:]
    return digits if len(digits) >= 8 else ""


def normalize_ownership(raw: str) -> str:
    val = (raw or "").strip().lower()
    if any(k in val for k in ("gov", "public", "state", "central", "municipal", "aiims", "esic", "railway", "defence")):
        return "Government"
    if any(k in val for k in ("trust", "charit", "mission", "ngo", "society")):
        return "Trust"
    if any(k in val for k in ("priv", "corp", "nursing home", "clinic")):
        return "Private"
    if val in {"government", "private", "trust", "other"}:
        return val.capitalize()
    return "Other"


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def find_duplicate_hospital(db: Session, row: Dict[str, Any]) -> Dict[str, Any]:
    """Match existing Hospital records carefully.

    NEVER auto-merges solely on similar hospital name.
    Requires HFR ID, Google Place ID, or multi-signal physical/contact match:
      - normalized phone + same state
      - normalized non-empty address + matching 6-digit PIN code
      - coordinates within 120m + matching PIN or shared address tokens
    """
    hfr_id = (row.get("hfr_facility_id") or "").strip()
    if hfr_id:
        match = db.query(Hospital).filter(Hospital.hfr_facility_id == hfr_id).first()
        if match:
            return {"matched": match, "reason": "Matched HFR Facility ID", "auto_merge": True, "name_only_warning": False}

    place_id = (row.get("google_place_id") or "").strip()
    if place_id:
        match = db.query(Hospital).filter(Hospital.google_place_id == place_id).first()
        if match:
            return {"matched": match, "reason": "Matched Google Place ID", "auto_merge": True, "name_only_warning": False}

    state_name = (row.get("state") or "").strip()
    candidates = db.query(Hospital).filter(Hospital.state.ilike(state_name)).all() if state_name else db.query(Hospital).all()

    norm_phone = normalize_phone(row.get("phone", ""))
    norm_addr = normalize_address(row.get("address", ""))
    pin = (row.get("pincode") or "").strip()
    norm_name = normalize_hospital_name(row.get("name", ""))
    lat = row.get("latitude")
    lng = row.get("longitude")

    for cand in candidates:
        cand_phone = normalize_phone(cand.phone)
        cand_name = normalize_hospital_name(cand.name)
        if (
            norm_phone
            and cand_phone
            and norm_phone == cand_phone
            and norm_name == cand_name
            and pin
            and cand.pincode == pin
        ):
            return {"matched": cand, "reason": "Matched normalized name + phone + state + PIN", "auto_merge": True, "name_only_warning": False}

        cand_addr = normalize_address(cand.address)
        if norm_addr and cand_addr and len(norm_addr) >= 12 and norm_addr == cand_addr and pin and cand.pincode == pin:
            return {"matched": cand, "reason": "Matched normalized address + PIN code", "auto_merge": True, "name_only_warning": False}

        if lat is not None and lng is not None and cand.latitude is not None and cand.longitude is not None:
            dist_m = _haversine_meters(float(lat), float(lng), float(cand.latitude), float(cand.longitude))
            if dist_m <= 120.0 and ((pin and cand.pincode == pin) or (norm_addr and cand_addr and norm_addr[:16] == cand_addr[:16])):
                return {"matched": cand, "reason": f"Matched location ({round(dist_m)}m) + address/PIN", "auto_merge": True, "name_only_warning": False}

    # Check if ONLY the name matches — flag as warning, DO NOT merge!
    for cand in candidates:
        if norm_name and normalize_hospital_name(cand.name) == norm_name:
            return {
                "matched": None,
                "name_collision_hospital_id": cand.id,
                "reason": "Name matches existing hospital without HFR ID, phone, or address/PIN confirmation — NOT merged",
                "auto_merge": False,
                "name_only_warning": True,
            }

    return {"matched": None, "reason": None, "auto_merge": False, "name_only_warning": False}


def parse_import_payload(
    *,
    file_format: str,
    raw_content: Optional[str] = None,
    records: Optional[List[Dict[str, Any]]] = None,
    raw_bytes: Optional[bytes] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    fmt = (file_format or "json").strip().lower()
    if fmt == "xlsx":
        from app.utils.xlsx_reader import read_xlsx_rows

        return read_xlsx_rows(raw_bytes or b"")
    if fmt == "csv":
        if not raw_content or not raw_content.strip():
            return [], "CSV payload is empty."
        reader = csv.DictReader(io.StringIO(raw_content.strip()))
        rows = [dict(r) for r in reader]
        return rows, None
    if fmt == "json":
        if records is not None:
            if not isinstance(records, list):
                return [], "JSON 'records' must be a list of objects."
            return records, None
        if not raw_content or not raw_content.strip():
            return [], "JSON payload is empty."
        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            return [], f"Invalid JSON syntax: {exc}"
        if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
            parsed = parsed["records"]
        if not isinstance(parsed, list):
            return [], "JSON import must be an array of hospital objects."
        return [r for r in parsed if isinstance(r, dict)], None
    return [], f"Unsupported file_format '{file_format}'. Use 'csv', 'xlsx' or 'json'."


def _validate_and_clean_row(raw: Dict[str, Any], state_filter: str = "") -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    # Flexible column aliases for data.gov.in OGD National Hospital Directory / CSV exports
    name = (raw.get("name") or raw.get("Hospital_Name") or raw.get("hospital_name") or "").strip()
    state_raw = (raw.get("state") or raw.get("State") or "").strip() or state_filter.strip()
    district = (raw.get("district") or raw.get("District") or "").strip()
    city = (raw.get("city") or raw.get("Location") or raw.get("Town") or district or "").strip()
    address = (raw.get("address") or raw.get("Address_Original_First_Line") or raw.get("Address") or "").strip()
    pincode = re.sub(r"\D", "", str(raw.get("pincode") or raw.get("Pincode") or ""))
    phone = str(raw.get("phone") or raw.get("Telephone") or raw.get("Mobile_Number") or raw.get("Emergency_Num") or "").strip()
    website = str(raw.get("website") or raw.get("Website") or "").strip()
    email = str(raw.get("email") or raw.get("Hospital_Primary_Email_Id") or "").strip()
    hfr_id = str(raw.get("hfr_facility_id") or raw.get("hfr_id") or "").strip() or None
    place_id = str(raw.get("google_place_id") or "").strip() or None
    category = str(raw.get("facility_type") or raw.get("Hospital_Category") or raw.get("category") or "Hospital").strip()
    ownership = normalize_ownership(str(raw.get("ownership_type") or raw.get("Hospital_Care_Type") or raw.get("ownership") or category))
    source_url_raw = raw.get("source_url") or raw.get("source_reference") or ""
    source_url = sanitize_source_url(source_url_raw)
    source_record_id = str(
        raw.get("source_record_id")
        or raw.get("external_record_id")
        or raw.get("external_id")
        or raw.get("record_id")
        or raw.get("Facility_ID")
        or raw.get("facility_id")
        or raw.get("osm_id")
        or raw.get("id")
        or ""
    ).strip()

    if not name or len(name) < 3:
        return None, "Missing or invalid hospital name (min 3 characters)."
    if source_url_raw and not source_url:
        return None, "source_url must be a valid HTTPS reference without embedded credentials."
    if not source_url:
        return None, "A record-level HTTPS source_url is required; a generic source homepage is not sufficient provenance."
    if not source_record_id or len(source_record_id) > 180:
        return None, "A source-provided record identifier is required; a generated fingerprint is not evidence of provenance."

    state_meta = resolve_state_entry(state_raw)
    if not state_meta:
        return None, f"Unrecognized Indian State or Union Territory: '{state_raw or 'empty'}'."

    if state_filter:
        filter_meta = resolve_state_entry(state_filter)
        if filter_meta and filter_meta["state_name"] != state_meta["state_name"]:
            return None, f"Row state '{state_meta['state_name']}' does not match selected state filter '{filter_meta['state_name']}'."

    if pincode and len(pincode) != 6:
        return None, f"Invalid Indian PIN code '{pincode}' (must be 6 digits when provided)."

    lat_val = raw.get("latitude") if raw.get("latitude") not in (None, "", "NA", "Not available") else raw.get("Location_Coordinates_Lat")
    lng_val = raw.get("longitude") if raw.get("longitude") not in (None, "", "NA", "Not available") else raw.get("Location_Coordinates_Lng")
    # Support comma-separated Location_Coordinates column from data.gov.in
    coords_combined = str(raw.get("Location_Coordinates") or "").strip()
    if (lat_val in (None, "") or lng_val in (None, "")) and "," in coords_combined:
        parts = [p.strip() for p in coords_combined.split(",")]
        if len(parts) == 2:
            lat_val, lng_val = parts[0], parts[1]

    lat_f: Optional[float] = None
    lng_f: Optional[float] = None
    if lat_val not in (None, "", "NA", "Not available") or lng_val not in (None, "", "NA", "Not available"):
        try:
            lat_f = float(lat_val)
            lng_f = float(lng_val)
        except (TypeError, ValueError):
            return None, "Invalid non-numeric latitude/longitude coordinates."
        if not (6.0 <= lat_f <= 38.0 and 68.0 <= lng_f <= 98.0):
            return None, f"Coordinates ({lat_f}, {lng_f}) fall outside Indian geographic bounds."

    if not address and not pincode and (lat_f is None or lng_f is None):
        return None, "Provide at least an address, PIN code, or valid coordinates."

    # District LGD matching if known
    district_code = ""
    for dc, dn in state_meta["districts"]:
        if normalize_hospital_name(dn) == normalize_hospital_name(district):
            district = dn
            district_code = dc
            break

    raw_specs = raw.get("registered_specialties") or raw.get("Specialties") or raw.get("specialties") or []
    if isinstance(raw_specs, str):
        specs = [s.strip() for s in re.split(r"[,;|]", raw_specs) if s.strip()]
    elif isinstance(raw_specs, list):
        specs = [str(s).strip() for s in raw_specs if str(s).strip()]
    else:
        specs = []

    raw_diags = raw.get("diagnostic_services") or raw.get("Diagnostics") or []
    if isinstance(raw_diags, str):
        diags = [s.strip() for s in re.split(r"[,;|]", raw_diags) if s.strip()]
    elif isinstance(raw_diags, list):
        diags = [str(s).strip() for s in raw_diags if str(s).strip()]
    else:
        diags = []

    return {
        "name": name,
        "state": state_meta["state_name"],
        "state_lgd_code": state_meta["state_lgd_code"],
        "district": district or "Not available",
        "district_lgd_code": district_code,
        "city": city or "Not available",
        "address": address,
        "pincode": pincode,
        "latitude": lat_f,
        "longitude": lng_f,
        "phone": phone,
        "email": email,
        "website": website,
        "hfr_facility_id": hfr_id,
        "source_record_id": source_record_id,
        "google_place_id": place_id,
        "facility_type": category,
        "ownership_type": ownership,
        "registered_specialties": specs,
        "diagnostic_services": diags,
        "source_url": source_url,
    }, None


def _redact_source_payload(value: Any) -> Any:
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if any(secret in str(key).lower() for secret in ("secret", "password", "token", "api-key", "apikey")):
                redacted[str(key)] = "[REDACTED]"
            else:
                redacted[str(key)] = _redact_source_payload(item)
        return redacted
    if isinstance(value, list):
        return [_redact_source_payload(item) for item in value]
    return value


def process_hospital_import(
    db: Session,
    *,
    admin_user_id: str,
    source_name: str,
    file_format: str,
    raw_content: Optional[str] = None,
    records: Optional[List[Dict[str, Any]]] = None,
    state_filter: str = "",
    dry_run: bool = True,
    raw_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    parsed_rows, parse_err = parse_import_payload(file_format=file_format, raw_content=raw_content, records=records, raw_bytes=raw_bytes)
    if parse_err:
        return {"error": parse_err, "valid": False}

    src = normalize_source_key(source_name or "ogd_directory")
    hospital_sources = {
        "abdm_hfr",
        "ogd_directory",
        "state_health_directory",
        "nha_pmjay",
        "nabh_accreditation",
        "official_website",
        "hospital_submitted",
        "openstreetmap",
    }
    if src not in hospital_sources:
        return {
            "error": "Unsupported or simulated source. Select an authorized source from the source catalog.",
            "valid": False,
        }
    is_mock_source = False
    if not dry_run:
        _ensure_import_source(db, src)
    if src in {"ogd_directory", "openstreetmap", "nabh_accreditation", "nha_pmjay", "state_health_directory", "abdm_hfr"}:
        assigned_status = "Source listed"
    else:
        assigned_status = "Pending verification"

    now = datetime.now(timezone.utc)
    preview_items: List[Dict[str, Any]] = []
    rejected_rows: List[Dict[str, Any]] = []
    imported_count = 0
    updated_count = 0
    duplicate_count = 0

    for idx, raw in enumerate(parsed_rows, start=1):
        cleaned, err = _validate_and_clean_row(raw, state_filter=state_filter)
        if err or not cleaned:
            rejected_rows.append({"row_number": idx, "name": raw.get("name") or raw.get("Hospital_Name") or "(unnamed)", "reason": err or "Validation failed"})
            continue

        external_record_id, record_identifier_type = _source_record_identity(raw, cleaned, src)
        prior_source_record = (
            db.query(HospitalSourceRecord)
            .filter(
                HospitalSourceRecord.source_key == src,
                HospitalSourceRecord.external_record_id == external_record_id,
            )
            .first()
        )

        dedupe_row = dict(cleaned)
        dedupe_row["hfr_facility_id"] = None
        dedupe_row["google_place_id"] = None
        dup_check = find_duplicate_hospital(db, dedupe_row)
        if prior_source_record and prior_source_record.hospital_id:
            previous_hospital = db.get(Hospital, prior_source_record.hospital_id)
            if previous_hospital:
                dup_check = {
                    "matched": previous_hospital,
                    "reason": "Matched previously imported source record",
                    "auto_merge": True,
                    "name_only_warning": False,
                }
        action = "insert"
        matched: Optional[Hospital] = dup_check.get("matched")
        duplicate_warning = None

        if matched is not None:
            duplicate_count += 1
            if matched.is_verified or matched.nationwide_status in {"Hospital verified", "ABDM registered"}:
                action = "update_preserve_verified"
                duplicate_warning = f"{dup_check['reason']} — preserved existing verified fields"
            else:
                action = "update_source_listed"
                duplicate_warning = dup_check["reason"]
        elif dup_check.get("name_only_warning"):
            duplicate_count += 1
            duplicate_warning = dup_check["reason"]

        preview_items.append(
            {
                "row_number": idx,
                "action": action,
                "assigned_status": assigned_status,
                "duplicate_warning": duplicate_warning,
                "source_record_identifier_type": record_identifier_type,
                "cleaned": cleaned,
            }
        )

        if dry_run:
            continue

        if matched is not None:
            # Update non-verified fields only; NEVER delete or overwrite verified hospital claims
            is_protected = bool(matched.is_verified or matched.nationwide_status in {"Hospital verified", "ABDM registered"})
            if not is_protected:
                if cleaned["address"] and not matched.address:
                    matched.address = cleaned["address"]
                if cleaned["phone"] and not matched.phone:
                    matched.phone = cleaned["phone"]
                if cleaned["website"] and not matched.website:
                    matched.website = cleaned["website"]
                if cleaned["latitude"] is not None and matched.latitude is None:
                    matched.latitude = cleaned["latitude"]
                    matched.longitude = cleaned["longitude"]
                if not matched.state_lgd_code:
                    matched.state_lgd_code = cleaned["state_lgd_code"]
                if cleaned["district_lgd_code"] and not matched.district_lgd_code:
                    matched.district_lgd_code = cleaned["district_lgd_code"]
            if cleaned["registered_specialties"] and not is_protected:
                existing_specs = list(matched.registered_specialties or [])
                merged_specs = list(dict.fromkeys(existing_specs + cleaned["registered_specialties"]))
                matched.registered_specialties = merged_specs
            fs = dict(matched.field_sources or {})
            fs["directory_import"] = {"source": src, "updated_at": now.isoformat(), "preserved_verified": is_protected}
            matched.field_sources = fs
            matched.last_sync_at = now
            source_record = prior_source_record or HospitalSourceRecord(
                id=f"hsr-{uuid.uuid4().hex[:12]}",
                source_key=src,
                external_record_id=external_record_id,
            )
            source_record.hospital_id = matched.id
            source_record.raw_payload = _redact_source_payload(raw)
            source_record.normalized_payload = {
                "name": normalize_hospital_name(cleaned["name"]),
                "address": normalize_address(cleaned["address"]),
                "source_record_id": external_record_id,
                "claimed_hfr_facility_id": cleaned["hfr_facility_id"],
            }
            source_record.match_confidence = 0.95
            source_record.match_reason = dup_check.get("reason") or "matched_update"
            source_record.import_status = "matched_update"
            source_record.is_mock_data = is_mock_source
            source_record.verification_status = "unverified"
            source_record.source_url = cleaned["source_url"]
            source_record.record_identifier_type = record_identifier_type
            source_record.fetched_at = now
            source_record.imported_at = now
            db.add(source_record)
            updated_count += 1
        else:
            new_id = f"hosp-ind-{uuid.uuid4().hex[:10]}"
            hosp = Hospital(
                id=new_id,
                hfr_facility_id=None,
                google_place_id=None,
                name=cleaned["name"],
                facility_type=cleaned["facility_type"],
                ownership_type=cleaned["ownership_type"],
                address=cleaned["address"],
                state=cleaned["state"],
                state_lgd_code=cleaned["state_lgd_code"],
                district=cleaned["district"],
                district_lgd_code=cleaned["district_lgd_code"],
                city=cleaned["city"],
                pincode=cleaned["pincode"],
                latitude=cleaned["latitude"],
                longitude=cleaned["longitude"],
                phone=cleaned["phone"],
                email=cleaned["email"],
                website=cleaned["website"],
                registered_specialties=cleaned["registered_specialties"],
                diagnostic_services=cleaned["diagnostic_services"],
                verification_status="source_listed" if assigned_status == "Source listed" else "pending_review",
                nationwide_status=assigned_status,
                is_verified=False,
                source_type=src,
                is_mock_data=is_mock_source,
                data_origin_tier="public_directory" if assigned_status == "Source listed" else "hospital_submitted",
                field_sources={"import_source": {"source": src, "imported_at": now.isoformat()}},
                last_sync_at=now,
            )
            db.add(hosp)
            db.flush()
            db.add(
                HospitalSourceRecord(
                    id=f"hsr-{uuid.uuid4().hex[:12]}",
                    hospital_id=new_id,
                    source_key=src,
                    external_record_id=external_record_id,
                    raw_payload=_redact_source_payload(raw),
                    normalized_payload={
                        "name": normalize_hospital_name(cleaned["name"]),
                        "address": normalize_address(cleaned["address"]),
                        "source_record_id": external_record_id,
                        "claimed_hfr_facility_id": cleaned["hfr_facility_id"],
                    },
                    match_confidence=1.0,
                    match_reason="new_dataset_import",
                    import_status="imported",
                    is_mock_data=is_mock_source,
                    verification_status="unverified",
                    source_url=cleaned["source_url"],
                    record_identifier_type=record_identifier_type,
                    fetched_at=now,
                    imported_at=now,
                )
            )
            if cleaned["hfr_facility_id"]:
                db.add(
                    HospitalFacilityIdentifier(
                        id=f"fid-{uuid.uuid4().hex[:10]}",
                        hospital_id=new_id,
                        identifier_type="ABDM_HFR_CLAIM",
                        identifier_value=cleaned["hfr_facility_id"],
                        issuing_authority="Source-listed claim; not confirmed by ABDM HFR",
                        is_primary=False,
                        verified_status="pending_verification",
                    )
                )
            db.add(
                HospitalVerification(
                    id=f"ver-{uuid.uuid4().hex[:10]}",
                    hospital_id=new_id,
                    hfr_facility_id=None,
                    verification_status=assigned_status,
                    abdm_registry_match=False,
                    review_notes=f"Imported via {src}; source listing is not independent verification.",
                    reviewed_by_user_id=None,
                    verified_at=None,
                )
            )
            imported_count += 1

    batch_id = None
    if not dry_run:
        batch_id = f"imp-{uuid.uuid4().hex[:10]}"
        db.add(
            HospitalImportBatch(
                id=batch_id,
                admin_user_id=admin_user_id,
                source_name=src,
                file_format=file_format.lower(),
                state_filter=state_filter,
                total_rows=len(parsed_rows),
                imported_count=imported_count,
                updated_count=updated_count,
                duplicate_count=duplicate_count,
                rejected_count=len(rejected_rows),
                rejected_rows=rejected_rows,
                status="completed" if (imported_count + updated_count) > 0 else "completed_with_rejections",
            )
        )

    return {
        "valid": True,
        "dry_run": dry_run,
        "batch_id": batch_id,
        "source_name": src,
        "assigned_status": assigned_status,
        "total_rows": len(parsed_rows),
        "ready_count": len(preview_items),
        "imported_count": imported_count if not dry_run else len([p for p in preview_items if p["action"] == "insert"]),
        "updated_count": updated_count if not dry_run else len([p for p in preview_items if p["action"] != "insert"]),
        "duplicate_count": duplicate_count,
        "rejected_count": len(rejected_rows),
        "rejected_rows": rejected_rows,
        "authorized_sources_only": True,
        "verification_notice": "Imported directory records are source-listed or pending; import does not verify a hospital or an ABDM HFR identity.",
        "preview": preview_items[:50],
    }


def _validate_staff_row(raw: Dict[str, Any], default_hospital_id: str = "") -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    hospital_id = str(raw.get("hospital_id") or default_hospital_id).strip()
    full_name = str(raw.get("full_name") or raw.get("name") or "").strip()
    designation = str(raw.get("designation") or raw.get("title") or "").strip()
    source_record_id = str(
        raw.get("source_record_id")
        or raw.get("external_record_id")
        or raw.get("record_id")
        or raw.get("professional_registration_number")
        or ""
    ).strip()
    source_url_raw = raw.get("source_url") or raw.get("profile_url") or ""
    source_url = sanitize_source_url(source_url_raw)
    if not hospital_id:
        return None, "A SMARTCARE hospital_id is required; staff are not linked by name-only matching."
    if len(full_name) < 2:
        return None, "A sourced full_name is required."
    if not designation:
        return None, "A sourced designation is required."
    if not source_record_id or len(source_record_id) > 180:
        return None, "A source_record_id or source-provided professional registration number is required."
    if not source_url:
        return None, "A record-level HTTPS source_url is required for staff provenance."

    experience_raw = raw.get("experience_years")
    experience_years = None
    if experience_raw not in (None, ""):
        try:
            experience_years = int(experience_raw)
        except (TypeError, ValueError):
            return None, "experience_years must be a non-negative integer."
        if experience_years < 0:
            return None, "experience_years must be a non-negative integer."

    profile_status = str(raw.get("public_profile_status") or "unknown").strip().lower()
    if profile_status not in {"public", "not_public", "unknown"}:
        return None, "public_profile_status must be public, not_public, or unknown."
    staff_type = str(raw.get("staff_type") or "staff").strip().lower()
    if staff_type not in {"doctor", "physician", "staff"}:
        return None, "staff_type must be doctor, physician, or staff."

    registration_number = str(
        raw.get("professional_registration_number") or raw.get("registration_number") or ""
    ).strip()
    credential_required = staff_type in {"doctor", "physician"} or bool(registration_number)
    return {
        "hospital_id": hospital_id,
        "full_name": full_name,
        "designation": designation,
        "department": str(raw.get("department") or raw.get("specialty") or "").strip(),
        "qualification": str(raw.get("qualification") or "").strip(),
        "experience_years": experience_years,
        "professional_registration_number": registration_number,
        "source_record_id": source_record_id,
        "source_url": source_url,
        "staff_type": "doctor" if staff_type in {"doctor", "physician"} else "staff",
        "professional_credential_status": "pending" if credential_required else "not_applicable",
        "public_profile_status": profile_status,
    }, None


def process_staff_import(
    db: Session,
    *,
    admin_user_id: str,
    source_name: str,
    file_format: str,
    raw_content: Optional[str] = None,
    records: Optional[List[Dict[str, Any]]] = None,
    hospital_id: str = "",
    dry_run: bool = True,
) -> Dict[str, Any]:
    parsed_rows, parse_err = parse_import_payload(file_format=file_format, raw_content=raw_content, records=records)
    if parse_err:
        return {"error": parse_err, "valid": False}

    source_key = normalize_source_key(source_name)
    allowed_sources = {"nmc_registry", "state_medical_council", "official_website", "hospital_submitted", "state_health_directory"}
    if source_key not in allowed_sources:
        return {
            "error": "Unsupported staff source. Use an official medical council/NMC register, official hospital source, or authorized submission.",
            "valid": False,
        }
    if not dry_run:
        _ensure_import_source(db, source_key)

    now = datetime.now(timezone.utc)
    preview: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    imported_count = 0
    updated_count = 0
    duplicate_count = 0

    for row_number, raw in enumerate(parsed_rows, start=1):
        cleaned, error = _validate_staff_row(raw, hospital_id)
        hospital = db.get(Hospital, cleaned["hospital_id"]) if cleaned else None
        if not error and (hospital is None or hospital.is_mock_data):
            error = "Staff can only be linked to an existing genuine (non-simulated) SMARTCARE hospital."
        if error or not cleaned:
            rejected.append({"row_number": row_number, "reason": error or "Staff row validation failed."})
            continue

        model = Doctor if cleaned["staff_type"] == "doctor" else HospitalStaff
        prior = (
            db.query(model)
            .filter(
                model.hospital_id == cleaned["hospital_id"],
                model.source_key == source_key,
                model.source_record_id == cleaned["source_record_id"],
            )
            .first()
        ) if not dry_run else None
        action = "update_source_record" if prior else "insert"
        if prior:
            duplicate_count += 1
        preview.append(
            {
                "row_number": row_number,
                "action": action,
                "staff_type": cleaned["staff_type"],
                "full_name": cleaned["full_name"],
                "hospital_id": cleaned["hospital_id"],
                "professional_credential_status": cleaned["professional_credential_status"],
                "affiliation_verification_status": "pending",
                "public_profile_status": cleaned["public_profile_status"],
            }
        )
        if dry_run:
            continue

        if prior:
            item = prior
            updated_count += 1
        elif model is Doctor:
            item = Doctor(
                id=f"doc-{uuid.uuid4().hex[:12]}",
                hospital_id=cleaned["hospital_id"],
                full_name=cleaned["full_name"],
                medical_registration_number=cleaned["professional_registration_number"],
                qualification=cleaned["qualification"],
                specialty=cleaned["department"],
                experience_years=cleaned["experience_years"] or 0,
                source_key=source_key,
                source_record_id=cleaned["source_record_id"],
                source_url=cleaned["source_url"],
                staff_verification_status="pending",
                professional_credential_status=cleaned["professional_credential_status"],
                affiliation_verification_status="pending",
                public_profile_status=cleaned["public_profile_status"],
            )
            db.add(item)
            imported_count += 1
        else:
            item = HospitalStaff(
                id=f"staff-{uuid.uuid4().hex[:12]}",
                hospital_id=cleaned["hospital_id"],
                source_key=source_key,
                source_record_id=cleaned["source_record_id"],
                source_url=cleaned["source_url"],
                full_name=cleaned["full_name"],
                designation=cleaned["designation"],
                department=cleaned["department"],
                qualification=cleaned["qualification"],
                experience_years=cleaned["experience_years"],
                professional_registration_number=cleaned["professional_registration_number"],
                staff_verification_status="pending",
                professional_credential_status=cleaned["professional_credential_status"],
                affiliation_verification_status="pending",
                public_profile_status=cleaned["public_profile_status"],
            )
            db.add(item)
            imported_count += 1

        if isinstance(item, Doctor):
            item.full_name = item.full_name or cleaned["full_name"]
            item.medical_registration_number = item.medical_registration_number or cleaned["professional_registration_number"]
            item.qualification = item.qualification or cleaned["qualification"]
            item.specialty = item.specialty or cleaned["department"]
            if item.experience_years == 0 and cleaned["experience_years"] is not None:
                item.experience_years = cleaned["experience_years"]
            if item.professional_credential_status == "not_applicable":
                item.professional_credential_status = cleaned["professional_credential_status"]
            if item.public_profile_status == "unknown":
                item.public_profile_status = cleaned["public_profile_status"]
            item.source_url = item.source_url or cleaned["source_url"]
            if item.source_key is None:
                item.source_key = source_key
                item.source_record_id = cleaned["source_record_id"]
        else:
            item.full_name = item.full_name or cleaned["full_name"]
            item.designation = item.designation or cleaned["designation"]
            item.department = item.department or cleaned["department"]
            item.qualification = item.qualification or cleaned["qualification"]
            if item.experience_years is None:
                item.experience_years = cleaned["experience_years"]
            item.professional_registration_number = (
                item.professional_registration_number or cleaned["professional_registration_number"]
            )
            if item.professional_credential_status == "not_applicable":
                item.professional_credential_status = cleaned["professional_credential_status"]
            if item.public_profile_status == "unknown":
                item.public_profile_status = cleaned["public_profile_status"]
            item.source_url = item.source_url or cleaned["source_url"]
        item.affiliation_verification_status = item.affiliation_verification_status or "pending"

    batch_id = None
    if not dry_run:
        batch_id = f"staff-imp-{uuid.uuid4().hex[:10]}"
        db.add(
            HospitalImportBatch(
                id=batch_id,
                admin_user_id=admin_user_id,
                source_name=f"staff:{source_key}",
                file_format=file_format.lower(),
                state_filter="",
                total_rows=len(parsed_rows),
                imported_count=imported_count,
                updated_count=updated_count,
                duplicate_count=duplicate_count,
                rejected_count=len(rejected),
                rejected_rows=rejected,
                status="completed" if not rejected else "completed_with_rejections",
            )
        )

    return {
        "valid": True,
        "dry_run": dry_run,
        "batch_id": batch_id,
        "source_name": source_key,
        "total_rows": len(parsed_rows),
        "imported_count": imported_count if not dry_run else sum(1 for row in preview if row["action"] == "insert"),
        "updated_count": updated_count if not dry_run else sum(1 for row in preview if row["action"] != "insert"),
        "duplicate_count": duplicate_count,
        "rejected_count": len(rejected),
        "rejected_rows": rejected,
        "preview": preview[:50],
        "verification_notice": "Imported staff remain pending. Professional credentials and hospital affiliation require separate evidence-backed review.",
        "privacy_notice": "Staff contact details are not imported or returned by the public directory.",
    }


def get_hospital_data_summary(db: Session) -> Dict[str, Any]:
    genuine_query = db.query(Hospital).filter(Hospital.is_mock_data.is_(False))
    genuine_hospitals = genuine_query.all()
    sourced_hospital_ids = {
        record.hospital_id
        for record in db.query(HospitalSourceRecord).filter(
            HospitalSourceRecord.is_mock_data.is_(False),
            HospitalSourceRecord.hospital_id.is_not(None),
            HospitalSourceRecord.external_record_id != "",
            HospitalSourceRecord.source_url != "",
        ).all()
    }
    sourced_hospital_ids.update(
        hospital.id for hospital in genuine_hospitals if hospital.source_type == "abdm_hfr_live"
    )
    verified_hospitals = sum(
        1 for hospital in genuine_hospitals
        if hospital.is_verified and hospital.verification_evidence_reference
    )
    pending_hospitals = sum(
        1 for hospital in genuine_hospitals
        if not (hospital.is_verified and hospital.verification_evidence_reference)
        and hospital.nationwide_status != "Source listed"
    )
    source_listed_hospitals = sum(
        1 for hospital in genuine_hospitals
        if not (hospital.is_verified and hospital.verification_evidence_reference)
        and hospital.nationwide_status == "Source listed"
    )
    genuine_hospital_ids = {hospital.id for hospital in genuine_hospitals}
    sourced_doctors = [
        doctor for doctor in db.query(Doctor).filter(
            Doctor.source_key.is_not(None),
            Doctor.source_record_id.is_not(None),
            Doctor.source_url != "",
        ).all()
        if doctor.hospital_id in genuine_hospital_ids
    ]
    sourced_staff = [
        staff for staff in db.query(HospitalStaff).all()
        if staff.hospital_id in genuine_hospital_ids and staff.source_record_id and staff.source_url
    ]
    all_batches = db.query(HospitalImportBatch).order_by(HospitalImportBatch.created_at.desc()).all()
    imported_batches = all_batches[:25]
    staff_counts: Dict[str, int] = {}
    for doctor in sourced_doctors:
        if doctor.hospital_id in genuine_hospital_ids:
            staff_counts[doctor.hospital_id] = staff_counts.get(doctor.hospital_id, 0) + 1
    for staff in sourced_staff:
        if staff.hospital_id in genuine_hospital_ids:
            staff_counts[staff.hospital_id] = staff_counts.get(staff.hospital_id, 0) + 1

    return {
        "metrics": {
            "total_hospitals": len(genuine_hospitals),
            "source_backed_hospitals": len(sourced_hospital_ids),
            "hospitals_without_record_source": len(genuine_hospitals) - len(sourced_hospital_ids),
            "verified_hospitals": verified_hospitals,
            "unverified_hospitals": sum(
                1 for hospital in genuine_hospitals
                if not (hospital.is_verified and hospital.verification_evidence_reference)
            ),
            "source_listed_hospitals": source_listed_hospitals,
            "pending_verification": pending_hospitals,
            "simulated_hospitals_preserved": db.query(Hospital).filter(Hospital.is_mock_data.is_(True)).count(),
            "total_sourced_staff": len(sourced_doctors) + len(sourced_staff),
            "verified_professional_credentials": sum(
                1
                for entity_type, people in (("doctor", sourced_doctors), ("staff", sourced_staff))
                for person in people
                if person.professional_credential_status == "verified"
                and db.query(VerificationHistory.id).filter(
                    VerificationHistory.entity_type == entity_type,
                    VerificationHistory.entity_id == person.id,
                    VerificationHistory.verification_aspect == "professional_credential",
                    VerificationHistory.new_status == "verified",
                    VerificationHistory.evidence_reference.is_not(None),
                ).first()
            ),
            "verified_hospital_affiliations": sum(
                1
                for entity_type, people in (("doctor", sourced_doctors), ("staff", sourced_staff))
                for person in people
                if person.affiliation_verification_status == "verified"
                and db.query(VerificationHistory.id).filter(
                    VerificationHistory.entity_type == entity_type,
                    VerificationHistory.entity_id == person.id,
                    VerificationHistory.verification_aspect == "affiliation",
                    VerificationHistory.new_status == "verified",
                    VerificationHistory.evidence_reference.is_not(None),
                ).first()
            ),
            "hospitals_below_50_sourced_staff": sum(1 for hospital in genuine_hospitals if staff_counts.get(hospital.id, 0) < 50),
            "failed_import_batches": sum(1 for batch in all_batches if batch.status in {"failed", "error"}),
            "rejected_import_rows": sum(batch.rejected_count or 0 for batch in all_batches),
        },
        "sources": [
            {
                "source_key": key,
                **policy,
                "last_import_at": next(
                    (batch.created_at.isoformat() for batch in imported_batches if batch.source_name in {key, f"staff:{key}"} and batch.created_at),
                    None,
                ),
            }
            for key, policy in SOURCE_CATALOG.items()
        ],
        "import_history": [
            {
                "id": batch.id,
                "source_name": batch.source_name,
                "file_format": batch.file_format,
                "total_rows": batch.total_rows,
                "imported_count": batch.imported_count,
                "updated_count": batch.updated_count,
                "duplicate_count": batch.duplicate_count,
                "rejected_count": batch.rejected_count,
                "status": batch.status,
                "created_at": batch.created_at.isoformat() if batch.created_at else None,
            }
            for batch in imported_batches
        ],
        "target_policy": "50 sourced staff per hospital is a reporting goal only; missing staff records are never generated.",
        "import_count_notice": "Counts exclude simulated facilities and reflect only records currently present in the SMARTCARE relational database.",
    }


def get_nationwide_coverage(db: Session) -> Dict[str, Any]:
    """Honest state-by-state coverage breakdown across all 28 States + 8 UTs."""
    hospitals = db.query(Hospital).all()
    batches = db.query(HospitalImportBatch).order_by(HospitalImportBatch.created_at.desc()).all()

    by_state: Dict[str, Dict[str, Any]] = {}
    for st in INDIA_STATES_AND_UTS:
        by_state[st["state_name"]] = {
            "state_name": st["state_name"],
            "state_lgd_code": st["state_lgd_code"],
            "is_union_territory": st["is_union_territory"],
            "districts_count": len(st["districts"]),
            "collected_count": 0,
            "abdm_registered_count": 0,
            "hospital_verified_count": 0,
            "source_listed_count": 0,
            "pending_count": 0,
            "mock_count": 0,
            "duplicates_detected": 0,
            "last_import_at": None,
            "sources": set(),
        }

    source_breakdown: Dict[str, int] = {}
    for h in hospitals:
        st_name = h.state
        if st_name not in by_state:
            st_meta = resolve_state_entry(st_name)
            st_name = st_meta["state_name"] if st_meta else st_name
        bucket = by_state.get(st_name)
        if not bucket:
            continue
        bucket["collected_count"] += 1
        status = h.nationwide_status or ("MOCK" if h.is_mock_data else "Pending verification")
        if status in {"Hospital verified", "ABDM registered"} and not (
            h.is_verified and h.verification_evidence_reference
        ):
            status = "Pending verification"
        if status == "ABDM registered":
            bucket["abdm_registered_count"] += 1
        elif status == "Hospital verified":
            bucket["hospital_verified_count"] += 1
        elif status == "Source listed":
            bucket["source_listed_count"] += 1
        elif status == "MOCK":
            bucket["mock_count"] += 1
        else:
            bucket["pending_count"] += 1
        src = h.source_type or "unknown"
        bucket["sources"].add(src)
        source_breakdown[src] = source_breakdown.get(src, 0) + 1

    for b in batches:
        if b.state_filter:
            st_meta = resolve_state_entry(b.state_filter)
            if st_meta and st_meta["state_name"] in by_state:
                entry = by_state[st_meta["state_name"]]
                entry["duplicates_detected"] += b.duplicate_count or 0
                if not entry["last_import_at"] and b.created_at:
                    entry["last_import_at"] = b.created_at.isoformat()

    rows = []
    states_with_records = 0
    for st in INDIA_STATES_AND_UTS:
        item = by_state[st["state_name"]]
        item["sources"] = sorted(item["sources"])
        if item["collected_count"] > 0:
            states_with_records += 1
        rows.append(item)

    return {
        "total_states": sum(1 for s in INDIA_STATES_AND_UTS if not s["is_union_territory"]),
        "total_union_territories": sum(1 for s in INDIA_STATES_AND_UTS if s["is_union_territory"]),
        "states_with_records": states_with_records,
        "total_records": len(hospitals),
        "real_non_mock_records": sum(1 for h in hospitals if not h.is_mock_data),
        "mock_records": sum(1 for h in hospitals if h.is_mock_data),
        "source_breakdown": source_breakdown,
        "last_successful_import": batches[0].created_at.isoformat() if batches and batches[0].created_at else None,
        "honesty_notice": (
            "These numbers count only the hospitals that are in SMARTCARE today. "
            "They do not show how many hospitals India has, and demo records are counted separately."
        ),
        "states": rows,
    }


def get_outdated_hospitals(db: Session, older_than_days: int = 90) -> List[Dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    rows = (
        db.query(Hospital)
        .filter(Hospital.is_mock_data == False)  # noqa: E712
        .all()
    )
    out = []
    for h in rows:
        has_evidence = bool(h.is_verified and h.verification_evidence_reference)
        effective_status = h.nationwide_status or "Pending verification"
        if effective_status in {"Hospital verified", "ABDM registered"} and not has_evidence:
            effective_status = "Pending verification"
        ref_dt = (h.last_verified_at if has_evidence else None) or h.last_sync_at or h.updated_at
        if ref_dt and ref_dt.tzinfo is None:
            ref_dt = ref_dt.replace(tzinfo=timezone.utc)
        is_old = ref_dt is None or ref_dt < cutoff
        if is_old or effective_status in {"Source listed", "Pending verification"}:
            out.append(
                {
                    # "listed": fresh entry from a public source. It can be verified, but nothing is overdue.
                    "reason": "old" if is_old else "listed" if effective_status == "Source listed" else "pending",
                    "id": h.id,
                    "name": h.name,
                    "state": h.state,
                    "district": na_or(h.district),
                    "source_type": h.source_type,
                    "nationwide_status": effective_status,
                    "last_verified_at": h.last_verified_at.isoformat() if has_evidence and h.last_verified_at else NOT_AVAILABLE,
                    "last_sync_at": h.last_sync_at.isoformat() if h.last_sync_at else NOT_AVAILABLE,
                }
            )
    return out
