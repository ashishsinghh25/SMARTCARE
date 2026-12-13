"""Super Admin: review diagnostic centres and pharmacies before patients can see them."""
from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_SUPER_ADMIN, log_audit, require_auth
from app.services.data_classification import SIMULATED_VERIFICATION_ERROR, is_simulated_document, label_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.nationwide_import_service import sanitize_source_url
from app.services.partner_service import InvalidInput, invalid_input_response, is_listed, item_classification, notify, text_value
from app.services.user_service import get_user, update_user

partner_admin_bp = Blueprint("partner_admin", __name__, url_prefix="/api/admin/partners")
partner_admin_bp.register_error_handler(InvalidInput, invalid_input_response)

# URL name -> (collection, catalogue collection, catalogue link field, label)
PARTNER_TYPES = {
    "lab": ("laboratories", "diagnostic_tests", "lab_id", "Diagnostic centre"),
    "pharmacy": ("pharmacies", "pharmacy_medicines", "pharmacy_id", "Pharmacy"),
}


def _partner_row(kind: str, org: dict) -> dict:
    admin = get_user(org.get("admin_user_id")) or {}
    row = {k: v for k, v in label_document(org).items() if k != "slot_config"}
    return {**row, "partner_type": kind, "partner_label": PARTNER_TYPES[kind][3], "is_listed": is_listed(org), "admin_name": admin.get("full_name")}


@partner_admin_bp.get("")
@require_auth(roles={ROLE_SUPER_ADMIN})
def list_partners():
    rows = [_partner_row(kind, org) for kind, spec in PARTNER_TYPES.items() for org in firebase_gw.store.query(spec[0])]
    order = {"pending_verification": 0, "rejected": 1}
    rows.sort(key=lambda r: (r["is_simulated"], order.get(r.get("verification_status"), 2), r.get("name") or ""))
    pending = sum(1 for r in rows if r.get("verification_status") == "pending_verification" and not r["is_simulated"])
    return jsonify({"partners": rows, "pending": pending}), 200


@partner_admin_bp.patch("/<kind>/<org_id>/verify")
@require_auth(roles={ROLE_SUPER_ADMIN})
def verify_partner(kind: str, org_id: str):
    """Verify (needs an HTTPS link to the evidence) or reject (needs a reason). Also updates the
    administrator's account, which decides whether they may handle bookings and orders."""
    spec = PARTNER_TYPES.get(kind)
    org = firebase_gw.store.get_doc(spec[0], org_id) if spec else None
    if not org:
        return jsonify({"error": "Organisation not found", "error_code": "NOT_FOUND"}), 404
    if is_simulated_document(org):
        return jsonify(SIMULATED_VERIFICATION_ERROR), 409
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    if decision not in {"verify", "reject"}:
        raise InvalidInput("decision must be verify or reject")
    notes = text_value(data, "reviewer_notes", 500, required=decision == "reject", label="Reason")
    evidence = sanitize_source_url(data.get("evidence_reference"))
    verified = decision == "verify"
    if verified and not evidence:
        return jsonify({"error": "A valid HTTPS evidence link is required before an organisation can be verified", "error_code": "EVIDENCE_REQUIRED"}), 422
    if verified and not (org.get("registration_number") or "").strip():
        return jsonify({"error": "The organisation has not entered its registration number yet", "error_code": "REGISTRATION_NUMBER_REQUIRED"}), 422

    status = "verified" if verified else "rejected"
    updated = firebase_gw.store.set_doc(
        spec[0],
        org_id,
        {
            "verification_status": status,
            "is_verified": verified,
            "verification_evidence_reference": evidence if verified else "",
            "reviewer_notes": notes,
            "reviewed_by_user_id": g.current_user["id"],
            "reviewed_at": utc_now_iso(),
        },
        merge=True,
    )
    # Catalogue entries carry the honesty label of their organisation.
    for item in firebase_gw.store.query(spec[1], [(spec[2], "==", org_id)]):
        firebase_gw.store.set_doc(spec[1], item["id"], {"data_classification": item_classification(updated)}, merge=True)
    if org.get("admin_user_id") and (get_user(org["admin_user_id"]) or {}).get("role") != ROLE_SUPER_ADMIN:
        update_user(org["admin_user_id"], {"verification_status": status, "is_verified": verified})
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="PARTNER_VERIFIED" if verified else "PARTNER_REJECTED",
        resource_type=spec[0],
        resource_id=org_id,
    )
    notify(
        org.get("admin_user_id"),
        "verification",
        f"{spec[3]} {'verified' if verified else 'not verified'}",
        "Patients can now find your organisation." if verified else f"Your organisation is not listed. Reason: {notes}",
        resource_id=org_id,
    )
    return jsonify({"partner": _partner_row(kind, updated)}), 200
