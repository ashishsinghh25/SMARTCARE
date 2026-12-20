from collections import Counter
from datetime import datetime, timedelta, timezone
import base64
import binascii
import uuid

from flask import Blueprint, g, jsonify, request
from sqlalchemy import or_

from app.db.models import (
    AmbulanceBooking,
    AmbulanceDriver,
    AmbulanceProvider,
    Doctor,
    Hospital,
    HospitalAdmin,
    HospitalImportBatch,
    HospitalStaff,
    HospitalVerification,
    VerificationHistory,
)
from app.config.settings import settings
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_HOSPITAL_ADMIN,
    ROLE_SUPER_ADMIN,
    log_audit,
    require_auth,
)
from app.models.schemas import DATA_SIMULATED
from app.services.data_classification import (
    SIMULATED_STATUS,
    SIMULATED_VERIFICATION_ERROR,
    is_simulated_document,
    is_simulated_hospital,
    label_document,
)
from app.services.facility_directory import DIRECTORY_SOURCE_TYPE, NOT_CARE_PROVIDERS, base_category
from app.services.firebase_service import firebase_gw
from app.services.partner_service import INDIA_TZ, india_now, notify
from app.services.password_reset_service import create_link_token, reset_not_allowed
from app.services.user_service import get_user, list_users, update_user
from app.services.nationwide_import_service import (
    NATIONWIDE_STATUSES,
    get_nationwide_coverage,
    get_hospital_data_summary,
    get_outdated_hospitals,
    process_staff_import,
    process_hospital_import,
    sanitize_source_url,
)
from app.services.abdm_hfr_service import abdm_hfr_client
from app.utils.validation import bounded_int

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")
ANALYTICS_DAYS = 400


def _record_failed_hospital_import(
    *,
    admin_user_id: str,
    source_name: str,
    file_format: str,
    error: str,
    state_filter: str = "",
) -> str:
    batch_id = f"imp-{uuid.uuid4().hex[:10]}"
    with get_db_session() as db:
        db.add(
            HospitalImportBatch(
                id=batch_id,
                admin_user_id=admin_user_id,
                source_name=source_name,
                file_format=file_format,
                state_filter=state_filter,
                total_rows=0,
                imported_count=0,
                updated_count=0,
                duplicate_count=0,
                rejected_count=1,
                rejected_rows=[{"row_number": 0, "reason": error}],
                status="failed",
            )
        )
    return batch_id


@admin_bp.get("/overview")
@require_auth(roles={ROLE_SUPER_ADMIN})
def super_admin_overview():
    users = list_users()
    hospitals = firebase_gw.store.query("hospitals")
    doctors = firebase_gw.store.query("doctor_profiles")
    appts = firebase_gw.store.query("appointments")
    emergencies = firebase_gw.store.query("emergency_requests")
    benefits = firebase_gw.store.query("benefits")
    audit_logs = firebase_gw.store.query("audit_logs", order_by="timestamp", descending=True, limit=30)
    pending_hospitals = [h for h in hospitals if not h.get("is_verified") and not is_simulated_document(h)]
    pending_doctors = [d for d in doctors if not d.get("is_verified") and not is_simulated_document(d)]

    # What people handed in and an administrator still has to check. Places and ambulance services that
    # we only list from public sources are not waiting for anything: nobody asked for their verification.
    with get_db_session() as db:
        rows = (
            db.query(Hospital)
            .filter(
                Hospital.is_mock_data.is_(False),
                Hospital.is_verified.is_(False),
                or_(Hospital.source_type != DIRECTORY_SOURCE_TYPE, Hospital.id.in_(db.query(HospitalAdmin.hospital_id).filter(HospitalAdmin.is_active.is_(True)))),
                Hospital.verification_status != "rejected",
            )
            .order_by(Hospital.created_at.desc())
            .limit(100)
            .all()
        )
        pending_facilities = [
            {"id": h.id, "name": h.name, "city": h.city, "state": h.state, "source_type": h.source_type, "legacy_hospital_id": h.legacy_hospital_id, "submitted_at": h.created_at.isoformat() if h.created_at else None}
            for h in rows
            if not is_simulated_hospital(h)
        ]
        pending_providers = [
            {"id": p.id, "organization_name": p.organization_name, "registration_number": p.registration_number, "city": p.city}
            for p in db.query(AmbulanceProvider).filter(
                AmbulanceProvider.is_mock_data.is_(False), AmbulanceProvider.is_verified.is_(False), AmbulanceProvider.listing_source.is_(None), AmbulanceProvider.verification_status != "rejected"
            )
            if p.verification_status != SIMULATED_STATUS
        ]
        pending_drivers = [
            {"id": d.id, "full_name": d.full_name, "license_number": d.license_number, "hospital_id": d.hospital_id}
            for d in db.query(AmbulanceDriver).filter(AmbulanceDriver.is_verified.is_(False), AmbulanceDriver.verification_status != "rejected")
            if d.verification_status != SIMULATED_STATUS
        ]
        listed_places = db.query(Hospital.id).filter(Hospital.source_type == DIRECTORY_SOURCE_TYPE).count()
        listed_ambulance_services = db.query(AmbulanceProvider.id).filter(AmbulanceProvider.listing_source.is_not(None)).count()

    return jsonify(
        {
            "analytics": {
                "total_users": len(users),
                "total_hospitals": len(hospitals),
                "pending_hospitals": len(pending_hospitals),
                "simulated_hospitals": len(hospitals) - sum(1 for h in hospitals if not is_simulated_document(h)),
                "total_doctors": len(doctors),
                "pending_doctors": len(pending_doctors),
                "simulated_doctors": len(doctors) - sum(1 for d in doctors if not is_simulated_document(d)),
                "appointments": len(appts),
                "emergency_requests": len(emergencies),
                "benefits": len(benefits),
                "listed_places": listed_places,
                "listed_ambulance_services": listed_ambulance_services,
            },
            # Simulated demo records can never be verified, so they are not waiting for review.
            "pending_doctors": [label_document(d) for d in pending_doctors],
            "pending_hospitals": [label_document(h) for h in pending_hospitals],
            "pending_facilities": pending_facilities,
            "pending_providers": pending_providers,
            "pending_drivers": pending_drivers,
            "pending_hospital_claims": [
                {
                    "id": c["id"],
                    "hospital_name": c.get("hospital_name"),
                    "city": c.get("city"),
                    "position": c.get("position"),
                    "proof_url": c.get("proof_url"),
                    "message": c.get("message"),
                    "claimant_name": (get_user(c.get("user_id")) or {}).get("full_name"),
                }
                for c in firebase_gw.store.query("hospital_claims", [("status", "==", "pending")])
            ],
            "pending_benefits": [
                {"id": b.get("id"), "title": b.get("title"), "provider": b.get("provider_name"), "status": b.get("status")}
                for b in benefits
                if b.get("status") == "pending"
            ],
            "audit_logs": audit_logs,
        }
    ), 200


@admin_bp.get("/analytics")
@require_auth(roles={ROLE_SUPER_ADMIN})
def super_admin_analytics():
    """Counts for the dashboard charts: numbers per day, never names or health details."""
    first = (india_now().date() - timedelta(days=ANALYTICS_DAYS)).isoformat()

    def india_day(created_at) -> str:
        """Times are stored in UTC; before 05:30 in India that is still the day before."""
        try:
            moment = datetime.fromisoformat(str(created_at or ""))
        except ValueError:
            return ""
        return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(INDIA_TZ).date().isoformat()

    def per_day(rows) -> dict[str, int]:
        days = Counter(india_day(r.get("created_at")) for r in rows)
        return {day: n for day, n in sorted(days.items()) if day >= first}

    users = list_users()
    appointments = firebase_gw.store.query("appointments")
    with get_db_session() as db:
        bookings = [{"created_at": t.isoformat() if t else "", "status": s} for t, s in db.query(AmbulanceBooking.created_at, AmbulanceBooking.status).all()]
        # Pharmacies and diagnostic centres share the table but are not hospitals.
        by_state = Counter(
            state for state, facility_type in db.query(Hospital.state, Hospital.facility_type).all() if base_category(facility_type) not in NOT_CARE_PROVIDERS
        ).most_common(8)
    return jsonify(
        {
            "days": ANALYTICS_DAYS,
            "per_day": {
                "users": per_day(users),
                "appointments": per_day(appointments),
                "lab_bookings": per_day(firebase_gw.store.query("lab_bookings")),
                "pharmacy_orders": per_day(firebase_gw.store.query("pharmacy_orders")),
                "ambulance_bookings": per_day(bookings),
                "sos_demonstrations": per_day(firebase_gw.store.query("emergency_requests")),
            },
            "users_by_role": dict(Counter(u.get("role") or "unknown" for u in users).most_common()),
            "demo_accounts": sum(1 for u in users if is_simulated_document(u)),
            "appointments_by_status": dict(Counter(a.get("status") or "unknown" for a in appointments).most_common()),
            "ambulance_bookings_by_status": dict(Counter(b["status"] or "unknown" for b in bookings).most_common()),
            "hospitals_by_state": [{"state": state or "Not given", "count": n} for state, n in by_state],
        }
    ), 200


@admin_bp.patch("/hospitals/<hospital_id>/verify")
@require_auth(roles={ROLE_SUPER_ADMIN})
def verify_hospital(hospital_id: str):
    data = request.get_json(silent=True) or {}
    requested_status = (data.get("nationwide_status") or "Hospital verified").strip()
    reviewer_notes = (data.get("reviewer_notes") or "").strip()
    evidence_reference = sanitize_source_url(data.get("evidence_reference"))

    if requested_status not in NATIONWIDE_STATUSES:
        return jsonify({"error": f"Invalid nationwide_status. Allowed: {', '.join(NATIONWIDE_STATUSES)}"}), 422
    if requested_status in {"Hospital verified", "ABDM registered"} and not evidence_reference:
        return jsonify({"error": "A valid HTTPS evidence_reference is required before a hospital can be marked verified."}), 422
    abdm_check = None
    with get_db_session() as db:
        candidate = db.get(Hospital, hospital_id)
    if candidate and is_simulated_hospital(candidate) and requested_status != "MOCK":
        return jsonify(SIMULATED_VERIFICATION_ERROR), 422
    if candidate and not candidate.is_mock_data and requested_status == "MOCK":
        return jsonify({"error": "A genuine imported hospital cannot be relabeled as simulated."}), 422
    if requested_status == "ABDM registered":
        if not candidate or not candidate.hfr_facility_id or candidate.is_mock_data:
            return jsonify({"error": "ABDM registration requires a genuine facility with an HFR Facility ID."}), 422
        abdm_check = abdm_hfr_client.verify_hfr_identifier(candidate.hfr_facility_id)
        if not abdm_check.get("registry_request_succeeded") or not abdm_check.get("matched"):
            return jsonify(
                {
                    "error": "ABDM registration was not confirmed by a successful authorized HFR request.",
                    "mode": abdm_check.get("mode"),
                }
            ), 422

    # First check legacy Firestore hospital document if present
    hosp_fb = firebase_gw.store.get_doc("hospitals", hospital_id)
    if hosp_fb and is_simulated_document(hosp_fb) and requested_status != "MOCK":
        return jsonify(SIMULATED_VERIFICATION_ERROR), 422
    if hosp_fb and not is_simulated_document(hosp_fb) and requested_status == "MOCK":
        return jsonify({"error": "A genuine hospital cannot be relabeled as simulated."}), 422
    if hosp_fb:
        is_verified = requested_status in {"Hospital verified", "ABDM registered"}
        firebase_gw.store.set_doc(
            "hospitals",
            hospital_id,
            {
                "nationwide_status": requested_status,
                "verification_status": "verified" if is_verified else (SIMULATED_STATUS if requested_status == "MOCK" else "pending_review"),
                "is_verified": is_verified,
                "verification_evidence_reference": evidence_reference if is_verified else "",
            },
            merge=True,
        )
        if hosp_fb.get("admin_user_id"):
            # The SQL account is the one that counts (the old `users` documents are not read any more).
            update_user(
                hosp_fb["admin_user_id"],
                {"verification_status": "verified" if is_verified else "pending_review", "is_verified": is_verified},
            )

    # Also check / update nationwide SQLAlchemy Hospital record
    with get_db_session() as db:
        sql_h = db.get(Hospital, hospital_id)
        if not sql_h and not hosp_fb:
            return jsonify({"error": "Hospital not found"}), 404
        if sql_h:
            if requested_status == "ABDM registered":
                if sql_h.is_mock_data or not abdm_check or not abdm_check.get("matched"):
                    return jsonify(
                        {
                            "error": "Cannot label facility 'ABDM registered' without a successful genuine ABDM HFR match."
                        }
                    ), 422
            if sql_h.is_mock_data and requested_status != "MOCK":
                return jsonify({"error": "Mock development hospital records cannot be promoted to real verified status."}), 422

            now = datetime.now(timezone.utc)
            previous_status = sql_h.nationwide_status
            sql_h.nationwide_status = requested_status
            sql_h.is_verified = requested_status in {"Hospital verified", "ABDM registered"}
            sql_h.verification_evidence_reference = evidence_reference if sql_h.is_verified else ""
            sql_h.verification_status = "verified" if sql_h.is_verified else (
                "source_listed" if requested_status == "Source listed" else "pending_review"
            )
            if sql_h.is_verified:
                sql_h.last_verified_at = now
            db.add(
                VerificationHistory(
                    id=f"vh-{uuid.uuid4().hex[:12]}",
                    entity_type="hospital",
                    entity_id=sql_h.id,
                    verification_aspect="facility",
                    previous_status=previous_status,
                    new_status=requested_status,
                    evidence_reference=evidence_reference or None,
                    checked_by_user_id=g.current_user["id"],
                    checked_at=now,
                )
            )
            db.add(
                HospitalVerification(
                    id=f"ver-{uuid.uuid4().hex[:10]}",
                    hospital_id=sql_h.id,
                    hfr_facility_id=sql_h.hfr_facility_id,
                    verification_status=requested_status,
                    abdm_registry_match=bool(abdm_check and abdm_check.get("matched")),
                    evidence_reference=evidence_reference or "",
                    review_notes=reviewer_notes or (f"Evidence: {evidence_reference}" if evidence_reference else "Verification status updated."),
                    reviewed_by_user_id=g.current_user["id"],
                    verified_at=now if sql_h.is_verified else None,
                )
            )
            log_audit(
                actor_user_id=g.current_user["id"],
                actor_role=ROLE_SUPER_ADMIN,
                action="HOSPITAL_NATIONWIDE_VERIFICATION_UPDATED",
                resource_type="hospitals",
                resource_id=hospital_id,
                metadata={"nationwide_status": requested_status, "evidence_reference": evidence_reference or None},
            )
            return jsonify(
                {
                    "hospital_id": hospital_id,
                    "verification_status": sql_h.verification_status,
                    "nationwide_status": sql_h.nationwide_status,
                    "is_verified": sql_h.is_verified,
                    "last_verified_at": sql_h.last_verified_at.isoformat() if sql_h.last_verified_at else None,
                }
            ), 200

    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_SUPER_ADMIN, action="HOSPITAL_VERIFIED", resource_type="hospitals", resource_id=hospital_id)
    return jsonify({"hospital_id": hospital_id, "verification_status": "verified", "nationwide_status": requested_status}), 200


@admin_bp.post("/hospitals/import")
@require_auth(roles={ROLE_SUPER_ADMIN})
def import_nationwide_hospitals():
    # Supports multipart/form-data file upload OR application/json body
    if request.files and "file" in request.files:
        uploaded = request.files["file"]
        raw_bytes = uploaded.read()
        filename = (uploaded.filename or "").lower()
        file_format = request.form.get("file_format") or (
            "xlsx" if filename.endswith(".xlsx") else "csv" if filename.endswith(".csv") else "json"
        )
        # Excel is read from the bytes; CSV / JSON as text.
        raw_content = None if file_format == "xlsx" else raw_bytes.decode("utf-8-sig", errors="replace")
        source_name = request.form.get("source_name") or "ogd_directory"
        state_filter = request.form.get("state_filter") or ""
        dry_run = str(request.form.get("dry_run", "true")).lower() == "true"
        records = None
    else:
        data = request.get_json(silent=True) or {}
        file_format = data.get("file_format") or ("csv" if data.get("raw_content") and not data.get("records") else "json")
        raw_content = data.get("raw_content")
        records = data.get("records")
        source_name = data.get("source_name") or "ogd_directory"
        state_filter = data.get("state_filter") or ""
        dry_run = bool(data.get("dry_run", True))
        raw_bytes = None
        if file_format == "xlsx":
            # The admin page sends an Excel file as base64 text inside the JSON body.
            try:
                raw_bytes = base64.b64decode(str(data.get("raw_base64") or ""), validate=True)
            except (binascii.Error, ValueError):
                return jsonify({"error": "raw_base64 is not valid base64 data", "valid": False}), 422

    with get_db_session() as db:
        result = process_hospital_import(
            db,
            admin_user_id=g.current_user["id"],
            source_name=source_name,
            file_format=file_format,
            raw_content=raw_content,
            records=records,
            state_filter=state_filter,
            dry_run=dry_run,
            raw_bytes=raw_bytes if file_format == "xlsx" else None,
        )
    if not result.get("valid"):
        if not dry_run:
            batch_id = _record_failed_hospital_import(
                admin_user_id=g.current_user["id"],
                source_name=source_name,
                file_format=file_format,
                state_filter=state_filter,
                error=result.get("error") or "Import validation failed.",
            )
            result["batch_id"] = batch_id
            log_audit(
                actor_user_id=g.current_user["id"],
                actor_role=ROLE_SUPER_ADMIN,
                action="NATIONWIDE_HOSPITAL_IMPORT_FAILED",
                resource_type="hospital_import_batches",
                resource_id=batch_id,
                metadata={"source": source_name},
            )
        return jsonify(result), 422

    if not dry_run:
        log_audit(
            actor_user_id=g.current_user["id"],
            actor_role=ROLE_SUPER_ADMIN,
            action="NATIONWIDE_HOSPITAL_IMPORT",
            resource_type="hospital_import_batches",
            resource_id=result.get("batch_id") or "",
            metadata={"source": source_name, "imported": result.get("imported_count"), "rejected": result.get("rejected_count")},
        )
    return jsonify(result), 200


@admin_bp.get("/hospitals/import-history")
@require_auth(roles={ROLE_SUPER_ADMIN})
def get_hospital_import_history():
    with get_db_session() as db:
        rows = db.query(HospitalImportBatch).order_by(HospitalImportBatch.created_at.desc()).limit(50).all()
        batches = [
            {
                "id": b.id,
                "admin_user_id": b.admin_user_id,
                "source_name": b.source_name,
                "file_format": b.file_format,
                "state_filter": b.state_filter or "All India",
                "total_rows": b.total_rows,
                "imported_count": b.imported_count,
                "updated_count": b.updated_count,
                "duplicate_count": b.duplicate_count,
                "rejected_count": b.rejected_count,
                "rejected_rows": b.rejected_rows or [],
                "status": b.status,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            }
            for b in rows
        ]
    return jsonify({"batches": batches}), 200


@admin_bp.get("/hospital-data/summary")
@require_auth(roles={ROLE_SUPER_ADMIN})
def hospital_data_summary():
    with get_db_session() as db:
        summary = get_hospital_data_summary(db)
    return jsonify(summary), 200


@admin_bp.post("/staff/import")
@require_auth(roles={ROLE_SUPER_ADMIN})
def import_hospital_staff():
    if request.files and "file" in request.files:
        uploaded = request.files["file"]
        raw_bytes = uploaded.read()
        filename = (uploaded.filename or "").lower()
        file_format = request.form.get("file_format") or (
            "xlsx" if filename.endswith(".xlsx") else "csv" if filename.endswith(".csv") else "json"
        )
        # Excel is read from the bytes; CSV / JSON as text.
        raw_content = None if file_format == "xlsx" else raw_bytes.decode("utf-8-sig", errors="replace")
        source_name = request.form.get("source_name") or ""
        hospital_id = request.form.get("hospital_id") or ""
        dry_run = str(request.form.get("dry_run", "true")).lower() == "true"
        records = None
    else:
        data = request.get_json(silent=True) or {}
        file_format = data.get("file_format") or ("csv" if data.get("raw_content") and not data.get("records") else "json")
        raw_content = data.get("raw_content")
        records = data.get("records")
        source_name = data.get("source_name") or ""
        hospital_id = data.get("hospital_id") or ""
        dry_run = bool(data.get("dry_run", True))
        raw_bytes = None
        if file_format == "xlsx":
            # The admin page sends an Excel file as base64 text inside the JSON body.
            try:
                raw_bytes = base64.b64decode(str(data.get("raw_base64") or ""), validate=True)
            except (binascii.Error, ValueError):
                return jsonify({"error": "raw_base64 is not valid base64 data", "valid": False}), 422

    with get_db_session() as db:
        result = process_staff_import(
            db,
            admin_user_id=g.current_user["id"],
            source_name=source_name,
            file_format=file_format,
            raw_content=raw_content,
            records=records,
            hospital_id=hospital_id,
            dry_run=dry_run,
        )
    if not result.get("valid"):
        if not dry_run:
            batch_id = _record_failed_hospital_import(
                admin_user_id=g.current_user["id"],
                source_name=f"staff:{source_name}",
                file_format=file_format,
                error=result.get("error") or "Staff import validation failed.",
            )
            result["batch_id"] = batch_id
            log_audit(
                actor_user_id=g.current_user["id"],
                actor_role=ROLE_SUPER_ADMIN,
                action="HOSPITAL_STAFF_IMPORT_FAILED",
                resource_type="hospital_import_batches",
                resource_id=batch_id,
                metadata={"source": source_name},
            )
        return jsonify(result), 422
    if not dry_run:
        log_audit(
            actor_user_id=g.current_user["id"],
            actor_role=ROLE_SUPER_ADMIN,
            action="HOSPITAL_STAFF_IMPORT",
            resource_type="hospital_import_batches",
            resource_id=result.get("batch_id") or "",
            metadata={"source": source_name, "imported": result.get("imported_count"), "rejected": result.get("rejected_count")},
        )
    return jsonify(result), 200


@admin_bp.patch("/staff/<entity_type>/<staff_id>/verify")
@require_auth(roles={ROLE_SUPER_ADMIN})
def verify_hospital_staff(entity_type: str, staff_id: str):
    data = request.get_json(silent=True) or {}
    aspect = (data.get("verification_aspect") or "").strip()
    new_status = (data.get("status") or "").strip().lower()
    evidence_reference = sanitize_source_url(data.get("evidence_reference"))
    allowed_aspects = {"professional_credential", "affiliation", "staff_identity"}
    allowed_statuses = {"pending", "verified", "unverified", "rejected", "stale"}
    if entity_type not in {"doctor", "staff"}:
        return jsonify({"error": "entity_type must be doctor or staff."}), 422
    if aspect not in allowed_aspects or new_status not in allowed_statuses:
        return jsonify({"error": "A supported verification_aspect and status are required."}), 422
    if new_status == "verified" and not evidence_reference:
        return jsonify({"error": "A valid HTTPS evidence_reference is required before a staff record can be verified."}), 422
    if aspect == "professional_credential" and new_status == "verified" and entity_type != "doctor":
        return jsonify({"error": "Professional credential verification for non-doctor staff requires an explicitly sourced registration record."}), 422

    with get_db_session() as db:
        entity = db.get(Doctor if entity_type == "doctor" else HospitalStaff, staff_id)
        if not entity:
            return jsonify({"error": "Sourced staff record not found."}), 404
        if entity_type == "doctor":
            attr = {
                "professional_credential": "professional_credential_status",
                "affiliation": "affiliation_verification_status",
                "staff_identity": "staff_verification_status",
            }[aspect]
        else:
            attr = {
                "professional_credential": "professional_credential_status",
                "affiliation": "affiliation_verification_status",
                "staff_identity": "staff_verification_status",
            }[aspect]
        owner_hospital = db.get(Hospital, entity.hospital_id) if entity.hospital_id else None
        if new_status == "verified" and (
            (owner_hospital is not None and is_simulated_hospital(owner_hospital))
            or getattr(entity, "source_key", "") == "smartcare_demo"
        ):
            return jsonify(SIMULATED_VERIFICATION_ERROR), 409
        previous_status = getattr(entity, attr)
        registration_number = (
            entity.medical_registration_number
            if entity_type == "doctor"
            else entity.professional_registration_number
        )
        if aspect == "professional_credential" and new_status == "verified" and not registration_number:
            return jsonify({"error": "Cannot verify a professional credential without a sourced registration number."}), 422
        setattr(entity, attr, new_status)
        if entity_type == "doctor":
            entity.is_verified = (
                entity.staff_verification_status == "verified"
                and entity.professional_credential_status == "verified"
                and entity.affiliation_verification_status == "verified"
            )
        entity.last_verified_at = datetime.now(timezone.utc)
        db.add(
            VerificationHistory(
                id=f"vh-{uuid.uuid4().hex[:12]}",
                entity_type=entity_type,
                entity_id=staff_id,
                verification_aspect=aspect,
                previous_status=previous_status,
                new_status=new_status,
                evidence_reference=evidence_reference or None,
                checked_by_user_id=g.current_user["id"],
            )
        )

    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=ROLE_SUPER_ADMIN,
        action="HOSPITAL_STAFF_VERIFICATION_UPDATED",
        resource_type=entity_type,
        resource_id=staff_id,
        metadata={"verification_aspect": aspect, "status": new_status},
    )
    return jsonify({"entity_type": entity_type, "staff_id": staff_id, "verification_aspect": aspect, "status": new_status}), 200


@admin_bp.get("/hospitals/coverage")
@require_auth(roles={ROLE_SUPER_ADMIN})
def get_hospital_coverage_stats():
    with get_db_session() as db:
        cov = get_nationwide_coverage(db)
    return jsonify(cov), 200


@admin_bp.get("/hospitals/outdated")
@require_auth(roles={ROLE_SUPER_ADMIN})
def list_outdated_hospitals():
    days = bounded_int(request.args.get("days"), 90, 1, 3650)
    with get_db_session() as db:
        items = get_outdated_hospitals(db, older_than_days=days)
    return jsonify({"older_than_days": days, "outdated": items}), 200


@admin_bp.get("/hospital-dashboard")
@require_auth(roles={ROLE_HOSPITAL_ADMIN})
def hospital_admin_dashboard():
    # Stage 5: found through every hospital this admin manages (document AND registry IDs, linked),
    # not only through the legacy document's admin_user_id.
    from app.services.access_control import for_viewer, managed_hospital_ids

    ids = sorted(managed_hospital_ids(g.current_user))
    if not ids:
        return jsonify({"hospital": None, "staff": [], "doctors": [], "appointments": [], "managed_hospital_ids": []}), 200
    hosp = next((d for d in (firebase_gw.store.get_doc("hospitals", i) for i in ids) if d), None)
    registry = None
    with get_db_session() as db:
        # The registry row linked to the hospital document comes first, then any other managed row.
        rows = [db.query(Hospital).filter(Hospital.legacy_hospital_id == hosp["id"]).first()] if hosp else []
        rows += [db.get(Hospital, i) for i in ids]
        row = next((r for r in rows if r is not None and r.id in ids), None)
        if row is not None:
            registry = {"id": row.id, "name": row.name, "city": row.city, "state": row.state, "is_simulated": is_simulated_hospital(row)}
    if hosp is None and registry is not None:
        hosp = {"id": registry["id"], "name": registry["name"], "city": registry["city"], "state": registry["state"]}
    staff, doctors, appts = [], [], []
    for hid in ids:
        staff += firebase_gw.store.query("hospital_staff", [("hospital_id", "==", hid)])
        doctors += firebase_gw.store.query("doctor_profiles", [("hospital_id", "==", hid)])
        appts += firebase_gw.store.query("appointments", [("hospital_id", "==", hid)])
    return jsonify(
        {
            "hospital": label_document(hosp) if hosp else None,
            "registry_hospital": registry,
            "profile_id": (hosp or {}).get("id"),
            "managed_hospital_ids": ids,
            "staff": staff,
            "doctors": [label_document(d) for d in doctors],
            "appointments": [for_viewer(g.current_user, a) for a in appts],
        }
    ), 200


@admin_bp.post("/benefits/moderate/<benefit_id>")
@require_auth(roles={ROLE_SUPER_ADMIN})
def moderate_benefit(benefit_id: str):
    data = request.get_json(silent=True) or {}
    status = str(data.get("status") or "approved").strip().lower()
    if status not in BENEFIT_MODERATION_STATUSES:
        return jsonify(
            {"error": f"status must be one of {sorted(BENEFIT_MODERATION_STATUSES)}", "error_code": "VALIDATION_ERROR"}
        ), 422
    ben = firebase_gw.store.get_doc("benefits", benefit_id)
    if not ben:
        return jsonify({"error": "Benefit not found"}), 404
    updated = firebase_gw.store.set_doc("benefits", benefit_id, {"status": status}, merge=True)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="BENEFIT_MODERATED",
        resource_type="benefits",
        resource_id=benefit_id,
        metadata={"status": status},
    )
    if ben.get("created_by_user_id") and status != "pending":
        notify(ben["created_by_user_id"], "benefit", f"Offer {status}", "Patients can take your offer now." if status == "approved" else "Your offer was not approved.", resource_id=benefit_id)
    return jsonify({"benefit": updated}), 200


# ---------------------------------------------------------------------------------------------
# Super Admin: user management and audit logs
# ---------------------------------------------------------------------------------------------

BENEFIT_MODERATION_STATUSES = {"approved", "rejected", "pending"}
USER_PAGE_MAX = 200
AUDIT_PAGE_MAX = 200
MAX_ADMIN_REASON_CHARS = 300


def _mask_phone(phone):
    """Show only the last 4 digits; the full number is not needed to manage an account."""
    if not phone:
        return None
    return f"{'•' * max(len(phone) - 4, 0)}{phone[-4:]}"


def _admin_user_row(user: dict) -> dict:
    return {
        "id": user["id"],
        "full_name": user.get("full_name"),
        "email": user.get("email"),
        "phone_masked": _mask_phone(user.get("phone")),
        "role": user.get("role"),
        "approved_roles": user.get("approved_roles") or [user.get("role")],
        "staff_subrole": user.get("staff_subrole"),
        "hospital_id": user.get("hospital_id"),
        "verification_status": user.get("verification_status"),
        "is_active": bool(user.get("is_active", True)),
        "is_demo": user.get("data_classification") == DATA_SIMULATED,
        "created_at": user.get("created_at"),
    }


@admin_bp.get("/users")
@require_auth(roles={ROLE_SUPER_ADMIN})
def admin_list_users():
    role = (request.args.get("role") or "").strip()
    status = (request.args.get("status") or "").strip()
    q = (request.args.get("q") or "").strip().lower()[:100]
    limit = bounded_int(request.args.get("limit"), 50, 1, USER_PAGE_MAX)
    offset = bounded_int(request.args.get("offset"), 0, 0, 1_000_000)

    users = list_users()
    role_counts: dict[str, int] = {}
    for u in users:
        role_counts[u.get("role") or "unknown"] = role_counts.get(u.get("role") or "unknown", 0) + 1

    def keep(u: dict) -> bool:
        if role and u.get("role") != role:
            return False
        if status == "active" and not u.get("is_active", True):
            return False
        if status == "inactive" and u.get("is_active", True):
            return False
        if status == "pending" and u.get("verification_status") != "pending_verification":
            return False
        if q and q not in f"{u.get('full_name') or ''} {u.get('email') or ''} {u.get('id')}".lower():
            return False
        return True

    matched = [u for u in users if keep(u)]
    matched.sort(key=lambda u: u.get("created_at") or "", reverse=True)
    page = matched[offset : offset + limit]
    return jsonify(
        {
            "users": [_admin_user_row(u) for u in page],
            "total": len(matched),
            "limit": limit,
            "offset": offset,
            "role_counts": role_counts,
        }
    ), 200


@admin_bp.patch("/users/<user_id>/status")
@require_auth(roles={ROLE_SUPER_ADMIN})
def admin_set_user_status(user_id: str):
    """Suspend or reactivate an account. A suspended account's existing sessions stop working at once
    (every request re-reads is_active). Nothing is deleted."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("is_active"), bool):
        return jsonify({"error": "is_active must be true or false", "error_code": "VALIDATION_ERROR"}), 422
    reason = str(data.get("reason") or "").strip()
    if not reason or len(reason) > MAX_ADMIN_REASON_CHARS:
        return jsonify(
            {"error": f"A reason of 1-{MAX_ADMIN_REASON_CHARS} characters is required", "error_code": "VALIDATION_ERROR"}
        ), 422
    if user_id == g.current_user["id"]:
        return jsonify({"error": "You cannot change the status of your own account", "error_code": "SELF_CHANGE_FORBIDDEN"}), 403
    target = get_user(user_id)
    if not target:
        return jsonify({"error": "User not found"}), 404
    if target.get("role") == ROLE_SUPER_ADMIN:
        return jsonify(
            {
                "error": "Super Admin accounts are managed on the server with scripts/create_super_admin.py",
                "error_code": "SUPER_ADMIN_PROTECTED",
            }
        ), 403

    is_active = data["is_active"]
    updated = update_user(user_id, {"is_active": is_active})
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="USER_REACTIVATED" if is_active else "USER_DEACTIVATED",
        resource_type="user",
        resource_id=user_id,
        metadata={"reason": reason},
    )
    return jsonify({"user": _admin_user_row(updated)}), 200


@admin_bp.post("/users/<user_id>/password-reset-link")
@require_auth(roles={ROLE_SUPER_ADMIN})
def admin_password_reset_link(user_id: str):
    """Forgot password without e-mail: a one-time link that the Super Admin gives to the person personally.

    The link is shown once and never stored (only its hash). Making it does not change the password; the
    person chooses the new password. The account is told in the app, and the audit log keeps the reason."""
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "").strip()
    if not reason or len(reason) > MAX_ADMIN_REASON_CHARS:
        return jsonify(
            {"error": f"A reason of 1-{MAX_ADMIN_REASON_CHARS} characters is required", "error_code": "VALIDATION_ERROR"}
        ), 422
    if user_id == g.current_user["id"]:
        return jsonify({"error": "You cannot make a reset link for your own account", "error_code": "SELF_CHANGE_FORBIDDEN"}), 403
    target = get_user(user_id)
    if not target:
        return jsonify({"error": "User not found"}), 404
    blocked = reset_not_allowed(target)
    if blocked:
        code, message = blocked
        return jsonify({"error": message, "error_code": code}), 403
    token, expires_at = create_link_token(target, made_by="admin", actor_user_id=g.current_user["id"])
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="PASSWORD_RESET_LINK_CREATED",
        resource_type="user",
        resource_id=user_id,
        metadata={"reason": reason},
    )
    notify(user_id, "account", "A password reset link was made", "The SMARTCARE administrator made a link to reset your password. If you did not ask for it, tell the administrator.")
    return jsonify({"token": token, "expires_at": expires_at, "valid_minutes": settings.PASSWORD_RESET_TTL_MINUTES}), 201


@admin_bp.get("/audit-logs")
@require_auth(roles={ROLE_SUPER_ADMIN})
def admin_audit_logs():
    action = (request.args.get("action") or "").strip().upper()[:60]
    actor = (request.args.get("actor_user_id") or "").strip()[:80]
    limit = bounded_int(request.args.get("limit"), 50, 1, AUDIT_PAGE_MAX)
    filters = []
    if action:
        filters.append(("action", "==", action))
    if actor:
        filters.append(("actor_user_id", "==", actor))
    logs = firebase_gw.store.query("audit_logs", filters or None, order_by="timestamp", descending=True, limit=limit)
    return jsonify({"audit_logs": logs, "limit": limit}), 200
