import logging
import uuid
from ipaddress import ip_address
from typing import Optional
from urllib.parse import urlsplit

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_socketio import SocketIO
from sqlalchemy.exc import (
    DataError,
    DisconnectionError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    ProgrammingError,
    SQLAlchemyError,
)
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config.settings import settings, validate_runtime_settings
from app.db.session import init_hfr_db, seed_hfr_database
from app.routes.admin_routes import admin_bp
from app.routes.aggregation_routes import aggregation_bp
from app.routes.ai_routes import ai_bp
from app.routes.appointment_routes import appointment_bp
from app.routes.auth_routes import auth_bp
from app.routes.benefits_routes import benefits_bp
from app.routes.blood_routes import blood_bp
from app.routes.demo_fleet_routes import demo_fleet_bp, register_demo_fleet_sockets
from app.routes.diagnostics_routes import diagnostics_bp
from app.routes.ecosystem_routes import eco_bp
from app.routes.emergency_routes import emergency_bp, register_emergency_sockets
from app.routes.hfr_routes import hfr_bp
from app.routes.hospital_routes import hospital_bp
from app.routes.insurance_routes import insurance_bp
from app.routes.maps_routes import maps_bp
from app.routes.nationwide_routes import nationwide_bp
from app.routes.partner_admin_routes import partner_admin_bp
from app.routes.patient_routes import patient_bp
from app.routes.payment_routes import payment_bp
from app.routes.pharmacy_routes import pharmacy_bp
from app.routes.records_routes import records_bp
from app.routes.system_routes import system_bp
from app.routes.telemedicine_routes import register_telemedicine_sockets, tele_bp
from app.services.legacy_store_migration import maybe_auto_import_legacy_store
from app.services.object_storage import StorageError, StorageNotConfigured
from app.services.seed_service import seed_demo_data
from app.utils.validation import json_body_problem


def socket_origin_allowed(origin, environ) -> bool:
    """Socket.IO: the site itself and the configured web origins may connect, every other website is refused."""
    if origin in settings.CORS_ORIGINS:
        return True
    # A browser cannot fake these headers on a WebSocket. Only the host is compared, because behind a
    # hosting proxy the server itself sees http while the visitor uses https.
    own_hosts = {environ.get("HTTP_HOST"), environ.get("HTTP_X_FORWARDED_HOST", "").split(",")[0].strip()}
    return urlsplit(origin or "").netloc in own_hosts - {None, ""}


socketio = SocketIO(cors_allowed_origins=socket_origin_allowed, async_mode="threading")
logger = logging.getLogger("smartcare")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(self), camera=(self), microphone=(self), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    # The API serves JSON and file downloads only, never pages or scripts.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
}


class VisitorAddress:
    """Use the visitor's address reported by the hosting proxy, so limits count per visitor, not per proxy."""

    def __init__(self, wsgi_app, header: str) -> None:
        self.wsgi_app, self.key = wsgi_app, "HTTP_" + header.upper().replace("-", "_")

    def __call__(self, environ, start_response):
        try:
            environ["REMOTE_ADDR"] = str(ip_address(environ.get(self.key, "").strip()))
        except ValueError:
            pass  # header missing or not an address: keep what ProxyFix found
        return self.wsgi_app(environ, start_response)


def add_security_headers(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if settings.IS_PRODUCTION:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.path.startswith("/api/") and (request.headers.get("Authorization") or request.path.startswith("/api/auth/")):
        # Personal data must not be kept by browsers or shared caches.
        response.headers["Cache-Control"] = "no-store"
    return response


def check_json_body():
    """Refuse a JSON request of the wrong shape in one place, before any route works with it."""
    if not request.path.startswith("/api/") or not request.is_json:
        return None
    problem = json_body_problem(request.get_json(silent=True))
    return (jsonify({"error": problem, "error_code": "VALIDATION_ERROR"}), 422) if problem else None


SCHEMA_ERROR_MARKERS = (
    "no such table",
    "no such column",
    "has no column named",
    "undefinedtable",
    "undefinedcolumn",
    "does not exist",
)


def configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )


def _error_id() -> str:
    return uuid.uuid4().hex[:12]


def _is_schema_error(err: Exception) -> bool:
    text = f"{type(getattr(err, 'orig', err)).__name__} {getattr(err, 'orig', err)}".lower()
    return any(marker in text for marker in SCHEMA_ERROR_MARKERS)


def classify_database_error(err: SQLAlchemyError) -> tuple[int, str, str]:
    """Map a SQLAlchemy exception to (HTTP status, error_code, user-facing message)."""
    if isinstance(err, IntegrityError):
        return 409, "DATA_CONFLICT", "This request conflicts with existing data (duplicate value or invalid reference)."
    if isinstance(err, DataError):
        return 400, "INVALID_DATA", "A submitted value is not valid for this field (wrong type or too long)."
    if isinstance(err, (OperationalError, ProgrammingError)) and _is_schema_error(err):
        return 500, "DATABASE_SCHEMA_ERROR", "The database schema is out of date. An administrator must run the database migrations."
    if isinstance(err, (OperationalError, InterfaceError, DisconnectionError, PoolTimeoutError)):
        return 503, "DATABASE_UNAVAILABLE", "Database service is temporarily unavailable. Please try again shortly."
    return 500, "DATABASE_ERROR", "A database error occurred while processing this request."


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(SQLAlchemyError)
    def handle_db_error(err: SQLAlchemyError):
        status, code, message = classify_database_error(err)
        error_id = _error_id()
        if status >= 500:
            app.logger.error("Database error %s [%s] on %s %s", code, error_id, request.method, request.path, exc_info=err)
        else:
            app.logger.warning("Database error %s [%s] on %s %s: %s", code, error_id, request.method, request.path, type(err).__name__)
        return jsonify({"error": message, "error_code": code, "error_id": error_id}), status

    @app.errorhandler(ValueError)
    def handle_value_error(err: ValueError):
        # PostgreSQL cannot store the character with code zero; its driver refuses it with this message.
        if "NUL (0x00)" in str(err):
            return jsonify({"error": "The text contains a character that cannot be stored.", "error_code": "INVALID_DATA"}), 400
        raise err

    @app.errorhandler(StorageNotConfigured)
    def handle_storage_not_configured(err: StorageNotConfigured):
        app.logger.warning("File storage is not configured: %s %s", request.method, request.path)
        return jsonify({"error": f"Files cannot be stored right now. {err}", "error_code": "STORAGE_NOT_CONFIGURED"}), 503

    @app.errorhandler(StorageError)
    def handle_storage_error(err: StorageError):
        error_id = _error_id()
        app.logger.error("File storage error [%s] on %s %s: %s", error_id, request.method, request.path, err)
        return jsonify({"error": str(err), "error_code": "STORAGE_ERROR", "error_id": error_id}), 502

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        if not request.path.startswith("/api/"):
            return err
        code = (err.name or "HTTP_ERROR").upper().replace(" ", "_").replace("'", "")
        return jsonify({"error": err.description or err.name, "error_code": code}), err.code

    @app.errorhandler(500)
    def handle_server_error(err):
        # Flask has already logged the traceback of the original exception.
        error_id = _error_id()
        original = getattr(err, "original_exception", None)
        app.logger.error(
            "Unhandled server error [%s] on %s %s: %s",
            error_id,
            request.method,
            request.path,
            type(original).__name__ if original else "InternalServerError",
        )
        return jsonify({"error": "An unexpected server error occurred. Please try again.", "error_code": "SERVER_ERROR", "error_id": error_id}), 500


def create_app(seed: Optional[bool] = None) -> Flask:
    configure_logging()
    validate_runtime_settings(settings, logger)

    app = Flask(__name__)
    if settings.CLIENT_IP_HEADER:
        app.wsgi_app = VisitorAddress(app.wsgi_app, settings.CLIENT_IP_HEADER)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.config["SECRET_KEY"] = settings.SECRET_KEY
    # Bodies larger than this are refused with 413 before they are read into memory.
    app.config["MAX_CONTENT_LENGTH"] = settings.MAX_REQUEST_MB * 1024 * 1024

    # A website on another address (Vercel) may read only these answer headers: the name of a
    # downloaded file and the waiting time after too many requests.
    CORS(
        app,
        resources={r"/api/*": {"origins": settings.CORS_ORIGINS, "expose_headers": ["Content-Disposition", "Retry-After"], "max_age": 3600}},
        supports_credentials=True,
    )
    register_error_handlers(app)
    app.before_request(check_json_body)
    app.after_request(add_security_headers)

    for bp in [
        auth_bp,
        system_bp,
        patient_bp,
        hospital_bp,
        records_bp,
        ai_bp,
        benefits_bp,
        appointment_bp,
        payment_bp,
        tele_bp,
        emergency_bp,
        demo_fleet_bp,
        hfr_bp,
        aggregation_bp,
        maps_bp,
        nationwide_bp,
        eco_bp,
        blood_bp,
        insurance_bp,
        diagnostics_bp,
        pharmacy_bp,
        admin_bp,
        partner_admin_bp,
    ]:
        app.register_blueprint(bp)

    socketio.init_app(app)
    register_emergency_sockets(socketio)
    register_telemedicine_sockets(socketio)
    register_demo_fleet_sockets(socketio)

    # 1. Schema: Alembic migrations (existing databases are stamped, never rebuilt).
    migration = init_hfr_db()
    if migration.get("action") != "none":
        logger.info("Database migration summary: %s", {k: v for k, v in migration.items() if k != "legacy_columns_added"})
    # 2. One-time import of the legacy JSON store (read-only source) into SQL.
    maybe_auto_import_legacy_store()
    # 3. Reference + clearly labelled demo data, section by section.
    if seed is None:
        seed = settings.SEED_DEMO_DATA
    if seed:
        seed_hfr_database()
        seed_demo_data()

    return app
