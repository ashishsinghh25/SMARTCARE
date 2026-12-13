import time
import uuid

from flask import Blueprint, g, jsonify, request

from app.db.models import AppointmentRecord, AppointmentSlotRecord
from app.db.session import get_db_session
from app.middleware.auth_middleware import (
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_STAFF,
    log_audit,
    require_auth,
)
from app.models.schemas import DATA_SIMULATED
from app.services.access_control import can_manage_appointment, can_respond_to_appointment, for_viewer, visible_appointments
from app.services import consultation_service
from app.services.data_classification import is_bookable_doctor, is_simulated_hospital
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, date_value, india_now, invalid_input_response, time_value

ACTIVE_APPOINTMENT_STATUSES = {"confirmed", "rescheduled"}
FEE_TOLERANCE_INR = 0.005

appointment_bp = Blueprint("appointments", __name__, url_prefix="/api")


VISIT_TYPES = {"in_person": "in_person_enabled", "online": "online_enabled"}


@appointment_bp.errorhandler(InvalidInput)
def _handle_invalid_input(err: InvalidInput):
    return invalid_input_response(err)


def _future_slot(raw_date, raw_time) -> tuple[str, str]:
    """A real calendar day and time that is not over yet (Indian time)."""
    day, clock = date_value(raw_date, "Date").isoformat(), time_value(raw_time, "Time")
    if f"{day} {clock}" <= india_now().strftime("%Y-%m-%d %H:%M"):
        raise InvalidInput("This time is already over. Please choose a later one.")
    return day, clock


def _slot_key(doctor_id: str, appt_date: str, slot_time: str) -> str:
    return f"{doctor_id}__{appt_date}__{slot_time}"


@appointment_bp.get("/slots/available")
def available_slots():
    doctor_id = request.args.get("doctor_id") or ""
    appt_date = request.args.get("date") or ""
    if not doctor_id or not appt_date:
        return jsonify({"error": "doctor_id and date are required"}), 422

    scheds = firebase_gw.store.query("doctor_schedules", [("doctor_id", "==", doctor_id), ("is_active", "==", True)])
    base_slots = scheds[0]["slots"] if scheds else ["09:00", "09:30", "10:00", "10:30", "11:00", "16:00"]

    now_ts = time.time()
    out = []
    for s in base_slots:
        lock_doc = firebase_gw.store.get_doc("appointment_slots", _slot_key(doctor_id, appt_date, s))
        is_taken = False
        if lock_doc:
            if lock_doc.get("status") == "booked":
                is_taken = True
            elif lock_doc.get("status") == "reserved" and float(lock_doc.get("expires_at", 0)) > now_ts:
                is_taken = True
        out.append({"slot_time": s, "available": not is_taken})
    return jsonify({"doctor_id": doctor_id, "date": appt_date, "slots": out}), 200


@appointment_bp.post("/appointments/reserve")
@require_auth(roles={ROLE_PATIENT})
def reserve_slot():
    data = request.get_json(silent=True) or {}
    doctor_id = data.get("doctor_id")
    appt_date = data.get("appointment_date")
    slot_time = data.get("slot_time")
    if not doctor_id or not appt_date or not slot_time:
        return jsonify({"error": "doctor_id, appointment_date, and slot_time are required"}), 422
    appt_date, slot_time = _future_slot(appt_date, slot_time)

    doc = firebase_gw.store.get_doc("doctor_profiles", doctor_id)
    # Verified doctors, or clearly labelled simulated demo doctors (never shown as verified).
    if not is_bookable_doctor(doc):
        return jsonify({"error": "Verified doctor not found"}), 404

    key = _slot_key(doctor_id, appt_date, slot_time)
    now_ts = time.time()

    def txn(store):
        existing = store.get_doc("appointment_slots", key)
        if existing:
            if existing.get("status") == "booked":
                return None, "Selected slot is already booked"
            if existing.get("status") == "reserved" and float(existing.get("expires_at", 0)) > now_ts:
                if existing.get("reserved_by") != g.current_user["id"]:
                    return None, "Selected slot is temporarily reserved by another patient"
        res_doc = store.set_doc(
            "appointment_slots",
            key,
            {
                "doctor_id": doctor_id,
                "appointment_date": appt_date,
                "slot_time": slot_time,
                "status": "reserved",
                "reserved_by": g.current_user["id"],
                "expires_at": now_ts + 600,
            },
        )
        return res_doc, None

    res_doc, err = firebase_gw.store.run_atomic(txn)
    if err:
        return jsonify({"error": err}), 409
    return jsonify({"reservation": res_doc, "requires_payment": float(doc.get("consultation_fee", 0)) > 0, "amount": float(doc.get("consultation_fee", 0))}), 200


@appointment_bp.post("/appointments/book")
@require_auth(roles={ROLE_PATIENT})
def book_appointment():
    data = request.get_json(silent=True) or {}
    doctor_id = data.get("doctor_id")
    hospital_id = data.get("hospital_id")
    department = (data.get("department") or "").strip()
    appt_date = data.get("appointment_date")
    slot_time = data.get("slot_time")
    visit_type = data.get("visit_type", "in_person")
    payment_id = data.get("payment_id")

    if not appt_date or not slot_time or (not doctor_id and not hospital_id):
        return jsonify({"error": "appointment_date, slot_time, and doctor_id or hospital_id are required"}), 422
    appt_date, slot_time = _future_slot(appt_date, slot_time)
    if visit_type not in VISIT_TYPES:
        raise InvalidInput("visit_type must be in_person or online")

    doc = None
    if doctor_id:
        doc = firebase_gw.store.get_doc("doctor_profiles", doctor_id)
        if not doc:
            from app.db.models import Doctor as SqlDoctor, Hospital as SqlHospital

            with get_db_session() as db:
                sql_doc = db.get(SqlDoctor, doctor_id)
                if sql_doc:
                    sql_hosp = db.get(SqlHospital, sql_doc.hospital_id) if sql_doc.hospital_id else None
                    doc = {
                        "id": sql_doc.id,
                        "full_name": sql_doc.full_name,
                        "user_id": sql_doc.user_id,
                        "hospital_id": sql_doc.hospital_id,
                        "hospital_name": sql_hosp.name if sql_hosp else "",
                        "speciality": sql_doc.specialty,
                        "consultation_fee": float(sql_doc.consultation_fee_inr or 0),
                        "is_verified": bool(sql_doc.is_verified),
                        "data_classification": DATA_SIMULATED if sql_hosp is not None and is_simulated_hospital(sql_hosp) else "",
                    }
        if not is_bookable_doctor(doc):
            return jsonify({"error": "Doctor is not verified to accept appointments"}), 403
    else:
        # Hospital-level department booking: match verified hospital doctor or create department slot
        all_docs = firebase_gw.store.query("doctor_profiles", [("hospital_id", "==", hospital_id)])
        matched = [
            d
            for d in all_docs
            if is_bookable_doctor(d)
            and (not department or department.lower() in (d.get("speciality") or "").lower())
        ]
        if matched:
            doc = matched[0]
            doctor_id = doc["id"]
        else:
            hosp = firebase_gw.store.get_doc("hospitals", hospital_id)
            if not hosp:
                from app.db.models import Hospital as SqlHospital

                with get_db_session() as db:
                    sql_hosp = db.get(SqlHospital, hospital_id)
                    if sql_hosp:
                        hosp = {"id": sql_hosp.id, "name": sql_hosp.name}
            if not hosp:
                return jsonify({"error": "Hospital not found"}), 404
            doctor_id = f"hosp-dept-{hospital_id}"
            doc = {
                "id": doctor_id,
                "full_name": f"{department or 'General OPD'} Desk",
                "user_id": hosp.get("admin_user_id"),
                "hospital_id": hospital_id,
                "hospital_name": hosp.get("name"),
                "speciality": department or "General Medicine",
                "consultation_fee": 0,
                "is_verified": True,
            }

    # A hospital desk has no camera; a doctor decides which kinds of visits to offer.
    if visit_type == "online" and not (doc.get("online_enabled") and doc.get("user_id")):
        raise InvalidInput("Online visits are not offered here. Please choose a visit at the hospital.")
    if visit_type == "in_person" and doc.get("in_person_enabled") is False:
        raise InvalidInput("This doctor offers online visits only.")

    fee = float(doc.get("consultation_fee", 0))
    if fee > 0:
        if not payment_id:
            return jsonify({"error": "Backend-verified payment_id is required for paid appointments"}), 402
        pay = firebase_gw.store.get_doc("payments", payment_id)
        if not pay or pay.get("status") != "paid" or pay.get("patient_user_id") != g.current_user["id"]:
            return jsonify({"error": "Payment not verified on backend"}), 402
        if abs(float(pay.get("amount_inr") or 0) - fee) > FEE_TOLERANCE_INR:
            return jsonify({"error": "Payment amount does not match this doctor's consultation fee", "error_code": "PAYMENT_AMOUNT_MISMATCH"}), 402
        if pay.get("doctor_id") and pay["doctor_id"] != doctor_id:
            return jsonify({"error": "This payment was made for a different doctor", "error_code": "PAYMENT_NOT_FOR_THIS_BOOKING"}), 402

    key = _slot_key(doctor_id, appt_date, slot_time)
    now_ts = time.time()

    def txn(store):
        if fee > 0:
            # Checked inside the atomic block so one payment can never confirm two appointments.
            current_payment = store.get_doc("payments", payment_id)
            if not current_payment or current_payment.get("appointment_id"):
                return None, "This payment has already been used for another appointment"
        existing = store.get_doc("appointment_slots", key)
        if existing:
            if existing.get("status") == "booked":
                return None, "Slot already booked (double-booking prevented)"
            if (
                existing.get("status") == "reserved"
                and float(existing.get("expires_at", 0)) > now_ts
                and existing.get("reserved_by") != g.current_user["id"]
            ):
                return None, "Slot is currently reserved by another patient"

        appt_id = f"appt-{uuid.uuid4().hex[:10]}"
        store.set_doc(
            "appointment_slots",
            key,
            {
                "doctor_id": doctor_id,
                "appointment_date": appt_date,
                "slot_time": slot_time,
                "status": "booked",
                "appointment_id": appt_id,
                "booked_by": g.current_user["id"],
            },
        )
        appt = store.set_doc(
            "appointments",
            appt_id,
            {
                "id": appt_id,
                "patient_user_id": g.current_user["id"],
                "patient_name": g.current_user["full_name"],
                "doctor_id": doctor_id,
                "doctor_user_id": doc.get("user_id"),
                "doctor_name": doc["full_name"],
                "hospital_id": doc.get("hospital_id") or hospital_id,
                "hospital_name": doc.get("hospital_name"),
                "department": department or doc.get("speciality", ""),
                "appointment_date": appt_date,
                "slot_time": slot_time,
                "visit_type": visit_type,
                "fee": fee,
                "payment_id": payment_id,
                "status": "confirmed",
                "reason": data.get("reason", ""),
            },
        )
        if fee > 0:
            store.set_doc("payments", payment_id, {"appointment_id": appt_id, "consumed_at": utc_now_iso()}, merge=True)
        return appt, None

    appt, err = firebase_gw.store.run_atomic(txn)
    if err:
        return jsonify({"error": err}), 409

    # Mirror into relational appointments & appointment_slots
    with get_db_session() as db:
        db.add(
            AppointmentRecord(
                id=appt["id"],
                patient_user_id=appt["patient_user_id"],
                patient_name=appt["patient_name"],
                doctor_id=appt["doctor_id"],
                doctor_name=appt["doctor_name"],
                hospital_id=None,
                hospital_name=appt.get("hospital_name") or "",
                department=appt.get("department") or "",
                appointment_date=appt_date,
                slot_time=slot_time,
                visit_type=visit_type,
                fee_inr=fee,
                payment_id=payment_id,
                status="confirmed",
                reason=appt.get("reason") or "",
            )
        )
        db.merge(
            AppointmentSlotRecord(
                id=key,
                doctor_id=doctor_id,
                appointment_date=appt_date,
                slot_time=slot_time,
                status="booked",
                reserved_by_user_id=g.current_user["id"],
                appointment_id=appt["id"],
            )
        )

    firebase_gw.store.add_doc(
        "notifications",
        {
            "user_id": g.current_user["id"],
            "category": "appointment",
            "title": "Appointment Confirmed",
            "body": f"Confirmed with {doc['full_name']} on {appt_date} at {slot_time}.",
            "is_read": False,
        },
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="APPOINTMENT_BOOKED", resource_type="appointments", resource_id=appt["id"])
    return jsonify({"appointment": appt}), 201


@appointment_bp.get("/appointments")
@require_auth()
def list_appointments():
    # Patients see their own, doctors theirs, hospital admins/staff their hospital's, super admin all.
    return jsonify({"appointments": visible_appointments(g.current_user)}), 200


def _close_appointment(appt: dict, status: str, *, release_slot: bool) -> None:
    """Mirror a status change into SQL, close the online room and, when asked, free the booked slot."""
    consultation_service.end_for_appointment(appt["id"], "appointment")
    slot_key = _slot_key(appt["doctor_id"], appt["appointment_date"], appt["slot_time"])
    if release_slot:
        firebase_gw.store.delete_doc("appointment_slots", slot_key)
    with get_db_session() as db:
        row = db.get(AppointmentRecord, appt["id"])
        if row:
            row.status = status
        if release_slot:
            slot_row = db.get(AppointmentSlotRecord, slot_key)
            if slot_row:
                db.delete(slot_row)


def _appointment_or_error(appt_id: str):
    appt = firebase_gw.store.get_doc("appointments", appt_id)
    if not appt:
        return None, (jsonify({"error": "Appointment not found"}), 404)
    if not can_manage_appointment(g.current_user, appt):
        return None, (jsonify({"error": "You are not allowed to change this appointment", "error_code": "FORBIDDEN_OWNERSHIP"}), 403)
    if appt.get("status") not in ACTIVE_APPOINTMENT_STATUSES:
        return None, (jsonify({"error": f"Appointment is {appt.get('status')} and can no longer be changed", "error_code": "APPOINTMENT_NOT_ACTIVE"}), 409)
    return appt, None


@appointment_bp.patch("/appointments/<appt_id>/cancel")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN, ROLE_STAFF})
def cancel_appointment(appt_id: str):
    appt, error = _appointment_or_error(appt_id)
    if error:
        return error

    firebase_gw.store.set_doc("appointments", appt_id, {"status": "cancelled", "cancelled_at": utc_now_iso()}, merge=True)
    _close_appointment(appt, "cancelled", release_slot=True)
    firebase_gw.store.add_doc(
        "notifications",
        {
            "user_id": appt["patient_user_id"],
            "category": "appointment",
            "title": "Appointment Cancelled",
            "body": f"Your appointment with {appt.get('doctor_name')} on {appt.get('appointment_date')} was cancelled.",
            "is_read": False,
        },
    )
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="APPOINTMENT_CANCELLED", resource_type="appointments", resource_id=appt_id)
    return jsonify({"id": appt_id, "status": "cancelled"}), 200


@appointment_bp.patch("/appointments/<appt_id>/reschedule")
@require_auth(roles={ROLE_PATIENT, ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN})
def reschedule_appointment(appt_id: str):
    appt, error = _appointment_or_error(appt_id)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    new_date = data.get("appointment_date")
    new_slot = data.get("slot_time")
    if not new_date or not new_slot:
        return jsonify({"error": "appointment_date and slot_time required"}), 422
    new_date, new_slot = _future_slot(new_date, new_slot)

    old_key = _slot_key(appt["doctor_id"], appt["appointment_date"], appt["slot_time"])
    new_key = _slot_key(appt["doctor_id"], new_date, new_slot)
    now_ts = time.time()

    def txn(store):
        clash = store.get_doc("appointment_slots", new_key)
        if clash and clash.get("appointment_id") != appt_id:
            if clash.get("status") == "booked":
                return None, "Target slot is already booked"
            if clash.get("status") == "reserved" and float(clash.get("expires_at", 0)) > now_ts and clash.get("reserved_by") != appt["patient_user_id"]:
                return None, "Target slot is currently reserved by another patient"
        if old_key != new_key:
            store.delete_doc("appointment_slots", old_key)
        store.set_doc(
            "appointment_slots",
            new_key,
            {"doctor_id": appt["doctor_id"], "appointment_date": new_date, "slot_time": new_slot, "status": "booked", "appointment_id": appt_id},
        )
        updated = store.set_doc(
            "appointments",
            appt_id,
            {"appointment_date": new_date, "slot_time": new_slot, "status": "rescheduled"},
            merge=True,
        )
        return updated, None

    updated, err = firebase_gw.store.run_atomic(txn)
    if err:
        return jsonify({"error": err}), 409

    # Keep the relational mirror in step (previously it kept the old date and slot).
    with get_db_session() as db:
        row = db.get(AppointmentRecord, appt_id)
        if row:
            row.appointment_date = new_date
            row.slot_time = new_slot
            row.status = "rescheduled"
        if old_key != new_key:
            old_slot = db.get(AppointmentSlotRecord, old_key)
            if old_slot:
                db.delete(old_slot)
        db.merge(
            AppointmentSlotRecord(
                id=new_key,
                doctor_id=appt["doctor_id"],
                appointment_date=new_date,
                slot_time=new_slot,
                status="booked",
                reserved_by_user_id=appt["patient_user_id"],
                appointment_id=appt_id,
            )
        )
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="APPOINTMENT_RESCHEDULED", resource_type="appointments", resource_id=appt_id)
    return jsonify({"appointment": for_viewer(g.current_user, updated)}), 200


# Doctor / hospital-admin response to a booking. Bookings are already paid and "confirmed" when
# created, so "accept" only records the doctor's acknowledgement; "reject" closes the appointment,
# frees the slot and tells the patient how a refund happens (refunds are issued by the hospital
# admin or super admin, POST /api/payments/<id>/refund); "complete" closes it after the visit.
RESPONSE_ACTIONS = {"accept", "reject", "complete"}
MAX_REASON_CHARS = 300


@appointment_bp.patch("/appointments/<appt_id>/respond")
@require_auth(roles={ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN}, require_verified=True)
def respond_to_appointment(appt_id: str):
    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "").strip().lower()
    if action not in RESPONSE_ACTIONS:
        return jsonify({"error": "action must be accept, reject or complete", "error_code": "VALIDATION_ERROR"}), 422
    reason = str(data.get("reason") or "").strip()
    if len(reason) > MAX_REASON_CHARS:
        return jsonify({"error": f"reason must be at most {MAX_REASON_CHARS} characters", "error_code": "VALIDATION_ERROR"}), 422
    if action == "reject" and not reason:
        return jsonify({"error": "Please give the patient a reason for rejecting the appointment", "error_code": "VALIDATION_ERROR"}), 422

    appt = firebase_gw.store.get_doc("appointments", appt_id)
    if not appt:
        return jsonify({"error": "Appointment not found"}), 404
    if not can_respond_to_appointment(g.current_user, appt):
        return jsonify({"error": "You are not allowed to respond to this appointment", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    if appt.get("status") not in ACTIVE_APPOINTMENT_STATUSES:
        return jsonify(
            {"error": f"Appointment is {appt.get('status')} and can no longer be changed", "error_code": "APPOINTMENT_NOT_ACTIVE"}
        ), 409
    if action == "accept" and appt.get("doctor_response") == "accepted":
        return jsonify({"appointment": for_viewer(g.current_user, appt)}), 200

    now = utc_now_iso()
    actor = {"id": g.current_user["id"], "role": g.current_user["role"]}
    if action == "accept":
        changes = {"doctor_response": "accepted", "responded_at": now, "responded_by": actor}
        title, body = "Appointment Accepted", f"{appt.get('doctor_name') or 'Your doctor'} accepted your appointment on {appt.get('appointment_date')} at {appt.get('slot_time')}."
    elif action == "reject":
        changes = {"status": "rejected", "doctor_response": "rejected", "rejection_reason": reason, "responded_at": now, "responded_by": actor}
        title = "Appointment Not Accepted"
        body = (
            f"{appt.get('doctor_name') or 'The doctor'} could not accept your appointment on {appt.get('appointment_date')}. "
            f"Reason: {reason}. If you paid, ask the hospital to refund it; the refund status appears in Payment History."
        )
    else:
        changes = {"status": "completed", "completed_at": now, "responded_by": actor}
        title, body = "Visit Completed", f"Your appointment with {appt.get('doctor_name') or 'the doctor'} on {appt.get('appointment_date')} is marked completed."

    updated = firebase_gw.store.set_doc("appointments", appt_id, changes, merge=True)
    if "status" in changes:
        _close_appointment(appt, changes["status"], release_slot=action == "reject")
    firebase_gw.store.add_doc(
        "notifications",
        {"user_id": appt["patient_user_id"], "category": "appointment", "title": title, "body": body, "is_read": False},
    )
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action={"accept": "APPOINTMENT_ACCEPTED", "reject": "APPOINTMENT_REJECTED", "complete": "APPOINTMENT_COMPLETED"}[action],
        resource_type="appointments",
        resource_id=appt_id,
    )
    return jsonify({"appointment": for_viewer(g.current_user, updated)}), 200
