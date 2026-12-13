from conftest import day
def _auth(client, email):
    res = client.post("/api/auth/login", json={"identifier": email, "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_driver_registration_verification_and_ambulance_availability(client):
    s_hdr = _auth(client, "demo.driver@example.org")
    h_hdr = _auth(client, "demo.hospital@example.org")

    # 1. Register new ambulance driver (starts pending_verification)
    drv = client.post(
        "/api/ambulance/drivers/register",
        headers=s_hdr,
        json={"full_name": "Suresh Naik", "license_number": "KA01-EMS-2026-99", "phone": "+919800011122"},
    )
    assert drv.status_code == 201
    drv_id = drv.get_json()["driver"]["id"]
    assert drv.get_json()["driver"]["is_verified"] is False

    # 2. The demo driver account belongs to a SIMULATED demo hospital, so its new driver profile is demo
    #    data and can never be marked verified (Stage 6 honesty rule).
    ver = client.patch(f"/api/ambulance/drivers/{drv_id}/verify", headers=h_hdr, json={"decision": "verified"})
    assert ver.status_code == 409
    assert ver.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"

    # 3. Register new ambulance & toggle availability
    amb = client.post(
        "/api/ambulance/register",
        headers=h_hdr,
        json={"vehicle_number": "KA-01-AE-9009", "ambulance_type": "ALS (Advanced Life Support)", "driver_id": drv_id},
    )
    assert amb.status_code == 201
    amb_id = amb.get_json()["ambulance"]["id"]

    tog = client.patch(f"/api/ambulance/{amb_id}/availability", headers=s_hdr, json={"is_available": False})
    assert tog.status_code == 200
    assert tog.get_json()["ambulance"]["is_available"] is False


def test_hospital_appointment_slots_reschedule_cancel_and_notifications(client):
    p_hdr = _auth(client, "demo.patient@example.org")

    # 1. Department / Hospital doctor filter & profile lookup
    docs = client.get("/api/doctors?department=Cardiology")
    assert docs.status_code == 200
    doc_id = docs.get_json()["doctors"][0]["id"]
    assert client.get(f"/api/doctors/{doc_id}").status_code == 200

    # 2. Check live available slots
    slots = client.get(f"/api/slots/available?doctor_id={doc_id}&date={day(7)}")
    assert slots.status_code == 200
    assert len(slots.get_json()["slots"]) >= 4

    # 3. Book hospital-level OPD appointment (hospital_id without doctor_id -> free OPD or hospital specialist)
    hosp_appt = client.post(
        "/api/appointments/book",
        headers=p_hdr,
        json={
            "hospital_id": "hosp-2",
            "department": "Orthopaedics",
            "appointment_date": day(8),
            "slot_time": "09:30",
            "visit_type": "in_person",
        },
    )
    assert hosp_appt.status_code == 201
    appt_id = hosp_appt.get_json()["appointment"]["id"]

    # 4. Reschedule and Cancel -> generates notifications
    resched = client.patch(
        f"/api/appointments/{appt_id}/reschedule",
        headers=p_hdr,
        json={"appointment_date": day(9), "slot_time": "10:30"},
    )
    assert resched.status_code == 200
    assert resched.get_json()["appointment"]["status"] == "rescheduled"

    cancel = client.patch(f"/api/appointments/{appt_id}/cancel", headers=p_hdr)
    assert cancel.status_code == 200
    assert cancel.get_json()["status"] == "cancelled"

    notifs = client.get("/api/notifications", headers=p_hdr)
    assert notifs.status_code == 200
    n_list = notifs.get_json()["notifications"]
    assert len(n_list) >= 2
    mark = client.patch(f"/api/notifications/{n_list[0]['id']}/read", headers=p_hdr)
    assert mark.status_code == 200
    assert mark.get_json()["notification"]["is_read"] is True
