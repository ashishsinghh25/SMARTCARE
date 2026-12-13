from datetime import datetime, timezone
import uuid

from app.db.models import (
    AmbulanceDriver,
    AmbulanceLocation,
    AmbulanceUnit,
    Hospital,
)
from app.db.session import get_db_session
from app.routes.emergency_routes import _genuine_unit_location, _registered_driver
from app.services.firebase_service import firebase_gw
from app.services.user_service import create_user
from app.utils.security import create_access_token, hash_password


def _auth(client, identifier):
    response = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": "SmartCare@2026"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def test_patient_driver_hospital_booking_lifecycle_and_simulation_exclusion(client):
    patient_headers = _auth(client, "demo.patient@example.org")
    # A dedicated driver account, so this test does not give the shared demo driver an ambulance.
    driver_user_id = f"user-dispatch-driver-{uuid.uuid4().hex[:8]}"
    create_user(
        user_id=driver_user_id,
        email=f"{driver_user_id}@example.org",
        phone=None,
        password_hash=hash_password("Test-Only-Password-1"),
        full_name="Dispatch Test Driver",
        role="ambulance_driver",
        verification_status="verified",
        is_verified=True,
        approved_roles=["ambulance_driver"],
    )
    driver_headers = {"Authorization": f"Bearer {create_access_token(driver_user_id, 'ambulance_driver')}"}
    hospital_id = f"dispatch-hosp-{uuid.uuid4().hex[:8]}"
    driver_id = f"dispatch-driver-{uuid.uuid4().hex[:8]}"
    unit_id = f"dispatch-unit-{uuid.uuid4().hex[:8]}"
    demo_unit_id = f"dispatch-demo-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)

    with get_db_session() as db:
        db.add(
            Hospital(
                id=hospital_id,
                name="Verified Dispatch Test Hospital",
                address="12 Test Road, Bengaluru",
                city="Bengaluru",
                latitude=12.9716,
                longitude=77.5946,
                is_verified=True,
                verification_status="verified",
                is_mock_data=False,
            )
        )
        db.add(
            AmbulanceDriver(
                id=driver_id,
                user_id=driver_user_id,
                full_name="Verified Test Driver",
                license_number=f"TEST-{uuid.uuid4().hex[:8]}",
                verification_status="verified",
                is_verified=True,
                is_active=True,
            )
        )
        db.flush()
        db.add(
            AmbulanceUnit(
                id=unit_id,
                vehicle_number=f"KA-TEST-{uuid.uuid4().hex[:5].upper()}",
                driver_id=driver_id,
                ambulance_type="BLS Test Unit",
                is_available=True,
                current_trip_id=None,
                current_lat=12.9700,
                current_lng=77.5900,
                last_gps_update=now,
                gps_source="browser_gps",
                verification_status="verified",
                is_verified=True,
                is_mock_data=False,
            )
        )
        db.add(
            AmbulanceLocation(
                id=f"dispatch-loc-{uuid.uuid4().hex[:8]}",
                ambulance_id=unit_id,
                vehicle_number="KA-TEST",
                driver_user_id=driver_user_id,
                latitude=12.9700,
                longitude=77.5900,
                gps_source="browser_gps",
                gps_label="REAL DRIVER GPS",
                is_available=True,
                updated_at=now,
            )
        )
        db.add(
            AmbulanceUnit(
                id=demo_unit_id,
                vehicle_number=f"DEMO-{uuid.uuid4().hex[:5].upper()}",
                driver_id=driver_id,
                is_available=True,
                gps_source="simulated_demo",
                verification_status="verified",
                is_verified=True,
                is_mock_data=True,
            )
        )
        db.add(
            AmbulanceLocation(
                id=f"dispatch-demo-loc-{uuid.uuid4().hex[:8]}",
                ambulance_id=demo_unit_id,
                vehicle_number="DEMO",
                driver_user_id=driver_user_id,
                latitude=12.9710,
                longitude=77.5910,
                gps_source="simulated_demo",
                gps_label="SIMULATED",
                is_available=True,
                updated_at=now,
            )
        )

    with get_db_session() as db:
        driver = _registered_driver(db, driver_user_id)
        unit = db.get(AmbulanceUnit, unit_id)
        assert driver is not None
        assert unit.driver_id == driver.id
        assert _genuine_unit_location(db, unit) is not None

    options = client.get(
        "/api/ambulance/bookings/options?lat=12.9710&lng=77.5910",
        headers=patient_headers,
    )
    assert options.status_code == 200
    available = options.get_json()["ambulances"]
    assert [unit["id"] for unit in available] == [unit_id]
    assert any(hospital["id"] == hospital_id for hospital in options.get_json()["hospitals"])

    patient_two_id = f"user-booking-test-{uuid.uuid4().hex[:8]}"
    # Accounts live in the SQL users table (the single source of truth since Stage 3).
    create_user(
        user_id=patient_two_id,
        email=f"{patient_two_id}@example.org",
        phone=None,
        password_hash=hash_password("Test-Only-Password-1"),
        full_name="Second Test Patient",
        role="patient",
        verification_status="verified",
        is_verified=True,
        approved_roles=["patient"],
    )
    patient_two_headers = {
        "Authorization": f"Bearer {create_access_token(patient_two_id, 'patient')}"
    }

    def create_booking(headers):
        response = client.post(
            "/api/ambulance/bookings",
            headers=headers,
            json={
                "emergency_type": "cardiac_emergency",
                "pickup_lat": 12.9710,
                "pickup_lng": 77.5910,
                "pickup_address": "12 Test Road, Bengaluru",
                "destination_hospital_id": hospital_id,
            },
        )
        assert response.status_code == 201
        return response.get_json()["booking"]

    booking = create_booking(patient_headers)
    assert booking["booking_id"].startswith("SC-AMB-")
    assert booking["status"] == "requested"
    assert booking["dispatch_confirmed"] is False
    assert booking["ambulance_id"] is None
    booking_id = booking["id"]

    assert client.post(
        f"/api/ambulance/bookings/{booking_id}/accept",
        headers=patient_headers,
    ).status_code == 403

    second_booking = create_booking(patient_two_headers)
    assert client.get("/api/ambulance/bookings", headers=patient_two_headers).get_json()["bookings"][0]["id"] == second_booking["id"]
    accepted = client.post(
        f"/api/ambulance/bookings/{booking_id}/accept",
        headers=driver_headers,
    )
    assert accepted.status_code == 200, accepted.get_json()
    accepted_booking = accepted.get_json()["booking"]
    assert accepted_booking["status"] == "accepted"
    assert accepted_booking["dispatch_confirmed"] is True
    assert accepted_booking["ambulance_id"] == unit_id
    assert client.post(
        f"/api/ambulance/bookings/{booking_id}/accept",
        headers=driver_headers,
    ).status_code == 409
    assert client.post(
        f"/api/ambulance/bookings/{second_booking['id']}/accept",
        headers=driver_headers,
    ).status_code == 409

    gps = client.put(
        f"/api/ambulance/bookings/{booking_id}/location",
        headers=driver_headers,
        json={"lat": 12.9705, "lng": 77.5905, "speed_kmh": 24},
    )
    assert gps.status_code == 200
    assert gps.get_json()["location"]["gps_label"] == "REAL DRIVER BROWSER GPS"
    assert gps.get_json()["booking"]["ambulance_lat"] == 12.9705

    for status in ("on_the_way", "arrived", "patient_picked_up", "reached_hospital", "completed"):
        response = client.patch(
            f"/api/ambulance/bookings/{booking_id}/status",
            headers=driver_headers,
            json={"status": status},
        )
        assert response.status_code == 200
        assert response.get_json()["booking"]["status"] == status
    history = client.get("/api/ambulance/bookings", headers=patient_headers).get_json()["bookings"]
    finished = next(item for item in history if item["id"] == booking_id)
    assert finished["dispatch_confirmed"] is True
    assert [event["status"] for event in finished["history"]] == [
        "requested",
        "accepted",
        "on_the_way",
        "arrived",
        "patient_picked_up",
        "reached_hospital",
        "completed",
    ]

    assert client.post(
        f"/api/ambulance/bookings/{second_booking['id']}/cancel",
        headers=patient_two_headers,
        json={"reason": ""},
    ).status_code == 422
    cancelled = client.post(
        f"/api/ambulance/bookings/{second_booking['id']}/cancel",
        headers=patient_two_headers,
        json={"reason": "Patient arranged alternate transport"},
    )
    assert cancelled.status_code == 200
    assert cancelled.get_json()["booking"]["status"] == "cancelled"

    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, unit_id)
        assert unit.is_available is True
        assert unit.current_trip_id is None
