import uuid

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import (
    ROLE_AMBULANCE_DRIVER,
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_STAFF,
    has_role,
    is_super_admin,
    log_audit,
    require_auth,
)
from app.models.schemas import DATA_USER_ENTERED
from app.services import emergency_id_service as emergency_id
from app.services.firebase_service import firebase_gw
from app.services.partner_service import InvalidInput, bool_value, date_value, hides_patient, invalid_input_response, notify, text_value
from app.services.user_service import get_user
from app.utils.rate_limit import rate_limit
from app.utils.validation import BLOOD_GROUPS, profile_fields_problem

patient_bp = Blueprint("patients", __name__, url_prefix="/api/patients")
RESPONDER_ROLES = (ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN, ROLE_STAFF, ROLE_AMBULANCE_DRIVER)
MAX_FAMILY = 20


@patient_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


@patient_bp.get("/profile")
@require_auth(roles={ROLE_PATIENT})
def get_patient_profile():
    return jsonify({"profile": emergency_id.ensure_profile(g.current_user["id"])}), 200


@patient_bp.put("/profile")
@require_auth(roles={ROLE_PATIENT})
def update_patient_profile():
    uid = g.current_user["id"]
    data = request.get_json(silent=True) or {}
    allowed = {
        "date_of_birth",
        "gender",
        "blood_group",
        "allergies",
        "medical_history",
        "existing_conditions",
        "emergency_contacts",
        "address",
        "city",
        "abha_id",
        "emergency_qr_enabled",
    }
    updates = {k: v for k, v in data.items() if k in allowed}
    problem = profile_fields_problem(updates)  # reject malformed values instead of failing later
    if problem:
        return jsonify({"error": problem}), 422
    updates["data_classification"] = DATA_USER_ENTERED
    emergency_id.ensure_profile(uid)
    firebase_gw.store.set_doc("patient_profiles", uid, updates, merge=True)
    prof = emergency_id.ensure_profile(uid)  # the QR code follows its on/off switch
    log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="PATIENT_PROFILE_UPDATED", resource_type="patient_profile", resource_id=uid)
    return jsonify({"profile": prof}), 200


# --- Emergency QR ID (rules: emergency_id_service.py) ---------------------------------------------


@patient_bp.get("/emergency-id")
@require_auth(roles={ROLE_PATIENT})
def get_emergency_id():
    return jsonify({"emergency_id": emergency_id.settings_view(emergency_id.ensure_profile(g.current_user["id"]))}), 200


@patient_bp.put("/emergency-id")
@require_auth(roles={ROLE_PATIENT})
def update_emergency_id():
    """Switch the code on or off and choose what it shows."""
    uid = g.current_user["id"]
    data = request.get_json(silent=True) or {}
    changes: dict = {}
    if "enabled" in data:
        changes["emergency_qr_enabled"] = bool_value(data, "enabled", label="The switch")
    if "public_access" in data:
        changes["emergency_public_access"] = bool_value(data, "public_access", label="Access without sign-in")
    if "notes" in data:
        changes["emergency_notes"] = text_value(data, "notes", emergency_id.MAX_NOTES_CHARS, label="Emergency notes")
    if "share" in data:
        share = data["share"]
        if not isinstance(share, dict) or set(share) - set(emergency_id.SHARE_FIELDS):
            raise InvalidInput("Choose what to show from: " + ", ".join(emergency_id.SHARE_FIELDS))
        current = emergency_id.settings_view(emergency_id.ensure_profile(uid))["share"]
        changes["emergency_share"] = {**current, **{k: bool_value(share, k) for k in share}}
    emergency_id.ensure_profile(uid)
    if changes:
        firebase_gw.store.set_doc("patient_profiles", uid, changes, merge=True)
        log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="EMERGENCY_ID_CHANGED", resource_type="emergency_id", resource_id=uid, metadata={"fields": sorted(changes)})
    return jsonify({"emergency_id": emergency_id.settings_view(emergency_id.ensure_profile(uid))}), 200


@patient_bp.post("/emergency-id/regenerate")
@require_auth(roles={ROLE_PATIENT})
def regenerate_emergency_id():
    uid = g.current_user["id"]
    profile = emergency_id.regenerate(uid)
    log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="EMERGENCY_ID_RENEWED", resource_type="emergency_id", resource_id=uid)
    return jsonify({"emergency_id": emergency_id.settings_view(profile)}), 200


NOT_FOUND = {"error": "This emergency code does not exist or was switched off by its owner.", "error_code": "EMERGENCY_ID_NOT_FOUND"}


def _open_card(token: str):
    """The card for a signed-in responder, or for its owner as a preview. The code itself is never logged."""
    found = emergency_id.lookup(token)
    if not found:
        return jsonify(NOT_FOUND), 404
    user, owner = g.current_user, found["patient_user_id"]
    responder = is_super_admin(user) or has_role(user, *RESPONDER_ROLES)
    if not responder and owner != user["id"] and not found["public_access"]:
        return jsonify({"error": "Patients may only preview their own Emergency QR ID", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    if hides_patient(user, get_user(owner)) and not found["public_access"]:
        return jsonify({"error": "Demo accounts have a public password, so they cannot open the emergency card of a real account.", "error_code": "DEMO_ORGANISATION_PRIVACY"}), 403
    if owner != user["id"]:
        log_audit(actor_user_id=user["id"], actor_role=user["role"], action="EMERGENCY_QR_SCANNED", resource_type="emergency_id", resource_id=owner)
        notify(owner, "emergency_id", "Your emergency ID was opened", f"{user.get('full_name') or 'A responder'} opened your emergency card. If you do not know why, get a new code under Emergency Services.")
    return jsonify(found["card"]), 200


@patient_bp.get("/emergency-qr/<token>")
@require_auth(roles={ROLE_PATIENT, *RESPONDER_ROLES})
def scan_emergency_qr(token: str):
    return _open_card(token)


@patient_bp.post("/emergency-id/lookup")
@require_auth()
def lookup_emergency_id():
    """Same as above with the code in the body, so that it does not appear in server logs."""
    return _open_card(str((request.get_json(silent=True) or {}).get("token") or "").strip())


@patient_bp.post("/emergency-id/public")
@rate_limit("emergency_public", 30, 600, what="emergency code lookups")
def public_emergency_id():
    """For helpers without an account: only when the patient allowed it."""
    found = emergency_id.lookup(str((request.get_json(silent=True) or {}).get("token") or "").strip())
    if not found:
        return jsonify(NOT_FOUND), 404
    if not found["public_access"]:
        return jsonify({"error": "Only signed-in medical staff can open this card.", "error_code": "SIGN_IN_REQUIRED"}), 403
    log_audit(actor_user_id=None, actor_role="public", action="EMERGENCY_QR_SCANNED", resource_type="emergency_id", resource_id=found["patient_user_id"])
    notify(found["patient_user_id"], "emergency_id", "Your emergency ID was opened", "Somebody without an account opened your emergency card. If you do not know why, get a new code under Emergency Services.")
    return jsonify(found["card"]), 200


@patient_bp.get("/family")
@require_auth(roles={ROLE_PATIENT})
def list_family():
    members = firebase_gw.store.query("family_profiles", [("guardian_user_id", "==", g.current_user["id"])])
    return jsonify({"family_members": members}), 200


@patient_bp.post("/family")
@require_auth(roles={ROLE_PATIENT})
def add_family():
    data = request.get_json(silent=True) or {}
    uid = g.current_user["id"]
    problem = profile_fields_problem({"allergies": data.get("allergies"), "existing_conditions": data.get("conditions")})
    if problem:
        raise InvalidInput(problem)
    if data.get("blood_group") and data["blood_group"] not in BLOOD_GROUPS:
        raise InvalidInput("Choose a blood group from the list")
    if len(firebase_gw.store.query("family_profiles", [("guardian_user_id", "==", uid)])) >= MAX_FAMILY:
        raise InvalidInput(f"You can add at most {MAX_FAMILY} family members")
    member = firebase_gw.store.add_doc(
        "family_profiles",
        {
            "guardian_user_id": uid,
            "full_name": text_value(data, "full_name", 120, required=True, label="Name"),
            "relationship": text_value(data, "relationship", 60, required=True, label="Relationship"),
            "date_of_birth": date_value(data["date_of_birth"], "Date of birth").isoformat() if data.get("date_of_birth") else None,
            "blood_group": data.get("blood_group") or None,
            "allergies": data.get("allergies") or [],
            "conditions": data.get("conditions") or [],
            "emergency_contact": text_value(data, "emergency_contact", 200, label="Emergency contact") or None,
            "guardian_consent_confirmed": bool(data.get("guardian_consent_confirmed", True)),
            "data_classification": DATA_USER_ENTERED,
        },
        doc_id=f"fam-{uuid.uuid4().hex[:10]}",
    )
    return jsonify({"family_member": member}), 201


@patient_bp.delete("/family/<member_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_family(member_id: str):
    doc = firebase_gw.store.get_doc("family_profiles", member_id)
    if not doc or doc.get("guardian_user_id") != g.current_user["id"]:
        return jsonify({"error": "Family profile not found"}), 404
    firebase_gw.store.delete_doc("family_profiles", member_id)
    return jsonify({"deleted": True}), 200
