import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
import logging
import re
from typing import Any, Optional

import requests
from sqlalchemy import func

from app.config.settings import settings
from app.db.demo_identity import DEMO_REFERENCE_AUTHORITY, DEMO_REFERENCE_TYPE, SIMULATED_STATUS
from app.db.models import (
    Hospital,
    HospitalApiSyncLog,
    HospitalFacilityIdentifier,
    HospitalSpecialty,
    IndiaLocation,
)
from app.db.session import get_db_session

logger = logging.getLogger(__name__)

# Simulated development samples used ONLY when live ABDM HFR credentials/access are unavailable.
# Every item is tagged is_mock_data=True and record_classification='SIMULATED' so it is never presented as genuine ABDM data.
# Names, addresses and contacts are FICTIONAL (example.org e-mail, non-dialable +91-00000 numbers);
# they do not describe any real institution. Their IDs are DEMO-HFR-xxxx, never the government "IN..." format,
# and a simulated hospital never stores them as an HFR facility ID (Stage 5).
MOCK_HFR_REGISTRY_CATALOG: list[dict[str, Any]] = [
    {
        "facilityId": "DEMO-HFR-0501",
        "facilityName": "Vaidurya Institute of Medical Sciences (MOCK HFR)",
        "ownershipName": "Government",
        "facilityType": "Medical College & Super Specialty",
        "address": "Plot 31 (DEMO ADDRESS), Punjagutta",
        "stateName": "Telangana",
        "districtName": "Hyderabad",
        "city": "Hyderabad",
        "pincode": "500082",
        "latitude": 17.4216,
        "longitude": 78.4525,
        "contactNumber": "+91-00000-03131",
        "email": "demo-hfr-31@example.org",
        "specialties": ["Cardiology", "Neurology", "Nephrology", "Emergency Medicine"],
    },
    {
        "facilityId": "DEMO-HFR-0502",
        "facilityName": "Nilakshi Multispecialty Clinic & ER (MOCK HFR)",
        "ownershipName": "Private",
        "facilityType": "Multi-Specialty Hospital",
        "address": "Plot 32 (DEMO ADDRESS), Sangamvadi",
        "stateName": "Maharashtra",
        "districtName": "Pune",
        "city": "Pune",
        "pincode": "411001",
        "latitude": 18.5333,
        "longitude": 73.8774,
        "contactNumber": "+91-00000-03232",
        "email": "demo-hfr-32@example.org",
        "specialties": ["Cardiology", "Oncology", "Orthopaedics", "Critical Care"],
    },
    {
        "facilityId": "DEMO-HFR-0503",
        "facilityName": "Suryakund Public Trauma Hospital (MOCK HFR)",
        "ownershipName": "Government",
        "facilityType": "Government Medical College Hospital",
        "address": "Plot 33 (DEMO ADDRESS), Gangawal Park",
        "stateName": "Rajasthan",
        "districtName": "Jaipur",
        "city": "Jaipur",
        "pincode": "302004",
        "latitude": 26.9068,
        "longitude": 75.8159,
        "contactNumber": "+91-00000-03333",
        "email": "demo-hfr-33@example.org",
        "specialties": ["Emergency Medicine", "Trauma Surgery", "General Medicine", "Cardiology"],
    },
    {
        "facilityId": "DEMO-HFR-0504",
        "facilityName": "Kayalvaram Tertiary Care Institute (MOCK HFR)",
        "ownershipName": "Trust",
        "facilityType": "Tertiary Care Hospital",
        "address": "Plot 34 (DEMO ADDRESS), Edappally",
        "stateName": "Kerala",
        "districtName": "Ernakulam",
        "city": "Kochi",
        "pincode": "682041",
        "latitude": 10.0329,
        "longitude": 76.2923,
        "contactNumber": "+91-00000-03434",
        "email": "demo-hfr-34@example.org",
        "specialties": ["Cardiology", "Paediatrics", "Neurology", "Obstetrics & Gynaecology"],
    },
]


class SlidingWindowRateLimiter:
    def __init__(self, max_calls_per_minute: int) -> None:
        self._max_calls = max(1, max_calls_per_minute)
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        with self._lock:
            while self._timestamps and now - self._timestamps[0] > 60.0:
                self._timestamps.popleft()
            if len(self._timestamps) >= self._max_calls:
                return False
            self._timestamps.append(now)
            return True


class AbdmHfrClient:
    """
    Official ABDM Health Facility Registry (HFR) integration client.
    - Stores ABDM_CLIENT_ID & ABDM_CLIENT_SECRET strictly in backend environment variables.
    - Uses ABDM Gateway session auth (/api/hiecm/gateway/v3/sessions)
      and HFR v1.5 facility search (/FacilityManagement/v1.5/facility/search).
    - Never claims live integration until an authorized API response has been successfully tested.
    """

    def __init__(self) -> None:
        self._token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._token_lock = threading.Lock()
        self._limiter = SlidingWindowRateLimiter(settings.ABDM_RATE_LIMIT_PER_MIN)
        self._live_verified: bool = False
        self._last_verified_at: Optional[str] = None
        self._last_connection_error: Optional[str] = None

    def credentials_configured(self) -> bool:
        return bool(settings.ABDM_CLIENT_ID and settings.ABDM_CLIENT_SECRET)

    def effective_mode(self) -> str:
        if settings.ABDM_HFR_MODE in {"sandbox", "production"} and self.credentials_configured():
            if settings.ABDM_HFR_MODE == "production" and (
                settings.ABDM_GATEWAY_BASE_URL.rstrip("/") == "https://dev.abdm.gov.in"
                or settings.ABDM_HFR_BASE_URL.rstrip("/") == "https://apihspsbx.abdm.gov.in/v4/int"
            ):
                return "mock"
            return settings.ABDM_HFR_MODE
        return "mock"

    def status_report(self) -> dict[str, Any]:
        creds_ok = self.credentials_configured()
        mode = self.effective_mode()
        if mode == "mock" and settings.ABDM_HFR_MODE == "production" and self.credentials_configured():
            conn_state = "CONFIGURATION_REQUIRED"
            explanation = (
                "Production mode is configured with sandbox endpoints. Set the production Gateway and HFR base URLs "
                "issued by ABDM before making production requests."
            )
        elif mode == "mock":
            conn_state = "DEVELOPMENT_MOCK"
            explanation = (
                "Live ABDM HFR API credentials (ABDM_CLIENT_ID and ABDM_CLIENT_SECRET) are not configured. "
                "SMARTCARE is running in Development Mock Mode: simulated samples are clearly tagged SIMULATED and separated from genuine facilities."
            )
        elif self._live_verified:
            conn_state = "LIVE_VERIFIED"
            explanation = f"Live ABDM HFR ({mode}) connection tested and verified via authorized Gateway session & HFR API."
        elif self._last_connection_error:
            conn_state = "UNAVAILABLE"
            explanation = f"Live ABDM HFR API access failed or is unauthorized: {self._last_connection_error}. Retaining development fallback."
        else:
            conn_state = "CREDENTIALS_CONFIGURED_UNTESTED"
            explanation = (
                f"ABDM credentials are configured for {mode}, but live connectivity has not been verified yet. "
                "Run POST /api/hfr/connection/test to verify an authorized ABDM response before treating sync as live."
            )

        return {
            "configured_mode": settings.ABDM_HFR_MODE,
            "effective_mode": mode,
            "connection_state": conn_state,
            "credentials_configured": creds_ok,
            "bridge_configured": bool(settings.ABDM_BRIDGE_ID),
            "live_verified": mode in {"sandbox", "production"} and self._live_verified,
            "last_verified_at": self._last_verified_at,
            "last_error_code": self._last_connection_error,
            "explanation": explanation,
            "onboarding_requirements": [
                "Apply for ABDM sandbox access at https://sbxai.abdm.gov.in/ and wait for approval.",
                "Store the issued ABDM_CLIENT_ID and ABDM_CLIENT_SECRET in the backend environment.",
                "Set ABDM_HFR_MODE=sandbox and run POST /api/hfr/connection/test with a real 12-character HFR facility ID.",
            ],
        }

    def _abdm_headers(self, token: Optional[str] = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "REQUEST-ID": str(uuid.uuid4()),
            "TIMESTAMP": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "X-CM-ID": settings.ABDM_CM_ID or ("abdm" if self.effective_mode() == "production" else "sbx"),
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def get_gateway_access_token(self, *, force_refresh: bool = False) -> str:
        if not self.credentials_configured():
            raise RuntimeError("ABDM_CLIENT_ID and ABDM_CLIENT_SECRET are not configured on the backend.")

        with self._token_lock:
            if not force_refresh and self._token and time.monotonic() < self._token_expires_at - 30:
                return self._token

            session_path = settings.ABDM_SESSION_PATH.lstrip("/")
            url = f"{settings.ABDM_GATEWAY_BASE_URL.rstrip('/')}/{session_path}"
            payload = {
                "clientId": settings.ABDM_CLIENT_ID,
                "clientSecret": settings.ABDM_CLIENT_SECRET,
                "grantType": "client_credentials",
            }
            resp = requests.post(
                url,
                json=payload,
                headers=self._abdm_headers(),
                timeout=settings.ABDM_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            body = resp.json()
            token = body.get("accessToken") or body.get("access_token")
            if not token:
                raise RuntimeError("ABDM Gateway session response did not include accessToken")
            expires_in = int(body.get("expiresIn") or 900)
            self._token = token
            self._token_expires_at = time.monotonic() + expires_in
            return token

    def test_live_connection(self, *, sample_facility_id: str = "") -> dict[str, Any]:
        """
        Tests live ABDM Gateway session token generation + authorized HFR endpoint reachability.
        Does NOT mark live_verified=True unless a real HTTP 200 response is returned.
        """
        mode = self.effective_mode()
        req_id = str(uuid.uuid4())
        t0 = time.monotonic()
        if mode == "mock":
            self._live_verified = False
            configuration_error = (
                settings.ABDM_HFR_MODE == "production" and self.credentials_configured()
            )
            self._last_connection_error = "CONFIGURATION_REQUIRED" if configuration_error else "CREDENTIALS_MISSING"
            return {
                "live_verified": False,
                "connection_state": "CONFIGURATION_REQUIRED" if configuration_error else "DEVELOPMENT_MOCK",
                "message": (
                    "Production endpoints must be explicitly configured before production requests are allowed."
                    if configuration_error
                    else "Cannot test live ABDM API without ABDM_CLIENT_ID, ABDM_CLIENT_SECRET, and ABDM_HFR_MODE=sandbox|production."
                ),
            }
        if not sample_facility_id:
            return {
                "live_verified": False,
                "connection_state": "FACILITY_ID_REQUIRED",
                "message": "Enter a real 12-character ABDM HFR facility ID to test the authenticated HFR search endpoint.",
            }
        sample_facility_id = sample_facility_id.strip().upper()
        if not re.fullmatch(r"IN[A-Z0-9]{10}", sample_facility_id):
            return {
                "live_verified": False,
                "connection_state": "INVALID_FACILITY_ID",
                "message": "The facility ID must be the real 12-character ABDM HFR ID beginning with IN.",
            }

        search_path = settings.ABDM_HFR_SEARCH_PATH.lstrip("/")
        endpoint = f"{settings.ABDM_HFR_BASE_URL.rstrip('/')}/{search_path}"
        try:
            token = self.get_gateway_access_token(force_refresh=True)
            probe_payload = {
                "ownershipCode": "",
                "stateLGDCode": "",
                "districtLGDCode": "",
                "subDistrictLGDCode": "",
                "pincode": "",
                "facilityName": "",
                "facilityId": sample_facility_id,
                "page": 1,
                "resultsPerPage": 10,
            }
            resp = requests.post(
                endpoint,
                json=probe_payload,
                headers=self._abdm_headers(token=token),
                timeout=settings.ABDM_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            body = resp.json()
            if not isinstance(body, dict) or not isinstance(body.get("facilities"), list):
                raise ValueError("Unexpected HFR search response schema")
            now_iso = datetime.now(timezone.utc).isoformat()
            self._live_verified = True
            self._last_verified_at = now_iso
            self._last_connection_error = None
            dur = int((time.monotonic() - t0) * 1000)
            self._record_sync_log(
                sync_type="connection_test",
                abdm_mode=mode,
                request_id=req_id,
                endpoint="ABDM_HFR_FACILITY_SEARCH",
                http_status=resp.status_code,
                records_fetched=0,
                status="success",
                duration_ms=dur,
            )
            logger.info("ABDM HFR connection verified (mode=%s, request_id=%s)", mode, req_id)
            return {
                "live_verified": True,
                "connection_state": "LIVE_VERIFIED",
                "verified_at": now_iso,
                "http_status": resp.status_code,
            }
        except Exception as exc:
            self._live_verified = False
            error_code = self._safe_error_code(exc)
            self._last_connection_error = error_code
            dur = int((time.monotonic() - t0) * 1000)
            self._record_sync_log(
                sync_type="connection_test",
                abdm_mode=mode,
                request_id=req_id,
                endpoint="ABDM_HFR_FACILITY_SEARCH",
                http_status=None,
                records_fetched=0,
                status="error",
                error_message=error_code,
                duration_ms=dur,
            )
            logger.warning("ABDM HFR connection test failed (mode=%s, error_code=%s)", mode, error_code)
            return {
                "live_verified": False,
                "connection_state": "UNAVAILABLE",
                "error_code": error_code,
                "message": "ABDM HFR connection test failed. Check backend configuration and authorized sandbox access.",
            }

    @staticmethod
    def _safe_error_code(exc: Exception) -> str:
        if isinstance(exc, requests.Timeout):
            return "REQUEST_TIMEOUT"
        if isinstance(exc, requests.ConnectionError):
            return "CONNECTION_ERROR"
        if isinstance(exc, requests.HTTPError):
            status = exc.response.status_code if exc.response is not None else None
            return f"HTTP_{status}" if status else "HTTP_ERROR"
        if isinstance(exc, (ValueError, requests.exceptions.JSONDecodeError)):
            return "INVALID_RESPONSE"
        return "REQUEST_FAILED"

    @staticmethod
    def _resolve_lgd_codes(state: str, district: str) -> tuple[str, str]:
        state_code = state.strip() if state.strip().isdigit() else ""
        district_code = district.strip() if district.strip().isdigit() else ""
        if state_code and (not district or district_code):
            return state_code, district_code
        if not state:
            return state_code, district_code

        with get_db_session() as db:
            query = db.query(IndiaLocation)
            if state_code:
                query = query.filter(IndiaLocation.state_lgd_code == state_code)
            else:
                query = query.filter(func.lower(IndiaLocation.state_name) == state.strip().lower())
            if district and not district_code:
                query = query.filter(func.lower(IndiaLocation.district_name) == district.strip().lower())
            location = query.first()
            if not location:
                return state_code, district_code
            return location.state_lgd_code, district_code or (location.district_lgd_code if district else "")

    def search_and_sync_facilities(
        self,
        *,
        facility_id: str = "",
        facility_name: str = "",
        state: str = "",
        district: str = "",
        pincode: str = "",
        ownership: str = "",
        page: int = 1,
    ) -> dict[str, Any]:
        mode = self.effective_mode()
        req_id = str(uuid.uuid4())
        t0 = time.monotonic()

        if not self._limiter.allow():
            self._record_sync_log(
                sync_type="search",
                abdm_mode=mode,
                request_id=req_id,
                endpoint="CLIENT_RATE_LIMIT",
                http_status=429,
                records_fetched=0,
                status="rate_limited",
                error_message="ABDM HFR API client rate limit exceeded. Try again in a few seconds.",
                duration_ms=0,
            )
            return {
                "mode": mode,
                "is_mock_data": mode == "mock",
                "status": "rate_limited",
                "error": "Rate limit exceeded; please retry shortly.",
                "synced_count": 0,
                "facilities": [],
            }

        if mode == "mock":
            matched = self._filter_mock_catalog(
                facility_id=facility_id,
                facility_name=facility_name,
                state=state,
                district=district,
                pincode=pincode,
                ownership=ownership,
            )
            upserted = self._upsert_hfr_records(matched, is_mock=True, source_type="abdm_hfr_mock")
            dur = int((time.monotonic() - t0) * 1000)
            self._record_sync_log(
                sync_type="search",
                abdm_mode="mock",
                request_id=req_id,
                endpoint="SIMULATED_CATALOG",
                http_status=200,
                records_fetched=len(upserted),
                status="mock_fallback",
                error_message="Development mock mode active (live ABDM credentials not configured).",
                duration_ms=dur,
            )
            return {
                "mode": "mock",
                "is_mock_data": True,
                "notice": "SIMULATED DEVELOPMENT DATA — Not genuine ABDM Health Facility Registry records.",
                "status": "mock_fallback",
                "synced_count": len(upserted),
                "facilities": upserted,
            }

        if facility_id and not re.fullmatch(r"IN[A-Z0-9]{10}", facility_id.strip().upper()):
            return {
                "mode": mode,
                "is_mock_data": False,
                "status": "invalid_request",
                "error_code": "FACILITY_ID_INVALID",
                "error": "A direct HFR search requires a real 12-character facility ID beginning with IN.",
                "synced_count": 0,
                "facilities": [],
            }
        facility_id = facility_id.strip().upper()
        state_lgd_code, district_lgd_code = self._resolve_lgd_codes(state, district)
        if not facility_id and (not facility_name.strip() or not state_lgd_code):
            return {
                "mode": mode,
                "is_mock_data": False,
                "status": "invalid_request",
                "error_code": "SEARCH_FILTERS_REQUIRED",
                "error": "HFR search requires a facility name and a valid state LGD code, or a real facility ID.",
                "synced_count": 0,
                "facilities": [],
            }

        # Authorized ABDM HFR v1.5 Facility Search
        search_path = settings.ABDM_HFR_SEARCH_PATH.lstrip("/")
        endpoint = f"{settings.ABDM_HFR_BASE_URL.rstrip('/')}/{search_path}"
        payload = {
            "ownershipCode": (
                "G" if ownership.lower().startswith("gov")
                else "P" if ownership.lower().startswith("priv")
                else ""
            ),
            "stateLGDCode": state_lgd_code,
            "districtLGDCode": district_lgd_code,
            "subDistrictLGDCode": "",
            "pincode": pincode,
            "facilityName": facility_name,
            "facilityId": facility_id,
            "page": max(1, page),
            "resultsPerPage": 10,
        }

        last_err = ""
        last_status = None
        for attempt in range(2):
            try:
                token = self.get_gateway_access_token()
                resp = requests.post(
                    endpoint,
                    json=payload,
                    headers=self._abdm_headers(token=token),
                    timeout=settings.ABDM_TIMEOUT_SECONDS,
                )
                last_status = resp.status_code
                if resp.status_code == 401 and attempt == 0:
                    self.get_gateway_access_token(force_refresh=True)
                    continue
                if resp.status_code in {429, 502, 503, 504} and attempt == 0:
                    time.sleep(0.8)
                    continue
                resp.raise_for_status()
                raw = resp.json()
                items = raw.get("facilities") if isinstance(raw, dict) else None
                if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                    raise ValueError("Unexpected HFR search response schema")
                upserted = self._upsert_hfr_records(items, is_mock=False, source_type="abdm_hfr_live")
                self._live_verified = True
                self._last_verified_at = datetime.now(timezone.utc).isoformat()
                self._last_connection_error = None
                dur = int((time.monotonic() - t0) * 1000)
                self._record_sync_log(
                    sync_type="search",
                    abdm_mode=mode,
                    request_id=req_id,
                    endpoint="ABDM_HFR_FACILITY_SEARCH",
                    http_status=resp.status_code,
                    records_fetched=len(upserted),
                    status="success",
                    duration_ms=dur,
                )
                logger.info(
                    "ABDM HFR search completed (mode=%s, request_id=%s, records=%s)",
                    mode,
                    req_id,
                    len(upserted),
                )
                return {
                    "mode": mode,
                    "is_mock_data": False,
                    "notice": "Synchronized via authorized ABDM Health Facility Registry API.",
                    "status": "success",
                    "synced_count": len(upserted),
                    "facilities": upserted,
                }
            except Exception as exc:
                last_err = self._safe_error_code(exc)

        self._live_verified = False
        self._last_connection_error = last_err
        dur = int((time.monotonic() - t0) * 1000)
        self._record_sync_log(
            sync_type="search",
            abdm_mode=mode,
            request_id=req_id,
            endpoint="ABDM_HFR_FACILITY_SEARCH",
            http_status=last_status,
            records_fetched=0,
            status="error",
            error_message=last_err,
            duration_ms=dur,
        )
        logger.warning("ABDM HFR search failed (mode=%s, request_id=%s, error_code=%s)", mode, req_id, last_err)
        return {
            "mode": mode,
            "is_mock_data": False,
            "status": "error",
            "error_code": last_err,
            "error": "ABDM HFR API request failed. Check backend configuration and authorized sandbox access.",
            "synced_count": 0,
            "facilities": [],
        }

    def verify_hfr_identifier(self, hfr_facility_id: str) -> dict[str, Any]:
        hfr_id = (hfr_facility_id or "").strip().upper()
        if not hfr_id:
            return {"matched": False, "mode": self.effective_mode(), "reason": "Empty HFR Facility ID"}

        res = self.search_and_sync_facilities(facility_id=hfr_id)
        registry_request_succeeded = res.get("status") == "success" and not res.get("is_mock_data", True)
        matched = registry_request_succeeded and any(
            (f.get("hfr_facility_id") or "").upper() == hfr_id
            for f in res.get("facilities", [])
        )
        return {
            "matched": matched,
            "registry_request_succeeded": registry_request_succeeded,
            "mode": res.get("mode", self.effective_mode()),
            "is_mock_data": res.get("is_mock_data", True),
            "hfr_facility_id": hfr_id,
        }

    def _filter_mock_catalog(
        self,
        *,
        facility_id: str,
        facility_name: str,
        state: str,
        district: str,
        pincode: str,
        ownership: str,
    ) -> list[dict[str, Any]]:
        fid = facility_id.strip().lower()
        fname = facility_name.strip().lower()
        st = state.strip().lower()
        dist = district.strip().lower()
        pin = pincode.strip()
        own = ownership.strip().lower()

        out = []
        for item in MOCK_HFR_REGISTRY_CATALOG:
            if fid and item["facilityId"].lower() != fid:
                continue
            if fname and fname not in item["facilityName"].lower():
                continue
            if st and st not in item["stateName"].lower():
                continue
            if dist and dist not in item["districtName"].lower() and dist not in item["city"].lower():
                continue
            if pin and item["pincode"] != pin:
                continue
            if own and own not in item["ownershipName"].lower():
                continue
            out.append(item)
        return out

    def _upsert_hfr_records(self, items: list[dict[str, Any]], *, is_mock: bool, source_type: str) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        saved: list[dict[str, Any]] = []

        with get_db_session() as db:
            for item in items:
                hfr_id = (item.get("facilityId") or item.get("hfr_facility_id") or "").strip() or None
                name = (item.get("facilityName") or item.get("name") or "").strip()
                pincode = str(item.get("pincode") or "").strip()
                if not name:
                    continue

                existing = None
                if hfr_id and is_mock:
                    ident = (
                        db.query(HospitalFacilityIdentifier)
                        .filter(
                            HospitalFacilityIdentifier.identifier_type == DEMO_REFERENCE_TYPE,
                            HospitalFacilityIdentifier.identifier_value == hfr_id,
                        )
                        .first()
                    )
                    existing = db.get(Hospital, ident.hospital_id) if ident else None
                elif hfr_id:
                    existing = db.query(Hospital).filter(Hospital.hfr_facility_id == hfr_id).first()
                    if not existing:
                        ident = (
                            db.query(HospitalFacilityIdentifier)
                            .filter(
                                HospitalFacilityIdentifier.identifier_type == "ABDM_HFR_ID",
                                HospitalFacilityIdentifier.identifier_value == hfr_id,
                            )
                            .first()
                        )
                        if ident:
                            existing = db.get(Hospital, ident.hospital_id)
                if not existing and pincode:
                    existing = (
                        db.query(Hospital)
                        .filter(func.lower(Hospital.name) == name.lower(), Hospital.pincode == pincode)
                        .first()
                    )

                specs = item.get("specialties") or item.get("specialities") or item.get("registered_specialties") or []
                own = item.get("ownershipName") or ("Government" if item.get("ownershipCode") == "G" else "Private")
                addr = item.get("address") or item.get("facilityAddress") or ""
                st = item.get("stateName") or item.get("state") or ""
                dist = item.get("districtName") or item.get("district") or ""
                city = item.get("city") or dist
                phone = item.get("contactNumber") or item.get("mobileNumber") or ""
                lat = item.get("latitude") if item.get("latitude") is not None else item.get("lat")
                lng = item.get("longitude") if item.get("longitude") is not None else item.get("long")

                if existing is not None and is_mock and not existing.is_mock_data:
                    # Simulated sample data never overwrites (or relabels) a genuine hospital.
                    continue
                if existing:
                    existing.name = name
                    existing.facility_type = item.get("facilityType") or existing.facility_type
                    existing.ownership_type = own or existing.ownership_type
                    existing.address = addr or existing.address
                    existing.state = st or existing.state
                    existing.district = dist or existing.district
                    existing.city = city or existing.city
                    existing.pincode = pincode or existing.pincode
                    if lat is not None:
                        existing.latitude = float(lat)
                    if lng is not None:
                        existing.longitude = float(lng)
                    existing.phone = phone or existing.phone
                    existing.email = item.get("email") or existing.email
                    if specs:
                        existing.registered_specialties = specs
                    existing.source_type = source_type
                    existing.is_mock_data = is_mock
                    existing.data_origin_tier = "official_registry" if not is_mock else "simulated_mock"
                    existing.last_sync_at = now
                    hosp = existing
                else:
                    hid = f"hfr-{uuid.uuid4().hex[:10]}"
                    hosp = Hospital(
                        id=hid,
                        hfr_facility_id=None if is_mock else hfr_id,
                        name=name,
                        facility_type=item.get("facilityType") or "Hospital",
                        ownership_type=own,
                        address=addr,
                        state=st,
                        district=dist,
                        city=city,
                        pincode=pincode,
                        latitude=float(lat) if lat is not None else None,
                        longitude=float(lng) if lng is not None else None,
                        phone=phone,
                        email=item.get("email") or "",
                        registered_specialties=specs,
                        verification_status=SIMULATED_STATUS if is_mock else ("verified" if hfr_id else "pending_review"),
                        is_verified=bool(not is_mock and hfr_id),
                        source_type=source_type,
                        is_mock_data=is_mock,
                        nationwide_status="MOCK" if is_mock else "Pending verification",
                        data_origin_tier="official_registry" if not is_mock else "simulated_mock",
                        last_sync_at=now,
                    )
                    db.add(hosp)
                    db.flush()

                    if hfr_id:
                        db.add(
                            HospitalFacilityIdentifier(
                                id=f"ident-{uuid.uuid4().hex[:10]}",
                                hospital_id=hosp.id,
                                identifier_type=DEMO_REFERENCE_TYPE if is_mock else "ABDM_HFR_ID",
                                identifier_value=hfr_id,
                                issuing_authority=DEMO_REFERENCE_AUTHORITY if is_mock else "ABDM HFR",
                                is_primary=not is_mock,
                                verified_status="not_applicable" if is_mock else "verified",
                            )
                        )
                    for spec in specs:
                        db.add(
                            HospitalSpecialty(
                                id=f"spec-{uuid.uuid4().hex[:10]}",
                                hospital_id=hosp.id,
                                specialty_name=spec,
                                source_type="hfr_registry" if not is_mock else "hfr_mock_sample",
                                is_verified=not is_mock,
                            )
                        )

                saved.append(
                    {
                        "id": hosp.id,
                        "hfr_facility_id": hosp.hfr_facility_id,
                        "name": hosp.name,
                        "state": hosp.state,
                        "district": hosp.district,
                        "city": hosp.city,
                        "pincode": hosp.pincode,
                        "ownership_type": hosp.ownership_type,
                        "is_mock_data": hosp.is_mock_data,
                        "source_type": hosp.source_type,
                        "record_classification": "SIMULATED" if hosp.is_mock_data else ("VERIFIED" if hosp.is_verified else "UNVERIFIED"),
                    }
                )
        return saved

    def _record_sync_log(
        self,
        *,
        sync_type: str,
        abdm_mode: str,
        request_id: str,
        endpoint: str,
        http_status: Optional[int],
        records_fetched: int,
        status: str,
        error_message: str = "",
        duration_ms: int = 0,
        hospital_id: Optional[str] = None,
    ) -> None:
        with get_db_session() as db:
            db.add(
                HospitalApiSyncLog(
                    id=f"sync-{uuid.uuid4().hex[:10]}",
                    hospital_id=hospital_id,
                    sync_type=sync_type,
                    abdm_mode=abdm_mode,
                    request_id=request_id,
                    endpoint_called=endpoint,
                    http_status=http_status,
                    records_fetched=records_fetched,
                    status=status,
                    error_message=error_message,
                    duration_ms=duration_ms,
                )
            )


abdm_hfr_client = AbdmHfrClient()
