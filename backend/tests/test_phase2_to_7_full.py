import io
from conftest import day


def _auth_header(client, email):
    res = client.post("/api/auth/login", json={"identifier": email, "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_phase2_hospitals_profiles_and_vault(client):
    p_hdr = _auth_header(client, "demo.patient@example.org")
    d_hdr = _auth_header(client, "demo.doctor@example.org")

    # Hospital discovery & strict capability distinction
    hosps = client.get("/api/hospitals/nearby?lat=12.9784&lng=77.6408")
    assert hosps.status_code == 200
    h_list = hosps.get_json()["hospitals"]
    assert len(h_list) >= 2
    assert h_list[0]["capability_breakdown"]["live_bed_capacity"] == "UNAVAILABLE / NOT CONNECTED"

    # Compare 2 hospitals
    cmp_res = client.get(f"/api/hospitals/compare?ids={h_list[0]['id']},{h_list[1]['id']}")
    assert cmp_res.status_code == 200
    assert len(cmp_res.get_json()["compared"]) == 2

    # Emergency QR scanned by verified doctor
    qr = client.get("/api/patients/emergency-qr/SC-QR-DEMO-001", headers=d_hdr)
    assert qr.status_code == 200
    assert qr.get_json()["blood_group"] == "O+"

    # Encrypted Vault upload -> download -> share -> revoke -> delete
    up = client.post(
        "/api/records/upload",
        headers=p_hdr,
        data={"title": "Blood Panel", "category": "lab_report", "file": (io.BytesIO(b"Hemoglobin: 11.2 g/dL"), "panel.txt")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    rec_id = up.get_json()["record"]["id"]

    dl = client.get(f"/api/records/{rec_id}/download", headers=p_hdr)
    assert dl.status_code == 200
    assert dl.data == b"Hemoglobin: 11.2 g/dL"

    share = client.post(f"/api/records/{rec_id}/share", headers=p_hdr, json={"grantee_user_id": "user-doctor-1", "grantee_name": "Dr. Vikram Rao"})
    assert share.status_code == 201
    cns_id = share.get_json()["consent"]["id"]

    # Shared doctor can download; after revoke, doctor gets 403
    assert client.get(f"/api/records/{rec_id}/download", headers=d_hdr).status_code == 200
    assert client.patch(f"/api/records/consents/{cns_id}/revoke", headers=p_hdr).status_code == 200
    assert client.get(f"/api/records/{rec_id}/download", headers=d_hdr).status_code == 403
    assert client.delete(f"/api/records/{rec_id}", headers=p_hdr).status_code == 200


def test_phase3_ai_ocr_and_abha_benefits_hub(client):
    p_hdr = _auth_header(client, "demo.patient@example.org")
    lab_hdr = _auth_header(client, "demo.lab@example.org")

    # Multilingual AI & emergency escalation
    ai_ok = client.post("/api/ai/chat", headers=p_hdr, json={"message": "I have mild knee pain", "language": "kn"})
    assert ai_ok.status_code == 200
    assert ai_ok.get_json()["suggested_department"] == "Orthopaedics"
    assert ai_ok.get_json()["emergency_escalation"] is False

    ai_sos = client.post("/api/ai/chat", headers=p_hdr, json={"message": "severe chest pain and cannot breathe", "language": "en"})
    assert ai_sos.status_code == 200
    assert ai_sos.get_json()["emergency_escalation"] is True

    # OCR Report Analysis
    rep = client.post("/api/ai/report/analyze", headers=p_hdr, json={"report_text": "Hemoglobin: 10.5 g/dL (12 - 16)\nHbA1c: 6.9 % (4.0 - 5.6)\nWBC: 6500 /cumm (4000 - 11000)\nCreatinine: 0.9 mg/dL"})
    assert rep.status_code == 200
    params = {p["test_name"]: p["flagged_result"] for p in rep.get_json()["analysis"]["extracted_parameters"]}
    assert params["Hemoglobin"] == "LOW"
    assert params["HbA1c"] == "HIGH"
    assert params["White blood cells (WBC)"] == "NORMAL"
    # Since Stage 8 a value is compared only with the range printed in the report itself.
    assert params["Creatinine"] == "NOT_COMPARED"

    # ABHA OTP link + Claim ABHA-gated benefit + Provider redemption
    abha_init = client.post("/api/abha/link", headers=p_hdr, json={"action": "initiate", "abha_id": "aarav.sharma@sbx"})
    assert abha_init.status_code == 200
    otp = abha_init.get_json()["dev_otp_preview"]
    txn = abha_init.get_json()["txn_id"]
    assert client.post("/api/abha/link", headers=p_hdr, json={"action": "confirm", "txn_id": txn, "otp_code": otp}).status_code == 200

    claim = client.post("/api/benefits/claim", headers=p_hdr, json={"benefit_id": "ben-2"})
    assert claim.status_code == 201
    code = claim.get_json()["claim"]["claim_code"]

    # Since Stage 9 only the provider of the offer (here the demo laboratory) can accept its code.
    redeem = client.post("/api/benefits/redeem", headers=lab_hdr, json={"claim_code": code})
    assert redeem.status_code == 200
    assert redeem.get_json()["status"] == "redeemed"


def test_phase4_atomic_appointments_razorpay_and_telemedicine(client):
    p_hdr = _auth_header(client, "demo.patient@example.org")
    d_hdr = _auth_header(client, "demo.doctor@example.org")

    # Reserve slot -> paid appointment without verified payment must fail (402)
    res_slot = client.post("/api/appointments/reserve", headers=p_hdr, json={"doctor_id": "doc-1", "appointment_date": day(2), "slot_time": "10:00"})
    assert res_slot.status_code == 200
    assert res_slot.get_json()["requires_payment"] is True

    unpaid_book = client.post(
        "/api/appointments/book",
        headers=p_hdr,
        json={"doctor_id": "doc-1", "appointment_date": day(2), "slot_time": "10:00", "visit_type": "online"},
    )
    assert unpaid_book.status_code == 402

    # Create order & verify signature on backend. Since Stage 3 an order belongs to one doctor's
    # consultation and the server sets the amount from that doctor's fee.
    assert client.post("/api/payments/create-order", headers=p_hdr, json={"amount_inr": 800}).status_code == 422
    ord_res = client.post("/api/payments/create-order", headers=p_hdr, json={"amount_inr": 800, "doctor_id": "doc-1"})
    assert ord_res.status_code == 201
    assert ord_res.get_json()["payment"]["amount_inr"] == 800
    pay = ord_res.get_json()["payment"]

    ver_res = client.post(
        "/api/payments/verify",
        headers=p_hdr,
        json={
            "payment_id": pay["id"],
            "razorpay_order_id": pay["razorpay_order_id"],
            "razorpay_payment_id": "pay_test_9988",
            "razorpay_signature": "test_verified_sig",
        },
    )
    assert ver_res.status_code == 200
    assert ver_res.get_json()["payment"]["status"] == "paid"

    # Now booking succeeds, and second attempt on same slot is rejected (409 double-booking prevention)
    book_ok = client.post(
        "/api/appointments/book",
        headers=p_hdr,
        json={"doctor_id": "doc-1", "appointment_date": day(2), "slot_time": "10:00", "visit_type": "online", "payment_id": pay["id"]},
    )
    assert book_ok.status_code == 201
    appt_id = book_ok.get_json()["appointment"]["id"]

    double_book = client.post(
        "/api/appointments/book",
        headers=p_hdr,
        json={"doctor_id": "doc-1", "appointment_date": day(2), "slot_time": "10:00", "visit_type": "online", "payment_id": pay["id"]},
    )
    assert double_book.status_code == 409

    # WebRTC Telemedicine & Digital Prescription
    cons = client.post("/api/consultations/create", headers=p_hdr, json={"appointment_id": appt_id})
    assert cons.status_code == 201
    cons_id = cons.get_json()["consultation"]["id"]
    join = client.get(f"/api/consultations/{cons_id}/join", headers=d_hdr)
    assert join.status_code == 200
    assert join.get_json()["consultation"]["recording_enabled"] is False

    rx = client.post(
        "/api/prescriptions/create",
        headers=d_hdr,
        json={"patient_user_id": "user-patient-1", "consultation_id": cons_id, "medications": [{"name": "Amlodipine 5mg"}]},
    )
    assert rx.status_code == 201


def test_phase5_6_7_emergency_ecosystem_and_admin(client):
    p_hdr = _auth_header(client, "demo.patient@example.org")
    s_hdr = _auth_header(client, "demo.driver@example.org")
    a_hdr = _auth_header(client, "test.superadmin@example.org")

    # Emergency SOS & automatic ambulance assignment
    sos = client.post("/api/emergency/request", headers=p_hdr, json={"lat": 12.9784, "lng": 77.6408, "category": "cardiac"})
    assert sos.status_code == 201
    trip = sos.get_json()["trip"]
    assert trip["status"] == "assigned"
    assert trip["gps_label"] == "DEMO / SIMULATED"
    assert len(trip["route_to_patient"]) >= 2
    assert len(trip["route_to_hospital"]) >= 2

    # Public fleet preview & privacy-safe shareable live tracking endpoint
    fleet_pub = client.get("/api/emergency/fleet/public")
    assert fleet_pub.status_code == 200
    assert len(fleet_pub.get_json()["ambulances"]) >= 4

    token = client.post(f"/api/emergency/trip/{trip['id']}/share", headers=p_hdr).get_json()["token"]
    track_pub = client.get(f"/api/emergency/track/{trip['id']}?share={token}")
    assert track_pub.status_code == 200
    assert track_pub.get_json()["trip"]["vehicle_number"] == trip["vehicle_number"]

    # Step live simulation forward
    sim = client.post(f"/api/emergency/trip/{trip['id']}/simulate", headers=p_hdr, json={"mode": "step"})
    assert sim.status_code == 200
    assert sim.get_json()["trip"]["status"] == "en_route_to_patient"

    # Driver updates GPS & completes trip
    gps = client.put(f"/api/ambulance/{trip['ambulance_id']}/location", headers=s_hdr, json={"lat": 12.976, "lng": 77.639, "gps_source": "simulated_demo"})
    assert gps.status_code == 200
    done = client.patch(f"/api/trip/{trip['id']}/status", headers=s_hdr, json={"status": "completed"})
    assert done.status_code == 200
    assert done.get_json()["trip"]["tracking_active"] is False

    # Care Ecosystem & Privacy-preserving Blood Donors
    assert client.get("/api/cost-estimator").status_code == 200
    donors = client.get("/api/blood/donors?blood_group=O%2B", headers=p_hdr)
    assert donors.status_code == 200
    assert "phone" not in donors.get_json()["donors"][0]

    # Super Admin analytics & audit logs
    adm = client.get("/api/admin/overview", headers=a_hdr)
    assert adm.status_code == 200
    assert adm.get_json()["analytics"]["total_hospitals"] >= 2
    assert len(adm.get_json()["audit_logs"]) >= 1
