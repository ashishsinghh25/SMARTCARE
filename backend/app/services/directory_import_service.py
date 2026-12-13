"""Import of the cross-checked healthcare directory (backend/data/directory/*.json) into `hospitals`.

Why a separate importer: the CSV/JSON importer in nationwide_import_service merges two rows that are
within 120 m of each other, whatever their names, which would fold a pharmacy into the hospital next
door. Here a place is matched only by its directory id, by a source record we already hold, or by the
same name and kind of facility within 400 m.

Safety rules:
- add-only: nothing is deleted, and simulated demo rows are never touched or matched;
- re-running is safe: a second run adds nothing;
- a field is refreshed only while it still holds the value the directory put there, so anything a
  hospital or an administrator edited later is kept;
- nothing is marked verified, and what no source states stays empty.
"""
from __future__ import annotations

import json
import math
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.db.india_locations_data import resolve_state_entry
from app.db.models import (
    AmbulanceProvider,
    Hospital,
    HospitalEmergencyService,
    HospitalImportBatch,
    HospitalLocation,
    HospitalSourceRecord,
    HospitalSpecialty,
)
from app.services.facility_directory import DIRECTORY_SOURCE_TYPE, base_category
from app.services.nationwide_import_service import SOURCE_CATALOG, _ensure_import_source

DEFAULT_DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "directory" / "sapthagiri_10km.json"
FACILITY_TYPES = {"Hospital", "Nursing Home", "Government Health Centre", "Clinic", "Dental Clinic", "Diagnostic Centre", "Pharmacy"}
OPERATOR_TYPES = {"government_ems", "hospital_group_ems", "private_ems", "hospital_ambulance_service"}
OPERATOR_LISTING = "directory_listing"
SAME_PLACE_KM = 0.4
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
PHONE_PATTERN = re.compile(r"^(\+91 [0-9 ]{10,13}|1[0-9]{3} [0-9 ]{6,9}|1[01][0-9])$")
GENERIC_WORDS = {
    "hospital", "hospitals", "multi", "multispeciality", "multispecialty", "speciality", "specialty", "super", "superspeciality",
    "centre", "center", "clinic", "clinics", "medical", "health", "care", "healthcare", "nursing", "home", "maternity", "and", "the",
    "dr", "pvt", "ltd", "private", "limited", "bengaluru", "bangalore", "a", "of", "unit",
}
# Column -> key in the data file. These are refreshed only while nobody changed them.
REFRESHABLE = {
    "name": "name", "facility_type": "facility_type", "ownership_type": "ownership_type", "address": "address",
    "pincode": "pincode", "latitude": "latitude", "longitude": "longitude", "phone": "phone", "website": "website",
}


class DirectoryDataError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__(f"{len(problems)} problem(s) in the directory file: " + "; ".join(problems[:10]))
        self.problems = problems


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def _is_web_address(value: Any) -> bool:
    parsed = urlparse(str(value or ""))
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def core_name(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower().split(",")[0].replace("'", "")).split()
    return "".join(w for w in words if w not in GENERIC_WORDS)


def validate_directory(data: dict[str, Any]) -> list[str]:
    """Every reason why this file must not be imported (empty list = fine)."""
    problems: list[str] = []
    centre, radius = data.get("centre") or {}, data.get("radius_km")
    if not isinstance(centre.get("latitude"), (int, float)) or not isinstance(centre.get("longitude"), (int, float)) or not isinstance(radius, (int, float)):
        return ["The file has no usable centre and radius"]
    seen_ids: set[str] = set()
    seen_records: set[tuple[str, str]] = set()
    for f in data.get("facilities") or []:
        fid = str(f.get("id") or "?")
        where = f"{fid}:"
        if not ID_PATTERN.match(fid) or fid in seen_ids:
            problems.append(f"{where} id is missing, badly formed or repeated")
        seen_ids.add(fid)
        if not str(f.get("name") or "").strip():
            problems.append(f"{where} no name")
        if f.get("facility_type") not in FACILITY_TYPES:
            problems.append(f"{where} unknown facility type {f.get('facility_type')!r}")
        if not resolve_state_entry(f.get("state") or ""):
            problems.append(f"{where} unknown state")
        lat, lng = f.get("latitude"), f.get("longitude")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            problems.append(f"{where} no coordinates")
        elif distance_km(centre["latitude"], centre["longitude"], lat, lng) > radius + 0.01:
            problems.append(f"{where} lies outside the {radius} km circle")
        if not f.get("position_source"):
            problems.append(f"{where} the source of its position is not recorded")
        for key in ("phone", "emergency_phone", "ambulance_phone"):
            if f.get(key) is not None and not PHONE_PATTERN.match(str(f[key])):
                problems.append(f"{where} {key} is not a usable phone number")
        if f.get("website") is not None and not _is_web_address(f["website"]):
            problems.append(f"{where} website is not a web address")
        if f.get("pincode") is not None and not re.match(r"^[1-9][0-9]{5}$", str(f["pincode"])):
            problems.append(f"{where} PIN code is not valid")
        if f.get("emergency_24x7") and not _is_web_address(f.get("emergency_source")):
            problems.append(f"{where} claims 24x7 emergency without a source page")
        if int(f.get("separate_sources") or 0) < 2:
            problems.append(f"{where} is confirmed by fewer than two sources")
        if not f.get("sources"):
            problems.append(f"{where} no source records")
        for s in f.get("sources") or []:
            identity = (str(s.get("source")), str(s.get("record_id") or ""))
            if identity[0] not in SOURCE_CATALOG or not identity[1] or len(identity[1]) > 180:
                problems.append(f"{where} source record {identity} is not usable")
            elif identity in seen_records:
                problems.append(f"{where} source record {identity} is used for two places")
            seen_records.add(identity)
            if not _is_web_address(s.get("url")) or not s.get("checked_at"):
                problems.append(f"{where} a source has no address or no checked date")
    for o in data.get("ambulance_operators") or []:
        where = f"{o.get('id')}:"
        if not ID_PATTERN.match(str(o.get("id") or "")) or o.get("id") in seen_ids:
            problems.append(f"{where} id is missing, badly formed or repeated")
        seen_ids.add(o.get("id"))
        if not o.get("name") or o.get("provider_type") not in OPERATOR_TYPES:
            problems.append(f"{where} no name or unknown operator type")
        if not _is_web_address(o.get("source_url")) or not o.get("evidence") or not o.get("checked_at"):
            problems.append(f"{where} an operator needs a source page, what it says and the checked date")
        if o.get("phone") is not None and not PHONE_PATTERN.match(str(o["phone"])):
            problems.append(f"{where} phone is not a usable phone number")
        if o.get("hospital_id") is not None and o["hospital_id"] not in seen_ids:
            problems.append(f"{where} is linked to a hospital that is not in the file")
        if o.get("vehicle_registrations") or o.get("live_gps"):
            problems.append(f"{where} vehicle registrations and GPS positions must not come from a file")
    return problems


def load_directory(path: Path | str = DEFAULT_DATA_FILE) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DirectoryDataError([f"Could not read {path}: {exc}"]) from exc
    problems = validate_directory(data)
    if problems:
        raise DirectoryDataError(problems)
    return data


@lru_cache(maxsize=1)
def directory_metadata() -> dict[str, Any]:
    """Centre, date and attribution of the bundled directory file (shown on the search page)."""
    data = json.loads(DEFAULT_DATA_FILE.read_text(encoding="utf-8"))
    return {key: data[key] for key in ("dataset", "checked_at", "centre", "radius_km", "attribution")}


def _day(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc) if value else None


def _column_values(f: dict[str, Any]) -> dict[str, Any]:
    """Table values. Text columns cannot be null, so "not known" is stored as empty and sent as null."""
    return {column: (f.get(key) if f.get(key) is not None else (None if column in {"latitude", "longitude"} else "")) for column, key in REFRESHABLE.items()}


def _directory_check(f: dict[str, Any]) -> dict[str, Any]:
    return {
        "directory_id": f["id"],
        "separate_sources": f["separate_sources"],
        "own_website_checked": bool(f.get("website_is_own_page_checked")),
        "checked_at": max(s["checked_at"] for s in f["sources"]),
        "former_names": f.get("former_names") or [],
        "emergency_department_named": True if f.get("emergency_department_named") else None,
        "emergency_phone": f.get("emergency_phone"),
        "emergency_source": f.get("emergency_source"),
        "ambulance_service": True if f.get("ambulance_service") else None,
        "ambulance_phone": f.get("ambulance_phone"),
        "specialties_source": f.get("specialties_source"),
        "phone_source": f.get("phone_source"),
        "position_source": f.get("position_source"),
        "opening_hours_text": f.get("opening_hours_text"),
        "imported_values": _column_values(f),
    }


def _find_existing(db: Session, f: dict[str, Any], real_rows: list[Hospital], records: dict[tuple[str, str], str]) -> tuple[Optional[Hospital], str]:
    row = db.get(Hospital, f["id"])
    if row is not None:
        return row, "same directory id"
    for s in f["sources"]:
        hospital_id = records.get((s["source"], s["record_id"]))
        row = db.get(Hospital, hospital_id) if hospital_id else None
        if row is not None and not row.is_mock_data:
            return row, "same source record"
    name, kind = core_name(f["name"]), base_category(f["facility_type"])
    for row in real_rows:
        if row.latitude is None or row.longitude is None or base_category(row.facility_type) != kind:
            continue
        if name and core_name(row.name) == name and distance_km(f["latitude"], f["longitude"], row.latitude, row.longitude) <= SAME_PLACE_KM:
            return row, "same name within 400 m"
    return None, ""


def _add_source_records(db: Session, hospital_id: str, f: dict[str, Any], known: dict[tuple[str, str], str], now: datetime, reason: str) -> int:
    added = 0
    for s in f["sources"]:
        identity = (s["source"], s["record_id"])
        if identity in known:
            continue
        _ensure_import_source(db, s["source"])
        db.add(
            HospitalSourceRecord(
                id=f"srec-{uuid.uuid4().hex[:16]}",
                hospital_id=hospital_id,
                source_key=s["source"],
                external_record_id=s["record_id"],
                raw_payload={k: s.get(k) for k in ("listed_name", "description", "record_date")},
                normalized_payload={"name": f["name"], "facility_type": f["facility_type"], "pincode": f["pincode"]},
                match_confidence=1.0,
                match_reason=reason[:255],
                import_status="imported",
                is_mock_data=False,
                verification_status="source_listed",
                source_url=s["url"],
                record_identifier_type="source_record_id",
                fetched_at=_day(s["checked_at"]),
                imported_at=now,
            )
        )
        known[identity] = hospital_id
        added += 1
    return added


def _add_specialties(db: Session, row: Hospital, f: dict[str, Any]) -> int:
    present = {s.specialty_name.lower() for s in row.specialties} | {str(s).lower() for s in (row.registered_specialties or [])}
    added = 0
    for name in f.get("specialties") or []:
        if name.lower() not in present:
            row.specialties.append(HospitalSpecialty(id=f"spec-{uuid.uuid4().hex[:16]}", specialty_name=name, source_type=OPERATOR_LISTING, is_verified=False))
            added += 1
    return added


def _add_emergency(db: Session, row: Hospital, f: dict[str, Any]) -> bool:
    """Only for hospitals whose own website states round-the-clock emergency care. No bed numbers."""
    if not f.get("emergency_24x7") or row.emergency_service is not None:
        return False
    row.emergency_service = HospitalEmergencyService(
        id=f"emg-{uuid.uuid4().hex[:16]}",
        emergency_24x7=True,
        trauma_level="Not stated",
        ambulance_available=bool(f.get("ambulance_service")),
        emergency_phone=f.get("emergency_phone") or "",
    )
    return True


def _insert_facility(db: Session, f: dict[str, Any], now: datetime) -> Hospital:
    state = resolve_state_entry(f["state"])
    district_code = next((code for code, name in state["districts"] if name == f.get("district")), "")
    row = Hospital(
        id=f["id"],
        **_column_values(f),
        state=state["state_name"],
        district=f.get("district") or "",
        city=f.get("city") or "",
        state_lgd_code=state["state_lgd_code"],
        district_lgd_code=district_code,
        registered_specialties=[],
        diagnostic_services=[],
        verification_status="source_listed",
        nationwide_status="Source listed",
        is_verified=False,
        source_type=DIRECTORY_SOURCE_TYPE,
        data_origin_tier="public_directory",
        is_mock_data=False,
        appointment_available=False,
        accreditation_info={},
        field_sources={"directory_check": _directory_check(f)},
        last_sync_at=now,
    )
    db.add(row)
    db.add(
        HospitalLocation(
            id=f"loc-{uuid.uuid4().hex[:16]}",
            hospital_id=f["id"],
            formatted_address=", ".join(p for p in (f.get("address"), f.get("city"), state["state_name"], f.get("pincode")) if p),
            latitude=f["latitude"],
            longitude=f["longitude"],
            geocoding_source="openstreetmap" if "openstreetmap.org" in f["position_source"] else "overture_places",
        )
    )
    return row


def _refresh_facility(row: Hospital, f: dict[str, Any], now: datetime) -> list[str]:
    """Three-way update: change a value only while it is empty or still what the directory wrote."""
    old_check = (row.field_sources or {}).get("directory_check") or {}
    last_written = old_check.get("imported_values") or {}
    changed = []
    for column, new in _column_values(f).items():
        current = getattr(row, column)
        if current == new or new in (None, ""):
            continue
        untouched = column in last_written and current == last_written[column]
        if current in (None, "") or (untouched and row.source_type == DIRECTORY_SOURCE_TYPE and not row.is_verified):
            setattr(row, column, new)
            changed.append(column)
    new_check = _directory_check(f)
    if new_check != old_check:
        row.field_sources = {**(row.field_sources or {}), "directory_check": new_check}
        row.last_sync_at = now
        changed.append("source details")
    return changed


def _sync_operator(db: Session, o: dict[str, Any], hospital_ids: dict[str, str]) -> str:
    row = db.get(AmbulanceProvider, o["id"])
    if row is not None and (row.is_mock_data or row.listing_source != OPERATOR_LISTING):
        return "conflict"
    values = {
        "organization_name": o["name"], "provider_type": o["provider_type"], "contact_phone": o.get("phone") or "",
        "city": "" if o["provider_type"] == "government_ems" else "Bengaluru", "state": "Karnataka",
        "website": o.get("website"), "service_area": o.get("service_area"), "address": o.get("address"),
        "latitude": o.get("latitude"), "longitude": o.get("longitude"), "available_24x7": True if o.get("available_24x7") else None,
        "hospital_id": hospital_ids.get(o.get("hospital_id") or ""), "phone_note": o.get("phone_note"),
        "evidence": o["evidence"], "source_url": o["source_url"],
    }
    if row is None:
        db.add(
            AmbulanceProvider(
                id=o["id"], registration_number="", verification_status="source_listed", is_verified=False, is_mock_data=False,
                listing_source=OPERATOR_LISTING, checked_at=_day(o["checked_at"]), **values,
            )
        )
        return "new"
    changed = [k for k, v in values.items() if getattr(row, k) != v]
    for key in changed:
        setattr(row, key, values[key])
    row.checked_at = _day(o["checked_at"])
    return "updated" if changed else "unchanged"


def import_directory(db: Session, data: dict[str, Any], *, requested_by: str = "command_line") -> dict[str, Any]:
    """Add the directory to this session. The caller commits (apply) or rolls back (dry run)."""
    now = datetime.now(timezone.utc)
    real_rows = db.query(Hospital).filter(Hospital.is_mock_data.is_(False)).all()
    records = {
        (key, ext): hospital_id
        for key, ext, hospital_id in db.query(HospitalSourceRecord.source_key, HospitalSourceRecord.external_record_id, HospitalSourceRecord.hospital_id)
    }
    summary: dict[str, Any] = {
        "facilities_total": len(data["facilities"]), "new": [], "updated": [], "unchanged": [], "linked_to_existing": [], "conflicts": [],
        "source_records_added": 0, "specialties_added": 0, "emergency_records_added": 0,
        "operators_total": len(data.get("ambulance_operators") or []), "operators_new": [], "operators_updated": [], "operators_conflicts": [],
        "by_type": {},
    }
    hospital_ids: dict[str, str] = {}
    for f in data["facilities"]:
        row, reason = _find_existing(db, f, real_rows, records)
        if row is not None and row.is_mock_data:
            summary["conflicts"].append({"id": f["id"], "name": f["name"], "reason": "this id belongs to a simulated record"})
            continue
        if row is None:
            row = _insert_facility(db, f, now)
            summary["new"].append(f["id"])
            reason = "cross-checked directory"
        else:
            changed = _refresh_facility(row, f, now)
            if row.id != f["id"]:
                summary["linked_to_existing"].append({"id": f["id"], "existing_id": row.id, "reason": reason})
            summary["updated" if changed else "unchanged"].append(f["id"])
        hospital_ids[f["id"]] = row.id
        summary["by_type"][f["facility_type"]] = summary["by_type"].get(f["facility_type"], 0) + 1
        summary["specialties_added"] += _add_specialties(db, row, f)
        summary["emergency_records_added"] += int(_add_emergency(db, row, f))
        db.flush()
        summary["source_records_added"] += _add_source_records(db, row.id, f, records, now, reason)
    for o in data.get("ambulance_operators") or []:
        result = _sync_operator(db, o, hospital_ids)
        if result != "unchanged":
            summary[{"new": "operators_new", "updated": "operators_updated", "conflict": "operators_conflicts"}[result]].append(o["id"])
    if summary["new"] or summary["updated"] or summary["operators_new"] or summary["operators_updated"]:
        db.add(
            HospitalImportBatch(
                id=f"batch-{uuid.uuid4().hex[:12]}",
                admin_user_id=requested_by,
                source_name=DIRECTORY_SOURCE_TYPE,
                file_format="json",
                state_filter="Karnataka",
                total_rows=summary["facilities_total"],
                imported_count=len(summary["new"]),
                updated_count=len(summary["updated"]),
                duplicate_count=len(summary["linked_to_existing"]),
                rejected_count=len(summary["conflicts"]),
                rejected_rows=summary["conflicts"],
                status="completed",
            )
        )
    db.flush()
    return summary
