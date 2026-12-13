from conftest import day
def _auth(client, identifier):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_complete_hospital_registration_discovery_and_profile_details(client):
    h_hdr = _auth(client, "demo.hospital@example.org")
    a_hdr = _auth(client, "test.superadmin@example.org")
    p_hdr = _auth(client, "demo.patient@example.org")

    # 1. Register a real hospital via HFR portal endpoint
    reg = client.post(
        "/api/hfr/hospitals/register",
        headers=h_hdr,
        json={
            "name": "Apex Multispecialty Center Patna",
            "facility_type": "Multi-Specialty Hospital",
            "ownership_type": "Private",
            "address": "Kankarbagh Main Road",
            "state": "Bihar",
            "district": "Patna",
            "city": "Patna",
            "pincode": "800020",
            "latitude": 25.5990,
            "longitude": 85.1550,
            "phone": "+91-612-2345678",
            "email": "care@apexpatna.in",
            "website": "https://apexpatna.example.in",
            "specialties": ["Cardiology", "Emergency Medicine"],
            "emergency_24x7": True,
            "trauma_level": "Level-1",
            "icu_beds_total": 16,
            "icu_beds_available": 6,
            "blood_bank_available": True,
        },
    )
    assert reg.status_code == 201
    hosp_id = reg.get_json()["hospital_id"]
    assert reg.get_json()["verification_status"] == "pending_review"

    # Hospital Admin adds department, verified treatment & doctor
    upd = client.put(
        f"/api/hfr/hospitals/{hosp_id}",
        headers=h_hdr,
        json={
            "add_department": {"name": "Cardiac Emergency", "head_doctor_name": "Dr. Amitabh Sinha", "is_24x7": True},
            "add_treatment": {"treatment_name": "Primary Angioplasty", "procedure_summary": "Emergency PCI"},
            "add_doctor": {"full_name": "Dr. Amitabh Sinha", "medical_registration_number": "BMC-44112", "qualification": "MD, DM", "specialty": "Cardiology", "consultation_fee_inr": 0},
        },
    )
    assert upd.status_code == 200

    # Admin verifies the hospital
    ver = client.patch(
        f"/api/admin/hospitals/{hosp_id}/verify",
        headers=a_hdr,
        json={
            "nationwide_status": "Hospital verified",
            "evidence_reference": "https://apexpatna.example.in/official-profile",
        },
    )
    assert ver.status_code == 200

    # 2 & 3. Search by state & current location returns registered hospital cleanly
    st_search = client.get("/api/hospitals?state=Bihar&q=Apex&include_mock=false")
    assert st_search.status_code == 200
    assert any(h["id"] == hosp_id for h in st_search.get_json()["hospitals"])

    loc_search = client.get("/api/maps/hospitals/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false")
    assert loc_search.status_code == 200
    assert any(h["id"] == hosp_id for h in loc_search.get_json()["hospitals"])

    # 4 & 5. Complete unified Hospital Details retrieval (HFR & standard endpoints return full profile)
    prof = client.get(f"/api/hospitals/{hosp_id}")
    assert prof.status_code == 200
    pdata = prof.get_json()
    assert pdata["hospital"]["name"] == "Apex Multispecialty Center Patna"
    assert pdata["hospital"]["phone"] == "+91-612-2345678"
    assert pdata["emergency_services"]["emergency_24x7"] is True
    assert pdata["emergency_services"]["icu_beds_available"] == 6
    assert pdata["emergency_services"]["blood_bank_available"] is True
    assert len(pdata["departments"]) >= 1
    assert len(pdata["treatments"]) >= 1
    assert pdata["doctors"] == []

    # Also test hospital appointment booking against SQL hospital OPD
    appt = client.post(
        "/api/appointments/book",
        headers=p_hdr,
        json={"hospital_id": hosp_id, "department": "Cardiology", "appointment_date": day(7), "slot_time": "10:00"},
    )
    assert appt.status_code == 201


def test_ambulance_provider_registration_verification_nearby_assignment_and_real_gps(client):
    p_hdr = _auth(client, "demo.patient@example.org")
    s_hdr = _auth(client, "demo.driver@example.org")
    a_hdr = _auth(client, "test.superadmin@example.org")

    # 13. Role permission guard: patient cannot register providers or ambulances or push GPS
    assert client.post("/api/ambulance/providers/register", headers=p_hdr, json={"organization_name": "Unauthorized"}).status_code == 403
    assert client.post("/api/ambulance/register", headers=p_hdr, json={"vehicle_number": "XX-00"}).status_code == 403

    # 6. Ambulance provider registration (starts pending_verification) + Admin verification
    prov_res = client.post(
        "/api/ambulance/providers/register",
        headers=s_hdr,
        json={"organization_name": "Patna Lifecare EMS", "registration_number": "BR-EMS-901", "contact_phone": "+919123456789", "city": "Patna", "state": "Bihar"},
    )
    assert prov_res.status_code == 201
    prov_id = prov_res.get_json()["provider"]["id"]
    assert prov_res.get_json()["provider"]["is_verified"] is False

    # Ambulance registration under unverified provider stays unverified
    amb_res = client.post(
        "/api/ambulance/register",
        headers=s_hdr,
        json={
            "vehicle_number": "BR-01-EM-2026",
            "ambulance_type": "ALS (Advanced Life Support)",
            "provider_id": prov_id,
            "station_area": "Kankarbagh, Patna",
            "contact_phone": "+919123456789",
            "lat": 25.5960,
            "lng": 85.1400,
        },
    )
    assert amb_res.status_code == 201
    amb_id = amb_res.get_json()["ambulance"]["id"]
    assert amb_res.get_json()["ambulance"]["provider_verified"] is False

    # Verify provider -> cascades verification cleanly
    v_res = client.patch(f"/api/ambulance/providers/{prov_id}/verify", headers=a_hdr, json={"decision": "verified"})
    assert v_res.status_code == 200
    assert v_res.get_json()["is_verified"] is True

    # 7. Nearby ambulance discovery: unauthenticated masks phone, authenticated reveals phone, DB persisted
    pub_near = client.get("/api/ambulances/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false&verified_only=true")
    assert pub_near.status_code == 200
    pub_list = pub_near.get_json()["ambulances"]
    assert len(pub_list) == 1
    assert pub_list[0]["vehicle_number"] == "BR-01-EM-2026"
    assert pub_list[0]["provider_verified"] is True
    assert "•" in pub_list[0]["driver_phone"]

    auth_near = client.get("/api/ambulances/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false", headers=p_hdr)
    assert auth_near.status_code == 200
    assert auth_near.get_json()["ambulances"][0]["driver_phone"] == "+919123456789"

    # 8 & 11. Emergency request missing lat/lng returns 422 (no silent hardcoded fallback)
    assert client.post("/api/emergency/request", headers=p_hdr, json={"category": "cardiac"}).status_code == 422

    # The legacy SOS is a DEMO simulation: it never takes a genuine unit, even when one is requested,
    # so simulated movement is never mixed with real GPS (Stage 6).
    sos = client.post(
        "/api/emergency/request",
        headers=p_hdr,
        json={"lat": 25.5941, "lng": 85.1376, "category": "cardiac", "ambulance_id": amb_id},
    )
    assert sos.status_code == 201
    trip = sos.get_json()["trip"]
    assert trip["ambulance_id"] != amb_id
    assert trip["status"] == "assigned"
    assert trip["demo_only"] is True and trip["gps_source"] == "simulated_demo"

    # 9. Real GPS update from driver rejects invalid coords & persists real coords
    assert client.put(f"/api/ambulance/{amb_id}/location", headers=s_hdr, json={"lat": 999, "lng": 85.1, "gps_source": "browser_gps"}).status_code == 422

    gps_upd = client.put(
        f"/api/ambulance/{amb_id}/location",
        headers=s_hdr,
        json={"lat": 25.5950, "lng": 85.1390, "speed_kmh": 42.5, "gps_source": "real_android_gps"},
    )
    assert gps_upd.status_code == 200
    assert gps_upd.get_json()["ambulance"]["gps_label"] == "REAL ANDROID GPS"
    # A genuine unit can never be given simulated positions.
    fake = client.put(f"/api/ambulance/{amb_id}/location", headers=s_hdr, json={"lat": 25.5951, "lng": 85.1391, "gps_source": "simulated_demo"})
    assert fake.status_code == 422

    # 10 & 12. The DEMO trip is untouched by the genuine unit's real GPS and stays labelled DEMO.
    track = client.get(f"/api/emergency/trip/{trip['id']}", headers=p_hdr)
    assert track.status_code == 200
    t_data = track.get_json()["trip"]
    assert t_data["ambulance_lat"] != 25.5950
    assert t_data["gps_label"] == "DEMO / SIMULATED"
    assert t_data["last_location_update"] is not None

    done = client.patch(f"/api/trip/{trip['id']}/status", headers=a_hdr, json={"status": "completed"})
    assert done.status_code == 200
    assert done.get_json()["trip"]["tracking_active"] is False

    # Ambulance is now available again in nearby discovery
    after_done = client.get("/api/ambulances/nearby?lat=25.5941&lng=85.1376&radius_km=10&include_mock=false")
    assert any(a["id"] == amb_id and a["is_available"] is True for a in after_done.get_json()["ambulances"])
