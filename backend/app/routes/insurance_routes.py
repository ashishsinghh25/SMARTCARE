"""Insurance notebook: policies and claims the patient writes down.

Everything here is entered by the patient. SMARTCARE is not connected to any insurer, checks nothing
and never says that a person is covered or that a claim will be paid.
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Any, Optional

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_PATIENT, require_auth
from app.models.schemas import DATA_SIMULATED, DATA_USER_ENTERED
from app.services.data_classification import is_simulated_document
from app.services.firebase_service import firebase_gw
from app.services.partner_service import InvalidInput, date_value, india_now, invalid_input_response, number_value, text_value

insurance_bp = Blueprint("insurance", __name__, url_prefix="/api/insurance")

POLICIES, CLAIMS = "insurance_documents", "insurance_claims"
POLICY_TYPES = ("individual", "family", "employer", "government_scheme", "other")
CLAIM_TYPES = ("cashless", "reimbursement")
CLAIM_STATUSES = ("preparing", "submitted", "more_papers_needed", "approved", "rejected", "paid")
EXPIRING_DAYS = 30
MAX_POLICIES, MAX_CLAIMS, MAX_DOCUMENTS = 20, 100, 10
NOTICE = "You entered these details yourself. SMARTCARE is not connected to any insurer and cannot confirm cover or promise that a claim is paid. Ask your insurer before a treatment."
CLAIM_PAPERS = (
    "Policy or health card and an identity proof",
    "Claim form of your insurer, filled in and signed",
    "Discharge summary and prescriptions",
    "Itemised hospital bill and payment receipts",
    "Test reports and the doctor's advice for admission",
)


@insurance_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


def days_left(policy: dict[str, Any]) -> Optional[int]:
    try:
        return (date.fromisoformat(str(policy.get("expiry_date"))) - india_now().date()).days
    except ValueError:
        return None


def _choice(data: dict[str, Any], key: str, allowed: tuple[str, ...], label: str) -> str:
    if data.get(key) not in allowed:
        raise InvalidInput(f"{label} must be one of: {', '.join(a.replace('_', ' ') for a in allowed)}")
    return data[key]


def _amount(data: dict[str, Any], key: str, label: str) -> Optional[float]:
    return None if data.get(key) in (None, "") else number_value(data, key, 0, 1_000_000_000, label=label)


def _day(data: dict[str, Any], key: str, label: str) -> Optional[str]:
    return date_value(data[key], label).isoformat() if data.get(key) else None


def _documents(data: dict[str, Any], user_id: str) -> list[str]:
    ids = data.get("record_ids") or []
    if not isinstance(ids, list) or len(ids) > MAX_DOCUMENTS or not all(isinstance(i, str) for i in ids):
        raise InvalidInput(f"Choose at most {MAX_DOCUMENTS} documents")
    for record_id in ids:
        record = firebase_gw.store.get_doc("medical_records", record_id)
        if not record or record.get("patient_user_id") != user_id:
            raise InvalidInput("One of the documents is not in your health records")
    return list(dict.fromkeys(ids))


def _policy_values(data: dict[str, Any]) -> dict[str, Any]:
    start, expiry = _day(data, "start_date", "Start date"), _day(data, "expiry_date", "End date")
    if start and expiry and expiry < start:
        raise InvalidInput("The end date must be after the start date")
    helpline = text_value(data, "helpline_phone", 20, label="Helpline")
    if helpline and not re.fullmatch(r"\+?[0-9 ()-]{3,20}", helpline):
        raise InvalidInput("Helpline may contain digits, spaces, + and - only")
    return {
        "insurer_name": text_value(data, "insurer_name", 120, required=True, label="Insurance company"),
        "plan_name": text_value(data, "plan_name", 120, label="Plan"),
        "policy_type": _choice(data, "policy_type", POLICY_TYPES, "Type") if data.get("policy_type") else "individual",
        "policy_number": text_value(data, "policy_number", 60, label="Policy number"),
        "sum_insured_inr": _amount(data, "sum_insured_inr", "Sum insured"),
        "start_date": start,
        "expiry_date": expiry,
        "people_covered": text_value(data, "people_covered", 300, label="People covered"),
        "coverage_notes": text_value(data, "coverage_notes", 1000, label="Cover and limits"),
        "helpline_phone": helpline,
        "record_ids": _documents(data, g.current_user["id"]),
    }


POLICY_FIELDS = ("id", "insurer_name", "plan_name", "policy_type", "policy_number", "sum_insured_inr", "start_date", "expiry_date", "people_covered", "coverage_notes", "helpline_phone", "created_at", "updated_at")


def _policy_view(policy: dict[str, Any]) -> dict[str, Any]:
    left = days_left(policy)
    status = "no_end_date" if left is None else "ended" if left < 0 else "ending_soon" if left <= EXPIRING_DAYS else "running"
    records = [firebase_gw.store.get_doc("medical_records", i) for i in policy.get("record_ids") or []]
    return {
        **{f: policy.get(f) for f in POLICY_FIELDS},
        "days_left": left,
        "status": status,
        "documents": [{"id": r["id"], "title": r.get("title")} for r in records if r and r.get("patient_user_id") == policy["patient_user_id"]],
        "source": "entered_by_you",
        "is_verified": False,
    }


def _claim_values(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "claim_type": _choice(data, "claim_type", CLAIM_TYPES, "Kind of claim"),
        "status": _choice(data, "status", CLAIM_STATUSES, "Status"),
        "hospital_name": text_value(data, "hospital_name", 160, required=True, label="Hospital"),
        "claim_number": text_value(data, "claim_number", 60, label="Claim number"),
        "amount_claimed_inr": _amount(data, "amount_claimed_inr", "Amount claimed"),
        "amount_approved_inr": _amount(data, "amount_approved_inr", "Amount approved"),
        "submitted_on": _day(data, "submitted_on", "Sent on"),
        "notes": text_value(data, "notes", 500, label="Notes"),
    }


def _mine(collection: str, doc_id: str) -> Optional[dict[str, Any]]:
    doc = firebase_gw.store.get_doc(collection, doc_id)
    return doc if doc and doc.get("patient_user_id") == g.current_user["id"] else None


def _list_mine(collection: str) -> list[dict[str, Any]]:
    return firebase_gw.store.query(collection, [("patient_user_id", "==", g.current_user["id"])], order_by="created_at", descending=True)


def _claim_view(claim: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in claim.items() if k != "patient_user_id"}


@insurance_bp.get("")
@require_auth(roles={ROLE_PATIENT})
def list_insurance():
    return jsonify(
        {
            "policies": [_policy_view(p) for p in _list_mine(POLICIES)],
            "claims": [_claim_view(c) for c in _list_mine(CLAIMS)],
            "claim_papers": list(CLAIM_PAPERS),
            "notice": NOTICE,
        }
    ), 200


@insurance_bp.post("/policies")
@require_auth(roles={ROLE_PATIENT})
def add_policy():
    values = _policy_values(request.get_json(silent=True) or {})
    if len(_list_mine(POLICIES)) >= MAX_POLICIES:
        raise InvalidInput(f"You can keep at most {MAX_POLICIES} policies")
    user = g.current_user
    kind = DATA_SIMULATED if is_simulated_document(user) else DATA_USER_ENTERED
    policy = firebase_gw.store.add_doc(POLICIES, {"patient_user_id": user["id"], **values, "data_classification": kind}, doc_id=f"ins-{uuid.uuid4().hex[:10]}")
    return jsonify({"policy": _policy_view(policy)}), 201


@insurance_bp.put("/policies/<policy_id>")
@require_auth(roles={ROLE_PATIENT})
def change_policy(policy_id: str):
    if not _mine(POLICIES, policy_id):
        return jsonify({"error": "Policy not found"}), 404
    policy = firebase_gw.store.set_doc(POLICIES, policy_id, _policy_values(request.get_json(silent=True) or {}), merge=True)
    return jsonify({"policy": _policy_view(policy)}), 200


@insurance_bp.delete("/policies/<policy_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_policy(policy_id: str):
    if not _mine(POLICIES, policy_id):
        return jsonify({"error": "Policy not found"}), 404
    if any(c.get("policy_id") == policy_id for c in _list_mine(CLAIMS)):
        return jsonify({"error": "Delete the claims of this policy first", "error_code": "HAS_CLAIMS"}), 409
    firebase_gw.store.delete_doc(POLICIES, policy_id)
    return jsonify({"deleted": True}), 200


@insurance_bp.post("/claims")
@require_auth(roles={ROLE_PATIENT})
def add_claim():
    data = request.get_json(silent=True) or {}
    policy = _mine(POLICIES, str(data.get("policy_id") or ""))
    if not policy:
        raise InvalidInput("Choose one of your policies")
    values = _claim_values(data)
    if len(_list_mine(CLAIMS)) >= MAX_CLAIMS:
        raise InvalidInput(f"You can keep at most {MAX_CLAIMS} claims")
    claim = firebase_gw.store.add_doc(CLAIMS, {"patient_user_id": g.current_user["id"], "policy_id": policy["id"], **values}, doc_id=f"icl-{uuid.uuid4().hex[:10]}")
    return jsonify({"claim": _claim_view(claim)}), 201


@insurance_bp.put("/claims/<claim_id>")
@require_auth(roles={ROLE_PATIENT})
def change_claim(claim_id: str):
    if not _mine(CLAIMS, claim_id):
        return jsonify({"error": "Claim not found"}), 404
    claim = firebase_gw.store.set_doc(CLAIMS, claim_id, _claim_values(request.get_json(silent=True) or {}), merge=True)
    return jsonify({"claim": _claim_view(claim)}), 200


@insurance_bp.delete("/claims/<claim_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_claim(claim_id: str):
    if not _mine(CLAIMS, claim_id):
        return jsonify({"error": "Claim not found"}), 404
    firebase_gw.store.delete_doc(CLAIMS, claim_id)
    return jsonify({"deleted": True}), 200
