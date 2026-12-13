"""Blood donors: voluntary registration, search and requests.

Privacy rules:
- A donor appears in the search only after agreeing to it, and only with blood group, city and PIN code.
- Name and phone number go to one requester, and only after the donor accepted that request. They
  disappear again when the request is closed, has expired or the donor takes the answer back.
- Demo accounts (public password) and real accounts never meet here: each sees only its own kind.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any, Optional

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import log_audit, require_auth
from app.models.schemas import DATA_SIMULATED, DATA_USER_ENTERED
from app.services.data_classification import is_simulated_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, bool_value, current_user_id, date_value, india_now, invalid_input_response, notify, number_value, text_value, timeline_entry
from app.services.user_service import get_user
from app.utils.rate_limit import rate_limit
from app.utils.validation import BLOOD_GROUPS

blood_bp = Blueprint("blood", __name__, url_prefix="/api/blood")

DONORS, REQUESTS, ANSWERS = "blood_donors", "blood_requests", "blood_request_answers"
# Indian guidelines ask for 3 months (men) or 4 months (women) between donations; 4 months fits everyone.
REST_DAYS = 120
MAX_ASKED = 20
MAX_DAYS_AHEAD = 30
PHONE_RE = re.compile(r"\+?[0-9 ()-]{6,20}")

# Red cells: which donor groups a patient can usually receive. The blood bank always cross-checks.
CAN_RECEIVE_FROM = {
    "O-": ("O-",),
    "O+": ("O+", "O-"),
    "A-": ("A-", "O-"),
    "A+": ("A+", "A-", "O+", "O-"),
    "B-": ("B-", "O-"),
    "B+": ("B+", "B-", "O+", "O-"),
    "AB-": ("AB-", "A-", "B-", "O-"),
    "AB+": ("AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-"),
}


@blood_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


def _today() -> date:
    return india_now().date()


def _blood_group(raw: Any) -> str:
    if raw not in BLOOD_GROUPS:
        raise InvalidInput("Choose a blood group from the list")
    return raw


def _pincode(data: dict[str, Any], *, required: bool) -> str:
    value = text_value(data, "pincode", 6, required=required, label="PIN code")
    if value and not re.fullmatch(r"[1-9]\d{5}", value):
        raise InvalidInput("PIN code must have 6 digits")
    return value


def _phone(data: dict[str, Any]) -> str:
    value = text_value(data, "contact_phone", 20, required=True, label="Phone number")
    if not PHONE_RE.fullmatch(value):
        raise InvalidInput("Phone number may contain digits, spaces, + and - only")
    return value


def _my_donor_entry(user_id: str) -> Optional[dict[str, Any]]:
    rows = firebase_gw.store.query(DONORS, [("user_id", "==", user_id)])
    return rows[0] if rows else None


def _rests_until(donor: dict[str, Any]) -> Optional[date]:
    try:
        ready = date.fromisoformat(str(donor.get("last_donation_date"))) + timedelta(days=REST_DAYS)
    except ValueError:
        return None
    return ready if ready > _today() else None


def _findable(donor: dict[str, Any], viewer: dict[str, Any]) -> bool:
    """Available, agreed to be found, rested, and of the viewer's own kind (demo or real)."""
    if not donor.get("is_available") or not donor.get("contact_consent") or _rests_until(donor):
        return False
    owner = get_user(donor.get("user_id"))
    return bool(owner and owner.get("is_active", True)) and is_simulated_document(owner) == is_simulated_document(viewer)


def _matches(donor: dict[str, Any], group: str, compatible: bool, city: str, pincode: str) -> bool:
    if group and donor.get("blood_group") not in (CAN_RECEIVE_FROM[group] if compatible else (group,)):
        return False
    if city and city not in str(donor.get("city") or "").lower():
        return False
    return not pincode or str(donor.get("pincode") or "").startswith(pincode)


# --- Being a donor --------------------------------------------------------------------------------


def _own_view(donor: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if donor is None:
        return None
    fields = ("blood_group", "city", "area", "pincode", "contact_phone", "is_available", "contact_consent", "consent_at", "last_donation_date", "created_at")
    rests = _rests_until(donor)
    return {"donor_id": donor["id"], **{f: donor.get(f) for f in fields}, "rests_until": rests.isoformat() if rests else None}


@blood_bp.get("/donor-profile")
@require_auth()
def my_donor_profile():
    demo = is_simulated_document(g.current_user)
    return jsonify({"donor": _own_view(_my_donor_entry(g.current_user["id"])), "rest_days": REST_DAYS, "is_demo_account": demo}), 200


@blood_bp.put("/donor-profile")
@require_auth()
def save_donor_profile():
    """Register as a donor, or change the entry."""
    data = request.get_json(silent=True) or {}
    user = g.current_user
    if not bool_value(data, "contact_consent", label="Your agreement"):
        raise InvalidInput("To be listed you must agree that others can find you and send requests through SMARTCARE")
    existing = _my_donor_entry(user["id"])
    if existing is None and data.get("is_adult") is not True:
        raise InvalidInput("Please confirm that you are between 18 and 65 years old and feel healthy")
    last = date_value(data["last_donation_date"], "Last donation") if data.get("last_donation_date") else None
    if last and last > _today():
        raise InvalidInput("The last donation cannot be in the future")
    entry = {
        "user_id": user["id"],
        "blood_group": _blood_group(data.get("blood_group")),
        "city": text_value(data, "city", 80, required=True, label="City"),
        "area": text_value(data, "area", 80, label="Area"),
        "pincode": _pincode(data, required=True),
        "contact_phone": _phone(data),
        "is_available": bool_value(data, "is_available", label="Availability"),
        "contact_consent": True,
        "consent_at": (existing or {}).get("consent_at") or utc_now_iso(),
        "last_donation_date": last.isoformat() if last else None,
        "data_classification": DATA_SIMULATED if is_simulated_document(user) else DATA_USER_ENTERED,
    }
    donor_id = existing["id"] if existing else f"donor-{uuid.uuid4().hex[:12]}"
    donor = firebase_gw.store.set_doc(DONORS, donor_id, {"id": donor_id, **entry}, merge=True)
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BLOOD_DONOR_SAVED", resource_type=DONORS, resource_id=donor_id)
    return jsonify({"donor": _own_view(donor), "rest_days": REST_DAYS}), 200 if existing else 201


@blood_bp.delete("/donor-profile")
@require_auth()
def delete_donor_profile():
    """Stop being a donor: the entry is deleted and answers to open requests are taken back."""
    user = g.current_user
    donor = _my_donor_entry(user["id"])
    if not donor:
        return jsonify({"error": "You are not registered as a donor"}), 404
    for answer in firebase_gw.store.query(ANSWERS, [("donor_id", "==", donor["id"])]):
        if answer.get("status") in {"asked", "accepted"}:
            _set_answer(answer, "withdrawn")
    firebase_gw.store.delete_doc(DONORS, donor["id"])
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BLOOD_DONOR_REMOVED", resource_type=DONORS, resource_id=donor["id"])
    return jsonify({"deleted": True}), 200


# --- Search ---------------------------------------------------------------------------------------


@blood_bp.get("/donors")
@require_auth()
def search_blood_donors():
    """Never returns names, phone numbers or addresses."""
    group = (request.args.get("blood_group") or "").strip()
    if group:
        _blood_group(group)
    compatible = request.args.get("compatible") == "true"
    city = (request.args.get("city") or "").strip().lower()
    pincode = (request.args.get("pincode") or "").strip()
    viewer = g.current_user
    out = [
        {
            "donor_id": d["id"],
            "blood_group": d["blood_group"],
            "city": d.get("city"),
            "pincode": d.get("pincode") or None,
            "contact_consent": True,
            "is_me": d.get("user_id") == viewer["id"],
            "is_simulated": is_simulated_document(d),
            "privacy_notice": "Name and phone number stay hidden until the donor accepts your request.",
        }
        for d in firebase_gw.store.query(DONORS)
        if _matches(d, group, compatible, city, pincode) and _findable(d, viewer)
    ]
    return jsonify({"donors": out[:200], "total": len(out), "compatible_groups": list(CAN_RECEIVE_FROM[group]) if group else []}), 200


# --- Requests -------------------------------------------------------------------------------------


def _request_status(req: dict[str, Any]) -> str:
    if req.get("status") == "open" and str(req.get("needed_by") or "") < _today().isoformat():
        return "expired"
    return req.get("status") or "open"


def _answers(request_id: str) -> list[dict[str, Any]]:
    return firebase_gw.store.query(ANSWERS, [("request_id", "==", request_id)])


def _set_answer(answer: dict[str, Any], status: str) -> dict[str, Any]:
    timeline = [*(answer.get("timeline") or []), timeline_entry(status, "donor")]
    return firebase_gw.store.set_doc(ANSWERS, answer["id"], {"status": status, "timeline": timeline}, merge=True)


BASIC_FIELDS = ("id", "blood_group", "include_compatible", "units_needed", "city", "pincode", "hospital_name", "needed_by", "note", "created_at")


def _requester_view(req: dict[str, Any]) -> dict[str, Any]:
    status = _request_status(req)
    answers = _answers(req["id"])
    accepted = []
    for answer in answers:
        if answer.get("status") != "accepted":
            continue
        donor, person = firebase_gw.store.get_doc(DONORS, answer["donor_id"]), get_user(answer.get("donor_user_id"))
        if status == "open" and donor and person:
            accepted.append({"name": person.get("full_name"), "phone": donor.get("contact_phone"), "blood_group": donor.get("blood_group"), "city": donor.get("city")})
    counts = {s: sum(1 for a in answers if a.get("status") == s) for s in ("asked", "accepted", "declined", "withdrawn")}
    return {**{f: req.get(f) for f in BASIC_FIELDS}, "contact_phone": req.get("contact_phone"), "status": status, "donors": accepted, "counts": counts}


def _donor_view(answer: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    status = _request_status(req)
    view = {**{f: req.get(f) for f in BASIC_FIELDS}, "status": status, "my_answer": answer.get("status")}
    if status == "open" and answer.get("status") == "accepted":
        view["requester_name"] = (get_user(req.get("requester_user_id")) or {}).get("full_name")
        view["requester_phone"] = req.get("contact_phone")
    return view


@blood_bp.get("/requests")
@require_auth()
def list_blood_requests():
    uid, store = g.current_user["id"], firebase_gw.store
    mine = [_requester_view(r) for r in store.query(REQUESTS, [("requester_user_id", "==", uid)], order_by="created_at", descending=True, limit=50)]
    for_me = []
    for answer in store.query(ANSWERS, [("donor_user_id", "==", uid)], order_by="created_at", descending=True, limit=50):
        req = store.get_doc(REQUESTS, answer["request_id"])
        if req:
            for_me.append(_donor_view(answer, req))
    return jsonify({"mine": mine, "for_me": for_me}), 200


@blood_bp.post("/requests")
@require_auth()
@rate_limit("blood_request", 5, 3600, key_func=current_user_id, what="blood requests")
def create_blood_request():
    """Ask matching donors. They see where and when blood is needed, but not who asks."""
    data = request.get_json(silent=True) or {}
    user, store = g.current_user, firebase_gw.store
    group = _blood_group(data.get("blood_group"))
    compatible = bool_value(data, "include_compatible") if "include_compatible" in data else False
    city = text_value(data, "city", 80, required=True, label="City")
    pincode = _pincode(data, required=False)
    needed_by = date_value(data.get("needed_by"), "Needed by")
    if not _today() <= needed_by <= _today() + timedelta(days=MAX_DAYS_AHEAD):
        raise InvalidInput(f"Choose a day within the next {MAX_DAYS_AHEAD} days")
    details = {
        "requester_user_id": user["id"],
        "blood_group": group,
        "include_compatible": compatible,
        "units_needed": number_value(data, "units_needed", 1, 10, integer=True, label="Units") if data.get("units_needed") is not None else 1,
        "city": city,
        "pincode": pincode,
        "hospital_name": text_value(data, "hospital_name", 160, required=True, label="Hospital or blood bank"),
        "needed_by": needed_by.isoformat(),
        "note": text_value(data, "note", 300, label="Note"),
        "contact_phone": _phone(data),
        "status": "open",
        "data_classification": DATA_SIMULATED if is_simulated_document(user) else DATA_USER_ENTERED,
    }
    donors = [
        d
        for d in store.query(DONORS, order_by="updated_at", descending=True)
        if d.get("user_id") != user["id"] and _matches(d, group, compatible, city.lower(), "") and _findable(d, user)
    ]
    # The same area first, then the rest of the city.
    donors.sort(key=lambda d: not (pincode and str(d.get("pincode") or "")[:3] == pincode[:3]))
    donors = donors[:MAX_ASKED]
    if not donors:
        return jsonify({"error": "No available donor matches. Try compatible groups or another city, and contact a blood bank.", "error_code": "NO_DONORS"}), 404

    req = store.add_doc(REQUESTS, details, doc_id=f"bld-{uuid.uuid4().hex[:10]}")
    for donor in donors:
        store.add_doc(
            ANSWERS,
            {"request_id": req["id"], "donor_id": donor["id"], "donor_user_id": donor["user_id"], "status": "asked", "timeline": [timeline_entry("asked", "system")]},
            doc_id=f"{req['id']}-{donor['id']}",
        )
        notify(donor["user_id"], "blood", "Somebody needs blood", f"A request in {city} fits your donor entry. Open Blood Donors to answer. Nothing is shared before you accept.", resource_id=req["id"])
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BLOOD_REQUEST_CREATED", resource_type=REQUESTS, resource_id=req["id"], metadata={"donors_asked": len(donors)})
    return jsonify({"blood_request": _requester_view(req)}), 201


@blood_bp.post("/requests/<request_id>/answer")
@require_auth()
def answer_blood_request(request_id: str):
    """The donor accepts (and agrees to share name and number), declines, or takes an acceptance back."""
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    if action not in {"accept", "decline", "withdraw"}:
        raise InvalidInput("action must be accept, decline or withdraw")
    user, store = g.current_user, firebase_gw.store
    rows = [a for a in _answers(request_id) if a.get("donor_user_id") == user["id"]]
    req = store.get_doc(REQUESTS, request_id)
    if not rows or not req:
        return jsonify({"error": "Request not found"}), 404
    answer = rows[0]
    if _request_status(req) != "open":
        return jsonify({"error": "This request is closed", "error_code": "REQUEST_CLOSED"}), 409
    needed = {"accept": {"asked", "declined", "withdrawn"}, "decline": {"asked"}, "withdraw": {"accepted"}}[action]
    if answer.get("status") not in needed or not store.get_doc(DONORS, answer["donor_id"]):
        return jsonify({"error": "This answer is not possible any more. Refresh the page.", "error_code": "INVALID_TRANSITION"}), 409
    if action == "accept" and data.get("share_contact") is not True:
        raise InvalidInput("To accept, agree that your name and phone number are shown to the person who asked")
    answer = _set_answer(answer, {"accept": "accepted", "decline": "declined", "withdraw": "withdrawn"}[action])
    if action == "accept":
        notify(req["requester_user_id"], "blood", "A donor accepted your request", "Open Blood Donors to see how to reach the donor.", resource_id=request_id)
        log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BLOOD_CONTACT_SHARED", resource_type=REQUESTS, resource_id=request_id)
    elif action == "withdraw":
        notify(req["requester_user_id"], "blood", "A donor is no longer available", "A donor took the answer to your blood request back.", resource_id=request_id)
    return jsonify({"request": _donor_view(answer, req)}), 200


@blood_bp.post("/requests/<request_id>/close")
@require_auth()
def close_blood_request(request_id: str):
    data = request.get_json(silent=True) or {}
    outcome = data.get("outcome")
    if outcome not in {"fulfilled", "cancelled"}:
        raise InvalidInput("outcome must be fulfilled or cancelled")
    user, store = g.current_user, firebase_gw.store
    req = store.get_doc(REQUESTS, request_id)
    if not req or req.get("requester_user_id") != user["id"]:
        return jsonify({"error": "Request not found"}), 404
    if req.get("status") != "open":
        return jsonify({"error": "This request is already closed", "error_code": "REQUEST_CLOSED"}), 409
    req = store.set_doc(REQUESTS, request_id, {"status": outcome, "closed_at": utc_now_iso()}, merge=True)
    for answer in _answers(request_id):
        if answer.get("status") == "accepted":
            notify(answer["donor_user_id"], "blood", "Blood request closed", "The request you accepted is closed. Your contact details are hidden again. Thank you for helping.", resource_id=request_id)
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="BLOOD_REQUEST_CLOSED", resource_type=REQUESTS, resource_id=request_id, metadata={"outcome": outcome})
    return jsonify({"blood_request": _requester_view(req)}), 200
