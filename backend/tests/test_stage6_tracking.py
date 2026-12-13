"""Stage 6: real-time ambulance GPS tracking, demo separation and Socket.IO privacy.

Covers the owner's test list: real GPS updates, driver authorisation, booking ownership, multiple
simultaneous bookings, Socket.IO reconnection, permission denied, stale GPS, completion and
cancellation, demo-mode separation (plus rate limiting, share links and demo fleet honesty).
"""
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from app.config.settings import settings
from app.db.demo_identity import SIMULATED_STATUS, apply_demo_identity_corrections
from app.db.models import (
    AmbulanceDriver,
    AmbulanceLocation,
    AmbulanceProvider,
    AmbulanceTrackingSession,
    AmbulanceUnit,
    Hospital,
    HospitalAdmin,
    LocationUpdate,
)
from app.db.session import get_db_session
from app.services import ambulance_tracking_service as tracking
from app.services.firebase_service import firebase_gw
from app.services.user_service import create_user
from app.utils.security import create_access_token, hash_password

PASSWORD = "SmartCare@2026"


# --- helpers ---------------------------------------------------------------------------------

def _account(role: str) -> dict:
    uid = f"user-s6-{role.replace('_', '')}-{uuid.uuid4().hex[:8]}"
    create_user(
        user_id=uid,
        email=f"{uid}@example.org",
        phone=None,
        password_hash=hash_password("Test-Only-Password-1"),
        full_name=f"Stage6 {role}",
        role=role,
        verification_status="verified",
        is_verified=True,
        approved_roles=[role],
    )
    token = create_access_token(uid, role)
    return {"id": uid, "token": token, "headers": {"Authorization": f"Bearer {token}"}}


def _hospital() -> str:
    hid = f"s6-hosp-{uuid.uuid4().hex[:8]}"
    with get_db_session() as db:
        db.add(
            Hospital(
                id=hid,
                name="Stage6 Verified Test Hospital",
                address="1 Test Road, Bengaluru",
                city="Bengaluru",
                latitude=12.9716,
                longitude=77.5946,
                is_verified=True,
                verification_status="verified",
                is_mock_data=False,
            )
        )
    return hid


def _driver(lat: float = 12.9700, lng: float = 77.5900) -> dict:
    account = _account("ambulance_driver")
    did, unit_id = f"s6-drv-{uuid.uuid4().hex[:8]}", f"s6-unit-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    with get_db_session() as db:
        db.add(
            AmbulanceDriver(
                id=did, user_id=account["id"], full_name="Stage6 Test Driver", phone="+91-00000-60001",
                license_number=f"TEST-{uuid.uuid4().hex[:8]}", verification_status="verified", is_verified=True, is_active=True,
            )
        )
        db.flush()
        db.add(
            AmbulanceUnit(
                id=unit_id, vehicle_number=f"TEST-{uuid.uuid4().hex[:6].upper()}", driver_id=did, ambulance_type="BLS Test Unit",
                is_available=True, current_lat=lat, current_lng=lng, last_gps_update=now, gps_source="browser_gps",
                verification_status="verified", is_verified=True, is_mock_data=False,
            )
        )
        db.add(
            AmbulanceLocation(
                id=f"aloc-{unit_id}", ambulance_id=unit_id, vehicle_number="TEST", driver_user_id=account["id"],
                latitude=lat, longitude=lng, gps_source="browser_gps", gps_label="REAL DRIVER BROWSER GPS", updated_at=now,
            )
        )
    return {**account, "driver_id": did, "unit_id": unit_id}


def _booking(client, patient: dict, hospital_id: str) -> str:
    res = client.post(
        "/api/ambulance/bookings",
        headers=patient["headers"],
        json={
            "emergency_type": "cardiac_emergency",
            "pickup_lat": 12.9750,
            "pickup_lng": 77.6000,
            "pickup_address": "Test pickup, Bengaluru",
            "destination_hospital_id": hospital_id,
        },
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["booking"]["id"]


def _accepted(client, driver: dict | None = None) -> tuple[dict, dict, str, str]:
    hospital_id = _hospital()
    patient = _account("patient")
    driver = driver or _driver()
    booking_id = _booking(client, patient, hospital_id)
    accepted = client.post(f"/api/ambulance/bookings/{booking_id}/accept", headers=driver["headers"])
    assert accepted.status_code == 200, accepted.get_json()
    return patient, driver, booking_id, hospital_id


def _gps(client, driver, booking_id, **extra):
    body = {"lat": 12.9720, "lng": 77.5950, "accuracy_m": 12.5, **extra}
    return client.put(f"/api/ambulance/bookings/{booking_id}/location", headers=driver["headers"], json=body)


def _tracking(client, headers, booking_id):
    return client.get(f"/api/ambulance/bookings/{booking_id}/tracking", headers=headers)


def _events(sock, name):
    return [e for e in sock.get_received() if e["name"] == name]


# --- tests -----------------------------------------------------------------------------------

def test_real_gps_updates_are_stored_and_tracked(client):
    patient, driver, booking_id, _ = _accepted(client)

    before = _tracking(client, patient["headers"], booking_id).get_json()["tracking"]
    assert before["state"] == "DRIVER_ASSIGNED" and before["position"] is None and before["remaining"] is None

    fix_time = (datetime.now(timezone.utc) - timedelta(seconds=2)).isoformat()
    res = _gps(client, driver, booking_id, recorded_at=fix_time)  # no speed sent
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["location"]["gps_label"] == "REAL DRIVER BROWSER GPS"
    assert res.get_json()["location"]["tracking_state"] == "LIVE_TRACKING"

    view = _tracking(client, patient["headers"], booking_id).get_json()
    t = view["tracking"]
    assert t["state"] == "LIVE_TRACKING" and t["gps_health"] == "LIVE" and t["mode"] == "REAL_GPS" and t["is_demo"] is False
    assert t["position"]["lat"] == 12.9720 and t["position"]["accuracy_m"] == 12.5
    assert t["position"]["speed_kmh"] is None  # not reported, never invented
    # Offline in tests: an honest straight-line estimate, labelled APPROXIMATE, towards the pickup.
    assert t["remaining"]["target"] == "pickup"
    assert t["remaining"]["source"] == "straight_line_estimate" and t["remaining"]["is_approximate"] is True
    assert len(t["remaining"]["waypoints"]) == 2 and t["remaining"]["eta_minutes"] >= 1
    assert view["booking"]["pickup_address"] == "Test pickup, Bengaluru"
    assert view["booking"]["driver_phone"] == "+91-00000-60001"  # the owning patient may call the driver
    assert "call 112" in view["disclaimer"]

    with get_db_session() as db:
        session = db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == booking_id).one()
        assert session.gps_status == "sharing" and session.last_location_at is not None
        row = db.query(LocationUpdate).filter(LocationUpdate.session_id == session.id).one()
        assert row.accuracy_m == 12.5 and row.speed_reported is False and row.device_timestamp is not None


def test_only_the_assigned_driver_pushes_and_only_allowed_viewers_see(client):
    patient, driver, booking_id, hospital_id = _accepted(client)
    other_driver = _driver()
    other_patient = _account("patient")

    assert _gps(client, other_driver, booking_id).status_code == 403
    assert client.put(f"/api/ambulance/bookings/{booking_id}/location", headers=patient["headers"], json={"lat": 1, "lng": 1}).status_code == 403
    assert client.get(f"/api/ambulance/bookings/{booking_id}/tracking").status_code == 401
    assert _tracking(client, other_patient["headers"], booking_id).status_code == 403
    assert _tracking(client, other_driver["headers"], booking_id).status_code == 403

    admin = _account("hospital_admin")
    with get_db_session() as db:
        db.add(HospitalAdmin(id=f"hadm-{uuid.uuid4().hex[:8]}", hospital_id=hospital_id, user_id=admin["id"], full_name="Stage6 Admin"))
    other_admin = _account("hospital_admin")
    assert _tracking(client, other_admin["headers"], booking_id).status_code == 403
    assert _tracking(client, admin["headers"], booking_id).get_json()["viewer"] == "hospital"
    assert _tracking(client, driver["headers"], booking_id).get_json()["viewer"] == "driver"
    super_admin = _account("super_admin")
    assert _tracking(client, super_admin["headers"], booking_id).get_json()["viewer"] == "admin"

    # Input validation
    assert _gps(client, driver, booking_id, accuracy_m=-1).status_code == 422
    assert _gps(client, driver, booking_id, speed_kmh=500).status_code == 422
    future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    assert _gps(client, driver, booking_id, recorded_at=future).status_code == 422
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    assert _gps(client, driver, booking_id, recorded_at=old).status_code == 422
    assert client.put(f"/api/ambulance/bookings/{booking_id}/location", headers=driver["headers"], json={"lat": 95, "lng": 77}).status_code == 422


def test_simultaneous_bookings_stay_isolated_on_socketio(app, client):
    from app import socketio

    patient_a, driver_a, booking_a, _ = _accepted(client)
    patient_b, driver_b, booking_b, _ = _accepted(client)

    sock_a = socketio.test_client(app, flask_test_client=client)
    sock_a.emit("join_ambulance_booking", {"booking_id": booking_a, "token": patient_a["token"]})
    assert _events(sock_a, "booking_tracking_joined")
    sock_b = socketio.test_client(app, flask_test_client=client)
    sock_b.emit("join_ambulance_booking", {"booking_id": booking_a, "token": patient_b["token"]})
    assert _events(sock_b, "booking_tracking_error")  # B cannot follow A's booking
    sock_b.emit("join_ambulance_booking", {"booking_id": booking_b, "token": patient_b["token"]})
    assert _events(sock_b, "booking_tracking_joined")

    assert _gps(client, driver_a, booking_a, lat=12.9731, lng=77.5961).status_code == 200
    assert _gps(client, driver_b, booking_b, lat=12.9811, lng=77.6011).status_code == 200
    got_a = _events(sock_a, "ambulance_booking_location")
    got_b = _events(sock_b, "ambulance_booking_location")
    assert [e["args"][0]["booking_id"] for e in got_a] == [booking_a]
    assert [e["args"][0]["booking_id"] for e in got_b] == [booking_b]
    assert got_a[0]["args"][0]["lat"] == 12.9731 and "pickup_address" not in got_a[0]["args"][0]
    for s in (sock_a, sock_b):
        s.disconnect()


def test_socketio_reconnection_and_private_trip_rooms(app, client):
    from app import socketio

    patient, driver, booking_id, _ = _accepted(client)
    first = socketio.test_client(app, flask_test_client=client)
    first.emit("join_ambulance_booking", {"booking_id": booking_id, "token": patient["token"]})
    assert _events(first, "booking_tracking_joined")
    first.disconnect()
    # Reconnect: a fresh connection re-joins with the same token and gets the next update.
    again = socketio.test_client(app, flask_test_client=client)
    again.emit("join_ambulance_booking", {"booking_id": booking_id, "token": patient["token"]})
    assert _events(again, "booking_tracking_joined")
    assert _gps(client, driver, booking_id).status_code == 200
    assert _events(again, "ambulance_booking_location")
    anonymous = socketio.test_client(app, flask_test_client=client)
    anonymous.emit("join_ambulance_booking", {"booking_id": booking_id})
    assert _events(anonymous, "booking_tracking_error")

    # Legacy DEMO SOS trip room: not joinable with the trip ID alone.
    owner = _account("patient")
    trip = client.post("/api/emergency/request", headers=owner["headers"], json={"lat": 12.9784, "lng": 77.6408}).get_json()["trip"]
    stranger = _account("patient")
    anonymous.emit("join_trip_tracking", {"trip_id": trip["id"]})
    assert _events(anonymous, "trip_tracking_error")
    anonymous.emit("join_trip_tracking", {"trip_id": trip["id"], "token": stranger["token"]})
    assert _events(anonymous, "trip_tracking_error")
    anonymous.emit("join_trip_tracking", {"trip_id": trip["id"], "token": owner["token"]})
    assert _events(anonymous, "trip_tracking_joined")
    share = client.post(f"/api/emergency/trip/{trip['id']}/share", headers=owner["headers"]).get_json()["token"]
    viewer = socketio.test_client(app, flask_test_client=client)
    viewer.emit("join_trip_tracking", {"trip_id": trip["id"], "share": share})
    assert _events(viewer, "trip_tracking_joined")
    for s in (again, anonymous, viewer):
        s.disconnect()
    client.patch(f"/api/trip/{trip['id']}/status", headers=_account("super_admin")["headers"], json={"status": "completed"})


def test_permission_denied_and_stale_gps_states(client):
    patient, driver, booking_id, _ = _accepted(client)
    report = lambda status: client.post(  # noqa: E731
        f"/api/ambulance/bookings/{booking_id}/gps-status", headers=driver["headers"], json={"status": status}
    )
    assert report("satellite").status_code == 422
    assert report("permission_denied").get_json()["tracking"]["state"] == "GPS_PERMISSION_REQUIRED"
    assert _tracking(client, patient["headers"], booking_id).get_json()["tracking"]["state"] == "GPS_PERMISSION_REQUIRED"
    assert _gps(client, driver, booking_id).get_json()["tracking"]["state"] == "LIVE_TRACKING"

    def age_fix(seconds):
        with get_db_session() as db:
            session = db.query(AmbulanceTrackingSession).filter(AmbulanceTrackingSession.trip_id == booking_id).one()
            session.last_location_at = datetime.now(timezone.utc) - timedelta(seconds=seconds)

    age_fix(tracking.STALE_AFTER_SECONDS + 15)
    stale = _tracking(client, patient["headers"], booking_id).get_json()["tracking"]
    assert stale["state"] == "LOCATION_STALE" and stale["gps_health"] == "STALE"
    assert stale["position"] is not None and stale["position"]["age_seconds"] >= tracking.STALE_AFTER_SECONDS
    age_fix(tracking.LOST_AFTER_SECONDS + 60)
    lost = _tracking(client, patient["headers"], booking_id).get_json()["tracking"]
    assert lost["state"] == "CONNECTION_LOST" and lost["position"] is not None  # last known, with its age

    # Milestones map to their own states.
    now = datetime.now(timezone.utc)
    assert tracking.tracking_state("requested", last_location_at=None, gps_status=None) == "WAITING_FOR_DRIVER"
    assert tracking.tracking_state("arrived", last_location_at=now, gps_status=None) == "ARRIVED_AT_PICKUP"
    assert tracking.tracking_state("patient_picked_up", last_location_at=now, gps_status=None) == "PATIENT_PICKED_UP"
    assert tracking.tracking_state("reached_hospital", last_location_at=now, gps_status=None) == "ARRIVED_AT_HOSPITAL"
    assert tracking.tracking_state("rejected", last_location_at=None, gps_status=None) == "CANCELLED"


def test_completion_and_cancellation_stop_tracking(client):
    patient, driver, booking_id, _ = _accepted(client)
    assert _gps(client, driver, booking_id).status_code == 200
    for status in ("on_the_way", "arrived", "patient_picked_up"):
        assert client.patch(f"/api/ambulance/bookings/{booking_id}/status", headers=driver["headers"], json={"status": status}).status_code == 200
    picked = _tracking(client, patient["headers"], booking_id).get_json()["tracking"]
    assert picked["remaining"]["target"] == "hospital"
    for status in ("reached_hospital", "completed"):
        assert client.patch(f"/api/ambulance/bookings/{booking_id}/status", headers=driver["headers"], json={"status": status}).status_code == 200
    ended = _gps(client, driver, booking_id)
    assert ended.status_code == 409 and ended.get_json()["error_code"] == "TRACKING_ENDED"
    done = _tracking(client, patient["headers"], booking_id).get_json()
    assert done["tracking"]["state"] == "COMPLETED" and done["tracking"]["position"] is None
    assert done["booking"]["driver_phone"] is None  # contact only while the trip is active

    patient2, driver2, booking2, _ = _accepted(client)
    assert client.post(f"/api/ambulance/bookings/{booking2}/cancel", headers=patient2["headers"], json={"reason": "No longer needed"}).status_code == 200
    assert _tracking(client, patient2["headers"], booking2).get_json()["tracking"]["state"] == "CANCELLED"
    assert client.post(f"/api/ambulance/bookings/{booking2}/gps-status", headers=driver2["headers"], json={"status": "stopped"}).status_code == 409
    assert _gps(client, driver2, booking2).status_code == 409


def test_shared_link_hides_private_details_and_expires_with_the_trip(client):
    patient, driver, booking_id, _ = _accepted(client)
    assert client.post(f"/api/ambulance/bookings/{booking_id}/share", headers=_account("patient")["headers"]).status_code == 403
    share = client.post(f"/api/ambulance/bookings/{booking_id}/share", headers=patient["headers"])
    assert share.status_code == 200
    token = share.get_json()["token"]
    assert share.get_json()["path"] == f"/track/booking/{token}"
    assert _gps(client, driver, booking_id).status_code == 200

    shared = client.get(f"/api/ambulance/track/shared/{token}").get_json()
    assert shared["viewer"] == "shared" and shared["tracking"]["position"]["lat"] == 12.9720
    for private in ("pickup_address", "pickup_lat", "pickup_lng", "emergency_type"):
        assert private not in shared["booking"]
    assert shared["booking"]["driver_phone"] is None
    assert client.get(f"/api/ambulance/track/shared/x{token}").status_code == 404
    assert client.get("/api/ambulance/track/shared/not-a-token").status_code == 404

    client.post(f"/api/ambulance/bookings/{booking_id}/cancel", headers=patient["headers"], json={"reason": "Test finished"})
    after = client.get(f"/api/ambulance/track/shared/{token}").get_json()
    assert after["tracking"]["state"] == "CANCELLED" and after["tracking"]["position"] is None
    assert client.post(f"/api/ambulance/bookings/{booking_id}/share", headers=patient["headers"]).status_code == 409


def test_gps_updates_are_rate_limited(client, monkeypatch):
    _patient, driver, booking_id, _ = _accepted(client)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    for _ in range(40):
        assert _gps(client, driver, booking_id).status_code == 200
    blocked = _gps(client, driver, booking_id)
    assert blocked.status_code == 429 and blocked.get_json()["error_code"] == "RATE_LIMITED"


def test_demo_tracking_is_separate_and_the_demo_fleet_is_never_verified(client):
    # Seeded demo fleet is labelled simulated, not verified.
    with get_db_session() as db:
        assert db.get(AmbulanceProvider, "prov-mock-1").verification_status == SIMULATED_STATUS
        assert db.get(AmbulanceDriver, "drv-1").is_verified is False
        for unit_id in ("amb-1", "amb-2", "amb-3", "amb-4"):
            unit = db.get(AmbulanceUnit, unit_id)
            assert unit.is_mock_data and not unit.is_verified and unit.verification_status == SIMULATED_STATUS
        # Exact-match correction of an old "verified" demo value is applied and idempotent.
        unit = db.get(AmbulanceUnit, "amb-2")
        unit.verification_status, unit.is_verified = "verified", True
    apply_demo_identity_corrections(sql=True, documents=False)
    apply_demo_identity_corrections(sql=True, documents=False)
    with get_db_session() as db:
        unit = db.get(AmbulanceUnit, "amb-2")
        assert unit.verification_status == SIMULATED_STATUS and unit.is_verified is False

    nearby = client.get("/api/ambulances/nearby?available_only=false").get_json()["ambulances"]
    demo = [a for a in nearby if a["id"] in {"amb-1", "amb-2", "amb-3", "amb-4"}]
    assert demo and all(a["is_simulated"] and not a["is_verified"] for a in demo)
    super_admin = _account("super_admin")
    refused = client.patch("/api/ambulance/providers/prov-mock-1/verify", headers=super_admin["headers"], json={"decision": "verified"})
    assert refused.status_code == 409 and refused.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"
    assert client.patch("/api/ambulance/drivers/drv-1/verify", headers=super_admin["headers"], json={"decision": "verified"}).status_code == 409

    # Real booking options never offer demo units; the legacy SOS DEMO never takes a genuine unit.
    genuine = _driver(lat=12.9785, lng=77.6409)  # right next to the SOS point
    patient = _account("patient")
    options = client.get("/api/ambulance/bookings/options?lat=12.9784&lng=77.6408", headers=patient["headers"]).get_json()
    assert not {"amb-1", "amb-2", "amb-3", "amb-4"} & {a["id"] for a in options["ambulances"]}
    firebase_gw.store.set_doc("ambulances", genuine["unit_id"], {"id": genuine["unit_id"], "lat": 12.9785, "lng": 77.6409, "is_available": True, "vehicle_number": "REAL", "driver_name": "Real"})
    sos = client.post("/api/emergency/request", headers=patient["headers"], json={"lat": 12.9784, "lng": 77.6408, "ambulance_id": genuine["unit_id"]})
    trip = sos.get_json()["trip"]
    assert trip["ambulance_id"] != genuine["unit_id"]
    assert trip["demo_only"] is True and trip["tracking_mode"] == "DEMO_TRACKING" and trip["gps_source"] == "simulated_demo"
    assert trip["hospital_is_simulated"] is True and trip["hospital_lat"] is not None
    # Demo GPS pushes to a demo unit are always labelled DEMO, even when they claim to be real.
    demo_push = client.put(
        f"/api/ambulance/{trip['ambulance_id']}/location", headers=super_admin["headers"],
        json={"lat": 12.976, "lng": 77.639, "gps_source": "browser_gps"},
    )
    assert demo_push.status_code == 200 and demo_push.get_json()["ambulance"]["gps_label"] == "DEMO / SIMULATED"
    # Simulation is refused for anything that is not a DEMO session.
    firebase_gw.store.set_doc("trips", trip["id"], {"demo_only": False}, merge=True)
    refused_sim = client.post(f"/api/emergency/trip/{trip['id']}/simulate", headers=patient["headers"], json={"mode": "step"})
    assert refused_sim.status_code in {403, 409}
    firebase_gw.store.set_doc("trips", trip["id"], {"demo_only": True}, merge=True)
    client.patch(f"/api/trip/{trip['id']}/status", headers=super_admin["headers"], json={"status": "completed"})


@pytest.fixture(autouse=True)
def _fresh_route_cache():
    tracking.clear_route_cache()
    yield


def test_live_connection_accepts_the_site_itself_but_no_other_website(client):
    url = "/socket.io/?EIO=4&transport=polling"

    def connect(origin, **headers):
        return client.get(url, headers={"Origin": origin, **headers}, base_url="http://smartcare.example").status_code

    assert connect("http://smartcare.example") == 200
    assert connect("https://smartcare.example") == 200  # https ends at the hosting proxy
    assert connect("https://www.smartcare.example", **{"X-Forwarded-Host": "www.smartcare.example"}) == 200
    assert connect(settings.CORS_ORIGINS[0]) == 200
    for other in ("https://evil.example", "https://smartcare.example.evil.example", "null"):
        assert connect(other) == 400, other


def test_new_hospital_gets_the_drivers_that_used_its_staff_code(client):
    tag = uuid.uuid4().hex[:6]

    def sign_up(role, **extra):
        body = {"role": role, "full_name": f"Link {role}", "email": f"link-{role}-{tag}@example.org", "password": PASSWORD, **extra}
        res = client.post("/api/auth/register", json=body)
        assert res.status_code == 201, res.get_json()
        return {"Authorization": f"Bearer {res.get_json()['access_token']}"}

    admin = sign_up("hospital_admin", hospital_name=f"Link Hospital {tag}", city="Bengaluru")
    account = client.get("/api/admin/hospital-dashboard", headers=admin).get_json()["hospital"]
    driver = sign_up("ambulance_driver", invite_code=account["invite_code"])
    licence = client.post("/api/ambulance/drivers/register", headers=driver, json={"license_number": f"LINK-{tag}"}).get_json()["driver"]["id"]

    # Before the profile exists nothing may be saved "for nobody": the administrator is told what is missing.
    early = client.post("/api/ambulance/register", headers=admin, json={"vehicle_number": f"LK {tag}", "hospital_id": account["id"]})
    assert early.status_code == 409 and early.get_json()["error_code"] == "HOSPITAL_PROFILE_MISSING"
    early = client.post("/api/ambulance/drivers/register", headers=admin, json={"full_name": "Some One", "license_number": f"LK2-{tag}", "hospital_id": account["id"]})
    assert early.status_code == 409 and early.get_json()["error_code"] == "HOSPITAL_PROFILE_MISSING"

    form = {"name": f"Link Hospital {tag}", "state": "Karnataka", "city": "Bengaluru", "pincode": "560001"}
    for bad in ({"latitude": "north", "longitude": 77}, {"latitude": 12.9}, {"latitude": 0, "longitude": 0}, {"latitude": 120, "longitude": 77}):
        assert client.post("/api/hfr/hospitals/register", headers=admin, json={**form, **bad}).status_code == 422, bad
    res = client.post("/api/hfr/hospitals/register", headers=admin, json={**form, "latitude": "12.97", "longitude": "77.59"})
    assert res.status_code == 201, res.get_json()
    hospital_id = res.get_json()["hospital_id"]
    with get_db_session() as db:
        assert db.get(Hospital, hospital_id).legacy_hospital_id == account["id"]
        assert db.get(AmbulanceDriver, licence).hospital_id == hospital_id

    drivers = client.get("/api/ambulance/drivers", headers=admin).get_json()["drivers"]
    assert [d["id"] for d in drivers] == [licence]
    assert client.patch(f"/api/ambulance/drivers/{licence}/verify", headers=admin, json={"decision": "verified"}).status_code == 200


def test_real_drivers_and_their_positions_are_not_public(client):
    driver = _driver()

    def unit(res):
        assert res.status_code == 200
        return next(a for a in res.get_json()["ambulances"] if a["id"] == driver["unit_id"])

    near = "/api/ambulances/nearby?lat=12.97&lng=77.59&radius_km=5"
    anonymous = [
        unit(client.get("/api/emergency/fleet/public")),
        unit(client.get(near)),
        unit(client.get(near, headers={"Authorization": "Bearer not-a-real-token"})),
    ]
    for seen in anonymous:
        assert seen["is_available"] is True
        assert all(seen[key] is None for key in ("driver_id", "driver_name", "lat", "lng", "current_trip_id"))
        assert "contact_phone" not in seen and "60001" not in seen["driver_phone"]
    # The fictional demo vehicles may be shown moving on the public demonstration map.
    public = client.get("/api/emergency/fleet/public").get_json()["ambulances"]
    assert all(a["lat"] is not None for a in public if a["id"] in {"amb-1", "amb-2", "amb-3"})

    signed_in = unit(client.get(near, headers=_account("patient")["headers"]))
    assert signed_in["driver_name"] == "Stage6 Test Driver" and signed_in["lat"] is not None
