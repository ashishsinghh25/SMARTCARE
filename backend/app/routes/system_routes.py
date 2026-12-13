from flask import Blueprint, current_app, jsonify
from sqlalchemy import text

from app.config.settings import settings
from app.db.migrations import database_status
from app.db.session import engine
from app.middleware.auth_middleware import ROLE_SUPER_ADMIN, require_auth
from app.services.firebase_service import firebase_gw
from app.services.integration_status import FIRST_CHECK_WAIT, integration_list, run_checks
from app.utils.rate_limit import rate_limit

system_bp = Blueprint("system", __name__, url_prefix="/api")


@system_bp.get("/health")
def health():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    status_code = 200 if db_ok else 503
    return jsonify(
        {
            "status": "healthy" if db_ok else "degraded",
            "database_connected": db_ok,
            "app": settings.APP_NAME,
            "tagline": settings.TAGLINE,
            "firebase_mode": firebase_gw.mode,
            "ai_mode": settings.AI_PROVIDER,
            "payment_mode": settings.PAYMENT_MODE,
            "abdm_mode": settings.ABDM_MODE,
        }
    ), status_code


@system_bp.get("/health/live")
def live():
    """Is this process running? Render asks every few seconds, so it must not wake the database."""
    return jsonify({"status": "alive"}), 200


@system_bp.get("/health/ready")
@rate_limit("readiness", 60, 60, what="status requests")
def ready():
    """Can the app do its work: is the database reachable and at the newest version?"""
    try:
        checks = {"database": True, "schema_current": database_status(engine)["is_current"]}
    except Exception:
        current_app.logger.exception("Readiness check failed")
        checks = {"database": False, "schema_current": False}
    is_ready = all(checks.values())
    return jsonify({"status": "ready" if is_ready else "not_ready", "checks": checks}), 200 if is_ready else 503


@system_bp.get("/system/integrations")
@rate_limit("integration_status", 60, 60, what="status requests")
def integration_status():
    """Which services are really connected: LIVE, DEMO, NOT_CONFIGURED or ERROR, from real calls."""
    return jsonify({"integrations": integration_list()}), 200


@system_bp.post("/system/integrations/check")
@require_auth(roles={ROLE_SUPER_ADMIN})
@rate_limit("integration_check", 6, 300, what="connection checks")
def check_integrations_now():
    run_checks(FIRST_CHECK_WAIT)
    return jsonify({"integrations": integration_list()}), 200
