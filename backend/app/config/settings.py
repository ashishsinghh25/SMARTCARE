import os
from pathlib import Path
from typing import Mapping, Optional

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()

# All relative storage paths are anchored here, so the same data files are used no matter
# which directory the server is started from (previously `./storage` meant different
# folders for `python backend/run.py` and `cd backend; python run.py`).
BACKEND_DIR = Path(__file__).resolve().parents[2]

# Development-only fallback secrets. They are kept identical to the previous defaults so that
# existing local sessions and locally encrypted vault files keep working in development.
# They are NEVER accepted when the app runs in production (see collect_settings_problems).
DEV_FALLBACK_SECRET_KEY = "smartcare-dev-secret-change-in-prod-32chars"
DEV_FALLBACK_JWT_SECRET_KEY = "smartcare-jwt-secret-change-in-prod-32chars"
MIN_SECRET_LENGTH = 32
PRODUCTION_ENV_NAMES = {"production", "prod"}
DOCUMENT_STORE_BACKENDS = {"sql", "json"}
STORAGE_BACKENDS = {"local", "s3"}


def env_bool(name: str, default: bool, environ: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if environ is None else environ
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def resolve_app_env(environ: Optional[Mapping[str, str]] = None) -> str:
    """APP_ENV wins, then the legacy FLASK_ENV. On Render (RENDER is set) default to production."""
    env = os.environ if environ is None else environ
    explicit = (env.get("APP_ENV") or env.get("FLASK_ENV") or "").strip().lower()
    if explicit:
        return explicit
    if env.get("RENDER"):
        return "production"
    return "development"


def resolve_backend_path(raw: str) -> str:
    """Return an absolute path; relative paths are resolved against the backend directory."""
    if not raw:
        return raw
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return str(path.resolve())


def resolve_database_url(raw: str) -> str:
    """Anchor relative SQLite paths to the backend directory and accept postgres:// URLs."""
    url = (raw or "").strip()
    if url.startswith("psql "):  # Neon's "psql" tab puts the command and quotes around the address
        url = url[len("psql "):].strip()
    url = url.strip("'\"")
    if url.startswith("postgres://"):
        # SQLAlchemy only accepts the postgresql:// scheme; some hosts still hand out postgres://
        url = "postgresql://" + url[len("postgres://"):]
    if not url.startswith("sqlite"):
        return url
    parsed = make_url(url)
    database = parsed.database or ""
    if database in {"", ":memory:"} or database.startswith("file:"):
        return url
    absolute = resolve_backend_path(database)
    return parsed.set(database=absolute).render_as_string(hide_password=False)


def is_insecure_secret(value: str) -> bool:
    if not value:
        return True
    lowered = value.strip().lower()
    if value in {DEV_FALLBACK_SECRET_KEY, DEV_FALLBACK_JWT_SECRET_KEY}:
        return True
    return any(marker in lowered for marker in ("change_me", "change-me", "changeme", "change-in-prod"))


def _secret(name: str, dev_fallback: str, is_production: bool) -> str:
    value = os.getenv(name, "")
    if value:
        return value
    # Production gets an empty value and is refused at startup instead of silently using a known key.
    return "" if is_production else dev_fallback


class Settings:
    APP_NAME: str = "SMARTCARE"
    TAGLINE: str = "One Platform. Complete Healthcare. Smarter Decisions."
    APP_ENV: str = resolve_app_env()
    FLASK_ENV: str = APP_ENV  # kept for backwards compatibility
    IS_PRODUCTION: bool = APP_ENV in PRODUCTION_ENV_NAMES
    DEBUG: bool = env_bool("FLASK_DEBUG", False)
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
    SECRET_KEY: str = _secret("SECRET_KEY", DEV_FALLBACK_SECRET_KEY, IS_PRODUCTION)
    JWT_SECRET_KEY: str = _secret("JWT_SECRET_KEY", DEV_FALLBACK_JWT_SECRET_KEY, IS_PRODUCTION)
    JWT_EXP_HOURS: int = int(os.getenv("JWT_EXP_HOURS", "24"))
    CORS_ORIGINS: list[str] = [
        o.strip().rstrip("/")  # browsers send the origin without a final slash
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173,http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if o.strip()
    ]

    FIREBASE_MODE: str = os.getenv("FIREBASE_MODE", "simulated")  # "live" | "simulated"
    FIREBASE_CREDENTIALS_PATH: str = resolve_backend_path(os.getenv("FIREBASE_CREDENTIALS_PATH", ""))
    FIREBASE_DATABASE_URL: str = os.getenv("FIREBASE_DATABASE_URL", "")
    FIREBASE_STORAGE_BUCKET: str = os.getenv("FIREBASE_STORAGE_BUCKET", "")

    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "simulated")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    # Google's fastest model ("Flash-Lite"). gemini-2.5-flash was retired in December 2026; when this one goes
    # too, or is busy, the server picks another model of the key itself.
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Google gives up after this many seconds (504). Gemini 3 models often need more than 20; the page waits 90.
    AI_TIMEOUT_SECONDS: int = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))
    # Path of the Tesseract program that reads text from photos. Empty: look for it on the PATH.
    TESSERACT_CMD: str = os.getenv("TESSERACT_CMD", "")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

    GOOGLE_MAPS_SERVER_KEY: str = os.getenv("GOOGLE_MAPS_SERVER_KEY", "")

    # OpenStreetMap / Leaflet / Overpass / OSRM / OpenRouteService
    OSM_ENABLE_EXTERNAL_APIS: bool = os.getenv("OSM_ENABLE_EXTERNAL_APIS", "true").lower() == "true"
    OSM_OVERPASS_URL: str = os.getenv("OSM_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
    OSM_OVERPASS_FALLBACK_URLS: list[str] = [
        u.strip()
        for u in os.getenv(
            "OSM_OVERPASS_FALLBACK_URLS",
            "https://overpass.kumi.systems/api/interpreter,https://maps.mail.ru/osm/tools/overpass/api/interpreter",
        ).split(",")
        if u.strip()
    ]
    OSM_NOMINATIM_URL: str = os.getenv("OSM_NOMINATIM_URL", "https://nominatim.openstreetmap.org")
    OSM_ROUTING_PROVIDER: str = os.getenv("OSM_ROUTING_PROVIDER", "osrm")  # "osrm" | "openrouteservice" | "fallback"
    OSRM_BASE_URL: str = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org")
    # Asked when the first router does not answer. {vehicle} becomes car, bike or foot.
    OSRM_FALLBACK_URLS: list[str] = [u.strip() for u in os.getenv("OSRM_FALLBACK_URLS", "https://routing.openstreetmap.de/routed-{vehicle}").split(",") if u.strip()]
    # Routes from the stored roads around the university (app/services/local_roads.py).
    LOCAL_ROADS_ENABLED: bool = os.getenv("LOCAL_ROADS_ENABLED", "true").lower() == "true"
    ORS_API_KEY: str = os.getenv("ORS_API_KEY", "")
    OSM_USER_AGENT: str = os.getenv("OSM_USER_AGENT", "SMARTCARE-Healthcare-Platform/1.0")

    RAZORPAY_KEY_ID: str = os.getenv("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_WEBHOOK_SECRET: str = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    PAYMENT_MODE: str = os.getenv("PAYMENT_MODE", "test_mode")

    ABDM_MODE: str = os.getenv("ABDM_MODE", "simulated")
    ABDM_CLIENT_ID: str = os.getenv("ABDM_CLIENT_ID", "")
    ABDM_CLIENT_SECRET: str = os.getenv("ABDM_CLIENT_SECRET", "")
    ABDM_BRIDGE_ID: str = os.getenv("ABDM_BRIDGE_ID", "")
    ABDM_HFR_MODE: str = os.getenv("ABDM_HFR_MODE", "mock")  # "mock" | "sandbox" | "production"
    ABDM_GATEWAY_BASE_URL: str = os.getenv("ABDM_GATEWAY_BASE_URL", "https://dev.abdm.gov.in")
    ABDM_SESSION_PATH: str = os.getenv("ABDM_SESSION_PATH", "/api/hiecm/gateway/v3/sessions")
    ABDM_HFR_BASE_URL: str = os.getenv("ABDM_HFR_BASE_URL", "https://apihspsbx.abdm.gov.in/v4/int")
    ABDM_HFR_SEARCH_PATH: str = os.getenv("ABDM_HFR_SEARCH_PATH", "/FacilityManagement/v1.5/facility/search")
    ABDM_CM_ID: str = os.getenv("ABDM_CM_ID", "sbx")
    ABDM_HPR_AUTH_TOKEN: str = os.getenv("ABDM_HPR_AUTH_TOKEN", "")
    ABDM_RATE_LIMIT_PER_MIN: int = int(os.getenv("ABDM_RATE_LIMIT_PER_MIN", "30"))
    ABDM_TIMEOUT_SECONDS: int = int(os.getenv("ABDM_TIMEOUT_SECONDS", "12"))

    AGGREGATION_MODE: str = os.getenv("AGGREGATION_MODE", "mock")  # "mock" | "live"
    DATA_GOV_IN_API_KEY: str = os.getenv("DATA_GOV_IN_API_KEY", "")
    DATA_GOV_IN_RESOURCE_ID: str = os.getenv("DATA_GOV_IN_RESOURCE_ID", "")
    NHA_DIRECTORY_API_URL: str = os.getenv("NHA_DIRECTORY_API_URL", "")
    NABH_DIRECTORY_API_URL: str = os.getenv("NABH_DIRECTORY_API_URL", "")
    AGGREGATION_CACHE_TTL_SECONDS: int = int(os.getenv("AGGREGATION_CACHE_TTL_SECONDS", "300"))
    AGGREGATION_SCHEDULER_ENABLED: bool = os.getenv("AGGREGATION_SCHEDULER_ENABLED", "false").lower() == "true"

    # --- Database -------------------------------------------------------------------------
    # One SQLAlchemy database is the source of truth: SQLite locally, PostgreSQL (Neon) in production.
    DATABASE_URL: str = resolve_database_url(os.getenv("DATABASE_URL", "sqlite:///./storage/smartcare_hfr.db"))
    # Apply Alembic migrations automatically at startup (safe: migrations only add schema).
    AUTO_MIGRATE: bool = env_bool("AUTO_MIGRATE", True)
    # Seed clearly labelled demonstration data (idempotent, section by section).
    SEED_DEMO_DATA: bool = env_bool("SEED_DEMO_DATA", True)
    ALLOW_SQLITE_IN_PRODUCTION: bool = env_bool("ALLOW_SQLITE_IN_PRODUCTION", False)
    # PostgreSQL only: connections kept open, extra ones under load, seconds to wait for a free one.
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    DB_POOL_TIMEOUT_SECONDS: int = int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "10"))

    # Where the app's document collections (appointments, records metadata, profiles, ...) live:
    #   "sql"  -> table app_documents in DATABASE_URL (default, survives restarts on Render/Neon)
    #   "json" -> legacy JSON file at LOCAL_STORE_PATH (rollback/fallback only, not for production)
    DOCUMENT_STORE_BACKEND: str = os.getenv("DOCUMENT_STORE_BACKEND", "sql").strip().lower()
    # Legacy JSON store. In "sql" mode it is only ever opened read-only, to import it once.
    LOCAL_STORE_PATH: str = resolve_backend_path(os.getenv("LOCAL_STORE_PATH", "./storage/dev_firestore.json"))
    LEGACY_JSON_AUTO_IMPORT: bool = env_bool("LEGACY_JSON_AUTO_IMPORT", True)

    # --- Security -------------------------------------------------------------------------
    # Login / registration / OTP / public map-proxy limits (in memory; one worker process).
    RATE_LIMIT_ENABLED: bool = env_bool("RATE_LIMIT_ENABLED", True)
    # New accounts per network address and hour. A class on one Wi-Fi shares one address.
    REGISTRATIONS_PER_HOUR: int = int(os.getenv("REGISTRATIONS_PER_HOUR", "10"))
    # Header in which the hosting proxy reports the visitor's address. Render puts Cloudflare in front of
    # every service, and Cloudflare always sets this header itself, so a visitor cannot fake it there.
    # Leave it empty on a server that visitors reach directly.
    CLIENT_IP_HEADER: str = os.getenv("CLIENT_IP_HEADER", "CF-Connecting-IP" if os.getenv("RENDER") else "").strip()
    # Demo OTP mode returns the one-time code in the API response because no SMS/e-mail provider is
    # connected. Default: on in development, OFF in production (must be enabled explicitly there).
    OTP_DEMO_MODE: bool = env_bool("OTP_DEMO_MODE", not IS_PRODUCTION)
    OTP_TTL_SECONDS: int = int(os.getenv("OTP_TTL_SECONDS", "300"))
    OTP_MAX_ATTEMPTS: int = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    # Forgot password: a link works once and for this many minutes (app/services/password_reset_service.py).
    PASSWORD_RESET_TTL_MINUTES: int = int(os.getenv("PASSWORD_RESET_TTL_MINUTES", "30"))
    # Website address put into reset e-mails. Empty: the first https:// address of CORS_ORIGINS.
    PUBLIC_WEB_URL: str = os.getenv("PUBLIC_WEB_URL", "").strip().rstrip("/")
    # E-mail through Brevo's web API (Render's free plan blocks normal SMTP mail). Both values are needed;
    # MAIL_FROM_EMAIL must be a sender address confirmed in the Brevo account. Empty: no e-mail is sent.
    BREVO_API_KEY: str = os.getenv("BREVO_API_KEY", "").strip()
    # "Continue with Google" for patients: the OAuth client ID (Web application) from Google Cloud Console.
    # Not a secret: Google shows it in every sign-in window. Empty: the button is not shown.
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    MAIL_FROM_EMAIL: str = os.getenv("MAIL_FROM_EMAIL", "").strip()
    MAIL_FROM_NAME: str = os.getenv("MAIL_FROM_NAME", "SMARTCARE").strip() or "SMARTCARE"
    # Largest accepted request body, in megabytes (medical record uploads allow up to 15 MB of file).
    MAX_REQUEST_MB: int = int(os.getenv("MAX_REQUEST_MB", "16"))

    WEBRTC_STUN_URL: str = os.getenv("WEBRTC_STUN_URL", "stun:stun.l.google.com:19302")
    # A relay (TURN) server is needed on many mobile networks. Either a fixed username and password, or
    # the shared secret of a coturn server ("use-auth-secret"), which gives every call its own password.
    WEBRTC_TURN_URL: str = os.getenv("WEBRTC_TURN_URL", "")
    WEBRTC_TURN_USERNAME: str = os.getenv("WEBRTC_TURN_USERNAME", "")
    WEBRTC_TURN_PASSWORD: str = os.getenv("WEBRTC_TURN_PASSWORD", "")
    WEBRTC_TURN_SECRET: str = os.getenv("WEBRTC_TURN_SECRET", "")

    # --- Medical files ----------------------------------------------------------------------
    # Files are encrypted with their own key, separate from the login (JWT) and application secrets.
    # Without it (development only) the key comes from SECRET_KEY, as before, so old files still open.
    VAULT_ENCRYPTION_KEY: str = os.getenv("VAULT_ENCRYPTION_KEY", "")
    # "local" = the folder LOCAL_VAULT_PATH (development); "s3" = any S3-compatible service.
    STORAGE_BACKEND: str = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    LOCAL_VAULT_PATH: str = resolve_backend_path(os.getenv("LOCAL_VAULT_PATH", "./storage/vault"))
    ALLOW_LOCAL_FILES_IN_PRODUCTION: bool = env_bool("ALLOW_LOCAL_FILES_IN_PRODUCTION", False)
    S3_ENDPOINT_URL: str = os.getenv("S3_ENDPOINT_URL", "")
    S3_REGION: str = os.getenv("S3_REGION", "auto")
    S3_BUCKET: str = os.getenv("S3_BUCKET", "")
    S3_PREFIX: str = os.getenv("S3_PREFIX", "vault")
    S3_ACCESS_KEY_ID: str = os.getenv("S3_ACCESS_KEY_ID", "")
    S3_SECRET_ACCESS_KEY: str = os.getenv("S3_SECRET_ACCESS_KEY", "")


settings = Settings()


def collect_settings_problems(cfg) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors only apply in production and block startup."""
    errors: list[str] = []
    warnings: list[str] = []
    production = bool(getattr(cfg, "IS_PRODUCTION", False))

    vault_key = getattr(cfg, "VAULT_ENCRYPTION_KEY", "")
    secret_checks = [("SECRET_KEY", cfg.SECRET_KEY), ("JWT_SECRET_KEY", cfg.JWT_SECRET_KEY)]
    if production:
        secret_checks.append(("VAULT_ENCRYPTION_KEY", vault_key))
    for name, value in secret_checks:
        if production:
            if not value:
                errors.append(f"{name} is not set.")
            elif is_insecure_secret(value):
                errors.append(f"{name} uses a placeholder or the public development default.")
            elif len(value) < MIN_SECRET_LENGTH:
                errors.append(f"{name} must be at least {MIN_SECRET_LENGTH} characters long.")
        elif not value or is_insecure_secret(value):
            warnings.append(f"{name} is using a development fallback. Never deploy with this value.")

    if production and cfg.SECRET_KEY and cfg.SECRET_KEY == cfg.JWT_SECRET_KEY:
        warnings.append("SECRET_KEY and JWT_SECRET_KEY are identical; use two different random values.")

    if production and vault_key and vault_key in {cfg.SECRET_KEY, cfg.JWT_SECRET_KEY}:
        errors.append("VAULT_ENCRYPTION_KEY must be different from SECRET_KEY and JWT_SECRET_KEY.")

    storage = getattr(cfg, "STORAGE_BACKEND", "local")
    if storage not in STORAGE_BACKENDS:
        errors.append(f"STORAGE_BACKEND must be one of {sorted(STORAGE_BACKENDS)}, got {storage!r}.")
    elif production and storage == "local" and not getattr(cfg, "ALLOW_LOCAL_FILES_IN_PRODUCTION", False):
        warnings.append("No permanent file storage is configured: uploading health records is switched off until STORAGE_BACKEND=s3 is set up.")

    if production and getattr(cfg, "OTP_DEMO_MODE", False):
        warnings.append("OTP_DEMO_MODE is on: one-time codes are returned in API responses. Use only for a labelled demo.")
    if production and not getattr(cfg, "RATE_LIMIT_ENABLED", True):
        warnings.append("RATE_LIMIT_ENABLED is off: login and OTP endpoints can be brute-forced.")

    origins = getattr(cfg, "CORS_ORIGINS", [])
    if production and not any(o.startswith("https://") for o in origins):
        warnings.append("CORS_ORIGINS has no https:// address: a website on another address (e.g. Vercel) cannot use this server.")
    if production and "*" in origins:
        errors.append("CORS_ORIGINS must list the website's address, not '*'.")

    if production and cfg.DEBUG:
        errors.append("FLASK_DEBUG must be off in production (the Werkzeug debugger allows remote code execution).")

    backend = getattr(cfg, "DOCUMENT_STORE_BACKEND", "sql")
    if backend not in DOCUMENT_STORE_BACKENDS:
        errors.append(f"DOCUMENT_STORE_BACKEND must be one of {sorted(DOCUMENT_STORE_BACKENDS)}, got {backend!r}.")
    elif production and backend == "json":
        errors.append("DOCUMENT_STORE_BACKEND=json keeps data in a local file, which is lost on Render restarts. Use sql.")

    if production and str(cfg.DATABASE_URL).startswith("sqlite") and not getattr(cfg, "ALLOW_SQLITE_IN_PRODUCTION", False):
        errors.append(
            "DATABASE_URL points to SQLite. Render's disk is wiped on restart; use PostgreSQL (Neon) "
            "or set ALLOW_SQLITE_IN_PRODUCTION=true only if you have a persistent disk."
        )
    return errors, warnings


def validate_runtime_settings(cfg=None, logger=None) -> list[str]:
    """Refuse to start in production with unsafe settings; log warnings in development."""
    cfg = cfg or settings
    errors, warnings = collect_settings_problems(cfg)
    if logger is not None:
        for message in warnings:
            logger.warning("Configuration warning: %s", message)
    if errors:
        bullet_list = "\n  - ".join(errors)
        raise RuntimeError(f"Refusing to start SMARTCARE in production (APP_ENV={cfg.APP_ENV}):\n  - {bullet_list}")
    return warnings
