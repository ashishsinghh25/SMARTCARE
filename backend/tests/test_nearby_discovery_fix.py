from unittest.mock import patch

from app.config.settings import settings
from app.services.osm_service import osm_service


def _clear_osm_cache():
    with osm_service._lock:
        osm_service._cache.clear()


def _login_super_admin(client):
    res = client.post("/api/auth/login", json={"identifier": "test.superadmin@example.org", "password": "SmartCare@2026"})
    assert res.status_code == 200
    return res.get_json()["access_token"]


class _FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def test_overpass_nodes_ways_relations_dedup_radius_and_fallback(client, monkeypatch):
    monkeypatch.setattr(settings, "OSM_ENABLE_EXTERNAL_APIS", True)
    _clear_osm_cache()

    token = _login_super_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Seed verified real DB hospital in Patna so we can test dedup + source merging
    imp = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={
            "source_name": "hospital_submitted",
            "file_format": "json",
            "records": [
                {
                    "name": "Ruban Memorial Hospital",
                    "state": "Bihar",
                    "district": "Patna",
                    "city": "Patna",
                    "address": "Patliputra Colony, Patna",
                    "pincode": "800013",
                    "latitude": 25.6258,
                    "longitude": 85.1112,
                    "ownership_type": "Private",
                    "source_record_id": "test-nearby-patna-001",
                    "source_url": "https://hospital.example/directory/test-nearby-patna-001",
                }
            ],
            "dry_run": False,
        },
    )
    assert imp.status_code == 200
    ruban_id = client.get("/api/hospitals?state=Bihar&q=Ruban&include_mock=false").get_json()["hospitals"][0]["id"]
    ver = client.patch(
        f"/api/admin/hospitals/{ruban_id}/verify",
        headers=headers,
        json={
            "nationwide_status": "Hospital verified",
            "reviewer_notes": "Confirmed SMARTCARE facility",
            "evidence_reference": "https://hospital.example/facilities/ruban-patna",
        },
    )
    assert ver.status_code == 200

    # Mock Overpass returning: node (clinic), way (relation center), duplicate Ruban Memorial way, invalid coord node, and distant 35km node
    mock_elements = [
        {
            "type": "node",
            "id": 1001,
            "lat": 25.5960,
            "lon": 85.1380,
            "tags": {"amenity": "clinic", "name": "Patna Central Family Clinic", "phone": "+91-612-2221111", "addr:street": "Frazer Road", "addr:city": "Patna"},
        },
        {
            "type": "way",
            "id": 2002,
            "center": {"lat": 25.6260, "lon": 85.1114},
            "tags": {"amenity": "hospital", "name": "Ruban Memorial Hospital", "emergency": "yes"},
        },
        {
            "type": "relation",
            "id": 3003,
            "center": {"lat": 25.6102, "lon": 85.1415},
            "tags": {"healthcare": "hospital", "name": "PMCH Patna Campus Relation", "emergency": "yes"},
        },
        {
            "type": "node",
            "id": 4004,
            "lat": 999.0,  # invalid coordinate -> must be rejected
            "lon": 85.14,
            "tags": {"amenity": "dentist", "name": "Invalid Coords Dentist"},
        },
        {
            "type": "node",
            "id": 5005,
            "lat": 25.8600,  # ~30 km north of Patna center
            "lon": 85.1400,
            "tags": {"healthcare": "centre", "name": "Hajipur Regional Centre"},
        },
    ]

    with patch("app.services.osm_service.requests.post") as mock_post:
        mock_post.return_value = _FakeResponse(200, {"elements": mock_elements})

        # 1. Radius 2 km in Patna: finds clinic + PMCH campus relation within 2km, excludes 4km Ruban and 30km Hajipur
        r2 = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=2&include_mock=false")
        assert r2.status_code == 200
        b2 = r2.get_json()
        names2 = [h["name"] for h in b2["hospitals"]]
        assert "Patna Central Family Clinic" in names2
        assert "PMCH Patna Campus Relation" in names2
        assert "Invalid Coords Dentist" not in names2
        assert "Hajipur Regional Centre" not in names2

        # 2. Radius 10 km in Patna: Ruban Memorial Hospital deduplicated & merged WITHOUT losing SMARTCARE Registered label
        r10 = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false")
        assert r10.status_code == 200
        b10 = r10.get_json()
        rubans = [h for h in b10["hospitals"] if h["name"] == "Ruban Memorial Hospital"]
        assert len(rubans) == 1
        assert rubans[0]["source_label"] == "SMARTCARE Registered"
        assert "OpenStreetMap" in rubans[0]["sources_merged"]
        assert rubans[0]["source_label"] != "ABDM HFR Registered"
        # Way & relation center facilities retain OpenStreetMap label
        pmch = next(h for h in b10["hospitals"] if h["name"] == "PMCH Patna Campus Relation")
        assert pmch["source_label"] == "OpenStreetMap"
        assert pmch["osm_element_type"] == "relation"
        # The map tag says "takes emergencies", never "open 24 hours"
        assert pmch["emergency_24x7"] is None and pmch["emergency_status"] == "department"
        # Category filters also work for live map results
        base = "/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false&facility_category="
        found = {c: [h["name"] for h in client.get(base + c).get_json()["hospitals"]] for c in ("hospital", "clinic", "emergency", "dental")}
        assert "PMCH Patna Campus Relation" in found["hospital"] and "PMCH Patna Campus Relation" in found["emergency"]
        assert "Patna Central Family Clinic" in found["clinic"] and "Patna Central Family Clinic" not in found["hospital"]
        assert found["dental"] == []

        # 3. Radius 50 km includes the 30 km Hajipur Regional Centre
        r50 = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=50&include_mock=false")
        assert r50.status_code == 200
        assert any(h["name"] == "Hajipur Regional Centre" for h in r50.get_json()["hospitals"])

    # 4. Overpass unavailable -> tries fallback endpoints, then returns service_degraded=True on empty area (e.g. Thar desert) without crashing
    _clear_osm_cache()
    with patch("app.services.osm_service.requests.post", side_effect=RuntimeError("Overpass 504 Timeout")):
        fail_res = client.get("/api/maps/hospitals/nearby?lat=26.9157&lng=70.9083&radius_km=10&include_mock=false")
        assert fail_res.status_code == 200
        fd = fail_res.get_json()
        assert fd["overpass_status"] == "overpass_unavailable"
        assert fd["service_degraded"] is True
        assert fd["hospitals"] == []

    # 4b. A server that timed out answers 200 with an empty list and a remark: the next server is tried, and it is never read as "no hospitals"
    _clear_osm_cache()
    timed_out = _FakeResponse(200, {"elements": [], "remark": "runtime error: Query timed out in \"query\" at line 1 after 13 seconds."})
    with patch("app.services.osm_service.requests.post", side_effect=[timed_out, _FakeResponse(200, {"elements": mock_elements})]):
        second = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false").get_json()
        assert second["overpass_status"] == "overpass_fallback_mirror" and len(second["hospitals"]) >= 2
    _clear_osm_cache()
    with patch("app.services.osm_service.requests.post", return_value=timed_out):
        td = client.get("/api/maps/hospitals/nearby?lat=26.9157&lng=70.9083&radius_km=10&include_mock=false").get_json()
        assert td["overpass_status"] == "overpass_unavailable" and td["service_degraded"] is True

    # 5. Missing lat/lng rejected (no hardcoded Bengaluru default)
    missing = client.get("/api/maps/hospitals/nearby")
    assert missing.status_code == 422


def test_overpass_rate_limit_fallback_and_empty_area_bengaluru_mumbai(client, monkeypatch):
    monkeypatch.setattr(settings, "OSM_ENABLE_EXTERNAL_APIS", True)
    _clear_osm_cache()

    # First server 429 rate-limit -> fallback mirror returns 200
    with patch("app.services.osm_service.requests.post") as mock_post:
        mock_post.side_effect = [
            _FakeResponse(429, {}),
            _FakeResponse(
                200,
                {
                    "elements": [
                        {
                            "type": "node",
                            "id": 9001,
                            "lat": 19.0765,
                            "lon": 72.8780,
                            "tags": {"amenity": "dentist", "name": "Mumbai Smile Dental Clinic"},
                        }
                    ]
                },
            ),
        ]
        mum = client.get("/api/maps/hospitals/nearby?lat=19.0760&lng=72.8777&radius_km=10&include_mock=false")
        assert mum.status_code == 200
        md = mum.get_json()
        assert md["overpass_status"] == "overpass_fallback_mirror"
        assert any(h["name"] == "Mumbai Smile Dental Clinic" for h in md["hospitals"])

    # Empty Overpass response in remote coordinates -> service_degraded=False, hospitals=[]
    _clear_osm_cache()
    with patch("app.services.osm_service.requests.post") as mock_post:
        mock_post.return_value = _FakeResponse(200, {"elements": []})
        blr_empty = client.get("/api/maps/hospitals/nearby?lat=11.1234&lng=74.5678&radius_km=10&include_mock=false")
        assert blr_empty.status_code == 200
        eb = blr_empty.get_json()
        assert eb["service_degraded"] is False
        assert eb["hospitals"] == []
