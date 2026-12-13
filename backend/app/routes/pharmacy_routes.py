"""Pharmacies: medicine search, prescription-safe DEMO orders and enquiries for patients; catalogue,
stock, prescription review, orders and analytics for the pharmacy's administrator (master prompt §12).

Collections: `pharmacies`, `pharmacy_medicines`, `pharmacy_orders`, `pharmacy_enquiries`.

Prescription safeguards (rules in services/prescription_rules.py, enforced here on the server):
- an order with a prescription-only item is refused unless the patient attaches a prescription;
- it cannot be accepted until the pharmacy has OPENED that prescription and confirmed four checks;
- the need for a prescription is worked out again when the order is accepted;
- controlled substances can be neither listed nor ordered.

Every order is a demonstration order: no payment is taken and nothing is delivered.
"""
import uuid
from typing import Any, Optional

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_PATIENT, ROLE_PHARMACY_ADMIN, log_audit, require_auth
from app.services.access_control import managed_pharmacy_ids
from app.services.data_classification import label_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import (
    DEMO_PRIVACY_ERROR,
    InvalidInput,
    bool_value,
    current_user_id,
    daily_counts,
    hides_patient,
    invalid_input_response,
    is_listed,
    item_classification,
    notify,
    number_value,
    org_profile_changes,
    patient_display_name,
    public_org_view,
    text_value,
    timeline_entry,
)
from app.services.prescription_rules import (
    MEDICINE_FORMS,
    PRESCRIPTION_VALID_DAYS,
    is_controlled,
    may_sell_without_prescription,
    needs_prescription,
    prescription_covers,
    prescription_is_current,
)
from app.services.user_service import get_user
from app.services.vault_service import file_response, read_encrypted_file
from app.utils.rate_limit import rate_limit

pharmacy_bp = Blueprint("pharmacy", __name__, url_prefix="/api")
pharmacy_bp.register_error_handler(InvalidInput, invalid_input_response)

DEMO_ORDER_NOTICE = "DEMO ORDER: no payment is taken and no medicine is delivered. Do not rely on it for real treatment."
PRESCRIPTION_RULE_NOTE = (
    "Anything not on a short list of basic items needs a prescription. The lists are a cautious prototype "
    "set, not the legal drug schedules. Controlled medicines are not available here."
)
MAX_PACKS_PER_ITEM = 10
MAX_ITEMS = 15

# placed -> accepted (stock is taken) -> preparing -> ready -> completed
ORDER_TRANSITIONS = {
    "placed": {"accepted", "rejected"},
    "accepted": {"preparing", "rejected"},
    "preparing": {"ready", "rejected"},
    "ready": {"completed", "rejected"},
}
PATIENT_CANCEL_STATUSES = {"placed", "accepted"}
CLOSED_STATUSES = {"completed", "rejected", "cancelled"}
STATUS_TEXT = {
    "accepted": "was accepted",
    "rejected": "was declined",
    "preparing": "is being prepared",
    "ready": "is ready",
    "completed": "is completed",
}
REVIEW_CHECKS = {
    "patient_matches": "the prescription is for this patient",
    "doctor_details_present": "the doctor's name and details are present",
    "medicines_match": "medicine, strength and quantity match",
    "date_valid": "the prescription is recent enough",
}


def _store():
    return firebase_gw.store


def _not_found(what: str):
    return jsonify({"error": f"{what} not found", "error_code": "NOT_FOUND"}), 404


def _refuse(message: str, code: str, status: int = 409, **extra: Any):
    return jsonify({"error": message, "error_code": code, **extra}), status


def _managed_pharmacy(pharmacy_id: str) -> Optional[dict[str, Any]]:
    return _store().get_doc("pharmacies", pharmacy_id) if pharmacy_id in managed_pharmacy_ids(g.current_user) else None


def _managed_order(order_id: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    order = _store().get_doc("pharmacy_orders", order_id)
    pharmacy = _managed_pharmacy(order["pharmacy_id"]) if order else None
    return (order, pharmacy) if pharmacy else (None, None)


def _availability(med: dict[str, Any]) -> str:
    stock = int(med.get("stock_quantity") or 0)
    if stock <= 0:
        return "out_of_stock"
    return "low_stock" if stock <= int(med.get("low_stock_threshold") or 0) else "in_stock"


def _admin_medicine_view(med: dict[str, Any]) -> dict[str, Any]:
    return {
        **label_document(med),
        "prescription_required": needs_prescription(med),
        "prescription_locked": not may_sell_without_prescription(med.get("generic_name"), med.get("form")),
        "availability": _availability(med),
    }


def _public_medicine_view(med: dict[str, Any], pharmacy: dict[str, Any]) -> dict[str, Any]:
    """Availability only: the exact stock is the pharmacy's own business information."""
    hidden = {"stock_quantity", "low_stock_threshold", "prescription_locked"}
    view = {k: v for k, v in _admin_medicine_view(med).items() if k not in hidden}
    return {**view, "pharmacy_name": pharmacy.get("name"), "pharmacy_city": pharmacy.get("city")}


# ---------------------------------------------------------------------------------------------
# Patients: pharmacies, medicine search, orders
# ---------------------------------------------------------------------------------------------


@pharmacy_bp.get("/pharmacies")
def list_pharmacies():
    city = (request.args.get("city") or "").strip().lower()[:80]
    rows = [p for p in _store().query("pharmacies") if is_listed(p) and (not city or city in (p.get("city") or "").lower())]
    return jsonify({"pharmacies": [public_org_view(p) for p in rows]}), 200


@pharmacy_bp.get("/pharmacies/medicines")
def search_medicines():
    q = (request.args.get("q") or "").strip().lower()[:100]
    city = (request.args.get("city") or "").strip().lower()[:80]
    pharmacy_id = (request.args.get("pharmacy_id") or "").strip()
    in_stock = request.args.get("in_stock") in {"1", "true"}
    pharmacies = {
        p["id"]: p
        for p in _store().query("pharmacies")
        if is_listed(p) and (not pharmacy_id or p["id"] == pharmacy_id) and (not city or city in (p.get("city") or "").lower())
    }
    rows = []
    for med in _store().query("pharmacy_medicines"):
        if med.get("pharmacy_id") not in pharmacies or not med.get("is_active", True) or is_controlled(med.get("name"), med.get("generic_name")):
            continue
        if q and q not in f"{med.get('name', '')} {med.get('generic_name', '')} {med.get('category', '')}".lower():
            continue
        if in_stock and _availability(med) == "out_of_stock":
            continue
        rows.append(_public_medicine_view(med, pharmacies[med["pharmacy_id"]]))
    rows.sort(key=lambda m: ((m.get("name") or "").lower(), m.get("price_inr") or 0))
    return jsonify(
        {
            "medicines": rows[:200],
            "total": len(rows),
            "order_notice": DEMO_ORDER_NOTICE,
            "prescription_note": PRESCRIPTION_RULE_NOTE,
            "prescription_valid_days": PRESCRIPTION_VALID_DAYS,
        }
    ), 200


def _requested_items(data: dict[str, Any], pharmacy_id: str) -> list[dict[str, Any]]:
    """The ordered items with the server's own price and prescription rule (never the browser's)."""
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise InvalidInput("Add at least one medicine to the order")
    if len(raw_items) > MAX_ITEMS:
        raise InvalidInput(f"An order can hold at most {MAX_ITEMS} different items")
    items, seen = [], set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            raise InvalidInput("Each item needs a medicine_id and a quantity")
        med = _store().get_doc("pharmacy_medicines", str(raw.get("medicine_id") or ""))
        if not med or med.get("pharmacy_id") != pharmacy_id or not med.get("is_active", True):
            raise InvalidInput("One of the medicines is not sold by this pharmacy")
        if is_controlled(med.get("name"), med.get("generic_name")):
            raise InvalidInput(f"{med.get('name')} is a controlled medicine and cannot be ordered here")
        if med["id"] in seen:
            raise InvalidInput(f"{med.get('name')} is in the order twice")
        seen.add(med["id"])
        quantity = number_value(raw, "quantity", 1, MAX_PACKS_PER_ITEM, integer=True, label=f"Quantity of {med.get('name')}")
        if int(med.get("stock_quantity") or 0) < quantity:
            raise InvalidInput(f"{med.get('name')} is not available in that quantity right now")
        price = float(med.get("price_inr") or 0)
        items.append(
            {
                "medicine_id": med["id"],
                "name": med.get("name"),
                "generic_name": med.get("generic_name"),
                "strength": med.get("strength") or "",
                "form": med.get("form") or "",
                "pack_size": med.get("pack_size") or "",
                "quantity": quantity,
                "unit_price_inr": price,
                "line_total_inr": round(price * quantity, 2),
                "prescription_required": needs_prescription(med),
            }
        )
    return items


def _attached_prescription(data: dict[str, Any], pharmacy: dict[str, Any], rx_items: list[dict[str, Any]]):
    """Returns (prescription link or None, error response or None)."""
    patient = g.current_user
    rx_id, record_id = str(data.get("prescription_id") or ""), str(data.get("record_id") or "")
    if not rx_id and not record_id:
        if not rx_items:
            return None, None
        names = [i["name"] for i in rx_items]
        return None, _refuse(f"A valid prescription is required for: {', '.join(names)}", "PRESCRIPTION_REQUIRED", 422, items=names)
    if data.get("share_prescription") is not True:
        return None, _refuse("Please agree to share this prescription with the pharmacy", "CONSENT_REQUIRED", 422)
    if hides_patient(pharmacy, patient):
        return None, (jsonify(DEMO_PRIVACY_ERROR), 403)
    if rx_id:
        rx = _store().get_doc("prescriptions", rx_id)
        if not rx or rx.get("patient_user_id") != patient["id"]:
            return None, _not_found("Prescription")
        if not prescription_is_current(rx):
            return None, _refuse(f"This prescription is older than {PRESCRIPTION_VALID_DAYS} days. Please ask your doctor for a new one.", "PRESCRIPTION_EXPIRED", 422)
        missing = [i["name"] for i in rx_items if not prescription_covers(rx, i)]
        if missing:
            return None, _refuse(f"This prescription does not list: {', '.join(missing)}", "PRESCRIPTION_DOES_NOT_COVER", 422, items=missing)
        return {"type": "smartcare_prescription", "id": rx_id, "label": f"SMARTCARE prescription by {rx.get('doctor_name') or 'doctor'}"}, None
    record = _store().get_doc("medical_records", record_id)
    if not record or record.get("patient_user_id") != patient["id"]:
        return None, _not_found("Health Vault document")
    if record.get("category") != "prescription":
        return None, _refuse("Only a document saved as a prescription in your Health Vault can be used", "NOT_A_PRESCRIPTION", 422)
    if read_encrypted_file(record) is None:
        return None, _refuse("The stored file of this document is missing. Please upload it again.", "FILE_MISSING", 422)
    return {"type": "vault_document", "id": record_id, "label": record.get("title") or "Uploaded prescription"}, None


@pharmacy_bp.post("/pharmacies/orders")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("pharmacy_orders", 15, 3600, key_func=current_user_id, what="orders")
def place_order():
    data = request.get_json(silent=True) or {}
    pharmacy = _store().get_doc("pharmacies", str(data.get("pharmacy_id") or ""))
    if not is_listed(pharmacy):
        return _not_found("Pharmacy")
    items = _requested_items(data, pharmacy["id"])
    fulfilment = str(data.get("fulfilment") or "pickup")
    if fulfilment not in {"pickup", "demo_delivery"}:
        raise InvalidInput("fulfilment must be pickup or demo_delivery")
    address = text_value(data, "delivery_address", 300, required=fulfilment == "demo_delivery", label="Delivery address")
    note = text_value(data, "patient_note", 300, label="Note")
    prescription, problem = _attached_prescription(data, pharmacy, [i for i in items if i["prescription_required"]])
    if problem:
        return problem

    order = _store().add_doc(
        "pharmacy_orders",
        {
            "patient_user_id": g.current_user["id"],
            "pharmacy_id": pharmacy["id"],
            "pharmacy_name": pharmacy.get("name"),
            "items": items,
            "total_inr": round(sum(i["line_total_inr"] for i in items), 2),
            "fulfilment": fulfilment,
            "delivery_address": address if fulfilment == "demo_delivery" else "",
            "patient_note": note,
            "prescription": prescription,
            "prescription_status": "pending_review" if prescription else "not_required",
            "prescription_opened_at": None,
            "prescription_review": None,
            "status": "placed",
            "stock_taken": False,
            "timeline": [timeline_entry("placed", "patient")],
            "is_demo_order": True,
            "payment_status": "not_collected",
            "data_classification": item_classification(pharmacy),
        },
        doc_id=f"pord-{uuid.uuid4().hex[:8]}",
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="PHARMACY_ORDER_PLACED", resource_type="pharmacy_orders", resource_id=order["id"], metadata={"prescription_attached": bool(prescription)})
    notify(pharmacy.get("admin_user_id"), "pharmacy_order", "New demo order", f"Order {order['id']} is waiting{' for a prescription check' if prescription else ''}.", resource_id=order["id"])
    return jsonify({"order": _patient_order_view(order), "notice": DEMO_ORDER_NOTICE}), 201


def _patient_order_view(order: dict[str, Any]) -> dict[str, Any]:
    return {**label_document(order), "can_cancel": order.get("status") in PATIENT_CANCEL_STATUSES, "notice": DEMO_ORDER_NOTICE}


@pharmacy_bp.get("/pharmacies/orders")
@require_auth(roles={ROLE_PATIENT})
def my_orders():
    rows = _store().query("pharmacy_orders", [("patient_user_id", "==", g.current_user["id"])], order_by="created_at", descending=True)
    return jsonify({"orders": [_patient_order_view(o) for o in rows], "notice": DEMO_ORDER_NOTICE}), 200


def _return_stock(store, order: dict[str, Any]) -> None:
    if not order.get("stock_taken"):
        return
    for item in order.get("items") or []:
        med = store.get_doc("pharmacy_medicines", item["medicine_id"])
        if med:
            store.set_doc("pharmacy_medicines", med["id"], {"stock_quantity": int(med.get("stock_quantity") or 0) + int(item["quantity"])}, merge=True)


@pharmacy_bp.patch("/pharmacies/orders/<order_id>/cancel")
@require_auth(roles={ROLE_PATIENT})
def cancel_order(order_id: str):
    def cancel(store):
        order = store.get_doc("pharmacy_orders", order_id)
        if not order or order.get("patient_user_id") != g.current_user["id"]:
            return None, None
        if order.get("status") not in PATIENT_CANCEL_STATUSES:
            return order, None
        _return_stock(store, order)
        changes = {"status": "cancelled", "stock_taken": False, "timeline": [*(order.get("timeline") or []), timeline_entry("cancelled", "patient")]}
        return order, store.set_doc("pharmacy_orders", order_id, changes, merge=True)

    order, updated = _store().run_atomic(cancel)
    if not order:
        return _not_found("Order")
    if not updated:
        return _refuse("This order can no longer be cancelled here. Please contact the pharmacy.", "NOT_CANCELLABLE")
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="PHARMACY_ORDER_CANCELLED", resource_type="pharmacy_orders", resource_id=order_id)
    pharmacy = _store().get_doc("pharmacies", order["pharmacy_id"]) or {}
    notify(pharmacy.get("admin_user_id"), "pharmacy_order", "Order cancelled", f"The patient cancelled order {order_id}.", resource_id=order_id)
    return jsonify({"order": _patient_order_view(updated)}), 200


# --- Enquiries ("do you have ...?") ---


@pharmacy_bp.post("/pharmacies/enquiries")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("pharmacy_enquiries", 20, 3600, key_func=current_user_id, what="enquiries")
def submit_pharmacy_enquiry():
    data = request.get_json(silent=True) or {}
    if not data.get("pharmacy_id") or not data.get("medicine_query"):
        return jsonify({"error": "pharmacy_id and medicine_query required", "error_code": "VALIDATION_ERROR"}), 422
    pharmacy = _store().get_doc("pharmacies", str(data["pharmacy_id"]))
    if not is_listed(pharmacy):
        return _not_found("Pharmacy")
    enq = _store().add_doc(
        "pharmacy_enquiries",
        {
            "patient_user_id": g.current_user["id"],
            "pharmacy_id": pharmacy["id"],
            "pharmacy_name": pharmacy.get("name"),
            "medicine_query": text_value(data, "medicine_query", 300, required=True, label="Question"),
            "status": "pending_pharmacy_confirmation",
            "note": "Availability must be confirmed by the participating pharmacy.",
            "data_classification": item_classification(pharmacy),
        },
        doc_id=f"penq-{uuid.uuid4().hex[:8]}",
    )
    notify(pharmacy.get("admin_user_id"), "pharmacy_enquiry", "New medicine enquiry", f"Enquiry {enq['id']} is waiting for an answer.", resource_id=enq["id"])
    return jsonify({"enquiry": enq}), 201


@pharmacy_bp.get("/pharmacies/enquiries")
@require_auth(roles={ROLE_PATIENT})
def my_enquiries():
    rows = _store().query("pharmacy_enquiries", [("patient_user_id", "==", g.current_user["id"])], order_by="created_at", descending=True)
    return jsonify({"enquiries": [label_document(e) for e in rows]}), 200


# ---------------------------------------------------------------------------------------------
# Pharmacy administrator: profile, catalogue, stock
# ---------------------------------------------------------------------------------------------


@pharmacy_bp.get("/pharmacy-admin/pharmacies")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def my_pharmacies():
    rows = []
    for pharmacy_id in sorted(managed_pharmacy_ids(g.current_user)):
        pharmacy = _store().get_doc("pharmacies", pharmacy_id)
        meds = [_admin_medicine_view(m) for m in _store().query("pharmacy_medicines", [("pharmacy_id", "==", pharmacy_id)])]
        meds.sort(key=lambda m: (m.get("name") or "").lower())
        rows.append({**label_document(pharmacy), "is_listed": is_listed(pharmacy), "medicines": meds})
    return jsonify({"pharmacies": rows, "medicine_forms": list(MEDICINE_FORMS), "prescription_note": PRESCRIPTION_RULE_NOTE}), 200


@pharmacy_bp.patch("/pharmacy-admin/pharmacies/<pharmacy_id>")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def update_pharmacy(pharmacy_id: str):
    pharmacy = _managed_pharmacy(pharmacy_id)
    if not pharmacy:
        return _not_found("Pharmacy")
    changes = org_profile_changes(pharmacy, request.get_json(silent=True) or {}, flags=("is_24x7",))
    if changes:
        pharmacy = _store().set_doc("pharmacies", pharmacy_id, changes, merge=True)
        log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="PHARMACY_PROFILE_UPDATED", resource_type="pharmacies", resource_id=pharmacy_id, metadata={"fields": sorted(changes)})
    return jsonify({"pharmacy": {**label_document(pharmacy), "is_listed": is_listed(pharmacy)}}), 200


def _medicine_fields(data: dict[str, Any], current: Optional[dict[str, Any]]) -> dict[str, Any]:
    creating = current is None
    out: dict[str, Any] = {}
    for key, max_len, label in (("name", 160, "Medicine name"), ("generic_name", 200, "Generic name (ingredients)")):
        if creating or key in data:
            out[key] = text_value(data, key, max_len, required=True, label=label)
    for key, max_len in (("strength", 60), ("pack_size", 60), ("manufacturer", 120), ("category", 60)):
        if key in data:
            out[key] = text_value(data, key, max_len, label=key.replace("_", " "))
    if creating or "form" in data:
        out["form"] = text_value(data, "form", 20, required=True, label="Form").lower()
        if out["form"] not in MEDICINE_FORMS:
            raise InvalidInput(f"Form must be one of: {', '.join(MEDICINE_FORMS)}")
    if creating or "price_inr" in data:
        out["price_inr"] = number_value(data, "price_inr", 0, 500000, label="Price")
    if creating or "stock_quantity" in data:
        out["stock_quantity"] = number_value(data, "stock_quantity", 0, 1000000, integer=True, label="Stock")
    if "low_stock_threshold" in data:
        out["low_stock_threshold"] = number_value(data, "low_stock_threshold", 0, 100000, integer=True, label="Low-stock level")
    if "is_active" in data:
        out["is_active"] = bool_value(data, "is_active", label="On sale")

    merged = {**(current or {}), **out}
    if is_controlled(merged.get("name"), merged.get("generic_name")):
        raise InvalidInput("Controlled medicines cannot be listed in this prototype")
    if "prescription_required" in data:
        wanted = bool_value(data, "prescription_required", label="Prescription needed")
        if not wanted and not may_sell_without_prescription(merged.get("generic_name"), merged.get("form")):
            raise InvalidInput("This medicine needs a prescription. Only items on the basic list can be sold without one.")
        out["prescription_required"] = wanted
    elif creating:
        out["prescription_required"] = True  # safe default: the pharmacy has to say otherwise
    elif not may_sell_without_prescription(merged.get("generic_name"), merged.get("form")):
        out["prescription_required"] = True
    return out


@pharmacy_bp.post("/pharmacy-admin/pharmacies/<pharmacy_id>/medicines")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def add_medicine(pharmacy_id: str):
    pharmacy = _managed_pharmacy(pharmacy_id)
    if not pharmacy:
        return _not_found("Pharmacy")
    fields = _medicine_fields(request.get_json(silent=True) or {}, None)
    existing = _store().query("pharmacy_medicines", [("pharmacy_id", "==", pharmacy_id)])
    if len(existing) >= 2000:
        return _refuse("A pharmacy can list at most 2000 medicines", "LIMIT_REACHED")

    def key(m):
        return tuple((m.get(k) or "").lower() for k in ("name", "strength", "form", "pack_size"))

    if key(fields) in {key(m) for m in existing}:
        return _refuse("This medicine is already in your catalogue. Change its stock instead.", "DUPLICATE")
    med = _store().add_doc(
        "pharmacy_medicines",
        {"is_active": True, "low_stock_threshold": 5, **fields, "pharmacy_id": pharmacy_id, "data_classification": item_classification(pharmacy)},
        doc_id=f"pmed-{uuid.uuid4().hex[:8]}",
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="MEDICINE_ADDED", resource_type="pharmacy_medicines", resource_id=med["id"], metadata={"prescription_required": needs_prescription(med)})
    return jsonify({"medicine": _admin_medicine_view(med)}), 201


@pharmacy_bp.patch("/pharmacy-admin/medicines/<medicine_id>")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def update_medicine(medicine_id: str):
    """Change a medicine, or add/remove stock with `stock_change` (safe while orders arrive)."""
    data = request.get_json(silent=True) or {}
    if "stock_change" in data and "stock_quantity" in data:
        raise InvalidInput("Send either stock_quantity or stock_change, not both")

    def change(store):
        med = store.get_doc("pharmacy_medicines", medicine_id)
        if not med or not _managed_pharmacy(med.get("pharmacy_id") or ""):
            return None, {}
        fields = _medicine_fields(data, med)
        if "stock_change" in data:
            delta = number_value(data, "stock_change", -1000000, 1000000, integer=True, label="Stock change")
            stock = int(med.get("stock_quantity") or 0) + delta
            if stock < 0:
                raise InvalidInput("Stock cannot go below zero")
            fields["stock_quantity"] = stock
        return (store.set_doc("pharmacy_medicines", medicine_id, fields, merge=True) if fields else med), fields

    med, fields = _store().run_atomic(change)
    if not med:
        return _not_found("Medicine")
    if fields:
        meta: dict[str, Any] = {"fields": sorted(fields)}
        if "stock_quantity" in fields:
            meta["stock_quantity"] = fields["stock_quantity"]
        log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="MEDICINE_UPDATED", resource_type="pharmacy_medicines", resource_id=medicine_id, metadata=meta)
    return jsonify({"medicine": _admin_medicine_view(med)}), 200


# ---------------------------------------------------------------------------------------------
# Pharmacy administrator: orders and prescription review
# ---------------------------------------------------------------------------------------------


def _pharmacy_order_view(order: dict[str, Any], pharmacy: dict[str, Any]) -> dict[str, Any]:
    out = label_document(order)
    patient = get_user(out.pop("patient_user_id", ""))
    hidden, is_open = hides_patient(pharmacy, patient), out.get("status") not in CLOSED_STATUSES
    out["patient_name"] = patient_display_name(pharmacy, order["patient_user_id"])
    if hidden or not is_open:
        out["delivery_address"] = ""
        out["patient_note"] = ""
    prescription = out.pop("prescription", None)
    out["prescription_type"] = (prescription or {}).get("type")
    out["can_open_prescription"] = bool(prescription) and is_open
    allowed = set(ORDER_TRANSITIONS.get(out.get("status"), set()))
    if out.get("prescription_status") not in {"not_required", "approved"}:
        allowed.discard("accepted")
    out["next_statuses"] = sorted(allowed)
    return out


@pharmacy_bp.get("/pharmacy-admin/orders")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def pharmacy_orders():
    pharmacies = {i: _store().get_doc("pharmacies", i) for i in managed_pharmacy_ids(g.current_user)}
    status = (request.args.get("status") or "").strip()
    rows = [
        _pharmacy_order_view(o, pharmacies[o["pharmacy_id"]])
        for o in _store().query("pharmacy_orders", order_by="created_at", descending=True)
        if o.get("pharmacy_id") in pharmacies and (not status or o.get("status") == status)
    ]
    return jsonify({"orders": rows, "notice": DEMO_ORDER_NOTICE, "review_checks": REVIEW_CHECKS}), 200


def _open_prescription_order(order_id: str):
    """(order, error). A prescription can be opened only for an open order of the caller's pharmacy."""
    order, pharmacy = _managed_order(order_id)
    if not order:
        return None, _not_found("Order")
    if not order.get("prescription"):
        return None, _refuse("No prescription is attached to this order", "NO_PRESCRIPTION", 404)
    if order.get("status") in CLOSED_STATUSES:
        return None, _refuse("This order is closed, so its prescription can no longer be opened", "ORDER_CLOSED", 403)
    if hides_patient(pharmacy, get_user(order["patient_user_id"])):
        return None, (jsonify(DEMO_PRIVACY_ERROR), 403)
    return order, None


def _mark_prescription_opened(order: dict[str, Any]) -> None:
    if not order.get("prescription_opened_at"):
        _store().set_doc("pharmacy_orders", order["id"], {"prescription_opened_at": utc_now_iso()}, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="PRESCRIPTION_OPENED_BY_PHARMACY", resource_type="pharmacy_orders", resource_id=order["id"])
    if order["prescription"]["type"] == "vault_document":
        # The file comes from the patient's Health Records, so it also appears in their access history.
        log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="RECORD_DOWNLOADED", resource_type="medical_records", resource_id=order["prescription"]["id"], metadata={"patient_user_id": order["patient_user_id"], "order_id": order["id"]})


def _other_orders_with_same_prescription(order: dict[str, Any]) -> int:
    """Shown to the pharmacist, so a prescription that was already used is noticed."""
    link = order["prescription"]
    return sum(
        1
        for o in _store().query("pharmacy_orders", [("patient_user_id", "==", order["patient_user_id"])])
        if o["id"] != order["id"] and (o.get("prescription") or {}).get("id") == link["id"] and o.get("status") not in {"cancelled", "rejected"}
    )


@pharmacy_bp.get("/pharmacy-admin/orders/<order_id>/prescription")
@require_auth(roles={ROLE_PHARMACY_ADMIN}, require_verified=True)
def view_order_prescription(order_id: str):
    order, problem = _open_prescription_order(order_id)
    if problem:
        return problem
    link = order["prescription"]
    patient = get_user(order["patient_user_id"]) or {}
    if link["type"] == "vault_document":
        record = _store().get_doc("medical_records", link["id"])
        if not record:
            return _refuse("The patient removed this document", "FILE_MISSING", 404)
        return jsonify(
            {
                "type": link["type"],
                "patient_name": patient.get("full_name"),
                "title": record.get("title"),
                "document_date": record.get("record_date"),
                "file_name": record.get("file_name"),
                "other_orders_with_this_prescription": _other_orders_with_same_prescription(order),
            }
        ), 200
    rx = _store().get_doc("prescriptions", link["id"])
    if not rx:
        return _not_found("Prescription")
    _mark_prescription_opened(order)
    # The diagnosis is not needed to dispense, so it is not shown.
    return jsonify(
        {
            "type": link["type"],
            "patient_name": patient.get("full_name"),
            "doctor_name": rx.get("doctor_name"),
            "written_at": rx.get("created_at"),
            "medications": rx.get("medications") or [],
            "advice": rx.get("advice") or "",
            "other_orders_with_this_prescription": _other_orders_with_same_prescription(order),
        }
    ), 200


@pharmacy_bp.get("/pharmacy-admin/orders/<order_id>/prescription/file")
@require_auth(roles={ROLE_PHARMACY_ADMIN}, require_verified=True)
def download_order_prescription(order_id: str):
    order, problem = _open_prescription_order(order_id)
    if problem:
        return problem
    if order["prescription"]["type"] != "vault_document":
        return _refuse("This prescription has no file", "NO_FILE", 404)
    record = _store().get_doc("medical_records", order["prescription"]["id"])
    raw = read_encrypted_file(record)
    if raw is None:
        return _refuse("The patient removed this document", "FILE_MISSING", 404)
    _mark_prescription_opened(order)
    return file_response(raw, record)


@pharmacy_bp.post("/pharmacy-admin/orders/<order_id>/prescription-review")
@require_auth(roles={ROLE_PHARMACY_ADMIN}, require_verified=True)
def review_prescription(order_id: str):
    """Approve only after opening the prescription and confirming every check; a refusal closes the order."""
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    if decision not in {"approve", "reject"}:
        raise InvalidInput("decision must be approve or reject")
    reviewer = text_value(data, "reviewer_name", 120, required=True, label="Pharmacist name")
    note = text_value(data, "note", 300, required=decision == "reject", label="Reason")
    checks = data.get("checks") if isinstance(data.get("checks"), dict) else {}
    if decision == "approve":
        missing = [text for key, text in REVIEW_CHECKS.items() if checks.get(key) is not True]
        if missing:
            return _refuse(f"Confirm every check before approving: {'; '.join(missing)}", "CHECKS_INCOMPLETE", 422)
    if not _managed_order(order_id)[0]:
        return _not_found("Order")

    def review(store):
        order = store.get_doc("pharmacy_orders", order_id)
        if order.get("patient_user_id") == g.current_user["id"]:
            return None, ("You cannot check the prescription of your own order", "OWN_PRESCRIPTION")
        if order.get("status") != "placed" or order.get("prescription_status") != "pending_review":
            return None, ("This order has no prescription waiting for a check", "INVALID_TRANSITION")
        if decision == "approve":
            if not order.get("prescription_opened_at"):
                return None, ("Open the prescription before approving it", "PRESCRIPTION_NOT_OPENED")
            if order["prescription"]["type"] == "smartcare_prescription":
                rx = store.get_doc("prescriptions", order["prescription"]["id"])
                if not rx or not prescription_is_current(rx):
                    return None, ("This prescription is not valid any more", "PRESCRIPTION_EXPIRED")
        changes: dict[str, Any] = {
            "prescription_status": "approved" if decision == "approve" else "rejected",
            "prescription_review": {
                "decision": decision,
                "reviewer_name": reviewer,
                "reviewer_user_id": g.current_user["id"],
                "note": note,
                "reviewed_at": utc_now_iso(),
            },
        }
        entry = timeline_entry("prescription_approved" if decision == "approve" else "rejected", "pharmacy", note)
        changes["timeline"] = [*(order.get("timeline") or []), entry]
        if decision == "reject":
            changes.update({"status": "rejected", "status_reason": f"Prescription not accepted: {note}"})
        return store.set_doc("pharmacy_orders", order_id, changes, merge=True), None

    updated, problem = _store().run_atomic(review)
    if problem:
        return _refuse(*problem)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action=f"PRESCRIPTION_{'APPROVED' if decision == 'approve' else 'REJECTED'}", resource_type="pharmacy_orders", resource_id=order_id)
    notify(updated["patient_user_id"], "pharmacy_order", "Prescription checked", f"The prescription for order {order_id} was {'accepted' if decision == 'approve' else 'not accepted. Open the order to see why'}.", resource_id=order_id)
    return jsonify({"order": _pharmacy_order_view(updated, _managed_pharmacy(updated["pharmacy_id"]))}), 200


def _accept_problem(store, order: dict[str, Any]) -> Optional[tuple[str, str]]:
    """Checked again at acceptance: prescription rules, controlled medicines, stock."""
    approved = order.get("prescription_status") == "approved"
    if order.get("prescription") and not approved:
        return "Check the prescription before accepting this order", "PRESCRIPTION_NOT_APPROVED"
    rx = None
    if approved and order["prescription"]["type"] == "smartcare_prescription":
        rx = store.get_doc("prescriptions", order["prescription"]["id"])
    for item in order.get("items") or []:
        med = store.get_doc("pharmacy_medicines", item["medicine_id"])
        if not med or not med.get("is_active", True) or is_controlled(med.get("name"), med.get("generic_name")):
            return f"{item['name']} is no longer on sale", "ITEM_NOT_AVAILABLE"
        if needs_prescription(med) or item.get("prescription_required"):
            if not approved or (rx is not None and not prescription_covers(rx, med)):
                return f"{item['name']} needs a checked prescription", "PRESCRIPTION_REQUIRED"
        if int(med.get("stock_quantity") or 0) < int(item["quantity"]):
            return f"Not enough stock of {item['name']}", "OUT_OF_STOCK"
    return None


@pharmacy_bp.patch("/pharmacy-admin/orders/<order_id>/status")
@require_auth(roles={ROLE_PHARMACY_ADMIN}, require_verified=True)
def update_order_status(order_id: str):
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status") or "")
    reason = text_value(data, "reason", 300, required=new_status == "rejected", label="Reason")
    if not _managed_order(order_id)[0]:
        return _not_found("Order")

    def move(store):
        order = store.get_doc("pharmacy_orders", order_id)
        current = order.get("status")
        if new_status not in ORDER_TRANSITIONS.get(current, set()):
            return None, (f"An order that is '{current}' cannot become '{new_status or '?'}'", "INVALID_TRANSITION")
        changes: dict[str, Any] = {"status": new_status}
        if new_status == "accepted":
            problem = _accept_problem(store, order)
            if problem:
                return None, problem
            for item in order["items"]:
                med = store.get_doc("pharmacy_medicines", item["medicine_id"])
                store.set_doc("pharmacy_medicines", med["id"], {"stock_quantity": int(med["stock_quantity"]) - int(item["quantity"])}, merge=True)
            changes["stock_taken"] = True
        elif new_status == "rejected":
            _return_stock(store, order)
            changes["stock_taken"] = False
        if reason:
            changes["status_reason"] = reason
        changes["timeline"] = [*(order.get("timeline") or []), timeline_entry(new_status, "pharmacy", reason)]
        return store.set_doc("pharmacy_orders", order_id, changes, merge=True), None

    updated, problem = _store().run_atomic(move)
    if problem:
        return _refuse(*problem)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action=f"PHARMACY_ORDER_{new_status.upper()}", resource_type="pharmacy_orders", resource_id=order_id)
    notify(updated["patient_user_id"], "pharmacy_order", "Demo order update", f"Order {order_id} {STATUS_TEXT[new_status]}.", resource_id=order_id)
    return jsonify({"order": _pharmacy_order_view(updated, _managed_pharmacy(updated["pharmacy_id"]))}), 200


# ---------------------------------------------------------------------------------------------
# Pharmacy administrator: enquiries and analytics
# ---------------------------------------------------------------------------------------------


@pharmacy_bp.get("/pharmacy-admin/enquiries")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def pharmacy_enquiries():
    ids = managed_pharmacy_ids(g.current_user)
    rows = [
        {k: v for k, v in label_document(e).items() if k != "patient_user_id"}
        for e in _store().query("pharmacy_enquiries", order_by="created_at", descending=True)
        if e.get("pharmacy_id") in ids
    ]
    return jsonify({"enquiries": rows}), 200


@pharmacy_bp.patch("/pharmacy-admin/enquiries/<enquiry_id>")
@require_auth(roles={ROLE_PHARMACY_ADMIN}, require_verified=True)
def answer_enquiry(enquiry_id: str):
    data = request.get_json(silent=True) or {}
    available = bool_value(data, "available", label="Available")
    reply = text_value(data, "reply", 300, label="Reply")
    enq = _store().get_doc("pharmacy_enquiries", enquiry_id)
    if not enq or enq.get("pharmacy_id") not in managed_pharmacy_ids(g.current_user):
        return _not_found("Enquiry")
    updated = _store().set_doc(
        "pharmacy_enquiries",
        enquiry_id,
        {"status": "available" if available else "not_available", "reply": reply, "answered_at": utc_now_iso()},
        merge=True,
    )
    notify(enq.get("patient_user_id"), "pharmacy_enquiry", "Pharmacy answered your enquiry", f"Enquiry {enquiry_id} has an answer.", resource_id=enquiry_id)
    return jsonify({"enquiry": {k: v for k, v in label_document(updated).items() if k != "patient_user_id"}}), 200


@pharmacy_bp.get("/pharmacy-admin/analytics")
@require_auth(roles={ROLE_PHARMACY_ADMIN})
def pharmacy_analytics():
    ids = managed_pharmacy_ids(g.current_user)
    orders = [o for o in _store().query("pharmacy_orders") if o.get("pharmacy_id") in ids]
    meds = [m for m in _store().query("pharmacy_medicines") if m.get("pharmacy_id") in ids and m.get("is_active", True)]
    by_status: dict[str, int] = {}
    by_medicine: dict[str, int] = {}
    reviews = {"approved": 0, "rejected": 0, "pending_review": 0}
    for o in orders:
        by_status[o["status"]] = by_status.get(o["status"], 0) + 1
        if o.get("prescription_status") in reviews and not (o["prescription_status"] == "pending_review" and o["status"] in CLOSED_STATUSES):
            reviews[o["prescription_status"]] += 1
        if o["status"] not in {"cancelled", "rejected"}:
            for i in o.get("items") or []:
                by_medicine[i["name"]] = by_medicine.get(i["name"], 0) + i["quantity"]
    return jsonify(
        {
            "total_orders": len(orders),
            "by_status": by_status,
            "last_30_days": daily_counts(orders),
            "prescription_reviews": reviews,
            "top_medicines": [{"name": n, "count": c} for n, c in sorted(by_medicine.items(), key=lambda x: (-x[1], x[0]))[:5]],
            "completed_value_inr": round(sum(o.get("total_inr") or 0 for o in orders if o["status"] == "completed"), 2),
            "value_note": "Listed prices of completed DEMO orders. No payment was collected.",
            "medicines_on_sale": len(meds),
            "low_stock": [
                {"id": m["id"], "name": m.get("name"), "stock_quantity": int(m.get("stock_quantity") or 0), "availability": _availability(m)}
                for m in sorted(meds, key=lambda m: int(m.get("stock_quantity") or 0))
                if _availability(m) != "in_stock"
            ][:20],
        }
    ), 200
