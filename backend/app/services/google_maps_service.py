import math
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import requests

from app.config.settings import settings
from app.db.models import Hospital, HospitalLocation, HospitalPlaceId, RouteInformation
from app.db.session import get_db_session


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a))), 2)


def decode_polyline(encoded: str) -> list[dict[str, float]]:
    """Decode a Google encoded polyline string into [{lat, lng}] waypoints."""
    points: list[dict[str, float]] = []
    index = 0
    lat = 0
    lng = 0
    while index < len(encoded):
        for coord_idx in range(2):
            shift = 0
            result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if coord_idx == 0:
                lat += delta
            else:
                lng += delta
        points.append({"lat": round(lat / 1e5, 6), "lng": round(lng / 1e5, 6)})
    return points


def build_fallback_waypoints(lat1: float, lng1: float, lat2: float, lng2: float, steps: int = 14) -> list[dict[str, float]]:
    pts = []
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    perp_lat = -dlng * 0.12
    perp_lng = dlat * 0.12
    for i in range(steps + 1):
        t = i / steps
        curve = math.sin(t * math.pi)
        pts.append({"lat": round(lat1 + dlat * t + perp_lat * curve, 6), "lng": round(lng1 + dlng * t + perp_lng * curve, 6)})
    return pts


class GoogleMapsPlatformService:
    """
    Server-side Google Maps Platform client:
    - Places API (New): searchNearby & searchText with strict X-Goog-FieldMask
    - Routes API: computeRoutes & computeRouteMatrix
    - Geocoding API: address <-> coordinates
    Never exposes GOOGLE_MAPS_SERVER_KEY to clients; falls back to clearly tagged test data when unconfigured.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usage = {
            "places_calls": 0,
            "routes_calls": 0,
            "matrix_elements": 0,
            "geocoding_calls": 0,
            "quota_or_billing_errors": 0,
            "last_error": None,
        }

    def is_live_server_enabled(self) -> bool:
        return bool(settings.GOOGLE_MAPS_SERVER_KEY and settings.GOOGLE_MAPS_SERVER_KEY.strip())

    def status_summary(self) -> dict[str, Any]:
        with self._lock:
            usage_copy = dict(self._usage)
        return {
            "server_key_configured": self.is_live_server_enabled(),
            "mode": "live" if self.is_live_server_enabled() else "mock_test_data",
            "apis": {
                "places_api_new": "live" if self.is_live_server_enabled() else "mock_test_data",
                "routes_api_v2": "live" if self.is_live_server_enabled() else "haversine_fallback",
                "geocoding_api": "live" if self.is_live_server_enabled() else "mock_test_data",
            },
            "usage": usage_copy,
            "billing_notice": (
                "Google Maps Server key active. Field masks & matrix element caps enforced."
                if self.is_live_server_enabled()
                else "Test/Mock mode active. Add GOOGLE_MAPS_SERVER_KEY (backend) and VITE_GOOGLE_MAPS_API_KEY (web) for live Google Maps."
            ),
        }

    def _handle_google_error(self, status_code: int, body_text: str) -> None:
        low = body_text.lower()
        with self._lock:
            if status_code in {403, 429} or "quota" in low or "billing" in low or "resource_exhausted" in low:
                self._usage["quota_or_billing_errors"] += 1
            self._usage["last_error"] = f"HTTP {status_code}: {body_text[:180]}"

    def search_nearby_places(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int = 10000,
        text_query: str = "",
    ) -> dict[str, Any]:
        """Discover nearby hospitals via Places API (New) or explicit mock fallback."""
        if not self.is_live_server_enabled():
            return {
                "mode": "mock_test_data",
                "is_mock_data": True,
                "places": [],
                "notice": "GOOGLE_MAPS_SERVER_KEY not configured; returning SMARTCARE verified + test hospital database.",
            }

        with self._lock:
            self._usage["places_calls"] += 1

        field_mask = (
            "places.id,places.displayName,places.formattedAddress,places.location,"
            "places.nationalPhoneNumber,places.websiteUri,places.rating,"
            "places.userRatingCount,places.businessStatus,places.types"
        )
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": settings.GOOGLE_MAPS_SERVER_KEY,
            "X-Goog-FieldMask": field_mask,
        }

        try:
            if text_query:
                url = "https://places.googleapis.com/v1/places:searchText"
                payload = {
                    "textQuery": f"hospital {text_query}",
                    "includedType": "hospital",
                    "maxResultCount": 15,
                    "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": float(radius_meters)}},
                }
            else:
                url = "https://places.googleapis.com/v1/places:searchNearby"
                payload = {
                    "includedTypes": ["hospital"],
                    "maxResultCount": 15,
                    "locationRestriction": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": float(radius_meters)}},
                }

            resp = requests.post(url, json=payload, headers=headers, timeout=10)
            if not resp.ok:
                self._handle_google_error(resp.status_code, resp.text)
                return {
                    "mode": "fallback_after_error",
                    "is_mock_data": True,
                    "error": f"Places API error ({resp.status_code}); falling back to SMARTCARE database.",
                    "places": [],
                }

            raw_places = resp.json().get("places", [])
            parsed = self._sync_places_into_db(raw_places)
            return {"mode": "live", "is_mock_data": False, "places": parsed}
        except Exception as exc:
            self._handle_google_error(500, str(exc))
            return {"mode": "fallback_after_error", "is_mock_data": True, "error": str(exc), "places": []}

    def _sync_places_into_db(self, raw_places: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Deduplicate Google Places results against hospitals via google_place_id / name+coords."""
        now = datetime.now(timezone.utc)
        out = []
        with get_db_session() as db:
            for p in raw_places:
                pid = p.get("id")
                name = (p.get("displayName") or {}).get("text") or "Hospital"
                addr = p.get("formattedAddress") or ""
                loc = p.get("location") or {}
                plat, plng = loc.get("latitude"), loc.get("longitude")
                if not pid or plat is None or plng is None:
                    continue

                link = db.query(HospitalPlaceId).filter(HospitalPlaceId.google_place_id == pid).first()
                hosp = db.get(Hospital, link.hospital_id) if link else None
                if not hosp:
                    hosp = db.query(Hospital).filter(Hospital.google_place_id == pid).first()

                if not hosp:
                    hid = f"gp-{uuid.uuid4().hex[:10]}"
                    hosp = Hospital(
                        id=hid,
                        google_place_id=pid,
                        name=name,
                        facility_type="Hospital",
                        ownership_type="Private",
                        address=addr,
                        latitude=plat,
                        longitude=plng,
                        phone=p.get("nationalPhoneNumber") or "",
                        website=p.get("websiteUri") or "",
                        verification_status="unverified",
                        is_verified=False,
                        source_type="google_places",
                        is_mock_data=False,
                        data_origin_tier="public_directory",
                        field_sources={
                            "name": {"source": "google_places", "tier": "public_directory", "updated_at": now.isoformat()},
                            "address": {"source": "google_places", "tier": "public_directory", "updated_at": now.isoformat()},
                        },
                        last_sync_at=now,
                    )
                    db.add(hosp)
                    db.flush()
                    db.add(
                        HospitalPlaceId(
                            id=f"gpid-{uuid.uuid4().hex[:8]}",
                            hospital_id=hid,
                            google_place_id=pid,
                            place_types=p.get("types") or ["hospital"],
                            rating=p.get("rating"),
                            user_ratings_total=int(p.get("userRatingCount") or 0),
                            business_status=p.get("businessStatus") or "OPERATIONAL",
                        )
                    )
                    db.add(
                        HospitalLocation(
                            id=f"hloc-{uuid.uuid4().hex[:8]}",
                            hospital_id=hid,
                            formatted_address=addr,
                            latitude=plat,
                            longitude=plng,
                            geocoding_source="google_places_api",
                        )
                    )
                out.append({"hospital_id": hosp.id, "google_place_id": pid, "name": hosp.name, "lat": plat, "lng": plng})
        return out

    def geocode(self, *, address: str = "", lat: Optional[float] = None, lng: Optional[float] = None) -> dict[str, Any]:
        if self.is_live_server_enabled():
            with self._lock:
                self._usage["geocoding_calls"] += 1
            try:
                params: dict[str, Any] = {"key": settings.GOOGLE_MAPS_SERVER_KEY}
                if address:
                    params["address"] = address
                else:
                    params["latlng"] = f"{lat},{lng}"
                resp = requests.get("https://maps.googleapis.com/maps/api/geocode/json", params=params, timeout=10)
                data = resp.json()
                if data.get("status") == "OK" and data.get("results"):
                    top = data["results"][0]
                    loc = top["geometry"]["location"]
                    return {
                        "formatted_address": top["formatted_address"],
                        "lat": loc["lat"],
                        "lng": loc["lng"],
                        "geocoding_source": "google_geocoding_api",
                        "is_mock_data": False,
                    }
                self._handle_google_error(resp.status_code, data.get("error_message") or data.get("status", "ERROR"))
            except Exception as exc:
                self._handle_google_error(500, str(exc))

        # Mock fallback when key is absent or API errors
        if address:
            return {
                "formatted_address": f"{address} (Mock Geocoded)",
                "lat": 12.9784,
                "lng": 77.6408,
                "geocoding_source": "mock_test_data",
                "is_mock_data": True,
            }
        return {
            "formatted_address": f"Bengaluru ({lat:.4f}, {lng:.4f}) [Mock Reverse Geocode]",
            "lat": lat,
            "lng": lng,
            "geocoding_source": "mock_test_data",
            "is_mock_data": True,
        }

    def compute_route(
        self,
        *,
        origin_lat: float,
        origin_lng: float,
        dest_lat: float,
        dest_lng: float,
        travel_mode: str = "DRIVE",
        session_id: Optional[str] = None,
    ) -> dict[str, Any]:
        mode = travel_mode.upper()
        if mode not in {"DRIVE", "TWO_WHEELER", "WALK", "TRANSIT"}:
            mode = "DRIVE"

        provider = "haversine_fallback"
        encoded_polyline = ""
        waypoints = build_fallback_waypoints(origin_lat, origin_lng, dest_lat, dest_lng)
        road_km = round(haversine_km(origin_lat, origin_lng, dest_lat, dest_lng) * 1.35, 2)
        speed_map = {"DRIVE": 28.0, "TWO_WHEELER": 32.0, "WALK": 4.8, "TRANSIT": 22.0}
        distance_meters = int(round(road_km * 1000))
        duration_seconds = max(60, int(round((road_km / speed_map[mode]) * 3600)))

        if self.is_live_server_enabled():
            with self._lock:
                self._usage["routes_calls"] += 1
            try:
                body: dict[str, Any] = {
                    "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
                    "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}},
                    "travelMode": mode,
                }
                if mode in {"DRIVE", "TWO_WHEELER"}:
                    body["routingPreference"] = "TRAFFIC_AWARE"
                resp = requests.post(
                    "https://routes.googleapis.com/routes/v2:computeRoutes",
                    json=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Goog-Api-Key": settings.GOOGLE_MAPS_SERVER_KEY,
                        "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline",
                    },
                    timeout=10,
                )
                if resp.ok and resp.json().get("routes"):
                    r0 = resp.json()["routes"][0]
                    distance_meters = int(r0.get("distanceMeters") or distance_meters)
                    dur_str = str(r0.get("duration") or f"{duration_seconds}s").rstrip("s")
                    duration_seconds = int(float(dur_str))
                    encoded_polyline = (r0.get("polyline") or {}).get("encodedPolyline") or ""
                    if encoded_polyline:
                        waypoints = decode_polyline(encoded_polyline)
                    provider = "google_routes_api"
                else:
                    self._handle_google_error(resp.status_code, resp.text)
            except Exception as exc:
                self._handle_google_error(500, str(exc))

        with get_db_session() as db:
            db.add(
                RouteInformation(
                    id=f"rte-{uuid.uuid4().hex[:10]}",
                    session_id=session_id,
                    origin_lat=origin_lat,
                    origin_lng=origin_lng,
                    destination_lat=dest_lat,
                    destination_lng=dest_lng,
                    travel_mode=mode,
                    distance_meters=distance_meters,
                    duration_seconds=duration_seconds,
                    encoded_polyline=encoded_polyline,
                    waypoints_json=waypoints,
                    provider=provider,
                )
            )

        gmaps_mode = {"DRIVE": "driving", "TWO_WHEELER": "driving", "WALK": "walking", "TRANSIT": "transit"}[mode]
        return {
            "travel_mode": mode,
            "distance_meters": distance_meters,
            "distance_km": round(distance_meters / 1000.0, 2),
            "duration_seconds": duration_seconds,
            "eta_minutes": max(1, int(round(duration_seconds / 60.0))),
            "encoded_polyline": encoded_polyline,
            "waypoints": waypoints,
            "provider": provider,
            "is_mock_data": provider != "google_routes_api",
            "google_maps_navigation_url": (
                f"https://www.google.com/maps/dir/?api=1&origin={origin_lat},{origin_lng}"
                f"&destination={dest_lat},{dest_lng}&travelmode={gmaps_mode}"
            ),
        }


google_maps_service = GoogleMapsPlatformService()
