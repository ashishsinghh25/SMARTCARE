def _auth(client, email):
    res = client.post("/api/auth/login", json={"identifier": email, "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_osm_nearby_filters_geocode_and_alternative_routes(client):
    # 1. Status reflects OpenStreetMap provider (no Google Maps key needed)
    st = client.get("/api/maps/status")
    assert st.status_code == 200
    assert st.get_json()["provider"] == "openstreetmap"

    # 2. Invalid coordinates return 422
    bad = client.get("/api/maps/hospitals/nearby?lat=999&lng=77.6")
    assert bad.status_code == 422

    # 3. Nearby search + facility_category filter
    near = client.get("/api/maps/hospitals/nearby?lat=12.9784&lng=77.6408&radius_km=25&facility_category=emergency")
    assert near.status_code == 200
    body = near.get_json()
    assert body["map_provider"] == "openstreetmap"
    hosps = body["hospitals"]
    assert len(hosps) >= 3
    assert "openstreetmap.org/directions" in hosps[0]["navigation_url"]

    # 4. Hospital detail retrieval
    det = client.get(f"/api/maps/hospitals/{hosps[0]['id']}")
    assert det.status_code == 200
    assert det.get_json()["hospital"]["name"] == hosps[0]["name"]

    # 5. Nominatim / fallback geocoding + OSRM/fallback routing with alternative routes
    geo = client.post("/api/maps/geocode", json={"address": "Indiranagar, Bengaluru"})
    assert geo.status_code == 200
    assert "lat" in geo.get_json()

    rte = client.post(
        "/api/maps/route",
        json={"origin_lat": 12.9784, "origin_lng": 77.6408, "dest_lat": 12.9611, "dest_lng": 77.6387, "travel_mode": "DRIVE"},
    )
    assert rte.status_code == 200
    route_data = rte.get_json()["route"]
    assert route_data["distance_km"] > 0
    assert route_data["eta_minutes"] >= 1
    assert len(route_data["waypoints"]) >= 2
    if route_data["provider"] == "straight_line_estimate":
        # Offline: an honest straight line labelled APPROXIMATE, never an invented road or alternative.
        assert route_data["is_approximate"] is True and "APPROXIMATE" in route_data["approximation_label"]
        assert len(route_data["waypoints"]) == 2 and route_data["alternative_routes"] == []
    assert "openstreetmap.org/directions" in route_data["osm_directions_url"]


def test_osm_emergency_finder_privacy_and_gps_validation(client):
    p_hdr = _auth(client, "demo.patient@example.org")
    s_hdr = _auth(client, "demo.driver@example.org")

    # 1. Emergency Hospital Finder
    ef = client.post("/api/maps/emergency-finder", json={"emergency_type": "cardiac", "lat": 12.9784, "lng": 77.6408})
    assert ef.status_code == 200
    ef_body = ef.get_json()
    assert len(ef_body["hospitals"]) >= 1
    assert "openstreetmap.org/directions" in ef_body["hospitals"][0]["navigation_url"]
    assert all(
        not hospital["is_verified"]
        and hospital["record_classification"] == "SIMULATED"
        for hospital in ef_body["hospitals"]
        if hospital["is_mock_data"]
    )
    assert "does not guarantee" in ef_body["disclaimer"]

    # 2. SOS + Public tracking privacy: patient_lat/patient_lng must NOT be exposed publicly
    sos = client.post("/api/emergency/request", headers=p_hdr, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"})
    assert sos.status_code == 201
    trip = sos.get_json()["trip"]

    # The trip ID alone opens nothing; the owner creates a signed share link (Stage 6).
    assert client.get(f"/api/emergency/track/{trip['id']}").status_code == 404
    assert client.post(f"/api/emergency/trip/{trip['id']}/share", headers=s_hdr).status_code == 403
    share = client.post(f"/api/emergency/trip/{trip['id']}/share", headers=p_hdr)
    assert share.status_code == 200
    assert client.get(f"/api/emergency/track/{trip['id']}?share=tampered{share.get_json()['token']}").status_code == 404
    pub = client.get(f"/api/emergency/track/{trip['id']}?share={share.get_json()['token']}")
    assert pub.status_code == 200
    pub_trip = pub.get_json()["trip"]
    assert pub_trip["patient_location_protected"] is True
    assert "patient_lat" not in pub_trip
    assert "patient_lng" not in pub_trip
    assert pub_trip["connectivity_status"] in {"LIVE", "SIGNAL_DELAYED", "CONNECTION_LOST"}

    # Authenticated owner gets full details + connectivity status
    priv = client.get(f"/api/emergency/trip/{trip['id']}", headers=p_hdr)
    assert priv.status_code == 200
    assert priv.get_json()["trip"]["patient_lat"] == 12.9784

    # 3. GPS coordinate validation rejects out-of-range coordinates
    bad_gps = client.post(
        "/api/maps/ambulance/location",
        headers=s_hdr,
        json={"ambulance_id": trip["ambulance_id"], "lat": 195.0, "lng": 77.64, "gps_source": "real_android_gps"},
    )
    assert bad_gps.status_code == 422

    # Complete trip to release ambulance & restore clean state
    client.patch(f"/api/trip/{trip['id']}/status", headers=s_hdr, json={"status": "completed"})
