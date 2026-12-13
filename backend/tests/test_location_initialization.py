def _login_super_admin(client):
    res = client.post("/api/auth/login", json={"identifier": "test.superadmin@example.org", "password": "SmartCare@2026"})
    assert res.status_code == 200
    return res.get_json()["access_token"]


def test_location_detection_nearby_for_bengaluru_patna_and_mumbai(client):
    token = _login_super_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Import non-mock hospitals in Patna and Mumbai so 10km radius discovery can be tested in all 3 cities
    records = [
        {
            "name": "Patna Regional Neuro Care",
            "state": "Bihar",
            "district": "Patna",
            "city": "Patna",
            "address": "Boring Road Crossing",
            "pincode": "800001",
            "latitude": 25.6110,
            "longitude": 85.1180,
            "ownership_type": "Private",
            "facility_type": "Hospital",
            "source_record_id": "test-location-patna-001",
            "source_url": "https://data.gov.in/resource/test-location-dataset",
        },
        {
            "name": "Mumbai Civic Trauma Center",
            "state": "Maharashtra",
            "district": "Mumbai City",
            "city": "Mumbai",
            "address": "Dr Annie Besant Rd, Worli",
            "pincode": "400018",
            "latitude": 19.0176,
            "longitude": 72.8162,
            "ownership_type": "Government",
            "facility_type": "Tertiary Care Hospital",
            "source_record_id": "test-location-mumbai-001",
            "source_url": "https://data.gov.in/resource/test-location-dataset",
        },
    ]
    imp = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={"source_name": "ogd_directory", "file_format": "json", "records": records, "dry_run": False},
    )
    assert imp.status_code == 200
    assert imp.get_json()["imported_count"] == 2

    # 1. User in Bengaluru (12.9716, 77.5946) with 10 km initial radius -> finds only Bengaluru hospitals
    blr = client.get("/api/maps/hospitals/nearby?lat=12.9716&lng=77.5946&radius_km=10")
    assert blr.status_code == 200
    blr_names = [h["name"] for h in blr.get_json()["hospitals"]]
    assert any("Bengaluru" in (h.get("city") or "") or "Aranyaka" in h["name"] or "Meghavarna" in h["name"] for h in blr.get_json()["hospitals"])
    assert "Patna Regional Neuro Care" not in blr_names
    assert "Mumbai Civic Trauma Center" not in blr_names

    # 2. User in Patna (25.5941, 85.1376) with 10 km initial radius -> finds Patna hospital within 10km
    patna = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=10")
    assert patna.status_code == 200
    patna_hosps = patna.get_json()["hospitals"]
    assert len(patna_hosps) >= 1
    assert any(h["name"] == "Patna Regional Neuro Care" for h in patna_hosps)
    assert all(h["distance_km"] <= 10.0 for h in patna_hosps)

    # 3. User in Mumbai (19.0760, 72.8777) with 10 km radius -> finds Mumbai hospitals only within 10km
    mumbai = client.get("/api/maps/hospitals/nearby?lat=19.0760&lng=72.8777&radius_km=10")
    assert mumbai.status_code == 200
    mumbai_hosps = mumbai.get_json()["hospitals"]
    assert len(mumbai_hosps) >= 1
    assert any(h["name"] == "Mumbai Civic Trauma Center" for h in mumbai_hosps)
    assert all(h["distance_km"] <= 10.0 for h in mumbai_hosps)
    assert all("Patna" not in h["name"] for h in mumbai_hosps)

    # 4. Manual geocode fallback resolves distinct cities accurately (not hardcoded Bengaluru)
    g_patna = client.post("/api/maps/geocode", json={"address": "Patna"}).get_json()
    assert abs(g_patna["lat"] - 25.5941) < 0.1
    assert g_patna["is_live_gps"] is False

    g_mumbai = client.post("/api/maps/geocode", json={"address": "Mumbai"}).get_json()
    assert abs(g_mumbai["lat"] - 19.0760) < 0.1
    assert g_mumbai["is_live_gps"] is False
