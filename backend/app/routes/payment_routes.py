import hashlib
import hmac
import logging
import secrets
import uuid
from typing import Optional

from flask import Blueprint, g, jsonify, request

from app.config.settings import settings
from app.db.models import Doctor, PaymentRecord
from app.db.session import get_db_session
from app.middleware.auth_middleware import ROLE_HOSPITAL_ADMIN, ROLE_PATIENT, ROLE_SUPER_ADMIN, is_super_admin, log_audit, require_auth
from app.services import integration_health
from app.services.access_control import managed_hospital_ids
from app.models.schemas import DATA_LIVE, DATA_SIMULATED
from app.services.firebase_service import firebase_gw, utc_now_iso
from app.services.partner_service import InvalidInput, invalid_input_response, part_value

payment_bp = Blueprint("payments", __name__, url_prefix="/api/payments")
payment_bp.register_error_handler(InvalidInput, invalid_input_response)


def _doctor_consultation_fee(doctor_id: str) -> Optional[float]:
    """The fee is always read on the server; a client-supplied amount is never trusted."""
    doc = firebase_gw.store.get_doc("doctor_profiles", doctor_id)
    if doc:
        return float(doc.get("consultation_fee") or 0)
    with get_db_session() as db:
        sql_doc = db.get(Doctor, doctor_id)
        if sql_doc:
            return float(sql_doc.consultation_fee_inr or 0)
    return None


@payment_bp.post("/create-order")
@require_auth(roles={ROLE_PATIENT})
def create_order():
    data = request.get_json(silent=True) or {}
    purpose = data.get("purpose", "doctor_consultation")
    if purpose != "doctor_consultation":
        return jsonify({"error": "Unsupported payment purpose", "error_code": "UNSUPPORTED_PURPOSE"}), 422
    doctor_id = (data.get("doctor_id") or "").strip()
    if not doctor_id:
        return jsonify({"error": "doctor_id is required to create a consultation payment", "error_code": "VALIDATION_ERROR"}), 422
    amount_inr = _doctor_consultation_fee(doctor_id)
    if amount_inr is None:
        return jsonify({"error": "Doctor not found"}), 404
    if data.get("amount_inr") is not None:
        try:
            client_amount = float(data.get("amount_inr") or 0)
        except (TypeError, ValueError):
            return jsonify({"error": "amount_inr must be a number", "error_code": "VALIDATION_ERROR"}), 422
        if abs(client_amount - amount_inr) > 0.005:
            return jsonify({"error": "The amount does not match the doctor's current fee. Refresh and try again.", "error_code": "PAYMENT_AMOUNT_MISMATCH"}), 409

    if amount_inr <= 0:
        return jsonify({"error": "Free services do not require a payment order"}), 400

    pay_id = f"pay-{uuid.uuid4().hex[:10]}"
    order_id = f"order_{secrets.token_hex(6)}"
    mode = DATA_SIMULATED
    payment_mode_label = "TEST MODE"

    if settings.PAYMENT_MODE == "live" and not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
        return jsonify({"error": "Payments are not set up on this website yet.", "error_code": "PAYMENTS_NOT_CONFIGURED"}), 503
    if settings.PAYMENT_MODE == "live":
        try:
            import razorpay

            rz = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
            rz_order = rz.order.create({"amount": int(amount_inr * 100), "currency": "INR", "receipt": pay_id})
            order_id = rz_order["id"]
            mode = DATA_LIVE
            payment_mode_label = "LIVE RAZORPAY"
            integration_health.record("payments", True, "Razorpay created an order")
        except Exception as exc:  # never fall back to a fake order in live mode
            logging.getLogger(__name__).error("Razorpay order creation failed: %s", type(exc).__name__)
            integration_health.record("payments", False, f"Razorpay did not create an order ({type(exc).__name__})")
            return jsonify({"error": "The payment provider could not create an order. No money was taken. Please try again.", "error_code": "PAYMENT_PROVIDER_ERROR"}), 502

    pay_doc = firebase_gw.store.set_doc(
        "payments",
        pay_id,
        {
            "id": pay_id,
            "patient_user_id": g.current_user["id"],
            "razorpay_order_id": order_id,
            "amount_inr": amount_inr,
            "currency": "INR",
            "purpose": purpose,
            "doctor_id": doctor_id,
            "appointment_id": None,
            "status": "created",
            "payment_mode_label": payment_mode_label,
            "data_classification": mode,
        },
    )
    return jsonify({"payment": pay_doc, "razorpay_key_id": settings.RAZORPAY_KEY_ID or "rzp_test_demo"}), 201


@payment_bp.post("/verify")
@require_auth(roles={ROLE_PATIENT})
def verify_payment():
    data = request.get_json(silent=True) or {}
    payment_id = data.get("payment_id")
    razorpay_order_id = data.get("razorpay_order_id")
    razorpay_payment_id = data.get("razorpay_payment_id")
    razorpay_signature = data.get("razorpay_signature")

    pay = firebase_gw.store.get_doc("payments", payment_id or "")
    if not pay or pay["patient_user_id"] != g.current_user["id"]:
        return jsonify({"error": "Payment record not found"}), 404
    if pay["status"] == "paid":
        return jsonify({"payment": pay, "message": "Already verified"}), 200

    # The proof must belong to the order of this payment, or one real payment could confirm many bookings.
    if razorpay_order_id != pay.get("razorpay_order_id"):
        return jsonify({"error": "This payment proof belongs to another order", "error_code": "ORDER_MISMATCH"}), 400
    live = settings.PAYMENT_MODE == "live"
    if live and not settings.RAZORPAY_KEY_SECRET:
        return jsonify({"error": "Payments are not set up on this website yet.", "error_code": "PAYMENTS_NOT_CONFIGURED"}), 503

    secret = settings.RAZORPAY_KEY_SECRET or "smartcare_test_payment_secret"
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # In test_mode without live key, require valid HMAC with test secret OR explicit test signature token
    if live:
        if not hmac.compare_digest(expected_sig, razorpay_signature or ""):
            firebase_gw.store.set_doc("payments", pay["id"], {"status": "failed"}, merge=True)
            return jsonify({"error": "Razorpay signature verification failed"}), 400
    else:
        if not razorpay_payment_id or (
            razorpay_signature != "test_verified_sig" and not hmac.compare_digest(expected_sig, razorpay_signature or "")
        ):
            return jsonify({"error": "Invalid test payment verification signature"}), 400

    updated = firebase_gw.store.set_doc(
        "payments",
        pay["id"],
        {"status": "paid", "razorpay_payment_id": razorpay_payment_id, "verified_at": utc_now_iso()},
        merge=True,
    )
    with get_db_session() as db:
        db.merge(
            PaymentRecord(
                id=pay["id"],
                patient_user_id=pay["patient_user_id"],
                razorpay_order_id=pay.get("razorpay_order_id") or "",
                razorpay_payment_id=razorpay_payment_id or "",
                amount_inr=float(pay.get("amount_inr") or 0),
                purpose=pay.get("purpose") or "doctor_consultation",
                status="paid",
                payment_mode=settings.PAYMENT_MODE,
            )
        )
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="PAYMENT_VERIFIED", resource_type="payments", resource_id=pay["id"])
    return jsonify({"payment": updated}), 200


@payment_bp.post("/webhook")
def payment_webhook():
    if settings.PAYMENT_MODE == "live":
        # Razorpay signs every message. Without the secret nobody can tell who sent it.
        expected = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), request.get_data(), hashlib.sha256).hexdigest()
        if not settings.RAZORPAY_WEBHOOK_SECRET or not hmac.compare_digest(expected, request.headers.get("X-Razorpay-Signature") or ""):
            return jsonify({"error": "Invalid webhook signature", "error_code": "INVALID_SIGNATURE"}), 400
    payload = request.get_json(silent=True) or {}
    event_id = payload.get("event_id") or part_value(part_value(part_value(payload, "payload"), "payment"), "entity").get("id")
    if event_id and not isinstance(event_id, str):
        raise InvalidInput("event_id must be text")
    if event_id and firebase_gw.store.get_ephemeral(f"rzp_wh:{event_id}"):
        return jsonify({"status": "duplicate_ignored"}), 200
    if event_id:
        firebase_gw.store.set_ephemeral(f"rzp_wh:{event_id}", True, ttl_seconds=3600)
    return jsonify({"status": "processed"}), 200


@payment_bp.post("/<payment_id>/refund")
@require_auth(roles={ROLE_HOSPITAL_ADMIN, ROLE_SUPER_ADMIN})
def refund_payment(payment_id: str):
    """Refunds are issued by the provider: the admin of the appointment's hospital, or the super admin."""
    pay = firebase_gw.store.get_doc("payments", payment_id)
    if not pay:
        return jsonify({"error": "Payment not found"}), 404
    if not is_super_admin(g.current_user):
        appt = firebase_gw.store.get_doc("appointments", pay.get("appointment_id") or "")
        if not appt or appt.get("hospital_id") not in managed_hospital_ids(g.current_user):
            return jsonify({"error": "You can only refund payments for your own hospital's appointments", "error_code": "FORBIDDEN_OWNERSHIP"}), 403
    if pay["status"] != "paid":
        return jsonify({"error": "Only paid transactions can be refunded"}), 400
    updated = firebase_gw.store.set_doc(
        "payments",
        payment_id,
        {"status": "refunded", "refunded_at": utc_now_iso(), "refunded_by": g.current_user["id"]},
        merge=True,
    )
    with get_db_session() as db:
        row = db.get(PaymentRecord, payment_id)
        if row:
            row.status = "refunded"
    log_audit(actor_user_id=g.current_user["id"], actor_role=g.current_user["role"], action="PAYMENT_REFUNDED", resource_type="payments", resource_id=payment_id)
    return jsonify({"payment": updated}), 200


@payment_bp.get("/history")
@require_auth(roles={ROLE_PATIENT})
def payment_history():
    items = firebase_gw.store.query("payments", [("patient_user_id", "==", g.current_user["id"])])
    return jsonify({"payments": items}), 200
