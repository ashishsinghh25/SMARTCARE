import math
import threading
import time
import uuid
from typing import Any, Optional

import requests

from sqlalchemy import or_

from app.config.settings import settings
from app.db.models import Hospital, RouteInformation
from app.db.session import get_db_session
from app.services import integration_health, local_roads

ROUTERS_REST_SECONDS = 600  # how long silent road routers are left alone

INDIA_CITY_CENTROIDS: dict[str, tuple[float, float, str]] = {
    "bengaluru": (12.9716, 77.5946, "Bengaluru, Karnataka"),
    "bangalore": (12.9716, 77.5946, "Bengaluru, Karnataka"),
    "indiranagar": (12.9784, 77.6408, "Indiranagar, Bengaluru"),
    "patna": (25.5941, 85.1376, "Patna, Bihar"),
    "mumbai": (19.0760, 72.8777, "Mumbai, Maharashtra"),
    "delhi": (28.6139, 77.2090, "New Delhi, Delhi"),
    "new delhi": (28.6139, 77.2090, "New Delhi, Delhi"),
    "chennai": (13.0827, 80.2707, "Chennai, Tamil Nadu"),
    "kolkata": (22.5726, 88.3639, "Kolkata, West Bengal"),
    "hyderabad": (17.3850, 78.4867, "Hyderabad, Telangana"),
    "pune": (18.5204, 73.8567, "Pune, Maharashtra"),
    "ahmedabad": (23.0225, 72.5714, "Ahmedabad, Gujarat"),
    "jaipur": (26.9124, 75.7873, "Jaipur, Rajasthan"),
    "lucknow": (26.8467, 80.9462, "Lucknow, Uttar Pradesh"),
    "guwahati": (26.1445, 91.7362, "Guwahati, Assam"),
    "kochi": (9.9312, 76.2673, "Kochi, Kerala"),
    "bhopal": (23.2599, 77.4126, "Bhopal, Madhya Pradesh"),
    "chandigarh": (30.7333, 76.7794, "Chandigarh"),
    "srinagar": (34.0837, 74.7973, "Srinagar, Jammu and Kashmir"),
    "leh": (34.1526, 77.5771, "Leh, Ladakh"),
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a))), 2)


def build_corridor_waypoints(lat1: float, lng1: float, lat2: float, lng2: float, steps: int = 14, curve_sign: float = 1.0) -> list[dict[str, float]]:
    pts = []
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    perp_lat = -dlng * 0.12 * curve_sign
    perp_lng = dlat * 0.12 * curve_sign
    for i in range(steps + 1):
        t = i / steps
        curve = math.sin(t * math.pi)
        pts.append({"lat": round(lat1 + dlat * t + perp_lat * curve, 6), "lng": round(lng1 + dlng * t + perp_lng * curve, 6)})
    return pts


def osm_directions_url(origin_lat: float, origin_lng: float, dest_lat: float, dest_lng: float, travel_mode: str = "DRIVE") -> str:
    engine = {
        "DRIVE": "fossgis_osrm_car",
        "TWO_WHEELER": "fossgis_osrm_car",
        "WALK": "fossgis_osrm_foot",
        "BICYCLE": "fossgis_osrm_bike",
    }.get(travel_mode.upper(), "fossgis_osrm_car")
    return f"https://www.openstreetmap.org/directions?engine={engine}&route={origin_lat}%2C{origin_lng}%3B{dest_lat}%2C{dest_lng}"


class OpenStreetMapService:
    """
    OpenStreetMap-compatible geospatial service:
    - Overpass API for nearby hospital/clinic/diagnostic discovery (rate-limited & cached)
    - Nominatim API for forward/reverse geocoding (with policy User-Agent)
    - Pluggable Routing Provider: OSRM | OpenRouteService | Local Urban Fallback (with alternative routes)
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, Any]] = {}
        self._good_router = ""  # the road router that answered last
        self._routers_rest_until = 0.0
        self._last_nominatim_call = 0.0
        self._usage = {
            "overpass_calls": 0,
            "routing_calls": 0,
            "nominatim_calls": 0,
            "fallback_count": 0,
            "last_error": None,
        }

    def status_summary(self) -> dict[str, Any]:
        with self._lock:
            usage = dict(self._usage)
        ext = settings.OSM_ENABLE_EXTERNAL_APIS
        return {
            "provider": "openstreetmap",
            "tile_provider": "OpenStreetMap",
            "routing_provider": settings.OSM_ROUTING_PROVIDER if ext else f"{settings.OSM_ROUTING_PROVIDER} (offline_fallback)",
            "external_apis_enabled": ext,
            "apis": {
                "overpass_api": "live" if ext else "cached_local_db",
                "routing_service": settings.OSM_ROUTING_PROVIDER if ext else "straight_line_estimate (approximate)",
                "nominatim_geocoder": "live" if ext else "local_fallback",
            },
            "usage": usage,
            "policy_notice": "Uses OpenStreetMap, Overpass, Nominatim & OSRM/ORS subject to fair-use rate limits. No Google Maps API key required.",
        }

    def search_overpass_facilities(self, *, lat: float, lng: float, radius_meters: int = 10000) -> dict[str, Any]:
        """Discover nearby healthcare facilities via Overpass API (nodes, ways, relations) with endpoint fallbacks and TTL cache."""
        radius_m = int(max(500, min(50000, radius_meters)))
        cache_key = f"overpass:{round(lat, 3)}:{round(lng, 3)}:{radius_m}"
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached and now < cached[0]:
                return cached[1]

        if not settings.OSM_ENABLE_EXTERNAL_APIS:
            return {
                "mode": "local_verified_db",
                "facilities": [],
                "error": None,
                "notice": "External Overpass queries disabled (set OSM_ENABLE_EXTERNAL_APIS=true to query live Overpass API).",
            }

        # Support nodes, ways, and relations across all requested amenity & healthcare tags
        query = (
            f"[out:json][timeout:12];"
            f"("
            f'nwr["amenity"~"^(hospital|clinic|doctors|dentist)$"](around:{radius_m},{lat},{lng});'
            f'nwr["healthcare"~"^(hospital|clinic|centre|doctor)$"](around:{radius_m},{lat},{lng});'
            f");"
            f"out center 120;"
        )

        endpoints = [settings.OSM_OVERPASS_URL, *settings.OSM_OVERPASS_FALLBACK_URLS]
        last_error = None

        for idx, endpoint in enumerate(endpoints):
            try:
                with self._lock:
                    self._usage["overpass_calls"] += 1
                resp = requests.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": settings.OSM_USER_AGENT},
                    timeout=10,
                )
                if resp.status_code == 429:
                    last_error = f"Rate limited (429) by {endpoint}"
                    integration_health.record("map_search", False, "The live map search is busy (429)")
                    continue
                resp.raise_for_status()
                payload = resp.json()
                elements = payload.get("elements") or []
                # A server that ran out of time answers "200 OK" with an empty list and a remark.
                # That is a failed search, not a place without hospitals.
                remark = str(payload.get("remark") or "")
                if not elements and "error" in remark.lower():
                    last_error = f"{endpoint}: {'the query timed out' if 'timed out' in remark.lower() else 'the map server reported an error'}"
                    integration_health.record("map_search", False, "The live map search ran out of time")
                    with self._lock:
                        self._usage["last_error"] = f"Overpass error ({last_error})"
                    continue
                integration_health.record("map_search", True, "The live OpenStreetMap place search answered")
                parsed = []
                seen_osm_ids = set()

                for el in elements:
                    osm_key = f"{el.get('type', 'node')}/{el.get('id')}"
                    if osm_key in seen_osm_ids:
                        continue
                    seen_osm_ids.add(osm_key)

                    tags = el.get("tags") or {}
                    amenity = (tags.get("amenity") or tags.get("healthcare") or "hospital").strip()
                    name = (tags.get("name") or tags.get("name:en") or "").strip()
                    if not name:
                        continue

                    center_obj = el.get("center") or {}
                    raw_lat = el.get("lat") if el.get("lat") is not None else center_obj.get("lat")
                    raw_lng = (
                        el.get("lng")
                        if el.get("lng") is not None
                        else (el.get("lon") if el.get("lon") is not None else center_obj.get("lon"))
                    )
                    try:
                        clat = float(raw_lat)
                        clng = float(raw_lng)
                    except (TypeError, ValueError):
                        continue
                    if not (-90.0 <= clat <= 90.0 and -180.0 <= clng <= 180.0) or (clat == 0.0 and clng == 0.0):
                        continue
                    if math.isnan(clat) or math.isnan(clng):
                        continue

                    dist_km = haversine_km(lat, lng, clat, clng)
                    if dist_km > (radius_m / 1000.0) + 1.5:
                        continue

                    # The map tag says that emergencies are taken, not that the place is open round the clock.
                    is_emg = tags.get("emergency") == "yes"
                    if amenity == "dentist":
                        cat = "dental"
                    elif amenity in {"clinic", "doctors", "doctor", "centre"}:
                        cat = "clinic"
                    elif amenity == "laboratory":
                        cat = "diagnostic"
                    else:
                        cat = "hospital"

                    addr_parts = [
                        tags.get("addr:full"),
                        tags.get("addr:housenumber"),
                        tags.get("addr:street"),
                        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
                        tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:district"),
                        tags.get("addr:state"),
                        tags.get("addr:postcode"),
                    ]
                    addr = ", ".join(dict.fromkeys([str(p).strip() for p in addr_parts if p and str(p).strip()]))

                    phone = (tags.get("phone") or tags.get("contact:phone") or tags.get("mobile") or "").strip()
                    website = (tags.get("website") or tags.get("contact:website") or "").strip()

                    parsed.append(
                        {
                            "id": f"osm-{el.get('type', 'n')}-{el.get('id')}",
                            "osm_id": osm_key,
                            "osm_element_type": el.get("type", "node"),
                            "name": name,
                            "facility_category": cat,
                            "facility_type": amenity.replace("_", " ").title(),
                            "address": addr or "Address unavailable in OpenStreetMap",
                            "city": tags.get("addr:city") or tags.get("addr:town") or "",
                            "state": tags.get("addr:state") or "",
                            "pincode": tags.get("addr:postcode") or "",
                            "latitude": clat,
                            "longitude": clng,
                            "phone": phone,
                            "website": website,
                            "category": cat,
                            "is_government": tags.get("operator:type") in {"government", "public"},
                            "emergency_24x7": None,
                            "emergency_status": "department" if is_emg else None,
                            "emergency_status_label": "Emergency department marked on OpenStreetMap (hours not stated)" if is_emg else "Emergency service not stated",
                            "specialties": [s.strip() for s in (tags.get("healthcare:speciality") or "").split(";") if s.strip()],
                            "verified_specialties": [],
                            "is_verified": False,
                            "is_mock_data": False,
                            "verification_status": "osm_public_unverified",
                            "source_type": "openstreetmap",
                            "source_label": "OpenStreetMap",
                            "distance_km": dist_km,
                            "road_distance_km": round(dist_km * 1.35, 2),
                            "eta_minutes": max(2, int(round((dist_km * 1.35 / 28.0) * 60))),
                            "trauma_level": "Not Specified",
                        }
                    )

                mode = "overpass_live" if idx == 0 else "overpass_fallback_mirror"
                result = {"mode": mode, "facilities": parsed, "error": None, "endpoint": endpoint}
                with self._lock:
                    self._cache[cache_key] = (now + 300, result)
                return result
            except Exception as exc:
                # The text of a request error can contain the searched place: keep the kind of error only.
                last_error = type(exc).__name__
                integration_health.record("map_search", False, f"The last search failed: {integration_health.reason(exc)}")
                with self._lock:
                    self._usage["fallback_count"] += 1
                    self._usage["last_error"] = f"Overpass error ({type(exc).__name__})"

        return {
            "mode": "overpass_unavailable",
            "facilities": [],
            "error": last_error or "All Overpass API endpoints failed or timed out.",
        }

    def geocode(self, *, address: str = "", lat: Optional[float] = None, lng: Optional[float] = None) -> dict[str, Any]:
        if settings.OSM_ENABLE_EXTERNAL_APIS:
            try:
                with self._lock:
                    wait = 1.05 - (time.monotonic() - self._last_nominatim_call)
                    if wait > 0:
                        time.sleep(wait)
                    self._last_nominatim_call = time.monotonic()
                    self._usage["nominatim_calls"] += 1

                headers = {"User-Agent": settings.OSM_USER_AGENT}
                if address:
                    resp = requests.get(
                        f"{settings.OSM_NOMINATIM_URL.rstrip('/')}/search",
                        params={"q": address, "format": "json", "limit": 1, "countrycodes": "in"},
                        headers=headers,
                        timeout=8,
                    )
                    resp.raise_for_status()
                    items = resp.json()
                    integration_health.record("maps", True, "The OpenStreetMap address search answered")
                    if items:
                        return {
                            "formatted_address": items[0].get("display_name", address),
                            "lat": float(items[0]["lat"]),
                            "lng": float(items[0]["lon"]),
                            "geocoding_source": "osm_nominatim",
                            "is_mock_data": False,
                        }
                elif lat is not None and lng is not None:
                    resp = requests.get(
                        f"{settings.OSM_NOMINATIM_URL.rstrip('/')}/reverse",
                        params={"lat": lat, "lon": lng, "format": "json"},
                        headers=headers,
                        timeout=8,
                    )
                    resp.raise_for_status()
                    item = resp.json()
                    if item.get("display_name"):
                        return {
                            "formatted_address": item["display_name"],
                            "lat": float(lat),
                            "lng": float(lng),
                            "geocoding_source": "osm_nominatim",
                            "is_mock_data": False,
                        }
            except Exception as exc:
                with self._lock:
                    self._usage["last_error"] = f"Nominatim error: {type(exc).__name__}"
                integration_health.record("maps", False, f"The last search failed: {integration_health.reason(exc)}")

        if address:
            q_lower = address.strip().lower()
            for key, (clat, clng, label) in INDIA_CITY_CENTROIDS.items():
                if key in q_lower:
                    return {
                        "formatted_address": label,
                        "lat": clat,
                        "lng": clng,
                        "geocoding_source": "india_city_reference",
                        "is_live_gps": False,
                        "is_mock_data": False,
                        "found": True,
                    }
            # Try resolving matching city/district/PIN from local SMARTCARE hospital coordinates
            with get_db_session() as db:
                match = (
                    db.query(Hospital)
                    .filter(
                        Hospital.latitude.is_not(None),
                        Hospital.longitude.is_not(None),
                        or_(
                            Hospital.pincode == address.strip(),
                            Hospital.city.ilike(f"%{address.strip()}%"),
                            Hospital.district.ilike(f"%{address.strip()}%"),
                            Hospital.state.ilike(f"%{address.strip()}%"),
                        ),
                    )
                    .first()
                )
                if match:
                    return {
                        "formatted_address": f"{match.city}, {match.state}".strip(", "),
                        "lat": float(match.latitude),
                        "lng": float(match.longitude),
                        "geocoding_source": "smartcare_location_db",
                        "is_live_gps": False,
                        "is_mock_data": False,
                        "found": True,
                    }
            return {
                "formatted_address": address,
                "lat": None,
                "lng": None,
                "geocoding_source": "unresolved_offline",
                "is_live_gps": False,
                "is_mock_data": False,
                "found": False,
            }
        return {
            "formatted_address": f"Coordinates ({lat:.4f}, {lng:.4f})",
            "lat": lat,
            "lng": lng,
            "geocoding_source": "local_fallback",
            "is_mock_data": True,
        }

    def ask_osrm(self, question: str, profile: str = "driving", params: Optional[dict[str, str]] = None, timeout: float = 5) -> dict[str, Any]:
        """One question to a road router. The routers are asked in turn until one answers; that one is asked first next time."""
        if time.monotonic() < self._routers_rest_until:
            raise requests.ConnectionError("the road routers did not answer a moment ago")
        routers = [settings.OSRM_BASE_URL, *settings.OSRM_FALLBACK_URLS]
        routers.sort(key=lambda url: url != self._good_router)
        problem: Exception = ValueError("no road router is set up")
        for url in routers:
            base = url.replace("{vehicle}", {"foot": "foot", "bike": "bike"}.get(profile, "car")).rstrip("/")
            try:
                resp = requests.get(
                    f"{base}/{question.replace('{profile}', profile)}",
                    params=params,
                    headers={"User-Agent": settings.OSM_USER_AGENT},
                    timeout=(min(3.05, timeout), timeout),
                )
                resp.raise_for_status()
                answer = resp.json()
            except (requests.RequestException, ValueError) as exc:
                problem = exc
                continue
            self._good_router = url
            return answer
        if isinstance(problem, (requests.ConnectionError, requests.Timeout)):
            # Nobody waits for silent servers again and again.
            self._routers_rest_until = time.monotonic() + ROUTERS_REST_SECONDS
        raise problem

    def travel_table(self, origins: list[tuple[float, float]], destination: tuple[float, float]) -> Optional[list[Optional[dict[str, float]]]]:
        """Driving time and road distance from many places to one, with a single question to the router.

        Without an answer the stored roads are used. None outside of them; None inside the list for a place without a road."""
        if not origins:
            return None
        if not settings.OSM_ENABLE_EXTERNAL_APIS or settings.OSM_ROUTING_PROVIDER != "osrm":
            return local_roads.times(origins, destination)
        points = ";".join(f"{lng:.5f},{lat:.5f}" for lat, lng in [*origins, destination])
        try:
            with self._lock:
                self._usage["routing_calls"] += 1
            data = self.ask_osrm(f"table/v1/{{profile}}/{points}", params={"destinations": str(len(origins)), "annotations": "duration,distance"})
            rows = [(data["durations"][i][0], data["distances"][i][0]) for i in range(len(origins))]
            integration_health.record("routing", True, "The OSRM road router answered")
            return [{"seconds": float(s), "metres": float(m)} if s is not None and m is not None else None for s, m in rows]
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
            with self._lock:
                self._usage["fallback_count"] += 1
                self._usage["last_error"] = f"OSRM error: {type(exc).__name__}"
            integration_health.record("routing", False, f"The last route failed: {integration_health.reason(exc)}")
            return local_roads.times(origins, destination)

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
        if mode not in {"DRIVE", "TWO_WHEELER", "WALK", "BICYCLE"}:
            mode = "DRIVE"

        cache_key = f"route:{mode}:{round(origin_lat, 4)}:{round(origin_lng, 4)}:{round(dest_lat, 4)}:{round(dest_lng, 4)}"
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached and now < cached[0]:
                return cached[1]

        # Without a road router the answer is a straight line, clearly labelled APPROXIMATE. (It used to
        # draw an invented curved "urban corridor" plus a made-up alternative, which looked like roads.)
        provider = "straight_line_estimate"
        primary_waypoints = [
            {"lat": round(origin_lat, 6), "lng": round(origin_lng, 6)},
            {"lat": round(dest_lat, 6), "lng": round(dest_lng, 6)},
        ]

        road_km = round(haversine_km(origin_lat, origin_lng, dest_lat, dest_lng) * 1.35, 2)
        speed_map = {"DRIVE": 28.0, "TWO_WHEELER": 32.0, "WALK": 4.8, "BICYCLE": 14.0}
        distance_meters = int(round(road_km * 1000))
        duration_seconds = max(60, int(round((road_km / speed_map[mode]) * 3600)))
        alternatives: list[dict[str, Any]] = []

        if settings.OSM_ENABLE_EXTERNAL_APIS and settings.OSM_ROUTING_PROVIDER == "osrm":
            profile = {"DRIVE": "driving", "TWO_WHEELER": "driving", "WALK": "foot", "BICYCLE": "bike"}[mode]
            try:
                with self._lock:
                    self._usage["routing_calls"] += 1
                question = f"route/v1/{{profile}}/{origin_lng},{origin_lat};{dest_lng},{dest_lat}"
                answer = self.ask_osrm(question, profile, {"overview": "full", "geometries": "geojson", "alternatives": "true"}, timeout=6)
                routes = answer.get("routes") or []
                if routes:
                    r0 = routes[0]
                    distance_meters = int(round(r0.get("distance") or distance_meters))
                    duration_seconds = int(round(r0.get("duration") or duration_seconds))
                    coords = (r0.get("geometry") or {}).get("coordinates") or []
                    if coords:
                        primary_waypoints = [{"lat": round(c[1], 6), "lng": round(c[0], 6)} for c in coords]
                    alternatives = []
                    for idx, alt in enumerate(routes[1:3], start=1):
                        acoords = (alt.get("geometry") or {}).get("coordinates") or []
                        alternatives.append(
                            {
                                "distance_km": round((alt.get("distance") or 0) / 1000.0, 2),
                                "eta_minutes": max(1, int(round((alt.get("duration") or 60) / 60.0))),
                                "waypoints": [{"lat": round(c[1], 6), "lng": round(c[0], 6)} for c in acoords],
                                "label": f"Alternative Route {idx}",
                            }
                        )
                    provider = "osrm"
                    integration_health.record("routing", True, "The OSRM road router answered")
            except Exception as exc:
                with self._lock:
                    self._usage["fallback_count"] += 1
                    self._usage["last_error"] = f"OSRM error: {type(exc).__name__}"
                integration_health.record("routing", False, f"The last route failed: {integration_health.reason(exc)}")

        elif settings.OSM_ENABLE_EXTERNAL_APIS and settings.OSM_ROUTING_PROVIDER == "openrouteservice" and settings.ORS_API_KEY:
            profile = {"DRIVE": "driving-car", "TWO_WHEELER": "driving-car", "WALK": "foot-walking", "BICYCLE": "cycling-regular"}[mode]
            try:
                with self._lock:
                    self._usage["routing_calls"] += 1
                url = f"https://api.openrouteservice.org/v2/directions/{profile}/geojson"
                resp = requests.post(
                    url,
                    json={"coordinates": [[origin_lng, origin_lat], [dest_lng, dest_lat]]},
                    headers={"Authorization": settings.ORS_API_KEY, "Content-Type": "application/json"},
                    timeout=8,
                )
                resp.raise_for_status()
                feats = resp.json().get("features") or []
                if feats:
                    props = feats[0].get("properties", {}).get("summary", {})
                    distance_meters = int(round(props.get("distance") or distance_meters))
                    duration_seconds = int(round(props.get("duration") or duration_seconds))
                    coords = feats[0].get("geometry", {}).get("coordinates") or []
                    if coords:
                        primary_waypoints = [{"lat": round(c[1], 6), "lng": round(c[0], 6)} for c in coords]
                    provider = "openrouteservice"
                    integration_health.record("routing", True, "OpenRouteService answered")
            except Exception as exc:
                with self._lock:
                    self._usage["fallback_count"] += 1
                    self._usage["last_error"] = f"ORS error: {type(exc).__name__}"
                integration_health.record("routing", False, f"The last route failed: {integration_health.reason(exc)}")

        if provider == "straight_line_estimate" and mode in {"DRIVE", "TWO_WHEELER"}:
            stored = local_roads.route((origin_lat, origin_lng), (dest_lat, dest_lng))
            if stored:
                provider = "local_roads"
                distance_meters, duration_seconds = int(round(stored["metres"])), max(1, int(round(stored["seconds"])))
                primary_waypoints = [{"lat": lat, "lng": lng} for lat, lng in stored["points"]]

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
                    encoded_polyline="",
                    waypoints_json=primary_waypoints,
                    provider=provider,
                )
            )

        out = {
            "travel_mode": mode,
            "distance_meters": distance_meters,
            "distance_km": round(distance_meters / 1000.0, 2),
            "duration_seconds": duration_seconds,
            "eta_minutes": max(1, int(round(duration_seconds / 60.0))),
            "waypoints": primary_waypoints,
            "alternative_routes": alternatives,
            "provider": provider,
            "is_fallback": provider == "straight_line_estimate",
            "is_approximate": provider == "straight_line_estimate",
            "approximation_label": (
                "APPROXIMATE: straight line, not a road route. Distance = straight line x 1.35 and the ETA "
                "assumes an average city speed. Use the directions link for real navigation."
                if provider == "straight_line_estimate"
                else None
            ),
            "osm_directions_url": osm_directions_url(origin_lat, origin_lng, dest_lat, dest_lng, mode),
        }
        with self._lock:
            self._cache[cache_key] = (now + 120, out)
        return out


osm_service = OpenStreetMapService()
