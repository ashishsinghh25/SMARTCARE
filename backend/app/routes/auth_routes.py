import re
import secrets
import uuid

from flask import Blueprint, g, jsonify, request

from app.config.settings import settings
from app.middleware.auth_middleware import (
    ROLE_AMBULANCE_DRIVER,
    ROLE_DIAGNOSTIC_ADMIN,
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_PATIENT,
    ROLE_PHARMACY_ADMIN,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN,
    log_audit,
    require_auth,
    revoke_token,
)
from app.db.demo_identity import DEMO_ACCOUNTS, DEMO_PASSWORD
from app.models.schemas import ALLOWED_STAFF_SUBROLES, ALLOWED_THEMES, DATA_USER_ENTERED, SUPPORTED_LANGUAGES
from app.services.emergency_id_service import ensure_profile
from app.services.firebase_service import firebase_gw
from app.services.partner_service import notify, notify_admins
from app.utils.validation import profile_fields_problem
from app.services.email_service import EmailNotSent, email_configured
from app.services.google_signin_service import (
    GoogleSigninRefused,
    google_identity,
    google_identity_from_access_token,
    google_signin_configured,
)
from app.services.password_reset_service import (
    cancel_links_of,
    create_link_token,
    password_version,
    reset_not_allowed,
    send_reset_email,
    use_link_token,
)
from app.services.otp_service import (
    OTP_LOCKED,
    OTP_OK,
    check_code,
    issue_code,
    otp_delivery_available,
    otp_delivery_not_configured_response,
)
from app.services.user_service import (
    create_user,
    find_user_by_identifier,
    identity_in_use,
    normalize_email,
    normalize_phone,
    public_user_view,
    update_user,
)
from app.utils.rate_limit import check_limits, client_ip
from app.utils.security import create_access_token, hash_password, verify_password

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# Roles anyone may register for. super_admin is never self-registered (see scripts/create_super_admin.py).
SELF_REGISTRATION_ROLES = {
    ROLE_PATIENT,
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_STAFF,
    ROLE_AMBULANCE_DRIVER,
    ROLE_DIAGNOSTIC_ADMIN,
    ROLE_PHARMACY_ADMIN,
}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?\d{7,15}$")
# Equalises response time when the account does not exist (no user-enumeration by timing).
_DUMMY_HASH = hash_password(secrets.token_hex(16))
DEMO_EMAILS = frozenset(a.email for a in DEMO_ACCOUNTS)
PUBLIC_DEMO_PASSWORD = DEMO_PASSWORD  # published for the demo accounts; never valid for a super admin in production


def _validation_error(message: str):
    return jsonify({"error": message, "error_code": "VALIDATION_ERROR"}), 422


def _find_hospital_by_invite(invite_code: str):
    if not invite_code:
        return None
    matches = firebase_gw.store.query("hospitals", [("invite_code", "==", invite_code)])
    return matches[0] if matches else None


@auth_bp.post("/register")
def register():
    limited = check_limits([("register:ip", client_ip(), settings.REGISTRATIONS_PER_HOUR, 3600)], "registration attempts")
    if limited is not None:
        return limited

    data = request.get_json(silent=True) or {}
    role = (data.get("role") or ROLE_PATIENT).strip()
    full_name = (data.get("full_name") or "").strip()
    email = normalize_email(data.get("email"))
    phone = normalize_phone(data.get("phone"))
    password = data.get("password") or ""
    staff_subrole = (data.get("staff_subrole") or "").strip()

    # Legacy registration form: drivers used to register as hospital_staff + ambulance_driver sub-role.
    if role == ROLE_STAFF and staff_subrole == ROLE_AMBULANCE_DRIVER:
        role = ROLE_AMBULANCE_DRIVER

    if role == ROLE_SUPER_ADMIN or role not in SELF_REGISTRATION_ROLES:
        return jsonify({"error": "Invalid or unauthorized registration role", "error_code": "ROLE_NOT_ALLOWED"}), 403
    if not (2 <= len(full_name) <= 120):
        return _validation_error("Full name must be 2 to 120 characters.")
    if not (8 <= len(password) <= 128):
        return _validation_error("Password must be 8 to 128 characters.")
    if not email and not phone:
        return _validation_error("An e-mail address or a mobile number is required.")
    if email and not EMAIL_RE.match(email):
        return _validation_error("Enter a valid e-mail address.")
    if phone and not PHONE_RE.match(phone):
        return _validation_error("Enter a valid mobile number (digits only, optional leading +).")

    # Validate every role-specific value BEFORE anything is written, so a bad value can never leave
    # a half-created account behind.
    experience_years, consultation_fee = 0, 500.0
    if role == ROLE_DOCTOR:
        try:
            experience_years = int(data.get("experience_years") or 0)
            fee = data.get("consultation_fee")
            consultation_fee = float(500 if fee in (None, "") else fee)  # a fee of 0 means free
        except (TypeError, ValueError):
            return _validation_error("experience_years and consultation_fee must be numbers.")
        if not 0 <= experience_years <= 70:
            return _validation_error("experience_years must be between 0 and 70.")
        if not (consultation_fee == consultation_fee and 0 <= consultation_fee <= 100000):  # also rejects NaN
            return _validation_error("consultation_fee must be between 0 and 100000.")
    if role == ROLE_PATIENT:
        problem = profile_fields_problem(
            {k: data[k] for k in ("allergies", "emergency_contacts", "blood_group", "date_of_birth", "gender", "address", "abha_id") if k in data}
        )
        if problem:
            return _validation_error(problem)

    taken = identity_in_use(email, phone)
    if taken:
        return jsonify({"error": f"An account with this {taken} already exists", "error_code": "DUPLICATE_ACCOUNT"}), 409

    user_id = f"user-{uuid.uuid4().hex[:12]}"
    verification_status = "verified" if role == ROLE_PATIENT else "pending_verification"
    extra: dict = {"data_classification": DATA_USER_ENTERED}
    hospital = None

    if role == ROLE_STAFF:
        if staff_subrole not in ALLOWED_STAFF_SUBROLES:
            return _validation_error(f"Invalid staff subrole. Allowed: {sorted(ALLOWED_STAFF_SUBROLES)}")
        hospital = _find_hospital_by_invite((data.get("invite_code") or "").strip())
        if not hospital:
            return jsonify({"error": "Valid hospital invitation code is required for staff registration", "error_code": "INVITE_REQUIRED"}), 403
        verification_status = "verified"
        extra.update(hospital_id=hospital["id"], staff_subrole=staff_subrole)
    elif role == ROLE_AMBULANCE_DRIVER:
        invite_code = (data.get("invite_code") or "").strip()
        if invite_code:
            hospital = _find_hospital_by_invite(invite_code)
            if not hospital:
                return jsonify({"error": "Hospital invitation code not recognised", "error_code": "INVITE_INVALID"}), 403
            extra["hospital_id"] = hospital["id"]
            verification_status = "verified"
        # A driver still needs a verified driver profile (licence) before accepting any booking.

    password_hash = hash_password(password)
    # The SQL account is written first: if it fails (e.g. a concurrent duplicate -> 409) nothing else is written.
    user = create_user(
        user_id=user_id,
        email=email,
        phone=phone,
        password_hash=password_hash,
        full_name=full_name,
        role=role,
        verification_status=verification_status,
        is_verified=verification_status == "verified",
        preferred_language=data.get("preferred_language") or "en",
        extra=extra,
    )

    store = firebase_gw.store
    if role in {ROLE_STAFF, ROLE_AMBULANCE_DRIVER} and hospital:
        store.add_doc(
            "hospital_staff",
            {
                "user_id": user_id,
                "hospital_id": hospital["id"],
                "full_name": full_name,
                "staff_subrole": staff_subrole if role == ROLE_STAFF else ROLE_AMBULANCE_DRIVER,
                "status": "active",
            },
        )
    elif role == ROLE_PATIENT:
        _start_patient_profile(user_id, data)
    elif role == ROLE_DOCTOR:
        doc_id = f"doc-{uuid.uuid4().hex[:10]}"
        store.set_doc(
            "doctor_profiles",
            doc_id,
            {
                "id": doc_id,
                "user_id": user_id,
                "full_name": full_name,
                "medical_registration_number": data.get("medical_registration_number", ""),
                "qualifications": data.get("qualifications", ""),
                "speciality": data.get("speciality", "General Medicine"),
                "experience_years": experience_years,
                "consultation_fee": consultation_fee,
                "hospital_id": data.get("hospital_id"),
                "hospital_name": data.get("hospital_affiliation", "Independent"),
                "online_enabled": bool(data.get("online_enabled", True)),
                "in_person_enabled": bool(data.get("in_person_enabled", True)),
                "verification_status": "pending_verification",
                "is_verified": False,
                "data_classification": DATA_USER_ENTERED,
            },
        )
        store.add_doc(
            "doctor_verifications",
            {
                "doctor_id": doc_id,
                "user_id": user_id,
                "registration_number": data.get("medical_registration_number", ""),
                "status": "pending_verification",
            },
        )
    elif role == ROLE_HOSPITAL_ADMIN:
        hosp_id = f"hosp-{uuid.uuid4().hex[:10]}"
        store.set_doc(
            "hospitals",
            hosp_id,
            {
                "id": hosp_id,
                "admin_user_id": user_id,
                "name": data.get("hospital_name") or full_name,
                "registration_number": data.get("hospital_registration_number", ""),
                "hospital_type": data.get("hospital_type", "Multi-Specialty"),
                "address": data.get("address", ""),
                "city": data.get("city", ""),
                "lat": data.get("lat"),
                "lng": data.get("lng"),
                "phone": phone or data.get("official_phone", ""),
                "email": email,
                "departments": data.get("departments") or [],
                "specialties": data.get("specialties") or [],
                "facilities": data.get("facilities") or [],
                "emergency_services": bool(data.get("emergency_services", False)),
                "verification_status": "pending_verification",
                "is_verified": False,
                "invite_code": f"HOSP-{secrets.token_hex(3).upper()}",
                "data_classification": DATA_USER_ENTERED,
            },
        )
        store.add_doc("hospital_verification", {"hospital_id": hosp_id, "admin_user_id": user_id, "status": "pending_verification"})
    elif role in {ROLE_DIAGNOSTIC_ADMIN, ROLE_PHARMACY_ADMIN}:
        collection = "laboratories" if role == ROLE_DIAGNOSTIC_ADMIN else "pharmacies"
        prefix = "lab" if role == ROLE_DIAGNOSTIC_ADMIN else "pharm"
        org_id = f"{prefix}-{uuid.uuid4().hex[:10]}"
        store.set_doc(
            collection,
            org_id,
            {
                "id": org_id,
                "admin_user_id": user_id,
                "name": (data.get("organization_name") or full_name).strip(),
                "registration_number": data.get("organization_registration_number", ""),
                "address": data.get("address", ""),
                "city": data.get("city", ""),
                "phone": phone or data.get("official_phone", ""),
                "email": email,
                "verification_status": "pending_verification",
                "is_verified": False,
                "data_classification": DATA_USER_ENTERED,
            },
        )

    if verification_status == "pending_verification" and role != ROLE_AMBULANCE_DRIVER:
        # Drivers are announced when they send their licence (emergency_routes).
        notify_admins("verification", "New account to verify", f"A new {role.replace('_', ' ')} account waits for verification.", resource_id=user_id)
    log_audit(actor_user_id=user_id, actor_role=role, action="USER_REGISTERED", resource_type="user", resource_id=user_id)
    token = create_access_token(user_id, role)
    return jsonify({"access_token": token, "user": public_user_view(user)}), 201


def _start_patient_profile(user_id: str, data: dict) -> None:
    """The health profile of a new patient account (registration form or Google), with its emergency QR code."""
    firebase_gw.store.set_doc(
        "patient_profiles",
        user_id,
        {
            "user_id": user_id,
            "date_of_birth": data.get("date_of_birth"),
            "gender": data.get("gender"),
            "address": data.get("address"),
            "emergency_contacts": data.get("emergency_contacts") or [],
            "abha_id": data.get("abha_id"),
            "medical_history": data.get("medical_history", ""),
            "allergies": data.get("allergies") or [],
            "blood_group": data.get("blood_group"),
            "emergency_qr_enabled": True,
            "data_classification": DATA_USER_ENTERED,
        },
    )
    ensure_profile(user_id)  # adds the emergency QR code


@auth_bp.get("/google/config")
def google_config():
    """Whether "Continue with Google" is set up, and the client ID that Google's button needs (not a secret)."""
    configured = google_signin_configured()
    return jsonify({"configured": configured, "client_id": settings.GOOGLE_CLIENT_ID if configured else None}), 200


@auth_bp.post("/google")
def google_signin():
    """Continue with Google, for patients: signs in the patient account with Google's verified e-mail address,
    or makes a new patient account. Staff and administrators always sign in with their password."""
    limited = check_limits([("google:ip", client_ip(), 30, 600)], "Google sign-in attempts")
    if limited is not None:
        return limited
    if not google_signin_configured():
        return jsonify(
            {"error": "Sign-in with Google is not set up on this server.", "error_code": "GOOGLE_SIGNIN_NOT_CONFIGURED", "integration_status": "NOT_CONFIGURED"}
        ), 503
    data = request.get_json(silent=True) or {}
    try:
        # SMARTCARE's own button sends an access token; Google's ready-made button sends an ID token ("credential").
        google = google_identity_from_access_token(data["access_token"]) if data.get("access_token") else google_identity(data.get("credential"))
    except GoogleSigninRefused as refused:
        return jsonify({"error": refused.message, "error_code": refused.code}), refused.status

    user = find_user_by_identifier(google["email"])
    created = user is None
    if created:
        limited = check_limits([("register:ip", client_ip(), settings.REGISTRATIONS_PER_HOUR, 3600)], "registration attempts")
        if limited is not None:
            return limited
        user_id = f"user-{uuid.uuid4().hex[:12]}"
        user = create_user(
            user_id=user_id,
            email=google["email"],
            phone=None,
            # Nobody knows this password: the person signs in with Google, or sets a password with "Forgot password".
            password_hash=hash_password(secrets.token_urlsafe(32)),
            full_name=google["name"],
            role=ROLE_PATIENT,
            verification_status="verified",
            is_verified=True,
            extra={"data_classification": DATA_USER_ENTERED, "google_account": google["account"], "signed_up_with": "google"},
        )
        _start_patient_profile(user_id, {})
    else:
        refused = _google_refusal(user, google)
        if refused is not None:
            return refused
        if not user.get("google_account"):
            user = update_user(user["id"], {"google_account": google["account"]}) or user

    log_audit(
        actor_user_id=user["id"],
        actor_role=user["role"],
        action="USER_REGISTERED" if created else "USER_LOGIN",
        resource_type="user",
        resource_id=user["id"],
        metadata={"method": "google"},
    )
    token = create_access_token(user["id"], user["role"], {"pwv": password_version(user)})
    return jsonify({"access_token": token, "user": public_user_view(user), "new_account": created}), 201 if created else 200


def _google_refusal(user: dict, google: dict):
    if user["email"] in DEMO_EMAILS:
        return jsonify({"error": "The demo accounts sign in with their password.", "error_code": "GOOGLE_SIGNIN_PATIENTS_ONLY"}), 403
    if not user.get("is_active", True):
        return jsonify({"error": "Account deactivated", "error_code": "ACCOUNT_INACTIVE"}), 403
    if user["role"] != ROLE_PATIENT or set(user.get("approved_roles") or [user["role"]]) != {ROLE_PATIENT}:
        return jsonify(
            {"error": "Continue with Google is for patient accounts. Doctors, staff and administrators sign in with their password.", "error_code": "GOOGLE_SIGNIN_PATIENTS_ONLY"}
        ), 403
    if user.get("google_account") and user["google_account"] != google["account"]:
        return jsonify(
            {"error": "This e-mail address is linked to another Google account. Please sign in with your password.", "error_code": "GOOGLE_ACCOUNT_MISMATCH"}
        ), 403
    return None


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or data.get("email") or "").strip()
    password = data.get("password") or ""
    if not identifier or not password:
        return jsonify({"error": "Email/mobile and password are required", "error_code": "VALIDATION_ERROR"}), 422

    # Only wrong passwords use up these attempts: a class may sign in together from one Wi-Fi. The password
    # of the demo accounts is public, so there is nothing to guess, and nobody may lock them for the others.
    wrong_passwords = [("login:ip", client_ip(), 30, 600)]
    if identifier.lower() not in DEMO_EMAILS:
        wrong_passwords.append(("login:identifier", identifier.lower(), 10, 600))
    limited = check_limits([("login:all", client_ip(), 300, 600)], "sign-in attempts")
    if limited is None:
        limited = check_limits(wrong_passwords, "sign-in attempts", record=False)
    if limited is not None:
        return limited

    user = find_user_by_identifier(identifier)
    if not verify_password(password, (user or {}).get("password_hash") or _DUMMY_HASH) or user is None:
        check_limits(wrong_passwords)
        return jsonify({"error": "Incorrect email or password.", "error_code": "INVALID_CREDENTIALS"}), 401
    if not user.get("is_active", True):
        return jsonify({"error": "Account deactivated", "error_code": "ACCOUNT_INACTIVE"}), 403
    if user["role"] == ROLE_SUPER_ADMIN and settings.IS_PRODUCTION and password == PUBLIC_DEMO_PASSWORD:
        return jsonify(
            {
                "error": "This administrator account still uses the public demo password. Set a private password with scripts/create_super_admin.py.",
                "error_code": "INSECURE_ADMIN_PASSWORD",
            }
        ), 403

    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="USER_LOGIN", resource_type="user", resource_id=user["id"])
    token = create_access_token(user["id"], user["role"], {"pwv": password_version(user)})
    return jsonify({"access_token": token, "user": public_user_view(user)}), 200


@auth_bp.post("/logout")
@require_auth()
def logout():
    revoke_token(g.token_claims)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="USER_LOGOUT",
        resource_type="user",
        resource_id=g.current_user["id"],
    )
    return jsonify({"status": "logged_out"}), 200


@auth_bp.get("/profile")
@require_auth()
def get_auth_profile():
    return jsonify({"user": public_user_view(g.current_user)}), 200


@auth_bp.patch("/profile")
@require_auth()
def update_account_profile():
    """Account details every role may change itself: display name and language.

    E-mail and phone are login identifiers. Changing them needs a verified OTP flow, which is not
    built yet, so they are refused here rather than changed unverified. Role and verification are
    never accepted from this endpoint.
    """
    data = request.get_json(silent=True) or {}
    blocked = sorted(set(data) & {"email", "phone", "role", "approved_roles", "verification_status", "is_verified", "is_active", "password", "password_hash"})
    if blocked:
        return jsonify(
            {"error": f"These fields cannot be changed here: {', '.join(blocked)}", "error_code": "FIELD_NOT_EDITABLE"}
        ), 422
    changes = {}
    if "full_name" in data:
        full_name = str(data.get("full_name") or "").strip()
        if not (2 <= len(full_name) <= 120):
            return jsonify({"error": "Full name must be 2-120 characters", "error_code": "VALIDATION_ERROR"}), 422
        changes["full_name"] = full_name
    if "preferred_language" in data:
        lang = str(data.get("preferred_language") or "").strip()
        if lang not in SUPPORTED_LANGUAGES:
            return jsonify(
                {"error": f"preferred_language must be one of {sorted(SUPPORTED_LANGUAGES)}", "error_code": "VALIDATION_ERROR"}
            ), 422
        changes["preferred_language"] = lang
    if not changes:
        return jsonify({"error": "Nothing to update (full_name or preferred_language)", "error_code": "VALIDATION_ERROR"}), 422
    updated = update_user(g.current_user["id"], changes)
    log_audit(
        actor_user_id=g.current_user["id"],
        actor_role=g.current_user["role"],
        action="ACCOUNT_PROFILE_UPDATED",
        resource_type="user",
        resource_id=g.current_user["id"],
        metadata={"fields": sorted(changes)},
    )
    return jsonify({"user": public_user_view(updated or g.current_user)}), 200


@auth_bp.patch("/theme")
@require_auth()
def update_theme():
    data = request.get_json(silent=True) or {}
    theme = data.get("theme_preference")
    if theme not in ALLOWED_THEMES:
        return jsonify({"error": "theme_preference must be light, dark, or system"}), 422
    updated = update_user(g.current_user["id"], {"theme_preference": theme})
    return jsonify({"user": public_user_view(updated or g.current_user)}), 200


@auth_bp.post("/verify")
def otp_verify():
    """One-time code for e-mail/phone verification.

    No SMS or e-mail provider is connected yet, so codes are only delivered in OTP_DEMO_MODE, where
    the code is returned in the response and clearly labelled as a demo. Codes are stored hashed,
    expire after OTP_TTL_SECONDS and allow OTP_MAX_ATTEMPTS wrong guesses.
    """
    data = request.get_json(silent=True) or {}
    action = data.get("action", "request")
    identifier = (data.get("identifier") or "").strip().lower()
    if not identifier:
        return jsonify({"error": "Email or phone identifier required", "error_code": "VALIDATION_ERROR"}), 422
    key = f"otp:{identifier}"

    if action == "request":
        limited = check_limits(
            [("otp_request:ip", client_ip(), 20, 900), ("otp_request:identifier", identifier, 5, 900)],
            "code requests",
        )
        if limited is not None:
            return limited
        if not otp_delivery_available():
            return otp_delivery_not_configured_response()
        code = issue_code(key, identifier)
        return jsonify(
            {
                "status": "otp_generated",
                "mode": "DEMO",
                "dev_otp_preview": code,
                "expires_in_seconds": settings.OTP_TTL_SECONDS,
                "message": "DEMO MODE: the code is shown here because no SMS/e-mail provider is connected.",
            }
        ), 200

    limited = check_limits([("otp_verify:ip", client_ip(), 30, 900), ("otp_verify:identifier", identifier, 10, 900)], "verification attempts")
    if limited is not None:
        return limited
    result, _entry = check_code(key, identifier, data.get("otp_code"))
    if result == OTP_LOCKED:
        return jsonify({"error": "Too many wrong codes. Request a new code.", "error_code": "OTP_LOCKED"}), 400
    if result != OTP_OK:
        return jsonify({"error": "Invalid or expired OTP", "error_code": "OTP_INVALID"}), 400
    return jsonify({"verified": True}), 200


# --- Forgot password -----------------------------------------------------------------------------
# A one-time link (app/services/password_reset_service.py). It arrives by e-mail when an e-mail service
# is set up; otherwise a Super Admin makes it in "Users and roles" (admin_routes) and hands it over.


@auth_bp.post("/password-reset/request")
def password_reset_request():
    data = request.get_json(silent=True) or {}
    email = normalize_email(data.get("email") or data.get("identifier"))
    if not email or not EMAIL_RE.match(email) or len(email) > 180:
        return _validation_error("Enter the e-mail address of your account.")
    limited = check_limits(
        [("password_reset:ip", client_ip(), 5, 900), ("password_reset:email", email, 3, 3600)],
        "password reset requests",
    )
    if limited is not None:
        return limited
    if not email_configured():
        return jsonify(
            {
                "error": "E-mail is not set up on this SMARTCARE server yet, so no reset e-mail can be sent. "
                "Please ask the SMARTCARE administrator for a reset link.",
                "error_code": "PASSWORD_RESET_EMAIL_NOT_CONFIGURED",
                "integration_status": "NOT_CONFIGURED",
            }
        ), 503

    # The answer is the same whether or not the address has an account, so nobody can test addresses.
    sent = {
        "status": "sent_if_account_exists",
        "message": f"If an account uses this e-mail address, we have sent it a link. The link works for {settings.PASSWORD_RESET_TTL_MINUTES} minutes. Also look in the spam folder.",
    }
    user = find_user_by_identifier(email)
    if not user or user.get("email") != email or reset_not_allowed(user):
        return jsonify(sent), 200
    token, _expires = create_link_token(user, made_by="email")
    try:
        send_reset_email(user, token)
    except EmailNotSent:
        cancel_links_of(user["id"])  # nobody received this link
        return jsonify(
            {"error": "The e-mail could not be sent right now. Please try again later.", "error_code": "EMAIL_NOT_SENT"}
        ), 502
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="PASSWORD_RESET_EMAIL_SENT", resource_type="user", resource_id=user["id"])
    return jsonify(sent), 200


@auth_bp.post("/password-reset/confirm")
def password_reset_confirm():
    data = request.get_json(silent=True) or {}
    limited = check_limits([("password_reset_confirm:ip", client_ip(), 20, 900)], "password reset attempts")
    if limited is not None:
        return limited
    password = data.get("new_password") or ""
    if not isinstance(password, str) or not (8 <= len(password) <= 128):
        return _validation_error("The new password must be 8 to 128 characters.")
    if password == PUBLIC_DEMO_PASSWORD:
        return _validation_error("This password is published for the demo accounts. Choose your own.")
    user, problem = use_link_token(data.get("token"), password)
    if problem:
        code, message = problem
        return jsonify({"error": message, "error_code": code}), 400
    log_audit(actor_user_id=user["id"], actor_role=user["role"], action="PASSWORD_RESET_COMPLETED", resource_type="user", resource_id=user["id"])
    notify(user["id"], "account", "Your password was changed", "Your password was changed with a reset link. If this was not you, tell the SMARTCARE administrator.")
    return jsonify({"status": "password_changed", "message": "Your password is changed. Sign in with your new password."}), 200
