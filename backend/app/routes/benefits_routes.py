import json
import re
import secrets
import uuid
from datetime import date, timedelta

from flask import Blueprint, g, jsonify, request

from app.config.settings import settings
from app.middleware.auth_middleware import (
    ROLE_DIAGNOSTIC_ADMIN,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_PHARMACY_ADMIN,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    is_super_admin,
    log_audit,
    require_auth,
)
from app.models.schemas import DATA_SIMULATED, DATA_USER_ENTERED
from app.services.access_control import clinical_staff_hospital_ids, managed_hospital_ids, managed_lab_ids, managed_pharmacy_ids
from app.services.data_classification import is_simulated_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.otp_service import (
    OTP_LOCKED,
    OTP_OK,
    check_code,
    issue_code,
    otp_delivery_available,
    otp_delivery_not_configured_response,
)
from app.services.partner_service import InvalidInput, date_value, hides_patient, india_now, invalid_input_response, notify, notify_admins, text_value
from app.services.user_service import get_user
from app.utils.rate_limit import check_limits, rate_limit

benefits_bp = Blueprint("benefits", __name__, url_prefix="/api")




@benefits_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


def _current_user_id() -> str:
    return g.current_user["id"]


# --- ABHA health ID (practice version) ------------------------------------------------------------
# Nothing here talks to the government ABDM service. What a real connection needs is written down in
# docs/abdm_hfr_integration.md.

ABHA_PARTS = [
    {"part": "Link my ABHA address", "status": "DEMO", "details": "Practised with a code shown on the screen."},
    {"part": "Choose records for my health ID", "status": "DEMO", "details": "Your choice is kept in SMARTCARE only."},
    {"part": "Exchange records with other hospitals through ABDM", "status": "NOT_CONFIGURED", "details": "Needs official ABDM approval and credentials."},
]


def _abha_connection(user_id: str):
    """The connection while it is linked, else None."""
    conn = firebase_gw.store.get_doc("abha_connections", user_id)
    return conn if conn and conn.get("status") == "verified" else None


def _abha_consents(user_id: str) -> list:
    """Consents for the ABHA link. Consents for single records are handled in records_routes.py."""
    return [c for c in firebase_gw.store.query("consent_records", [("patient_user_id", "==", user_id)]) if not c.get("record_id")]


@benefits_bp.get("/abha/status")
@require_auth(roles={ROLE_PATIENT})
def abha_status():
    uid = g.current_user["id"]
    conn = _abha_connection(uid)
    typed = (firebase_gw.store.get_doc("patient_profiles", uid) or {}).get("abha_id")
    return jsonify(
        {
            "linked": bool(conn),
            "abha_connection": conn,
            # An address typed at registration was never checked, so it is only a suggestion for the form.
            "unverified_abha_id": typed or None,
            "consents": _abha_consents(uid),
            "parts": ABHA_PARTS,
            "notice": "Practice version of ABHA linking. It is not connected to the government ABDM service and proves no identity.",
            "mode": DATA_SIMULATED,
        }
    ), 200


@benefits_bp.put("/abha/records")
@require_auth(roles={ROLE_PATIENT})
def choose_abha_records():
    """Which health records would be shared through the health ID. Simulated: nothing leaves SMARTCARE."""
    uid = g.current_user["id"]
    if not _abha_connection(uid):
        return jsonify({"error": "Link your ABHA address first", "error_code": "ABHA_NOT_LINKED"}), 409
    ids = (request.get_json(silent=True) or {}).get("record_ids")
    if not isinstance(ids, list) or len(ids) > 200 or not all(isinstance(i, str) for i in ids):
        raise InvalidInput("record_ids must be a list of your health records")
    own = {r["id"] for r in firebase_gw.store.query("medical_records", [("patient_user_id", "==", uid)])}
    if set(ids) - own:
        raise InvalidInput("One of these records is not yours")
    conn = firebase_gw.store.set_doc("abha_connections", uid, {"linked_record_ids": list(dict.fromkeys(ids))}, merge=True)
    log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="ABHA_RECORDS_CHOSEN", resource_type="abha_connections", resource_id=uid, metadata={"count": len(ids)})
    return jsonify({"abha_connection": conn, "mode": DATA_SIMULATED}), 200


@benefits_bp.post("/abha/link")
@require_auth(roles={ROLE_PATIENT})
def abha_link():
    data = request.get_json(silent=True) or {}
    action = data.get("action", "initiate")
    uid = g.current_user["id"]

    if action == "initiate":
        abha_id = str(data.get("abha_id") or "").strip()
        if not re.match(r"^[a-zA-Z0-9._-]{3,50}@[a-zA-Z0-9._-]{2,20}$", abha_id):
            return jsonify({"error": "Invalid ABHA address format (e.g., name@abdm or name@sbx)"}), 422
        limited = check_limits([("abha_otp_request", uid, 5, 900)], "ABHA code requests")
        if limited is not None:
            return limited
        # This route does not call ABDM yet: the code can only be shown in explicit demo mode.
        if not otp_delivery_available():
            return otp_delivery_not_configured_response("ABDM")
        txn = f"abdm-{secrets.token_hex(6)}"
        # The transaction is bound to this patient: nobody else can complete it with the code.
        otp = issue_code(f"abdm:{txn}", f"{uid}:{abha_id}", extra={"uid": uid, "abha_id": abha_id})
        return jsonify(
            {
                "txn_id": txn,
                "dev_otp_preview": otp,
                "mode": DATA_SIMULATED,
                "message": "DEMO MODE: ABHA linking is simulated; the code is shown here because ABDM is not connected.",
            }
        ), 200

    limited = check_limits([("abha_otp_verify", uid, 10, 900)], "ABHA verification attempts")
    if limited is not None:
        return limited
    txn_id = str(data.get("txn_id") or "")
    key = f"abdm:{txn_id}"
    pending = firebase_gw.store.get_ephemeral(key)
    if not isinstance(pending, dict) or pending.get("uid") != uid:
        return jsonify({"error": "ABDM transaction expired"}), 400
    abha_id = pending["abha_id"]
    result, _entry = check_code(key, f"{uid}:{abha_id}", data.get("otp_code"))
    if result == OTP_LOCKED:
        return jsonify({"error": "Too many wrong codes. Start ABHA linking again.", "error_code": "OTP_LOCKED"}), 400
    if result != OTP_OK:
        return jsonify({"error": "Invalid ABDM OTP"}), 400

    conn = firebase_gw.store.set_doc(
        "abha_connections",
        uid,
        {
            "patient_user_id": uid,
            "abha_id": abha_id,
            "verification_method": "abdm_otp_sandbox",
            "status": "verified",
            "linked_at": utc_now_iso(),
            "linked_record_ids": [],
            "data_classification": DATA_SIMULATED,
        },
    )
    _end_abha_consents(uid)  # linking again replaces the older consent
    firebase_gw.store.add_doc(
        "consent_records",
        {
            "patient_user_id": uid,
            "grantee_name": "SMARTCARE ABDM Consent Manager (Sandbox)",
            "purpose": "Consent-based PHR linking",
            "status": "active",
        },
    )
    log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="ABHA_LINKED", resource_type="abha_connections", resource_id=uid)
    return jsonify({"linked": True, "abha_connection": conn}), 200


def _end_abha_consents(user_id: str) -> None:
    for consent in _abha_consents(user_id):
        if consent.get("status") == "active":
            firebase_gw.store.set_doc("consent_records", consent["id"], {"status": "revoked", "revoked_at": utc_now_iso()}, merge=True)


@benefits_bp.post("/abha/revoke")
@require_auth(roles={ROLE_PATIENT})
def abha_revoke():
    """Unlink: the connection, its consent and the chosen records all end."""
    uid = g.current_user["id"]
    if _abha_connection(uid):
        firebase_gw.store.set_doc("abha_connections", uid, {"status": "revoked", "revoked_at": utc_now_iso(), "linked_record_ids": []}, merge=True)
        log_audit(actor_user_id=uid, actor_role=ROLE_PATIENT, action="ABHA_UNLINKED", resource_type="abha_connections", resource_id=uid)
    _end_abha_consents(uid)
    return jsonify({"linked": False, "status": "revoked"}), 200


# --- Offers (benefits): catalogue and wallet --------------------------------------------------------
# An offer belongs to one provider. Only that provider can mark its codes as used.

PROVIDERS = {"hospital": "hospitals", "laboratory": "laboratories", "pharmacy": "pharmacies"}
OFFER_NOTICE = "The provider decides whether you can use an offer. SMARTCARE does not guarantee a discount or any government benefit."
MAX_WAITING_OFFERS = 10
PROVIDER_ROLES = {ROLE_HOSPITAL_ADMIN, ROLE_DIAGNOSTIC_ADMIN, ROLE_PHARMACY_ADMIN}


def _today() -> str:
    return india_now().date().isoformat()


def _is_over(item: dict) -> bool:
    return bool(item.get("valid_until")) and str(item["valid_until"]) < _today()


def _my_providers(user: dict, *, admin_only: bool = False) -> dict:
    hospitals = managed_hospital_ids(user) if admin_only else clinical_staff_hospital_ids(user)
    return {"hospital": hospitals, "laboratory": managed_lab_ids(user), "pharmacy": managed_pharmacy_ids(user)}


def _is_mine(item: dict, providers: dict) -> bool:
    return bool(item.get("provider_id")) and item["provider_id"] in providers.get(item.get("provider_type") or "", set())


@benefits_bp.get("/benefits")
@require_auth()
def list_benefits():
    uid = g.current_user["id"]
    has_abha = _abha_connection(uid) is not None
    taken = {c.get("benefit_id") for c in firebase_gw.store.query("benefit_claims", [("patient_user_id", "==", uid)])}
    out = []
    for o in firebase_gw.store.query("benefits", [("status", "==", "approved")]):
        if _is_over(o):
            continue
        view = {k: v for k, v in o.items() if k != "created_by_user_id"}
        out.append({**view, "eligible": not o.get("requires_abha") or has_abha, "already_claimed": o["id"] in taken, "is_simulated": is_simulated_document(o)})
    return jsonify({"benefits": out, "notice": OFFER_NOTICE}), 200


@benefits_bp.post("/benefits/claim")
@require_auth(roles={ROLE_PATIENT})
def claim_benefit():
    data = request.get_json(silent=True) or {}
    benefit_id = str(data.get("benefit_id") or "")
    offer = firebase_gw.store.get_doc("benefits", benefit_id)
    if not offer or offer.get("status") != "approved" or _is_over(offer):
        return jsonify({"error": "Benefit offer not found"}), 404

    uid = g.current_user["id"]
    if offer.get("requires_abha") and not _abha_connection(uid):
        return jsonify({"error": "Verified ABHA consent link is required for this offer"}), 403

    def txn(store):
        if store.query("benefit_claims", [("patient_user_id", "==", uid), ("benefit_id", "==", benefit_id)]):
            return None
        code = f"SC-BEN-{secrets.token_hex(4).upper()}"
        claim = store.add_doc(
            "benefit_claims",
            {
                "benefit_id": benefit_id,
                "benefit_title": offer["title"],
                "provider_name": offer["provider_name"],
                "provider_type": offer.get("provider_type"),
                "provider_id": offer.get("provider_id"),
                "terms": offer.get("terms"),
                "valid_until": offer.get("valid_until"),
                "patient_user_id": uid,
                "claim_code": code,
                "qr_payload": json.dumps({"claim_code": code, "benefit_id": benefit_id}),
                "status": "approved",
                "offer_label": offer.get("offer_label", "DEMONSTRATION OFFER"),
            },
            doc_id=f"clm-{uuid.uuid4().hex[:10]}",
        )
        store.add_doc("benefit_wallet", claim, doc_id=claim["id"])
        return claim

    claim = firebase_gw.store.run_atomic(txn)
    if claim is None:
        return jsonify({"error": "You already have this offer. Each person can use it once.", "error_code": "ALREADY_CLAIMED"}), 409
    return jsonify({"claim": claim}), 201


@benefits_bp.get("/benefits/wallet")
@require_auth(roles={ROLE_PATIENT})
def benefit_wallet():
    """Offers I took: ready to use, used (with date) and expired."""
    items = firebase_gw.store.query("benefit_wallet", [("patient_user_id", "==", g.current_user["id"])], order_by="created_at", descending=True)
    out = []
    for item in items:
        state = "used" if item.get("status") == "redeemed" else "expired" if _is_over(item) else "ready"
        out.append({**{k: v for k, v in item.items() if k != "redeemed_by_user_id"}, "state": state})
    counts = {s: sum(1 for i in out if i["state"] == s) for s in ("ready", "used", "expired")}
    return jsonify({"wallet": out, "counts": counts, "notice": OFFER_NOTICE}), 200


@benefits_bp.post("/benefits/redeem")
@require_auth(roles={*PROVIDER_ROLES, ROLE_STAFF, ROLE_SUPER_ADMIN}, require_verified=True)
# Claim codes are short; limiting attempts stops anyone from guessing other patients' codes.
@rate_limit("benefit_redeem", 30, 600, key_func=_current_user_id, what="redemption attempts")
def redeem_benefit():
    data = request.get_json(silent=True) or {}
    code = str(data.get("claim_code") or "").strip().upper()
    if not code:
        return jsonify({"error": "claim_code is required"}), 422
    user = g.current_user
    providers = _my_providers(user)

    def txn(store):
        matches = store.query("benefit_claims", [("claim_code", "==", code)])
        if not matches:
            return None, ("Claim code not found", "NOT_FOUND", 404)
        claim = matches[0]
        if not claim.get("provider_id"):  # taken before offers knew their provider
            offer = store.get_doc("benefits", claim.get("benefit_id") or "") or {}
            claim = {**claim, "provider_id": offer.get("provider_id"), "provider_type": offer.get("provider_type")}
        if not is_super_admin(user) and not _is_mine(claim, providers):
            return None, (f"This offer belongs to {claim.get('provider_name')}. Only they can accept the code.", "NOT_YOUR_OFFER", 403)
        if claim["status"] == "redeemed":
            return None, ("Benefit already redeemed", "ALREADY_USED", 400)
        if _is_over(claim):
            return None, (f"This offer ended on {claim['valid_until']}", "OFFER_EXPIRED", 409)
        changes = {"status": "redeemed", "redeemed_at": utc_now_iso(), "redeemed_by_user_id": user["id"]}
        if store.get_doc("benefit_wallet", claim["id"]):
            store.set_doc("benefit_wallet", claim["id"], changes, merge=True)
        return store.set_doc("benefit_claims", claim["id"], changes, merge=True), None

    claim, problem = firebase_gw.store.run_atomic(txn)
    if problem:
        return jsonify({"error": problem[0], "error_code": problem[1]}), problem[2]
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BENEFIT_REDEEMED", resource_type="benefit_claims", resource_id=claim["id"])
    notify(claim["patient_user_id"], "benefit", "Offer used", f"{claim.get('provider_name')} marked your offer code as used.", resource_id=claim["id"])
    patient = get_user(claim["patient_user_id"])
    name = None if hides_patient(user, patient) else (patient or {}).get("full_name")
    return jsonify({"claim_code": code, "status": "redeemed", "benefit_title": claim.get("benefit_title"), "terms": claim.get("terms"), "patient_name": name}), 200


# --- Offers of a provider ---------------------------------------------------------------------------


def _offer_row(offer: dict) -> dict:
    claims = firebase_gw.store.query("benefit_claims", [("benefit_id", "==", offer["id"])])
    used = sorted((c for c in claims if c.get("status") == "redeemed"), key=lambda c: c.get("redeemed_at") or "", reverse=True)
    return {
        **{k: offer.get(k) for k in ("id", "title", "description", "terms", "valid_until", "status", "provider_name", "offer_label", "created_at")},
        "is_over": _is_over(offer),
        "claimed": len(claims),
        "used": len(used),
        "uses": [{"code": f"...{str(c.get('claim_code'))[-4:]}", "used_at": c.get("redeemed_at")} for c in used[:20]],
    }


@benefits_bp.get("/benefits/offers")
@require_auth(roles={*PROVIDER_ROLES, ROLE_STAFF})
def list_own_offers():
    providers = _my_providers(g.current_user)
    rows = [_offer_row(o) for o in firebase_gw.store.query("benefits", order_by="created_at", descending=True) if _is_mine(o, providers)]
    return jsonify({"offers": rows}), 200


@benefits_bp.post("/benefits/offers")
@require_auth(roles=PROVIDER_ROLES, require_verified=True)
def submit_offer():
    """A provider proposes an offer. Patients see it after a Super Admin approved it."""
    user, store = g.current_user, firebase_gw.store
    data = request.get_json(silent=True) or {}
    org, kind = None, ""
    for kind, ids in _my_providers(user, admin_only=True).items():
        org = next((doc for doc in (store.get_doc(PROVIDERS[kind], i) for i in sorted(ids)) if doc), None)
        if org:
            break
    if not org:
        return jsonify({"error": "Complete your organisation's profile first", "error_code": "ORGANISATION_MISSING"}), 409
    valid_until = date_value(data.get("valid_until"), "Valid until")
    if not date.fromisoformat(_today()) <= valid_until <= date.fromisoformat(_today()) + timedelta(days=366):
        raise InvalidInput("Choose an end date within the next year")
    waiting = [o for o in store.query("benefits", [("provider_id", "==", org["id"])]) if o.get("status") == "pending"]
    if len(waiting) >= MAX_WAITING_OFFERS:
        raise InvalidInput("Too many of your offers are waiting for approval")
    demo = is_simulated_document(org) or is_simulated_document(user)
    offer = store.add_doc(
        "benefits",
        {
            "provider_id": org["id"],
            "provider_type": kind,
            "provider_name": org.get("name"),
            "title": text_value(data, "title", 120, required=True, label="Title"),
            "description": text_value(data, "description", 400, required=True, label="Description"),
            "terms": text_value(data, "terms", 400, required=True, label="Conditions"),
            "category": "provider_offer",
            "requires_abha": False,
            "valid_until": valid_until.isoformat(),
            "status": "pending",
            "offer_label": "DEMONSTRATION OFFER" if demo else "OFFER OF THE PROVIDER",
            "created_by_user_id": user["id"],
            "data_classification": DATA_SIMULATED if demo else DATA_USER_ENTERED,
        },
        doc_id=f"ben-{uuid.uuid4().hex[:10]}",
    )
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BENEFIT_SUBMITTED", resource_type="benefits", resource_id=offer["id"])
    notify_admins("benefit", "Offer waiting for approval", f"{org.get('name')} proposed an offer.", resource_id=offer["id"])
    return jsonify({"offer": _offer_row(offer)}), 201


@benefits_bp.post("/benefits/offers/<benefit_id>/withdraw")
@require_auth(roles=PROVIDER_ROLES)
def withdraw_offer(benefit_id: str):
    """No new patients can take the offer. Codes already handed out stay valid until their end date."""
    offer = firebase_gw.store.get_doc("benefits", benefit_id)
    if not offer or not _is_mine(offer, _my_providers(g.current_user, admin_only=True)):
        return jsonify({"error": "Offer not found"}), 404
    offer = firebase_gw.store.set_doc("benefits", benefit_id, {"status": "withdrawn"}, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="BENEFIT_WITHDRAWN", resource_type="benefits", resource_id=benefit_id)
    return jsonify({"offer": _offer_row(offer)}), 200
