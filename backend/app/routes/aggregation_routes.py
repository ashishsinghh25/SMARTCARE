from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from app.db.models import (
    Disease,
    DiseaseSpecialtyMapping,
    Hospital,
    HospitalSourceRecord,
    HospitalSyncLog,
    HospitalTreatment,
)
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_HOSPITAL_ADMIN,
    ROLE_SUPER_ADMIN,
    log_audit,
    require_auth,
)
from app.services.data_classification import SIMULATED_STATUS, is_simulated_hospital
from app.services.hospital_aggregation_service import aggregation_service
from app.services.partner_service import InvalidInput, invalid_input_response, web_address_value

aggregation_bp = Blueprint("aggregation", __name__, url_prefix="/api/aggregation")
aggregation_bp.register_error_handler(InvalidInput, invalid_input_response)


@aggregation_bp.get("/sources")
@require_auth(roles={ROLE_SUPER_ADMIN, ROLE_HOSPITAL_ADMIN})
def list_aggregation_sources():
    return jsonify({"sources": aggregation_service.list_sources()}), 200


@aggregation_bp.post("/discover")
@require_auth(roles={ROLE_SUPER_ADMIN, ROLE_HOSPITAL_ADMIN})
def discover_hospitals_from_sources():
    data = request.get_json(silent=True) or {}
    sources = data.get("sources") or None
    if sources is not None and not (isinstance(sources, list) and all(isinstance(s, str) for s in sources)):
        return jsonify({"error": "sources must be a list of source names.", "error_code": "VALIDATION_ERROR"}), 422
    res = aggregation_service.discover_and_stage(
        city=(data.get("city") or "").strip(),
        district=(data.get("district") or "").strip(),
        state=(data.get("state") or "").strip(),
        pincode=(data.get("pincode") or "").strip(),
        query=(data.get("query") or "").strip(),
        source_keys=sources,
        sync_trigger="manual",
    )
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="HOSPITAL_AGGREGATION_DISCOVER",
        resource_type="hospital_source_records",
        resource_id=str(res["discovered"]),
    )
    return jsonify(res), 200


@aggregation_bp.get("/records")
@require_auth(roles={ROLE_SUPER_ADMIN, ROLE_HOSPITAL_ADMIN})
def list_source_records():
    status = (request.args.get("status") or "").strip()
    source_key = (request.args.get("source_key") or "").strip()

    with get_db_session() as db:
        q = db.query(HospitalSourceRecord)
        if status == "open":  # everything that still needs a decision
            q = q.filter(HospitalSourceRecord.import_status.notin_(["imported", "merged", "rejected"]))
        elif status:
            q = q.filter(HospitalSourceRecord.import_status == status)
        if source_key:
            q = q.filter(HospitalSourceRecord.source_key == source_key)
        rows = q.order_by(HospitalSourceRecord.fetched_at.desc()).limit(100).all()
        return jsonify(
            {
                "records": [
                    {
                        "id": r.id,
                        "source_key": r.source_key,
                        "external_record_id": r.external_record_id,
                        "hospital_id": r.hospital_id,
                        "duplicate_candidate_hospital_id": r.duplicate_candidate_hospital_id,
                        "match_confidence": r.match_confidence,
                        "match_reason": r.match_reason,
                        "import_status": r.import_status,
                        "is_mock_data": r.is_mock_data,
                        "error_message": r.error_message,
                        "normalized_payload": r.normalized_payload,
                        "fetched_at": r.fetched_at.isoformat() if r.fetched_at else None,
                        "imported_at": r.imported_at.isoformat() if r.imported_at else None,
                    }
                    for r in rows
                ]
            }
        ), 200


@aggregation_bp.get("/records/<record_id>/compare")
@require_auth(roles={ROLE_SUPER_ADMIN, ROLE_HOSPITAL_ADMIN})
def compare_source_record(record_id: str):
    try:
        diff = aggregation_service.compare_record(record_id)
        return jsonify(diff), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@aggregation_bp.post("/records/<record_id>/import")
@require_auth(roles={ROLE_SUPER_ADMIN})
def import_source_record(record_id: str):
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "auto")
    if mode not in {"auto", "import_new", "merge"}:
        return jsonify({"error": "mode must be auto, import_new, or merge"}), 422
    try:
        res = aggregation_service.import_record(
            record_id, mode=mode, selected_fields=data.get("selected_fields")
        )
        log_audit(
            actor_user_id=g.current_user["id"],
            actor_role=ROLE_SUPER_ADMIN,
            action="HOSPITAL_SOURCE_RECORD_IMPORTED",
            resource_type="hospital_source_records",
            resource_id=record_id,
        )
        return jsonify(res), 200 if res.get("status") != "failed" else 422
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@aggregation_bp.post("/records/<record_id>/retry")
@require_auth(roles={ROLE_SUPER_ADMIN})
def retry_failed_record(record_id: str):
    patch = (request.get_json(silent=True) or {}).get("patch") or {}
    if not isinstance(patch, dict) or any(not isinstance(v, str) or len(v) > 500 for v in patch.values()):
        return jsonify({"error": "patch must hold corrected fields as text (at most 500 characters each)", "error_code": "VALIDATION_ERROR"}), 422
    with get_db_session() as db:
        rec = db.get(HospitalSourceRecord, record_id)
        if not rec:
            return jsonify({"error": "Record not found"}), 404
        # Allow admin to patch missing fields on retry
        if patch:
            rec.normalized_payload = {**(rec.normalized_payload or {}), **patch}
        rec.import_status = "pending_import"
        rec.error_message = ""

    res = aggregation_service.import_record(record_id, mode="auto")
    return jsonify(res), 200 if res.get("status") != "failed" else 422


@aggregation_bp.post("/records/<record_id>/reject")
@require_auth(roles={ROLE_SUPER_ADMIN})
def reject_source_record(record_id: str):
    with get_db_session() as db:
        rec = db.get(HospitalSourceRecord, record_id)
        if not rec:
            return jsonify({"error": "Record not found"}), 404
        rec.import_status = "rejected"
    return jsonify({"status": "rejected", "record_id": record_id}), 200


@aggregation_bp.patch("/hospitals/<hospital_id>/correct")
@require_auth(roles={ROLE_SUPER_ADMIN})
def manual_correct_hospital(hospital_id: str):
    data = request.get_json(silent=True) or {}
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_session() as db:
        h = db.get(Hospital, hospital_id)
        if not h:
            return jsonify({"error": "Hospital not found"}), 404
        fs = dict(h.field_sources or {})
        if data.get("website"):
            web_address_value(data, "website", 255, label="Website")
        editable = ["name", "address", "city", "district", "state", "pincode", "phone", "email", "website", "facility_type", "ownership_type"]
        for fld in editable:
            if fld in data and data[fld] is not None:
                setattr(h, fld, str(data[fld]).strip())
                fs[fld] = {"source": "manual_admin_correction", "tier": "admin_verified", "updated_at": now_iso}
        if "accreditation_info" in data and isinstance(data["accreditation_info"], dict):
            h.accreditation_info = data["accreditation_info"]
            fs["accreditation"] = {"source": "manual_admin_correction", "tier": "admin_verified", "updated_at": now_iso}
        h.field_sources = fs

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=ROLE_SUPER_ADMIN,
        action="HOSPITAL_MANUAL_CORRECTION",
        resource_type="hospitals",
        resource_id=hospital_id,
    )
    return jsonify({"status": "corrected", "hospital_id": hospital_id}), 200


@aggregation_bp.get("/sync-logs")
@require_auth(roles={ROLE_SUPER_ADMIN, ROLE_HOSPITAL_ADMIN})
def list_aggregation_sync_logs():
    with get_db_session() as db:
        logs = db.query(HospitalSyncLog).order_by(HospitalSyncLog.synced_at.desc()).limit(50).all()
        return jsonify(
            {
                "logs": [
                    {
                        "id": l.id,
                        "source_key": l.source_key,
                        "sync_trigger": l.sync_trigger,
                        "mode_used": l.mode_used,
                        "query_params": l.query_params,
                        "records_discovered": l.records_discovered,
                        "records_imported": l.records_imported,
                        "duplicates_flagged": l.duplicates_flagged,
                        "records_failed": l.records_failed,
                        "status": l.status,
                        "error_message": l.error_message,
                        "duration_ms": l.duration_ms,
                        "synced_at": l.synced_at.isoformat() if l.synced_at else None,
                    }
                    for l in logs
                ]
            }
        ), 200


@aggregation_bp.post("/schedule/run")
@require_auth(roles={ROLE_SUPER_ADMIN})
def run_scheduled_aggregation_sweep():
    res = aggregation_service.discover_and_stage(sync_trigger="scheduled")
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=ROLE_SUPER_ADMIN,
        action="HOSPITAL_SCHEDULED_SYNC_RUN",
        resource_type="hospital_sync_logs",
        resource_id=str(res["discovered"]),
    )
    return jsonify(res), 200


@aggregation_bp.get("/disease-map")
def disease_specialty_lookup():
    """
    Matches diseases to relevant medical specialties while strictly separating
    verified hospital treatments from specialty-only matches.
    """
    q = (request.args.get("q") or "").strip().lower()
    with get_db_session() as db:
        diseases = db.query(Disease).order_by(Disease.name).all()
        if q:
            diseases = [d for d in diseases if q in f"{d.name} {d.icd10_code} {d.category}".lower()]

        mappings = db.query(DiseaseSpecialtyMapping).all()
        hospitals = db.query(Hospital).all()
        treatments = db.query(HospitalTreatment).filter(HospitalTreatment.verification_status == "verified").all()
        # Demo treatments are listed separately and labelled; they never count as verified.
        demo_treatments = db.query(HospitalTreatment).filter(HospitalTreatment.verification_status == SIMULATED_STATUS).all()

        results = []
        for dis in diseases:
            rel_specs = [m.specialty_name for m in mappings if m.disease_id == dis.id]
            verified_hids = {t.hospital_id for t in treatments if t.disease_id == dis.id}
            demo_hids = {t.hospital_id for t in demo_treatments if t.disease_id == dis.id}

            verified_hospitals = []
            simulated_hospitals = []
            specialty_only_hospitals = []
            for h in hospitals:
                h_specs = {*(h.registered_specialties or []), *(s.specialty_name for s in h.specialties)}
                if h.id in demo_hids and is_simulated_hospital(h):
                    simulated_hospitals.append(
                        {
                            "id": h.id,
                            "name": h.name,
                            "city": h.city,
                            "demo_treatments": [t.treatment_name for t in demo_treatments if t.hospital_id == h.id and t.disease_id == dis.id],
                            "notice": "SIMULATED DEMO DATA: fictional hospital, not a verified treatment.",
                        }
                    )
                elif h.id in verified_hids:
                    tr_names = [t.treatment_name for t in treatments if t.hospital_id == h.id and t.disease_id == dis.id]
                    verified_hospitals.append(
                        {"id": h.id, "name": h.name, "city": h.city, "verified_treatments": tr_names}
                    )
                elif any(sp in h_specs for sp in rel_specs):
                    specialty_only_hospitals.append(
                        {
                            "id": h.id,
                            "name": h.name,
                            "city": h.city,
                            "matched_specialties": [sp for sp in rel_specs if sp in h_specs],
                            "notice": "Specialty present, but specific disease treatment is NOT yet verified by the hospital.",
                        }
                    )

            results.append(
                {
                    "disease_id": dis.id,
                    "name": dis.name,
                    "icd10_code": dis.icd10_code,
                    "category": dis.category,
                    "mapped_specialties": rel_specs,
                    "verified_treatment_hospitals": verified_hospitals,
                    "simulated_treatment_hospitals": simulated_hospitals,
                    "related_specialty_only_hospitals": specialty_only_hospitals,
                }
            )

        return jsonify(
            {
                "policy_note": "Specialty mapping is informational only. SMARTCARE never claims a hospital treats a disease unless verified in hospital_treatments.",
                "results": results,
            }
        ), 200
