from functools import wraps
from typing import Any, Optional

from flask import g, jsonify, request
import jwt

from app.services.firebase_service import firebase_gw, utc_now_iso
from app.utils.security import decode_access_token

# --- The seven SMARTCARE roles ---------------------------------------------------------------
ROLE_PATIENT = "patient"
ROLE_DOCTOR = "doctor"
ROLE_HOSPITAL_ADMIN = "hospital_admin"
ROLE_AMBULANCE_DRIVER = "ambulance_driver"
ROLE_DIAGNOSTIC_ADMIN = "diagnostic_admin"
ROLE_PHARMACY_ADMIN = "pharmacy_admin"
ROLE_SUPER_ADMIN = "super_admin"
# Legacy role kept for existing hospital staff accounts (nurse, receptionist, ...). Ambulance drivers
# that were registered as hospital_staff + staff_subrole="ambulance_driver" are migrated to
# ROLE_AMBULANCE_DRIVER (Alembic revision 0003) and are also recognised by effective_roles().
ROLE_STAFF = "hospital_staff"

VALID_ROLES = {
    ROLE_PATIENT,
    ROLE_DOCTOR,
    ROLE_HOSPITAL_ADMIN,
    ROLE_AMBULANCE_DRIVER,
    ROLE_DIAGNOSTIC_ADMIN,
    ROLE_PHARMACY_ADMIN,
    ROLE_SUPER_ADMIN,
    ROLE_STAFF,
}
# Roles that need credential verification before acting on other people's data.
ROLES_REQUIRING_VERIFICATION = {ROLE_DOCTOR, ROLE_HOSPITAL_ADMIN, ROLE_DIAGNOSTIC_ADMIN, ROLE_PHARMACY_ADMIN}

REVOKED_TOKENS_COLLECTION = "revoked_tokens"


def effective_roles(user: Optional[dict[str, Any]]) -> set[str]:
    """All roles a user may act as: primary role + approved roles (+ legacy driver sub-role)."""
    if not user:
        return set()
    roles = {user.get("role")} | set(user.get("approved_roles") or [])
    if user.get("role") == ROLE_STAFF and user.get("staff_subrole") == ROLE_AMBULANCE_DRIVER:
        roles.add(ROLE_AMBULANCE_DRIVER)
    roles.discard(None)
    return roles


def has_role(user: Optional[dict[str, Any]], *roles: str) -> bool:
    return bool(effective_roles(user) & set(roles))


def is_super_admin(user: Optional[dict[str, Any]]) -> bool:
    return bool(user) and user.get("role") == ROLE_SUPER_ADMIN


def is_ambulance_driver(user: Optional[dict[str, Any]]) -> bool:
    return ROLE_AMBULANCE_DRIVER in effective_roles(user)


def log_audit(
    *,
    actor_user_id: Optional[str],
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Record who did what. Never put health details, passwords, OTPs or tokens in metadata."""
    firebase_gw.store.add_doc(
        "audit_logs",
        {
            "actor_user_id": actor_user_id,
            "actor_role": actor_role,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "ip_address": request.remote_addr if request else None,
            "metadata": metadata or {},
            "timestamp": utc_now_iso(),
        },
    )


def is_token_revoked(claims: dict[str, Any]) -> bool:
    jti = claims.get("jti")
    return bool(jti) and firebase_gw.store.get_doc(REVOKED_TOKENS_COLLECTION, jti) is not None


def revoke_token(claims: dict[str, Any]) -> None:
    jti = claims.get("jti")
    if jti:
        firebase_gw.store.set_doc(
            REVOKED_TOKENS_COLLECTION,
            jti,
            {"user_id": claims.get("sub"), "expires_at": claims.get("exp"), "revoked_at": utc_now_iso()},
        )


def authenticate_token(token: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]], Optional[tuple[str, str]]]:
    """Return (user, claims, error). The user always comes from the SQL users table."""
    from app.services.user_service import get_user

    if not token:
        return None, None, ("Authentication token required", "TOKEN_REQUIRED")

    if firebase_gw.mode == "live" and firebase_gw.live_auth is not None:
        try:
            decoded_fb = firebase_gw.live_auth.verify_id_token(token)
            user = get_user(decoded_fb["uid"])
            if user:
                return user, {"sub": decoded_fb["uid"]}, None
        except Exception:
            pass

    try:
        claims = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        return None, None, ("Your session has expired. Please sign in again.", "TOKEN_EXPIRED")
    except Exception:
        return None, None, ("Invalid authentication session. Please sign in again.", "INVALID_TOKEN")

    if claims.get("type", "access") != "access" or not claims.get("sub"):
        return None, None, ("Invalid authentication session. Please sign in again.", "INVALID_TOKEN")
    if is_token_revoked(claims):
        return None, None, ("This session was signed out. Please sign in again.", "TOKEN_REVOKED")

    user = get_user(claims["sub"])
    if not user or not user.get("is_active", True):
        return None, None, ("Account not found or deactivated", "ACCOUNT_INACTIVE")
    # A password reset raises password_version: sessions from before it stop working (password_reset_service).
    if _int(claims.get("pwv")) != _int(user.get("password_version")):
        return None, None, ("Your password was changed. Please sign in with the new password.", "TOKEN_REVOKED")
    return user, claims, None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def require_auth(roles: Optional[set[str]] = None, require_verified: bool = False):
    """Decorator enforcing JWT authentication, role-based access and optional verification checks.

    Database errors propagate to the app-wide handler (app/__init__.py), which reports the real cause.
    """

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            auth_header = request.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                return jsonify({"error": "Authentication token required", "error_code": "TOKEN_REQUIRED"}), 401

            user, claims, error = authenticate_token(auth_header.split(" ", 1)[1].strip())
            if error:
                message, code = error
                return jsonify({"error": message, "error_code": code}), 401

            if roles and not is_super_admin(user) and not (effective_roles(user) & roles):
                return jsonify({"error": f"Access denied. Allowed roles: {sorted(roles)}", "error_code": "FORBIDDEN_ROLE"}), 403

            if require_verified and user.get("role") in ROLES_REQUIRING_VERIFICATION:
                if user.get("verification_status") != "verified":
                    return jsonify(
                        {
                            "error": "Account is pending credential verification and cannot perform this action yet.",
                            "error_code": "VERIFICATION_REQUIRED",
                            "verification_status": user.get("verification_status", "pending_verification"),
                        }
                    ), 403

            g.current_user = user
            g.token_claims = claims or {}
            return fn(*args, **kwargs)

        return wrapper

    return decorator
