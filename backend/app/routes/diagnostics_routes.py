"""Diagnostic centres: discovery and booking for patients, catalogue / slots / bookings / reports for
the centre's own administrator (master prompt section 11).

Collections: `laboratories`, `diagnostic_tests`, `lab_bookings`, and `medical_records` for reports (a
report goes straight into the patient's encrypted health vault).
"""
import uuid
from datetime import timedelta
from typing import Any, Optional

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_DIAGNOSTIC_ADMIN, ROLE_PATIENT, is_super_admin, log_audit, require_auth
from app.services.access_control import managed_lab_ids
from app.services.data_classification import label_document
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import (
    DEMO_PRIVACY_ERROR,
    InvalidInput,
    bool_value,
    current_user_id,
    daily_counts,
    date_value,
    hides_patient,
    india_now,
    invalid_input_response,
    is_listed,
    item_classification,
    notify,
    number_value,
    org_profile_changes,
    parse_iso,
    patient_display_name,
    public_org_view,
    text_value,
    time_value,
    timeline_entry,
)
from app.services.user_service import get_user
from app.services.vault_service import file_response, read_encrypted_file, store_encrypted_file
from app.utils.file_validation import UploadRejected, safe_filename, validate_upload
from app.utils.rate_limit import rate_limit

diagnostics_bp = Blueprint("diagnostics", __name__, url_prefix="/api")
diagnostics_bp.register_error_handler(InvalidInput, invalid_input_response)

# Suggested categories. A centre may use its own category name as well.
TEST_CATEGORIES = {"blood": "Blood tests", "urine": "Urine tests", "imaging": "Imaging", "ecg": "ECG and heart", "other": "Other tests"}
MAX_DAYS_AHEAD = 60

# booked -> confirmed -> sample_collected -> processing -> report_ready -> completed
LAB_TRANSITIONS = {
    "booked": {"confirmed", "rejected"},
    "confirmed": {"sample_collected", "rejected"},
    "sample_collected": {"processing"},
    "report_ready": {"completed"},
}
REPORT_UPLOAD_STATUSES = {"sample_collected", "processing", "report_ready", "completed"}
PATIENT_CANCEL_STATUSES = {"booked", "confirmed"}
SLOT_HOLDING_STATUSES = {"booked", "confirmed", "sample_collected", "processing", "report_ready", "completed"}
CLOSED_STATUSES = {"completed", "rejected", "cancelled"}
STATUS_TEXT = {
    "confirmed": "was confirmed by the centre",
    "rejected": "was declined by the centre",
    "sample_collected": "is in progress: sample collected / test performed",
    "processing": "is being processed",
    "report_ready": "has a report. It is in your Health Vault",
    "completed": "is completed",
}


def _store():
    return firebase_gw.store


def _not_found(what: str):
    return jsonify({"error": f"{what} not found", "error_code": "NOT_FOUND"}), 404


def _managed_lab(lab_id: str) -> Optional[dict[str, Any]]:
    """The centre, only if the signed-in user administers it (super admins read through /labs/bookings)."""
    return _store().get_doc("laboratories", lab_id) if lab_id in managed_lab_ids(g.current_user) else None


def _managed_booking(booking_id: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    booking = _store().get_doc("lab_bookings", booking_id)
    lab = _managed_lab(booking["lab_id"]) if booking else None
    return (booking, lab) if lab else (None, None)


def _test_view(test: dict[str, Any]) -> dict[str, Any]:
    return {**label_document(test), "category": test.get("category") or "other", "is_active": test.get("is_active", True)}


# ---------------------------------------------------------------------------------------------
# Slots
# ---------------------------------------------------------------------------------------------


def _slot_config(data: dict[str, Any]) -> dict[str, Any]:
    days, times, closed = data.get("days"), data.get("times"), data.get("closed_dates") or []
    if not isinstance(days, list) or not days or any(isinstance(d, bool) or d not in range(7) for d in days):
        raise InvalidInput("days must list weekdays from 0 (Monday) to 6 (Sunday)")
    if not isinstance(times, list) or not 1 <= len(times) <= 48:
        raise InvalidInput("times must list between 1 and 48 start times")
    if not isinstance(closed, list) or len(closed) > 60:
        raise InvalidInput("closed_dates may list at most 60 dates")
    return {
        "days": sorted(set(days)),
        "times": sorted({time_value(t, "Each slot time") for t in times}),
        "capacity": number_value(data, "capacity", 1, 50, integer=True, label="Patients per slot"),
        "closed_dates": sorted({date_value(d, "Each closed date").isoformat() for d in closed}),
    }


def _slots_for(lab: dict[str, Any], day, *, ignore_booking_id: str = "") -> list[dict[str, Any]]:
    """Open start times of one day with the places left (past times of today are left out)."""
    config = lab.get("slot_config") or {}
    if day.weekday() not in (config.get("days") or []) or day.isoformat() in (config.get("closed_dates") or []):
        return []
    now = india_now()
    taken: dict[str, int] = {}
    for b in _store().query("lab_bookings", [("lab_id", "==", lab["id"]), ("booking_date", "==", day.isoformat())]):
        if b.get("slot_time") and b.get("status") in SLOT_HOLDING_STATUSES and b["id"] != ignore_booking_id:
            taken[b["slot_time"]] = taken.get(b["slot_time"], 0) + 1
    return [
        {"time": t, "available": max(0, int(config.get("capacity") or 0) - taken.get(t, 0))}
        for t in config.get("times") or []
        if day > now.date() or t > now.strftime("%H:%M")
    ]


def _booking_day(raw: Any):
    today = india_now().date()
    day = date_value(raw, "booking_date")
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise InvalidInput(f"booking_date must be between today and {MAX_DAYS_AHEAD} days from now")
    return day


# ---------------------------------------------------------------------------------------------
# Patients: discover, book, follow
# ---------------------------------------------------------------------------------------------


@diagnostics_bp.get("/labs")
def list_labs_and_tests():
    q = (request.args.get("q") or "").strip().lower()[:100]
    city = (request.args.get("city") or "").strip().lower()[:80]
    category = (request.args.get("category") or "").strip().lower()[:40]
    lab_id = (request.args.get("lab_id") or "").strip()
    home_only = request.args.get("home_collection") in {"1", "true"}

    labs = {}
    for lab in _store().query("laboratories"):
        if not is_listed(lab) or (lab_id and lab["id"] != lab_id) or (home_only and not lab.get("home_collection")):
            continue
        if city and city not in (lab.get("city") or "").lower():
            continue
        labs[lab["id"]] = lab
    tests = [_test_view(t) for t in _store().query("diagnostic_tests") if t.get("lab_id") in labs and t.get("is_active", True)]
    for t in tests:
        t["lab_name"] = labs[t["lab_id"]].get("name")
        t["lab_city"] = labs[t["lab_id"]].get("city")
    categories = sorted({t["category"] for t in tests})
    if category:
        tests = [t for t in tests if t["category"] == category]
    if q:
        tests = [t for t in tests if q in f"{t.get('test_name', '')} {t.get('lab_name', '')} {t['category']}".lower()]
    tests.sort(key=lambda t: (t.get("published_price") or 0, t.get("test_name") or ""))
    if q or category:  # a search shows the centres that offer a matching test (or match by name)
        offering = {t["lab_id"] for t in tests}
        labs = {i: lab for i, lab in labs.items() if i in offering or (q and not category and q in (lab.get("name") or "").lower())}
    return jsonify(
        {
            "laboratories": [{**public_org_view(lab), "has_slots": bool(lab.get("slot_config"))} for lab in labs.values()],
            "tests": tests,
            "categories": [{"id": c, "label": TEST_CATEGORIES.get(c, c.title())} for c in categories],
            "payment_note": "Prices are set by each centre. SMARTCARE takes no payment for tests; you pay the centre directly.",
        }
    ), 200


@diagnostics_bp.get("/labs/<lab_id>/slots")
def list_lab_slots(lab_id: str):
    lab = _store().get_doc("laboratories", lab_id)
    if not is_listed(lab):
        return _not_found("Laboratory")
    day = _booking_day(request.args.get("date"))
    slots = _slots_for(lab, day)
    next_free = None
    if lab.get("slot_config") and not any(s["available"] > 0 for s in slots):
        # A closed or full day: say which day to try instead of leaving the patient to guess.
        last = india_now().date() + timedelta(days=MAX_DAYS_AHEAD)
        later = (day + timedelta(days=n) for n in range(1, 22))
        next_free = next((d.isoformat() for d in later if d <= last and any(s["available"] > 0 for s in _slots_for(lab, d))), None)
    return jsonify(
        {"lab_id": lab_id, "date": day.isoformat(), "publishes_slots": bool(lab.get("slot_config")), "slots": slots, "next_available_date": next_free}
    ), 200


@diagnostics_bp.post("/labs/bookings")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("lab_bookings", 15, 3600, key_func=current_user_id, what="test bookings")
def book_lab_test():
    data = request.get_json(silent=True) or {}
    if not data.get("lab_id") or not data.get("test_id"):
        return jsonify({"error": "lab_id and test_id required", "error_code": "VALIDATION_ERROR"}), 422
    lab = _store().get_doc("laboratories", str(data["lab_id"]))
    test = _store().get_doc("diagnostic_tests", str(data["test_id"]))
    if not is_listed(lab):
        return _not_found("Laboratory")
    if not test or test.get("lab_id") != lab["id"] or not test.get("is_active", True):
        return jsonify({"error": "This test is not offered by the selected laboratory", "error_code": "TEST_NOT_OFFERED"}), 422

    day = _booking_day(data.get("booking_date") or india_now().date().isoformat())
    slot_time = time_value(data["slot_time"], "slot_time") if data.get("slot_time") else None
    home = bool_value(data, "home_collection") if "home_collection" in data else False
    address = text_value(data, "collection_address", 300, required=home, label="Collection address")
    if home and not lab.get("home_collection"):
        return jsonify({"error": "This centre does not offer home collection", "error_code": "HOME_COLLECTION_NOT_OFFERED"}), 422
    if home and test.get("home_collection_available") is False:
        return jsonify({"error": "This test cannot be done at home", "error_code": "HOME_COLLECTION_NOT_OFFERED"}), 422
    if home and data.get("share_contact") is not True:
        raise InvalidInput("Home collection needs your agreement to share your phone number and address with the centre")

    def create(store):
        if slot_time and not any(s["time"] == slot_time and s["available"] > 0 for s in _slots_for(lab, day)):
            return None
        return store.add_doc(
            "lab_bookings",
            {
                "patient_user_id": g.current_user["id"],
                "lab_id": lab["id"],
                "lab_name": lab.get("name"),
                "test_id": test["id"],
                # A copy, so later catalogue changes never change what was booked.
                "test_name": test.get("test_name"),
                "category": test.get("category") or "other",
                "price_inr": test.get("published_price"),
                "booking_date": day.isoformat(),
                "slot_time": slot_time,
                "home_collection": home,
                "collection_address": address if home else "",
                "patient_note": text_value(data, "patient_note", 300, label="Note"),
                "share_contact": data.get("share_contact") is True,
                "status": "booked",
                "timeline": [timeline_entry("booked", "patient")],
                "reports": [],
                "data_classification": item_classification(lab),
            },
            doc_id=f"labb-{uuid.uuid4().hex[:8]}",
        )

    booking = _store().run_atomic(create)
    if booking is None:
        return jsonify({"error": "This time is not available any more. Please choose another one.", "error_code": "SLOT_NOT_AVAILABLE"}), 409
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="LAB_TEST_BOOKED", resource_type="lab_bookings", resource_id=booking["id"])
    notify(lab.get("admin_user_id"), "lab_booking", "New test booking", f"Booking {booking['id']} for {booking['booking_date']} is waiting for confirmation.", resource_id=booking["id"])
    return jsonify({"booking": _patient_booking_view(booking)}), 201


def _with_names(booking: dict[str, Any]) -> dict[str, Any]:
    """Bookings made before Stage 7 hold only IDs: fill in the names for display."""
    out = {**booking, "status": booking.get("status") or "booked", "timeline": booking.get("timeline") or [], "reports": booking.get("reports") or []}
    if not out.get("test_name"):
        test = _store().get_doc("diagnostic_tests", booking.get("test_id") or "") or {}
        out.update({"test_name": test.get("test_name") or "Test", "category": test.get("category") or "other", "price_inr": test.get("published_price")})
    if not out.get("lab_name"):
        out["lab_name"] = (_store().get_doc("laboratories", booking.get("lab_id") or "") or {}).get("name") or "Diagnostic centre"
    return label_document(out)


def _patient_booking_view(booking: dict[str, Any]) -> dict[str, Any]:
    out = _with_names(booking)
    out["can_cancel"] = out["status"] in PATIENT_CANCEL_STATUSES
    return out


def _centre_booking_view(booking: dict[str, Any], lab: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Name and booking facts only. Contact details need the patient's consent and are audited."""
    out = _with_names(booking)
    patient_id = out.pop("patient_user_id", "")
    hidden = hides_patient(lab, get_user(patient_id))
    out["patient_name"] = patient_display_name(lab, patient_id)
    out["has_collection_address"] = bool(out.pop("collection_address", ""))
    if hidden:
        out["patient_note"] = ""
    out["details_available"] = bool(out.get("share_contact")) and out["status"] not in CLOSED_STATUSES and not hidden
    out["next_statuses"] = sorted(LAB_TRANSITIONS.get(out["status"], set()))
    out["can_upload_report"] = out["status"] in REPORT_UPLOAD_STATUSES
    return out


@diagnostics_bp.get("/labs/bookings")
@require_auth()
def list_lab_bookings():
    """Patients: their own bookings. Centre administrators: their centres. Super admin: all, without contact details."""
    user = g.current_user
    labs = {lab["id"]: lab for lab in _store().query("laboratories")}
    managed = set(labs) if is_super_admin(user) else managed_lab_ids(user)
    rows = []
    for b in _store().query("lab_bookings"):
        if b.get("patient_user_id") == user["id"]:
            rows.append(_patient_booking_view(b))
        elif b.get("lab_id") in managed or is_super_admin(user):
            rows.append(_centre_booking_view(b, labs.get(b.get("lab_id"))))
    rows.sort(key=lambda b: b.get("created_at") or "", reverse=True)
    return jsonify({"bookings": rows}), 200


@diagnostics_bp.patch("/labs/bookings/<booking_id>/cancel")
@require_auth(roles={ROLE_PATIENT})
def cancel_lab_booking(booking_id: str):
    def cancel(store):
        booking = store.get_doc("lab_bookings", booking_id)
        if not booking or booking.get("patient_user_id") != g.current_user["id"]:
            return None, None
        if (booking.get("status") or "booked") not in PATIENT_CANCEL_STATUSES:
            return booking, None
        changes = {"status": "cancelled", "timeline": [*(booking.get("timeline") or []), timeline_entry("cancelled", "patient")]}
        return booking, store.set_doc("lab_bookings", booking_id, changes, merge=True)

    booking, updated = _store().run_atomic(cancel)
    if not booking:
        return _not_found("Booking")
    if not updated:
        return jsonify({"error": "This booking can no longer be cancelled here. Please contact the centre.", "error_code": "NOT_CANCELLABLE"}), 409
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="LAB_BOOKING_CANCELLED", resource_type="lab_bookings", resource_id=booking_id)
    lab = _store().get_doc("laboratories", booking.get("lab_id") or "") or {}
    notify(lab.get("admin_user_id"), "lab_booking", "Booking cancelled", f"The patient cancelled booking {booking_id}.", resource_id=booking_id)
    return jsonify({"booking": _patient_booking_view(updated)}), 200


@diagnostics_bp.get("/labs/bookings/<booking_id>/reports/<record_id>/download")
@require_auth(roles={ROLE_PATIENT, ROLE_DIAGNOSTIC_ADMIN})
def download_lab_report(booking_id: str, record_id: str):
    """The booking's patient and the centre that uploaded the report; nobody else (not even a super admin)."""
    booking = _store().get_doc("lab_bookings", booking_id)
    uid = g.current_user["id"]
    allowed = booking and (booking.get("patient_user_id") == uid or booking.get("lab_id") in managed_lab_ids(g.current_user))
    if not allowed or record_id not in {r.get("record_id") for r in booking.get("reports") or []}:
        return _not_found("Report")
    record = _store().get_doc("medical_records", record_id)
    raw = read_encrypted_file(record)
    if raw is None:
        return jsonify({"error": "This report was removed from the patient's Health Vault", "error_code": "REPORT_REMOVED"}), 404
    log_audit(actor_user_id=uid, actor_role=g.current_user["role"], action="LAB_REPORT_DOWNLOADED", resource_type="medical_records", resource_id=record_id, metadata={"patient_user_id": booking["patient_user_id"]})
    return file_response(raw, record)


# ---------------------------------------------------------------------------------------------
# Centre administrator: profile, slots, catalogue
# ---------------------------------------------------------------------------------------------


@diagnostics_bp.get("/lab-admin/centres")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def my_centres():
    ids = managed_lab_ids(g.current_user)
    centres = []
    for lab_id in sorted(ids):
        lab = _store().get_doc("laboratories", lab_id)
        tests = [_test_view(t) for t in _store().query("diagnostic_tests", [("lab_id", "==", lab_id)])]
        tests.sort(key=lambda t: (t["category"], t.get("test_name") or ""))
        centres.append({**label_document(lab), "is_listed": is_listed(lab), "tests": tests})
    return jsonify({"centres": centres, "suggested_categories": [{"id": k, "label": v} for k, v in TEST_CATEGORIES.items()]}), 200


@diagnostics_bp.patch("/lab-admin/centres/<lab_id>")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def update_centre(lab_id: str):
    lab = _managed_lab(lab_id)
    if not lab:
        return _not_found("Diagnostic centre")
    changes = org_profile_changes(lab, request.get_json(silent=True) or {}, flags=("home_collection",))
    if changes:
        lab = _store().set_doc("laboratories", lab_id, changes, merge=True)
        log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_PROFILE_UPDATED", resource_type="laboratories", resource_id=lab_id, metadata={"fields": sorted(changes)})
    return jsonify({"centre": {**label_document(lab), "is_listed": is_listed(lab)}}), 200


@diagnostics_bp.put("/lab-admin/centres/<lab_id>/slots")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def set_centre_slots(lab_id: str):
    """Weekly opening slots. Bookings already made keep their time."""
    if not _managed_lab(lab_id):
        return _not_found("Diagnostic centre")
    config = _slot_config(request.get_json(silent=True) or {})
    _store().set_doc("laboratories", lab_id, {"slot_config": config}, merge=True)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_SLOTS_UPDATED", resource_type="laboratories", resource_id=lab_id)
    return jsonify({"slot_config": config}), 200


def _test_fields(data: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if creating or "test_name" in data:
        out["test_name"] = text_value(data, "test_name", 160, required=True, label="Test name")
    if creating or "category" in data:
        out["category"] = text_value(data, "category", 40, required=True, label="Category").lower()
    if creating or "published_price" in data:
        out["published_price"] = number_value(data, "published_price", 0, 500000, label="Price")
    if creating or "turnaround_hours" in data:
        out["turnaround_hours"] = number_value(data, "turnaround_hours", 1, 2160, integer=True, label="Report time in hours")
    for key, max_len in (("sample_type", 80), ("preparation", 400), ("description", 600)):
        if key in data:
            out[key] = text_value(data, key, max_len, label=key.replace("_", " "))
    for key in ("home_collection_available", "is_active"):
        if key in data:
            out[key] = bool_value(data, key, label=key.replace("_", " "))
    return out


@diagnostics_bp.post("/lab-admin/centres/<lab_id>/tests")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def add_test(lab_id: str):
    lab = _managed_lab(lab_id)
    if not lab:
        return _not_found("Diagnostic centre")
    fields = _test_fields(request.get_json(silent=True) or {}, creating=True)
    existing = _store().query("diagnostic_tests", [("lab_id", "==", lab_id)])
    if len(existing) >= 500:
        return jsonify({"error": "A centre can list at most 500 tests", "error_code": "LIMIT_REACHED"}), 409
    if any((t.get("test_name") or "").lower() == fields["test_name"].lower() for t in existing):
        return jsonify({"error": "This test is already in your catalogue", "error_code": "DUPLICATE"}), 409
    test = _store().add_doc(
        "diagnostic_tests",
        {"is_active": True, "home_collection_available": True, **fields, "lab_id": lab_id, "lab_name": lab.get("name"), "data_classification": item_classification(lab)},
        doc_id=f"test-{uuid.uuid4().hex[:8]}",
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_TEST_ADDED", resource_type="diagnostic_tests", resource_id=test["id"])
    return jsonify({"test": _test_view(test)}), 201


@diagnostics_bp.patch("/lab-admin/tests/<test_id>")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def update_test(test_id: str):
    """Change or switch off a test. Tests are never deleted, so old bookings stay readable."""
    test = _store().get_doc("diagnostic_tests", test_id)
    if not test or not _managed_lab(test.get("lab_id") or ""):
        return _not_found("Test")
    fields = _test_fields(request.get_json(silent=True) or {}, creating=False)
    if fields:
        test = _store().set_doc("diagnostic_tests", test_id, fields, merge=True)
        log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_TEST_UPDATED", resource_type="diagnostic_tests", resource_id=test_id, metadata={"fields": sorted(fields)})
    return jsonify({"test": _test_view(test)}), 200


# ---------------------------------------------------------------------------------------------
# Centre administrator: bookings, patient details, reports
# ---------------------------------------------------------------------------------------------


@diagnostics_bp.get("/lab-admin/bookings/<booking_id>/patient")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN}, require_verified=True)
def booking_patient_details(booking_id: str):
    """Contact details, only with the patient's consent, only while the booking is open; audited."""
    booking, lab = _managed_booking(booking_id)
    if not booking:
        return _not_found("Booking")
    patient = get_user(booking.get("patient_user_id"))
    if not patient:
        return _not_found("Patient account")
    if hides_patient(lab, patient):
        return jsonify(DEMO_PRIVACY_ERROR), 403
    if not booking.get("share_contact"):
        return jsonify({"error": "The patient did not agree to share contact details for this booking", "error_code": "CONSENT_REQUIRED"}), 403
    if booking.get("status") in CLOSED_STATUSES:
        return jsonify({"error": "This booking is closed, so contact details are no longer available", "error_code": "BOOKING_CLOSED"}), 403
    profile = (_store().query("patient_profiles", [("user_id", "==", patient["id"])]) or [{}])[0]
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_PATIENT_DETAILS_VIEWED", resource_type="lab_bookings", resource_id=booking_id)
    return jsonify(
        {
            "patient": {
                "full_name": patient.get("full_name"),
                "phone": patient.get("phone"),
                "gender": profile.get("gender"),
                "date_of_birth": profile.get("date_of_birth"),
                "collection_address": booking.get("collection_address") if booking.get("home_collection") else "",
            }
        }
    ), 200


@diagnostics_bp.patch("/lab-admin/bookings/<booking_id>/status")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN}, require_verified=True)
def update_booking_status(booking_id: str):
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status") or "")
    reason = text_value(data, "reason", 300, required=new_status == "rejected", label="Reason")
    new_time = time_value(data["slot_time"], "slot_time") if data.get("slot_time") else None
    if new_status == "report_ready":
        return jsonify({"error": "Upload the report to mark it ready", "error_code": "REPORT_REQUIRED"}), 422
    if not _managed_booking(booking_id)[0]:
        return _not_found("Booking")

    def move(store):
        booking = store.get_doc("lab_bookings", booking_id)
        current = booking.get("status") or "booked"
        if new_status not in LAB_TRANSITIONS.get(current, set()):
            return None, (f"A booking that is '{current.replace('_', ' ')}' cannot become '{new_status.replace('_', ' ') or '?'}'", "INVALID_TRANSITION")
        changes: dict[str, Any] = {"status": new_status}
        if new_status == "confirmed":
            slot = new_time or booking.get("slot_time")
            if not slot:
                return None, ("Choose a time for this booking first (slot_time)", "SLOT_REQUIRED")
            lab = store.get_doc("laboratories", booking["lab_id"])
            if new_time and lab.get("slot_config"):
                open_slots = _slots_for(lab, date_value(booking.get("booking_date")), ignore_booking_id=booking_id)
                if not any(s["time"] == new_time and s["available"] > 0 for s in open_slots):
                    return None, ("This time is full or outside your opening slots", "SLOT_NOT_AVAILABLE")
            changes["slot_time"] = slot
        if reason:
            changes["status_reason"] = reason
        changes["timeline"] = [*(booking.get("timeline") or []), timeline_entry(new_status, "centre", reason)]
        return store.set_doc("lab_bookings", booking_id, changes, merge=True), None

    updated, problem = _store().run_atomic(move)
    if problem:
        return jsonify({"error": problem[0], "error_code": problem[1]}), 409
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action=f"LAB_BOOKING_{new_status.upper()}", resource_type="lab_bookings", resource_id=booking_id)
    when = f" Time: {updated['booking_date']} {updated['slot_time']}." if new_status == "confirmed" else ""
    notify(updated["patient_user_id"], "lab_booking", "Test booking update", f"Booking {booking_id} {STATUS_TEXT[new_status]}.{when}", resource_id=booking_id)
    return jsonify({"booking": _centre_booking_view(updated, _managed_lab(updated["lab_id"]))}), 200


@diagnostics_bp.post("/lab-admin/bookings/<booking_id>/report")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN}, require_verified=True)
@rate_limit("lab_reports", 60, 3600, key_func=current_user_id, what="report uploads")
def upload_lab_report(booking_id: str):
    """Put a report into the patient's encrypted Health Vault. A corrected report is added, never swapped."""
    booking, lab = _managed_booking(booking_id)
    if not booking:
        return _not_found("Booking")
    if booking.get("status") not in REPORT_UPLOAD_STATUSES:
        return jsonify({"error": "Mark the sample as collected before uploading a report", "error_code": "INVALID_TRANSITION"}), 409
    if len(booking.get("reports") or []) >= 10:
        return jsonify({"error": "A booking can hold at most 10 reports", "error_code": "LIMIT_REACHED"}), 409
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "No file attached", "error_code": "VALIDATION_ERROR"}), 422
    raw = upload.read()
    try:
        mime_type = validate_upload(raw, upload.filename)
    except UploadRejected as err:
        return jsonify({"error": str(err), "error_code": "UPLOAD_REJECTED"}), 422

    named = _with_names(booking)
    record_id = f"rec-{uuid.uuid4().hex[:10]}"
    stored = store_encrypted_file(raw, safe_filename(upload.filename, "report"), record_id)
    _store().set_doc(
        "medical_records",
        record_id,
        {
            "id": record_id,
            "patient_user_id": booking["patient_user_id"],
            "title": f"{named['test_name']} report"[:200],
            "category": "lab_report",
            "provider_name": lab.get("name"),
            "record_date": india_now().date().isoformat(),
            "mime_type": mime_type,
            **stored,
            "ocr_text_preview": "",
            "ocr_source": "not_run",
            "shared_with": [],
            "lab_booking_id": booking_id,
            "uploaded_by_user_id": g.current_user["id"],
            "data_classification": item_classification(lab),
        },
    )

    def attach(store):
        fresh = store.get_doc("lab_bookings", booking_id)
        done = fresh.get("status") == "completed"
        report = {"record_id": record_id, "file_name": stored["file_name"], "uploaded_at": utc_now_iso()}
        changes = {
            "reports": [*(fresh.get("reports") or []), report],
            "status": "completed" if done else "report_ready",
            "timeline": [*(fresh.get("timeline") or []), timeline_entry("report_ready", "centre", "Report added" if done else "")],
        }
        if not fresh.get("report_ready_at"):
            changes["report_ready_at"] = report["uploaded_at"]
        return store.set_doc("lab_bookings", booking_id, changes, merge=True)

    updated = _store().run_atomic(attach)
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="LAB_REPORT_UPLOADED", resource_type="medical_records", resource_id=record_id, metadata={"booking_id": booking_id, "patient_user_id": booking["patient_user_id"]})
    notify(booking["patient_user_id"], "lab_report", "Your report is ready", f"Booking {booking_id} {STATUS_TEXT['report_ready']}.", resource_id=booking_id)
    return jsonify({"booking": _centre_booking_view(updated, lab)}), 201


@diagnostics_bp.get("/lab-admin/analytics")
@require_auth(roles={ROLE_DIAGNOSTIC_ADMIN})
def lab_analytics():
    ids = managed_lab_ids(g.current_user)
    bookings = [_with_names(b) for b in _store().query("lab_bookings") if b.get("lab_id") in ids]
    by_status: dict[str, int] = {}
    by_test: dict[str, int] = {}
    by_category: dict[str, int] = {}
    turnaround = []
    for b in bookings:
        by_status[b["status"]] = by_status.get(b["status"], 0) + 1
        by_test[b["test_name"]] = by_test.get(b["test_name"], 0) + 1
        by_category[b["category"]] = by_category.get(b["category"], 0) + 1
        collected = next((parse_iso(t.get("at")) for t in b["timeline"] if t.get("status") == "sample_collected"), None)
        ready = parse_iso(b.get("report_ready_at"))
        if collected and ready:
            turnaround.append((ready - collected).total_seconds() / 3600)
    return jsonify(
        {
            "total_bookings": len(bookings),
            "by_status": by_status,
            "by_category": by_category,
            "top_tests": [{"name": n, "count": c} for n, c in sorted(by_test.items(), key=lambda x: (-x[1], x[0]))[:5]],
            "last_30_days": daily_counts(bookings),
            "completed_value_inr": round(sum(b.get("price_inr") or 0 for b in bookings if b["status"] == "completed"), 2),
            "value_note": "Listed prices of completed bookings. SMARTCARE does not collect test payments.",
            "average_report_hours": round(sum(turnaround) / len(turnaround), 1) if turnaround else None,
        }
    ), 200
