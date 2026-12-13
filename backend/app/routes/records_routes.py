import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN, ROLE_PATIENT, has_role, log_audit, require_auth
from app.models.schemas import DATA_USER_ENTERED
from app.services.data_classification import is_bookable_doctor, is_simulated_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.ocr_service import extract_text
from app.services.partner_service import hides_patient, notify, parse_iso
from app.services.user_service import get_user
from app.services.vault_service import delete_encrypted_file, file_response, read_encrypted_file, store_encrypted_file
from app.utils.file_validation import UploadRejected, safe_filename, validate_upload

records_bp = Blueprint("records", __name__, url_prefix="/api/records")

# Only clinicians may be granted access to a record (they are the roles allowed to download).
SHAREABLE_ROLES = (ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN)


def _form_text(name: str, default: str, max_len: int) -> str:
    return (request.form.get(name) or default).strip()[:max_len]


def _owner_view(record: dict) -> dict:
    """A record as its owner sees it, without the internal name of the stored file."""
    return {k: v for k, v in record.items() if k not in {"storage_key", "storage_backend", "checksum_sha256"}}


# --- Consent ------------------------------------------------------------------------------------


def _is_active(consent: dict) -> bool:
    """A consent counts until it is revoked or its end date has passed."""
    if consent.get("status") != "active":
        return False
    ends = parse_iso(consent.get("expires_at"))
    return ends is None or ends > datetime.now(timezone.utc)


def _active_consents(record_id: str, grantee_user_id: str) -> list[dict]:
    rows = firebase_gw.store.query("consent_records", [("record_id", "==", record_id), ("grantee_user_id", "==", grantee_user_id)])
    return [c for c in rows if _is_active(c)]


def _may_open(record: dict, user: dict) -> bool:
    """The owner, or a clinician with an active consent for exactly this record."""
    if record.get("patient_user_id") == user["id"]:
        return True
    return user["id"] in (record.get("shared_with") or []) and bool(_active_consents(record["id"], user["id"]))


@records_bp.get("")
@require_auth(roles={ROLE_PATIENT})
def list_records():
    category = (request.args.get("category") or "").strip()
    q = (request.args.get("q") or "").strip().lower()
    recs = firebase_gw.store.query("medical_records", [("patient_user_id", "==", g.current_user["id"])])
    out = []
    for r in recs:
        if category and r.get("category") != category:
            continue
        if q and q not in f"{r.get('title', '')} {r.get('provider_name', '')}".lower():
            continue
        out.append(_owner_view(r))
    return jsonify({"records": out}), 200


@records_bp.get("/shared-with-me")
@require_auth(roles=set(SHAREABLE_ROLES))
def list_shared_with_me():
    """Records patients have shared with this clinician through an active consent.

    Returns descriptive fields only. The file itself is fetched with /download, which checks the
    consent again and writes an audit entry. OCR text and storage keys are never included.
    """
    uid = g.current_user["id"]
    items = []
    for consent in firebase_gw.store.query("consent_records", [("grantee_user_id", "==", uid)]):
        if not _is_active(consent) or not consent.get("record_id"):
            continue
        rec = firebase_gw.store.get_doc("medical_records", consent["record_id"])
        if not rec or uid not in (rec.get("shared_with") or []):
            continue
        patient = get_user(rec.get("patient_user_id"))
        if hides_patient(g.current_user, patient):
            continue
        items.append(
            {
                "record_id": rec["id"],
                "consent_id": consent["id"],
                "purpose": consent.get("purpose"),
                "shared_at": consent.get("created_at"),
                "expires_at": consent.get("expires_at"),
                "patient_name": (patient or {}).get("full_name") or "Patient",
                "title": rec.get("title"),
                "category": rec.get("category"),
                "record_date": rec.get("record_date"),
                "provider_name": rec.get("provider_name"),
                "file_name": rec.get("file_name"),
                "file_size_bytes": rec.get("file_size_bytes"),
            }
        )
    items.sort(key=lambda i: i.get("shared_at") or "", reverse=True)
    return jsonify({"records": items}), 200


@records_bp.post("/upload")
@require_auth(roles={ROLE_PATIENT})
def upload_record():
    if "file" not in request.files:
        return jsonify({"error": "No file attached"}), 422
    f = request.files["file"]
    filename = safe_filename(f.filename)
    raw = f.read()
    try:
        mime_type = validate_upload(raw, f.filename)
    except UploadRejected as err:
        return jsonify({"error": str(err), "error_code": "UPLOAD_REJECTED"}), 422

    rec_id = f"rec-{uuid.uuid4().hex[:10]}"
    stored = store_encrypted_file(raw, filename, rec_id)

    read = extract_text(raw, filename)
    rec = firebase_gw.store.set_doc(
        "medical_records",
        rec_id,
        {
            "id": rec_id,
            "patient_user_id": g.current_user["id"],
            "title": _form_text("title", filename, 200),
            "category": _form_text("category", "lab_report", 60),
            "provider_name": _form_text("provider_name", "", 200),
            "record_date": _form_text("record_date", utc_now_iso()[:10], 20),
            "mime_type": mime_type,
            **stored,
            "ocr_text_preview": read.text[:500],
            "ocr_source": read.source,
            "shared_with": [],
            "data_classification": DATA_USER_ENTERED,
        },
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="RECORD_UPLOADED", resource_type="medical_records", resource_id=rec_id)
    return jsonify({"record": _owner_view(rec)}), 201


@records_bp.get("/<record_id>/download")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN})
def download_record(record_id: str):
    rec = firebase_gw.store.get_doc("medical_records", record_id)
    if not rec:
        return jsonify({"error": "Record not found"}), 404
    uid = g.current_user["id"]
    if not _may_open(rec, g.current_user):
        return jsonify({"error": "Access denied: patient consent required"}), 403
    if rec["patient_user_id"] != uid and hides_patient(g.current_user, get_user(rec["patient_user_id"])):
        return jsonify({"error": "Demo accounts cannot open the records of non-demo patients"}), 403

    raw = read_encrypted_file(rec)
    if raw is None:
        return jsonify({"error": "Stored file missing"}), 404

    log_audit(
        actor_user_id=uid,
        actor_role=g.current_user["role"],
        action="RECORD_DOWNLOADED",
        resource_type="medical_records",
        resource_id=record_id,
        metadata={"patient_user_id": rec["patient_user_id"]},
    )
    if rec["patient_user_id"] != uid:
        notify(rec["patient_user_id"], "records", "A health record was opened", f"{g.current_user.get('full_name') or 'A clinician'} opened a record you shared. You can stop sharing in Health Records.", resource_id=record_id)
    return file_response(raw, rec)


@records_bp.post("/<record_id>/share")
@require_auth(roles={ROLE_PATIENT})
def share_record(record_id: str):
    rec = firebase_gw.store.get_doc("medical_records", record_id)
    if not rec or rec["patient_user_id"] != g.current_user["id"]:
        return jsonify({"error": "Record not found"}), 404
    data = request.get_json(silent=True) or {}
    grantee_user_id = str(data.get("grantee_user_id") or "").strip()
    if not grantee_user_id:
        return jsonify({"error": "grantee_user_id required"}), 422
    grantee = get_user(grantee_user_id)
    if not grantee or not grantee.get("is_active", True) or not has_role(grantee, *SHAREABLE_ROLES):
        return jsonify({"error": "Records can only be shared with a registered doctor or hospital administrator"}), 422
    if hides_patient(grantee, g.current_user):
        # Anyone can sign in to a demo account, so a non-demo patient's record must never reach one.
        return jsonify({"error": "This is a demo account with a public password. Your own records cannot be shared with it.", "error_code": "DEMO_RECIPIENT"}), 422
    days = data.get("days")
    if days is not None and (isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 365):
        return jsonify({"error": "Choose between 1 and 365 days, or no end date"}), 422
    terms = {
        # The name always comes from the account, so a consent can never name somebody else.
        "grantee_name": str(grantee.get("full_name") or "Clinician")[:120],
        "purpose": " ".join(str(data.get("purpose") or "Medical consultation").split())[:200],
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=days)).isoformat() if days else None,
        "status": "active",
    }

    shared = list(rec.get("shared_with") or [])
    if grantee_user_id not in shared:
        shared.append(grantee_user_id)
    firebase_gw.store.set_doc("medical_records", record_id, {"shared_with": shared}, merge=True)
    existing = _active_consents(record_id, grantee_user_id)
    if existing:
        # Sharing again changes the terms of the same consent. A second one would survive a revocation.
        consent = firebase_gw.store.set_doc("consent_records", existing[0]["id"], terms, merge=True)
    else:
        consent = firebase_gw.store.add_doc(
            "consent_records",
            {"patient_user_id": g.current_user["id"], "grantee_user_id": grantee_user_id, "record_id": record_id, **terms},
            doc_id=f"cns-{uuid.uuid4().hex[:8]}",
        )
        notify(grantee_user_id, "records", "A patient shared a record with you", f"{g.current_user.get('full_name') or 'A patient'} gave you access to a health record. Open it under Shared records.", resource_id=record_id)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=ROLE_PATIENT,
        action="RECORD_SHARED",
        resource_type="medical_records",
        resource_id=record_id,
        metadata={"grantee_user_id": grantee_user_id, "consent_id": consent["id"], "patient_user_id": g.current_user["id"]},
    )
    return jsonify({"consent": consent}), 201


@records_bp.get("/recipients")
@require_auth(roles={ROLE_PATIENT})
def list_recipients():
    """Doctors this patient can share with: bookable ones, those of the patient's own appointments first."""
    visits = {a.get("doctor_id") for a in firebase_gw.store.query("appointments", [("patient_user_id", "==", g.current_user["id"])])}
    out = []
    for doctor in firebase_gw.store.query("doctor_profiles"):
        account = get_user(doctor.get("user_id")) if doctor.get("user_id") and is_bookable_doctor(doctor) else None
        if not account or not account.get("is_active", True) or not has_role(account, *SHAREABLE_ROLES) or hides_patient(account, g.current_user):
            continue
        out.append(
            {
                "user_id": account["id"],
                "name": doctor.get("full_name") or account.get("full_name"),
                "speciality": doctor.get("speciality"),
                "hospital_name": doctor.get("hospital_name"),
                "my_doctor": doctor.get("id") in visits,
                "is_simulated": is_simulated_document(doctor),
            }
        )
    out.sort(key=lambda d: (not d["my_doctor"], d["name"] or ""))
    return jsonify({"recipients": out}), 200


@records_bp.get("/consents")
@require_auth(roles={ROLE_PATIENT})
def list_consents():
    """Who may open which record, until when. Ended consents stay visible as history."""
    titles = {r["id"]: r.get("title") for r in firebase_gw.store.query("medical_records", [("patient_user_id", "==", g.current_user["id"])])}
    out = []
    for c in firebase_gw.store.query("consent_records", [("patient_user_id", "==", g.current_user["id"])]):
        if not c.get("record_id"):
            continue  # the ABHA link has its own page
        status = "active" if _is_active(c) else "revoked" if c.get("status") == "revoked" else "expired"
        out.append(
            {
                "id": c["id"],
                "record_id": c["record_id"],
                "record_title": titles.get(c["record_id"]) or c.get("record_title") or "Deleted record",
                "grantee_name": c.get("grantee_name"),
                "purpose": c.get("purpose"),
                "status": status,
                "shared_at": c.get("created_at"),
                "expires_at": c.get("expires_at"),
                "revoked_at": c.get("revoked_at"),
            }
        )
    out.sort(key=lambda c: c["shared_at"] or "", reverse=True)
    out.sort(key=lambda c: c["status"] != "active")  # active ones first, each group newest first
    return jsonify({"consents": out}), 200


_LOG_WORDS = {
    "RECORD_UPLOADED": "added",
    "RECORD_DOWNLOADED": "opened",
    "RECORD_SHARED": "shared",
    "RECORD_DELETED": "deleted",
    "LAB_REPORT_UPLOADED": "added",
    "LAB_REPORT_DOWNLOADED": "opened",
}


@records_bp.get("/access-log")
@require_auth(roles={ROLE_PATIENT})
def record_access_log():
    """Every time one of the patient's records was added, shared or opened, and by whom."""
    uid = g.current_user["id"]
    titles = {r["id"]: r.get("title") for r in firebase_gw.store.query("medical_records", [("patient_user_id", "==", uid)])}
    names: dict[str, str] = {uid: "You"}
    out = []
    for log in firebase_gw.store.query("audit_logs", [("resource_type", "==", "medical_records")], order_by="timestamp", descending=True):
        record_id = log.get("resource_id")
        mine = record_id in titles or log.get("actor_user_id") == uid or (log.get("metadata") or {}).get("patient_user_id") == uid
        if not mine or log.get("action") not in _LOG_WORDS:
            continue
        actor = log.get("actor_user_id") or ""
        if actor not in names:
            names[actor] = (get_user(actor) or {}).get("full_name") or "A former account"
        out.append({"at": log.get("timestamp"), "action": _LOG_WORDS[log["action"]], "by": names[actor], "record_title": titles.get(record_id) or "a deleted record"})
        if len(out) >= 100:
            break
    return jsonify({"entries": out}), 200


@records_bp.patch("/consents/<consent_id>/revoke")
@require_auth(roles={ROLE_PATIENT})
def revoke_consent(consent_id: str):
    cns = firebase_gw.store.get_doc("consent_records", consent_id)
    if not cns or cns["patient_user_id"] != g.current_user["id"]:
        return jsonify({"error": "Consent not found"}), 404
    ended = {"status": "revoked", "revoked_at": utc_now_iso()}
    firebase_gw.store.set_doc("consent_records", consent_id, ended, merge=True)
    if cns.get("record_id"):
        for twin in _active_consents(cns["record_id"], cns.get("grantee_user_id") or ""):
            firebase_gw.store.set_doc("consent_records", twin["id"], ended, merge=True)
        rec = firebase_gw.store.get_doc("medical_records", cns["record_id"])
        if rec:
            shared = [u for u in (rec.get("shared_with") or []) if u != cns.get("grantee_user_id")]
            firebase_gw.store.set_doc("medical_records", cns["record_id"], {"shared_with": shared}, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="CONSENT_REVOKED", resource_type="consent_records", resource_id=consent_id)
    return jsonify({"status": "revoked"}), 200


@records_bp.delete("/<record_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_record(record_id: str):
    rec = firebase_gw.store.get_doc("medical_records", record_id)
    if not rec or rec["patient_user_id"] != g.current_user["id"]:
        return jsonify({"error": "Record not found"}), 404
    delete_encrypted_file(rec)
    for consent in firebase_gw.store.query("consent_records", [("record_id", "==", record_id)]):
        if consent.get("status") == "active":
            firebase_gw.store.set_doc("consent_records", consent["id"], {"status": "revoked", "revoked_at": utc_now_iso(), "record_title": rec.get("title")}, merge=True)
    firebase_gw.store.delete_doc("medical_records", record_id)
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="RECORD_DELETED", resource_type="medical_records", resource_id=record_id)
    return jsonify({"deleted": True}), 200
