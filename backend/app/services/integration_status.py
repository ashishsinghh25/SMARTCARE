"""What is connected for real (owner's brief, section 25).

Exactly four states are used:
  LIVE            a real call to the service succeeded (or the function runs inside SMARTCARE itself)
  DEMO            it can be tried, but the result is simulated
  NOT_CONFIGURED  nobody has set it up
  ERROR           it is set up, but the last real call failed

Having a key is never enough for LIVE. The checks are small real calls: they run at the first look
at the status page after a start, and again in the background when they are older than 15 minutes.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import requests
from sqlalchemy import text

from app.config.settings import settings
from app.db.models import AmbulanceLocation, AmbulanceUnit
from app.db.session import engine, get_db_session
from app.services.google_signin_service import google_signin_configured
from app.services import ai_service, consultation_service, email_service, integration_health, ocr_service
from app.services.abdm_hfr_service import abdm_hfr_client
from app.services.firebase_service import firebase_gw
from app.services.object_storage import StorageError, check_storage, storage_problem
from app.services.osm_service import osm_service

logger = logging.getLogger("smartcare.integrations")

LIVE, DEMO, NOT_CONFIGURED, ERROR = "LIVE", "DEMO", "NOT_CONFIGURED", "ERROR"
RECHECK_SECONDS = 15 * 60
FIRST_CHECK_WAIT = 8  # seconds the first visitor waits at most; slower answers appear on the next look
GPS_FRESH = timedelta(minutes=10)


def _get(key: str, url: str, good: str, **kwargs) -> bool:
    """One small GET. Returns whether the service answered well."""
    try:
        res = requests.get(url, headers={"User-Agent": settings.OSM_USER_AGENT, **kwargs.pop("headers", {})}, timeout=kwargs.pop("timeout", 6), **kwargs)
        integration_health.record(key, res.ok, good if res.ok else f"The last test failed: it answered with error {res.status_code}")
        return res.ok
    except requests.RequestException as err:
        integration_health.record(key, False, f"The last test failed: {integration_health.reason(err)}")
        return False


def _check_maps() -> None:
    _get("maps", f"{settings.OSM_NOMINATIM_URL.rstrip('/')}/status", "The OpenStreetMap address search answered")


def _check_map_search() -> None:
    """The search tries its backup servers one after the other, so one that answers is enough."""
    for url in [settings.OSM_OVERPASS_URL, *settings.OSM_OVERPASS_FALLBACK_URLS]:
        if _get("map_search", url.replace("/interpreter", "/status"), "The live OpenStreetMap place search answered", timeout=4):
            return


def _check_routing() -> None:
    if settings.OSM_ROUTING_PROVIDER == "osrm":
        # A fixed public place (Vidhana Soudha, Bengaluru): never the position of a person.
        try:
            osm_service.ask_osrm("nearest/v1/{profile}/77.5907,12.9797")
            integration_health.record("routing", True, "The OSRM road router answered")
        except (requests.RequestException, ValueError) as err:
            integration_health.record("routing", False, f"The last test failed: {integration_health.reason(err)}")
    elif settings.OSM_ROUTING_PROVIDER == "openrouteservice" and settings.ORS_API_KEY:
        _get(
            "routing",
            "https://api.openrouteservice.org/v2/directions/driving-car",
            "OpenRouteService answered",
            params={"start": "77.5907,12.9797", "end": "77.5946,12.9763"},
            headers={"Authorization": settings.ORS_API_KEY},
        )


def _check_storage() -> None:
    if settings.STORAGE_BACKEND != "s3" or storage_problem():
        return
    try:
        check_storage()
        integration_health.record("storage", True, "A test file was saved, read and deleted")
    except StorageError as err:
        integration_health.record("storage", False, str(err))


def _check_firebase() -> None:
    if firebase_gw.mode != "live":
        return
    try:
        firebase_gw.live_auth.list_users(max_results=1)
        integration_health.record("firebase", True, "Firebase Authentication answered")
    except Exception as err:
        integration_health.record("firebase", False, f"The last test failed: {integration_health.reason(err)}")


def _check_payments() -> None:
    if not _razorpay_live():
        return
    try:
        res = requests.get("https://api.razorpay.com/v1/payments", params={"count": 1}, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET), timeout=6)
        integration_health.record("payments", res.ok, "Razorpay accepted the keys" if res.ok else f"The last test failed: it answered with error {res.status_code}")
    except requests.RequestException as err:
        integration_health.record("payments", False, f"The last test failed: {integration_health.reason(err)}")


def _razorpay_live() -> bool:
    return bool(settings.PAYMENT_MODE == "live" and settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def _checks() -> list[Callable[[], None]]:
    checks: list[Callable[[], None]] = [ocr_service.check_ocr, ai_service.check_gemini, _check_storage, _check_firebase, _check_payments]
    if settings.OSM_ENABLE_EXTERNAL_APIS:
        checks += [_check_maps, _check_map_search, _check_routing]
    return checks


_state_lock = threading.Lock()
_last_run = 0.0
_running = False


def _run_safely(check: Callable[[], None]) -> None:
    try:
        check()
    except Exception:  # a broken check must not break the page
        logger.exception("A connection check failed unexpectedly")


def run_checks(wait_seconds: Optional[float] = None) -> None:
    """Run all checks next to each other. With wait_seconds, slow ones finish in the background."""
    global _last_run, _running
    with _state_lock:
        if _running:
            return
        _running = True
    pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="integration-check")
    try:
        wait([pool.submit(_run_safely, check) for check in _checks()], timeout=wait_seconds)
    finally:
        pool.shutdown(wait=False)
        with _state_lock:
            _last_run, _running = time.monotonic(), False


def _refresh_if_old() -> None:
    with _state_lock:
        never, age = _last_run == 0.0, time.monotonic() - _last_run
    if never:
        run_checks(FIRST_CHECK_WAIT)
    elif age > RECHECK_SECONDS:
        threading.Thread(target=run_checks, name="integration-recheck", daemon=True).start()


def reset_checks() -> None:
    global _last_run
    with _state_lock:
        _last_run = 0.0
    integration_health.reset()


# --- The list ---------------------------------------------------------------------------------


def _item(key: str, service: str, status: str, details: str) -> dict[str, Any]:
    seen = integration_health.last(key) or {}
    return {
        "key": key,
        "service": service,
        "status": status,
        "details": details,
        "checked_at": seen["checked_at"].isoformat() if seen.get("checked_at") else None,
        "last_success_at": seen["last_success_at"].isoformat() if seen.get("last_success_at") else None,
    }


def _by_last_call(key: str, service: str, live_text: str, error_text: str) -> dict[str, Any]:
    """For a service that is set up: LIVE or ERROR, depending on its last real call."""
    seen = integration_health.last(key)
    if seen and seen["ok"]:
        return _item(key, service, LIVE, live_text)
    reason = seen["detail"] if seen else "It has not answered yet"
    return _item(key, service, ERROR, f"{reason}. {error_text}")


def _ai() -> dict[str, Any]:
    if not ai_service.gemini_configured():
        return _item("ai", "AI assistant", NOT_CONFIGURED, "No AI service is connected. Questions are answered from SMARTCARE's own short health texts.")
    return _by_last_call("ai", "AI assistant", f"Google Gemini answers questions ({ai_service.current_model()}).", "Until it works again, SMARTCARE's own short health texts are used.")


def _ocr() -> dict[str, Any]:
    if not ocr_service.tesseract_path():
        return _item("ocr", "Reading text from photos (OCR)", NOT_CONFIGURED, "The Tesseract program is not installed on this server. PDF files with text, text files and pasted text work.")
    return _by_last_call("ocr", "Reading text from photos (OCR)", "Tesseract reads photos of reports.", "PDF files with text and pasted text still work.")


def _maps() -> list[dict[str, Any]]:
    if not settings.OSM_ENABLE_EXTERNAL_APIS:
        off = "Outside map services are switched off. SMARTCARE uses its own list of places."
        return [
            _item("maps", "Maps and address search", NOT_CONFIGURED, off),
            _item("map_search", "Live place search", NOT_CONFIGURED, off),
            _item("routing", "Road routes", NOT_CONFIGURED, "Outside map services are switched off. Distances are straight-line estimates and are marked as approximate."),
        ]
    router = {"osrm": "OSRM", "openrouteservice": "OpenRouteService"}.get(settings.OSM_ROUTING_PROVIDER)
    if not router or (settings.OSM_ROUTING_PROVIDER == "openrouteservice" and not settings.ORS_API_KEY):
        routing = _item("routing", "Road routes", NOT_CONFIGURED, "No road router is set up. Distances are straight-line estimates and are marked as approximate.")
    else:
        routing = _by_last_call("routing", "Road routes", f"Routes and travel times come from {router}. They do not include traffic.", "Around Sapthagiri NPS University, SMARTCARE still works out routes itself on stored OpenStreetMap roads. Elsewhere, distances are estimates and are marked as approximate.")
    return [
        _by_last_call("maps", "Maps and address search", "OpenStreetMap finds addresses and draws the map.", "Places from SMARTCARE's own list still work."),
        _by_last_call("map_search", "Live place search", "More places can be searched live in OpenStreetMap.", "SMARTCARE's own list of places still works."),
        routing,
    ]


def _gps() -> dict[str, Any]:
    since = datetime.now(timezone.utc) - GPS_FRESH
    with get_db_session() as db:
        fresh = (
            db.query(AmbulanceLocation)
            .join(AmbulanceUnit, AmbulanceUnit.id == AmbulanceLocation.ambulance_id)
            .filter(AmbulanceUnit.is_mock_data.is_(False), AmbulanceLocation.gps_source != "simulated_demo", AmbulanceLocation.updated_at >= since)
            .count()
        )
    if fresh:
        return _item("gps", "Ambulance GPS", LIVE, f"{fresh} {'driver is' if fresh == 1 else 'drivers are'} sharing a real position from a phone right now.")
    return _item("gps", "Ambulance GPS", DEMO, "No driver is sharing a real position right now. The SOS and fleet demonstrations show simulated positions, marked DEMO GPS.")


def _payments() -> dict[str, Any]:
    if settings.PAYMENT_MODE != "live":
        return _item("payments", "Payments", DEMO, "Test mode: nothing is charged.")
    if not _razorpay_live():
        return _item("payments", "Payments", NOT_CONFIGURED, "Live payments are chosen, but the Razorpay keys are missing. Paid bookings are refused.")
    return _by_last_call("payments", "Payments", "Razorpay processes payments.", "Paid bookings are refused until it works again.")


def _abha() -> dict[str, Any]:
    if settings.OTP_DEMO_MODE:
        return _item("abha", "ABHA health ID", DEMO, "Practice version. It is not connected to the government ABDM service, and the code is shown on the screen.")
    return _item("abha", "ABHA health ID", NOT_CONFIGURED, "Not connected to the government ABDM service.")


def _hfr() -> dict[str, Any]:
    report = abdm_hfr_client.status_report()
    if report["live_verified"]:
        return _item("hfr", "Government hospital registry (HFR)", LIVE, "The official registry answered.")
    if not report["credentials_configured"]:
        return _item("hfr", "Government hospital registry (HFR)", NOT_CONFIGURED, "Needs official ABDM access. Until then only marked sample data is used here.")
    if report["last_error_code"]:
        return _item("hfr", "Government hospital registry (HFR)", ERROR, "The registry refused or did not answer the last request.")
    return _item("hfr", "Government hospital registry (HFR)", DEMO, "Access data is entered, but no request has succeeded yet. Only marked sample data is used.")


def _video() -> dict[str, Any]:
    name = "Video consultations"
    seen = integration_health.last("video")
    if seen and seen["ok"]:
        return _item("video", name, LIVE, "A video call connected since the server started.")
    if not consultation_service.relay_configured():
        return _item("video", name, NOT_CONFIGURED, "No relay server (TURN) is set up, so calls connect only on some networks. The consultation room offers text messages and a phone call instead.")
    return _item("video", name, DEMO, "Set up and ready to try, but no call has connected since the server started.")


def _email() -> dict[str, Any]:
    name = "E-mail (password reset links)"
    if not email_service.email_configured():
        return _item("email", name, NOT_CONFIGURED, "No e-mail service is connected, so no e-mail is sent. A Super Admin can make a reset link in Users and roles.")
    seen = integration_health.last("email")
    if not seen:
        return _item("email", name, DEMO, "Brevo is set up, but no e-mail has been sent since the server started.")
    return _by_last_call("email", name, "Brevo accepted the last password reset e-mail.", "A Super Admin can make a reset link in Users and roles.")


def _google_signin() -> dict[str, Any]:
    name = "Continue with Google (patients)"
    if not google_signin_configured():
        return _item("google_signin", name, NOT_CONFIGURED, "No Google client ID is set, so the button is not shown. Everybody signs in with a password.")
    if not integration_health.last("google_signin"):
        return _item("google_signin", name, DEMO, "Set up, but nobody has signed in with Google since the server started.")
    return _by_last_call("google_signin", name, "Google confirmed the last sign-in.", "Patients can sign in with their password.")


def _firebase() -> dict[str, Any]:
    if settings.FIREBASE_MODE != "live":
        return _item("firebase", "Firebase", NOT_CONFIGURED, "Not used. Accounts and data are kept in SMARTCARE's own database.")
    if firebase_gw.mode != "live":
        return _item("firebase", "Firebase", ERROR, "Firebase is switched on, but it could not be started with the given access file. Accounts work without it.")
    return _by_last_call("firebase", "Firebase", "Firebase Authentication is connected.", "Accounts work without it.")


def _storage() -> dict[str, Any]:
    name = "File storage"
    problem = storage_problem()
    if problem:
        return _item("storage", name, NOT_CONFIGURED, f"{problem} Uploading health records is switched off.")
    if settings.STORAGE_BACKEND != "s3":
        return _item("storage", name, NOT_CONFIGURED, "No online storage is connected. Files are kept encrypted in a folder on this computer, which is fine for development.")
    return _by_last_call("storage", name, "Files are encrypted and then kept in S3-compatible storage.", "Health record files cannot be opened or added right now.")


def _database() -> dict[str, Any]:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return _item("database", "Database", LIVE, f"{'PostgreSQL' if engine.dialect.name == 'postgresql' else 'SQLite'} answered.")
    except Exception as err:
        logger.error("Database check failed: %s", type(err).__name__)
        return _item("database", "Database", ERROR, "The database did not answer.")


def integration_list() -> list[dict[str, Any]]:
    _refresh_if_old()
    return [
        _database(),
        _ai(),
        _ocr(),
        *_maps(),
        _gps(),
        _payments(),
        _abha(),
        _hfr(),
        _video(),
        _item("notifications", "Notifications in the app", LIVE, "Messages appear under the bell. They need no outside service."),
        _email(),
        _google_signin(),
        _item("messaging", "SMS and push messages", NOT_CONFIGURED, "No sending service is connected. No SMS or push message is sent."),
        _firebase(),
        _storage(),
    ]
