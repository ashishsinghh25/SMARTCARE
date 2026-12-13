import logging
import uuid

from flask import Blueprint, g, jsonify, request

from app.middleware.auth_middleware import ROLE_PATIENT, require_auth
from app.models.schemas import DATA_USER_ENTERED
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, date_value, india_now, invalid_input_response, is_listed, text_value, time_value
from app.services.reminder_service import is_running, write_due_reminders

eco_bp = Blueprint("ecosystem", __name__, url_prefix="/api")
logger = logging.getLogger("smartcare.ecosystem")

MAX_MEDICINES, MAX_DOSES_A_DAY, LOG_LENGTH = 50, 8, 400


@eco_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


# --- Medicines (reminders: reminder_service.py) ---------------------------------------------------


def _my_medicine(rem_id: str):
    rem = firebase_gw.store.get_doc("medicine_schedules", rem_id)
    return rem if rem and rem.get("patient_user_id") == g.current_user["id"] else None


def _medicine_view(rem: dict) -> dict:
    return {**rem, "is_running": is_running(rem, india_now().date().isoformat())}


@eco_bp.get("/medicines/reminders")
@require_auth(roles={ROLE_PATIENT})
def list_medicine_reminders():
    items = firebase_gw.store.query("medicine_schedules", [("patient_user_id", "==", g.current_user["id"])])
    return jsonify({"reminders": [_medicine_view(i) for i in items], "medical_note": "Medicine schedules must follow your prescribing doctor's instructions."}), 200


@eco_bp.post("/medicines/reminders")
@require_auth(roles={ROLE_PATIENT})
def create_medicine_reminder():
    data = request.get_json(silent=True) or {}
    times = data.get("schedule_times") or ["08:30"]
    if not isinstance(times, list) or len(times) > MAX_DOSES_A_DAY:
        raise InvalidInput(f"Give at most {MAX_DOSES_A_DAY} times a day")
    start = date_value(data["start_date"], "Start date") if data.get("start_date") else india_now().date()
    end = date_value(data["end_date"], "End date") if data.get("end_date") else None
    if end and end < start:
        raise InvalidInput("The end date must be after the start date")
    uid = g.current_user["id"]
    values = {
        "patient_user_id": uid,
        "medicine_name": text_value(data, "medicine_name", 120, required=True, label="Medicine"),
        "dosage": text_value(data, "dosage", 120, required=True, label="How much"),
        "schedule_times": sorted({time_value(t, "Time") for t in times}),
        "start_date": start.isoformat(),
        "end_date": end.isoformat() if end else None,
        "taken_log": [],
        "data_classification": DATA_USER_ENTERED,
    }
    if len(firebase_gw.store.query("medicine_schedules", [("patient_user_id", "==", uid)])) >= MAX_MEDICINES:
        raise InvalidInput(f"You can keep at most {MAX_MEDICINES} medicines. Remove old ones first.")
    rem = firebase_gw.store.add_doc("medicine_schedules", values, doc_id=f"med-{uuid.uuid4().hex[:8]}")
    return jsonify({"reminder": _medicine_view(rem)}), 201


@eco_bp.post("/medicines/reminders/<rem_id>/log")
@require_auth(roles={ROLE_PATIENT})
def log_medicine_dose(rem_id: str):
    rem = _my_medicine(rem_id)
    if not rem:
        return jsonify({"error": "Reminder not found"}), 404
    status = (request.get_json(silent=True) or {}).get("status", "taken")
    if status not in {"taken", "skipped"}:
        raise InvalidInput("status must be taken or skipped")
    logs = [*(rem.get("taken_log") or []), {"status": status, "logged_at": utc_now_iso()}]
    updated = firebase_gw.store.set_doc("medicine_schedules", rem_id, {"taken_log": logs[-LOG_LENGTH:]}, merge=True)
    return jsonify({"reminder": _medicine_view(updated)}), 200


@eco_bp.delete("/medicines/reminders/<rem_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_medicine_reminder(rem_id: str):
    if not _my_medicine(rem_id):
        return jsonify({"error": "Reminder not found"}), 404
    firebase_gw.store.delete_doc("medicine_schedules", rem_id)
    return jsonify({"deleted": True}), 200


# Diagnostic centres and pharmacies: diagnostics_routes.py, pharmacy_routes.py. Blood donors: blood_routes.py.
# Insurance: insurance_routes.py.


# --- Cost estimator ---
@eco_bp.get("/cost-estimator")
def cost_estimator():
    treatments = firebase_gw.store.query("treatments")
    from app.services.data_classification import is_bookable_doctor, is_simulated_document

    doctors = [d for d in firebase_gw.store.query("doctor_profiles") if is_bookable_doctor(d)]
    # Only tests a patient can book: listed centre, test switched on.
    listed_labs = {lab["id"] for lab in firebase_gw.store.query("laboratories") if is_listed(lab)}
    tests = [
        t for t in firebase_gw.store.query("diagnostic_tests") if t.get("lab_id") in listed_labs and t.get("is_active", True)
    ]
    return jsonify(
        {
            "treatment_estimates": treatments,
            "consultation_fees": [
                {"doctor": d["full_name"], "speciality": d["speciality"], "fee": d["consultation_fee"], "is_simulated": is_simulated_document(d)}
                for d in doctors
            ],
            "diagnostic_prices": tests,
            "estimate_disclaimer": "INDICATIVE ESTIMATE ONLY — Final hospital or lab billing may vary based on clinical course.",
        }
    ), 200


# --- Notifications --------------------------------------------------------------------------------


@eco_bp.get("/notifications")
@require_auth()
def list_notifications():
    try:
        write_due_reminders(g.current_user)
    except Exception:  # a broken reminder must not hide the other messages
        logger.exception("Reminders could not be prepared")
    items = firebase_gw.store.query("notifications", [("user_id", "==", g.current_user["id"])])
    items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return jsonify({"notifications": items[:200], "unread": sum(1 for n in items if not n.get("is_read"))}), 200


@eco_bp.post("/notifications/read-all")
@require_auth()
def mark_all_notifications_read():
    unread = [n for n in firebase_gw.store.query("notifications", [("user_id", "==", g.current_user["id"])]) if not n.get("is_read")]
    for notif in unread:
        firebase_gw.store.set_doc("notifications", notif["id"], {"is_read": True}, merge=True)
    return jsonify({"marked": len(unread)}), 200


@eco_bp.patch("/notifications/<notif_id>/read")
@require_auth()
def mark_notification_read(notif_id: str):
    notif = firebase_gw.store.get_doc("notifications", notif_id)
    if not notif or notif.get("user_id") != g.current_user["id"]:
        return jsonify({"error": "Notification not found"}), 404
    updated = firebase_gw.store.set_doc("notifications", notif_id, {"is_read": True}, merge=True)
    return jsonify({"notification": updated}), 200
