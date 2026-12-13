"""The real healthcare directory around Sapthagiri College: data file, import, search, honest labels."""
import copy

import pytest

from app.db.models import (
    AmbulanceProvider,
    AmbulanceUnit,
    Hospital,
    HospitalEmergencyService,
    HospitalImportBatch,
    HospitalLocation,
    HospitalSourceRecord,
    HospitalSpecialty,
)
from app.db.session import get_db_session
from app.services.directory_import_service import (
    DEFAULT_DATA_FILE,
    DirectoryDataError,
    core_name,
    distance_km,
    import_directory,
    load_directory,
    validate_directory,
)
from app.services.facility_directory import DIRECTORY_SOURCE_TYPE
from app.services.osm_service import osm_service
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL

CENTRE = "lat=13.0674701&lng=77.5043645"
NEARBY = f"/api/maps/hospitals/nearby?{CENTRE}"
SAPTHAGIRI = "blr-sapthagiri-super-speciality-hospital"
NRR = "blr-nrr-hospital"


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _remove_directory():
    with get_db_session() as db:
        for row in db.query(Hospital).filter(Hospital.source_type == DIRECTORY_SOURCE_TYPE).all():
            db.query(HospitalSourceRecord).filter(HospitalSourceRecord.hospital_id == row.id).delete()
            db.query(HospitalLocation).filter(HospitalLocation.hospital_id == row.id).delete()
            db.delete(row)
        db.query(AmbulanceProvider).filter(AmbulanceProvider.listing_source.is_not(None)).delete()
        db.query(HospitalImportBatch).filter(HospitalImportBatch.source_name == DIRECTORY_SOURCE_TYPE).delete()


@pytest.fixture(scope="module")
def data():
    return load_directory()


@pytest.fixture(scope="module")
def directory(app, data):
    """The directory imported once for this file, then removed so other tests see the usual demo data.

    Tests that need a database without the directory come first in this file.
    """
    with get_db_session() as db:
        summary = import_directory(db, data)
    yield summary
    _remove_directory()


# ---- data file -------------------------------------------------------------------------------------


def test_data_file_is_complete_and_every_place_has_evidence(data):
    places = data["facilities"]
    assert len(places) == len({p["id"] for p in places}) >= 200
    assert sum(p["facility_type"] == "Hospital" for p in places) >= 100
    names = {p["id"]: p["name"] for p in places}
    assert "Sapthagiri" in names[SAPTHAGIRI] and names[NRR] == "NRR Hospital"
    centre = data["centre"]
    for p in places:
        assert distance_km(centre["latitude"], centre["longitude"], p["latitude"], p["longitude"]) <= 10
        assert p["separate_sources"] >= 2 and all(s["url"].startswith("http") and s["checked_at"] for s in p["sources"]), p["id"]
        if p["emergency_24x7"]:
            assert p["emergency_source"].startswith("http"), p["id"]
        assert "doctor" not in " ".join(p.keys())  # no staff are listed
    assert {a["name"].split(",")[0] for a in data["attribution"]} == {"OpenStreetMap contributors", "Overture Maps Foundation"}


def test_ambulance_operators_carry_no_vehicles_or_positions(data):
    operators = data["ambulance_operators"]
    assert operators[0]["phone"] == "108"
    for o in operators:
        assert o["vehicle_registrations"] is None and o["live_gps"] is None
        assert o["evidence"] and o["source_url"].startswith("https://")


def test_broken_files_are_refused(data, tmp_path):
    def problems(change):
        bad = copy.deepcopy(data)
        change(bad)
        return " ".join(validate_directory(bad))

    assert "outside" in problems(lambda d: d["facilities"][0].update(latitude=12.0))
    assert "repeated" in problems(lambda d: d["facilities"].append(d["facilities"][0]))
    assert "fewer than two" in problems(lambda d: d["facilities"][0].update(separate_sources=1))
    assert "without a source page" in problems(lambda d: d["facilities"][0].update(emergency_24x7=True, emergency_source=None))
    assert "not a usable phone" in problems(lambda d: d["facilities"][0].update(phone="+91-00000-12345"))
    assert "must not come from a file" in problems(lambda d: d["ambulance_operators"][0].update(vehicle_registrations=["KA 01 XX 0000"]))
    assert "used for two places" in problems(lambda d: d["facilities"][1]["sources"].append(d["facilities"][0]["sources"][0]))
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(DirectoryDataError):
        load_directory(tmp_path / "bad.json")


# ---- import ----------------------------------------------------------------------------------------


def test_a_hospital_that_already_exists_is_linked_not_duplicated(client, data):
    place = next(p for p in data["facilities"] if p["id"] == NRR)
    try:
        with get_db_session() as db:
            db.add(Hospital(id="own-nrr", name="N R R Hospital" if core_name("N R R Hospital") == core_name("NRR Hospital") else "NRR Hospital",
                            facility_type="Hospital", address="Own address", state="Karnataka", city="Bengaluru",
                            latitude=place["latitude"] + 0.001, longitude=place["longitude"], source_type="hospital_submitted", is_mock_data=False))
        with get_db_session() as db:
            summary = import_directory(db, data)
            assert summary["linked_to_existing"] == [{"id": NRR, "existing_id": "own-nrr", "reason": "same name within 400 m"}]
            assert db.get(Hospital, NRR) is None
            own = db.get(Hospital, "own-nrr")
            assert own.address == "Own address" and own.phone == place["phone"] and own.source_type == "hospital_submitted"
    finally:
        with get_db_session() as db:
            db.query(HospitalSourceRecord).filter(HospitalSourceRecord.hospital_id == "own-nrr").delete()
            row = db.get(Hospital, "own-nrr")
            if row is not None:
                db.delete(row)
        _remove_directory()


def test_command_is_a_dry_run_unless_told_otherwise(client, capsys):
    from scripts.import_healthcare_directory import main

    assert DEFAULT_DATA_FILE.exists()
    assert main([]) == 0
    assert "DRY RUN" in capsys.readouterr().out
    with get_db_session() as db:
        assert db.query(Hospital).filter(Hospital.source_type == DIRECTORY_SOURCE_TYPE).count() == 0


def test_import_adds_real_places_once_and_never_marks_them_verified(directory, data):
    assert len(directory["new"]) == len(data["facilities"]) and not directory["conflicts"]
    with get_db_session() as db:
        again = import_directory(db, data)
        assert not again["new"] and not again["updated"] and not again["operators_new"] and not again["operators_updated"]
        assert again["source_records_added"] == again["specialties_added"] == again["emergency_records_added"] == 0
        rows = db.query(Hospital).filter(Hospital.source_type == DIRECTORY_SOURCE_TYPE).all()
        assert len(rows) == len(data["facilities"])
        assert not any(h.is_verified or h.is_mock_data or h.hfr_facility_id or h.google_place_id or h.bed_capacity_verified for h in rows)
        assert {h.verification_status for h in rows} == {"source_listed"}
        assert db.query(HospitalSourceRecord).filter(HospitalSourceRecord.hospital_id == SAPTHAGIRI).count() >= 5
        assert db.query(Hospital).filter(Hospital.id.like("hfr-hosp-%"), Hospital.is_mock_data.is_(True)).count() == 6
        assert db.query(HospitalEmergencyService).filter(HospitalEmergencyService.hospital_id.like("blr-%")).count() == sum(bool(p["emergency_24x7"]) for p in data["facilities"])


def test_reimport_refreshes_old_values_but_keeps_edits(directory, data):
    changed = copy.deepcopy(data)
    sapthagiri = next(p for p in changed["facilities"] if p["id"] == SAPTHAGIRI)
    nrr = next(p for p in changed["facilities"] if p["id"] == NRR)
    sapthagiri["phone"] = "+91 80 1111 2222"
    nrr["phone"] = "+91 80 3333 4444"
    with get_db_session() as db:
        db.get(Hospital, NRR).phone = "+91 80 9999 8888"  # edited inside SMARTCARE after the import
    with get_db_session() as db:
        summary = import_directory(db, changed)
        assert set(summary["updated"]) == {SAPTHAGIRI, NRR}
        assert db.get(Hospital, SAPTHAGIRI).phone == "+91 80 1111 2222"
        assert db.get(Hospital, NRR).phone == "+91 80 9999 8888"
    with get_db_session() as db:  # back to the real file for the tests that follow
        db.get(Hospital, NRR).phone = next(p["phone"] for p in data["facilities"] if p["id"] == NRR)
        import_directory(db, data)
        assert db.get(Hospital, SAPTHAGIRI).phone == "+91 80 2839 3392"


# ---- search ----------------------------------------------------------------------------------------


def test_nearby_search_by_distance_category_speciality_and_emergency(client, directory):
    near = client.get(f"{NEARBY}&radius_km=3&include_mock=false").get_json()["hospitals"]
    assert [h["distance_km"] for h in near] == sorted(h["distance_km"] for h in near) and near[-1]["distance_km"] <= 3
    ids = [h["id"] for h in near]
    assert SAPTHAGIRI in ids and NRR in ids
    assert not {h["category"] for h in near} & {"pharmacy", "diagnostic"}  # shops and labs only when asked for

    for category in ("pharmacy", "diagnostic", "dental", "clinic", "nursing_home", "government", "hospital"):
        rows = client.get(f"{NEARBY}&radius_km=10&include_mock=false&facility_category={category}").get_json()["hospitals"]
        assert rows, category
        if category != "government":  # government hospitals keep the category "hospital"
            assert {h["category"] for h in rows} == {category}
    assert client.get(f"{NEARBY}&facility_category=spa").status_code == 422

    eyes = client.get(f"{NEARBY}&radius_km=10&include_mock=false&specialty=ophthalmology").get_json()["hospitals"]
    assert len(eyes) > 10 and all("Ophthalmology" in h["specialties"] for h in eyes)

    emergency = client.get(f"{NEARBY}&radius_km=10&include_mock=false&emergency_only=true").get_json()["hospitals"]
    assert {h["emergency_status"] for h in emergency} == {"24x7", "department"}
    assert emergency[0]["id"] == SAPTHAGIRI and emergency[0]["emergency_24x7"] is True


def test_unknown_details_are_null_and_labels_are_honest(client, directory, data):
    by_id = {h["id"]: h for h in client.get(f"{NEARBY}&radius_km=10&include_mock=false&facility_category=all").get_json()["hospitals"]}
    nrr = by_id[NRR]
    assert nrr["emergency_24x7"] is None and nrr["emergency_status"] is None
    assert nrr["website"] is None and nrr["ownership_type"] is None
    assert nrr["is_verified"] is False and nrr["record_classification"] == "UNVERIFIED"
    assert "separate sources, checked 2026-12-12" in nrr["source_label"]
    no_address = next(p for p in data["facilities"] if p["address"] is None and p["facility_type"] == "Clinic")
    assert by_id[no_address["id"]]["address"] is None
    assert nrr["google_maps_url"].startswith("https://www.google.com/maps/search/?api=1&query=13.")

    listing = client.get("/api/hfr/hospitals/search?q=people tree&per_page=50&exclude_simulated=true").get_json()["hospitals"]
    assert "blr-fortis-hospital-yeshwanthpur" in {h["id"] for h in listing}  # found by its former name
    card = next(h for h in listing if h["id"] == "blr-fortis-hospital-yeshwanthpur")
    assert card["smartcare_verified_data"]["is_verified"] is False
    assert card["smartcare_verified_data"]["icu_beds_total"] is None and card["smartcare_verified_data"]["blood_bank_available"] is None


def test_plain_lists_and_counts_leave_out_pharmacies_and_labs(client, directory, data):
    care = sum(p["facility_type"] not in {"Pharmacy", "Diagnostic Centre"} for p in data["facilities"])
    with get_db_session() as db:  # other test files may have registered hospitals in Karnataka
        karnataka_rows = db.query(Hospital).filter(Hospital.state == "Karnataka", Hospital.source_type != DIRECTORY_SOURCE_TYPE)
        demo = karnataka_rows.filter(Hospital.is_mock_data.is_(True)).count()
        others = karnataka_rows.filter(Hospital.is_mock_data.is_(False)).count()
    listed = client.get("/api/hospitals?state=Karnataka&include_mock=false&per_page=5").get_json()
    assert listed["pagination"]["total"] == care + others
    assert client.get("/api/hospitals?category=pharmacy&include_mock=false&per_page=5").get_json()["pagination"]["total"] == 25
    assert client.get("/api/hospitals?q=medplus&include_mock=false&per_page=5").get_json()["pagination"]["total"] > 3
    karnataka = next(s for s in client.get("/api/hospitals/states").get_json()["states"] if s["state_name"] == "Karnataka")
    assert karnataka["hospitals_count"] == care + others + demo
    assert client.get("/api/hfr/hospitals/search?category=spa").status_code == 422


def test_profile_shows_sources_and_no_invented_capacity(client, directory):
    p = client.get(f"/api/hospitals/{SAPTHAGIRI}/profile").get_json()
    assert p["hospital"]["is_verified"] is False and "has not verified it" in p["data_notice"]
    assert p["overview"]["emergency"]["status"] == "24x7" and p["overview"]["emergency"]["emergency_phone"] == "+91 96069 97351"
    assert p["overview"]["emergency"]["blood_bank_available"] is None
    assert p["overview"]["capacity"] is None and p["doctors"] == [] and p["staff"] == []
    assert len(p["sources"]) >= 5 and all(s["url"] and s["checked_at"].startswith("2026-12-12") for s in p["sources"])
    assert p["location"]["google_maps_embed_url"].endswith("output=embed")
    assert p["actions"]["appointment"]["available"] is False and p["actions"]["ambulance"]["available"] is False

    fortis = client.get("/api/hospitals/blr-fortis-hospital-yeshwanthpur/profile").get_json()
    assert fortis["overview"]["emergency"]["emergency_24x7"] is None and fortis["overview"]["emergency"]["status"] == "department"
    assert fortis["hospital"]["former_names"] == ["People Tree Hospital, Yeshwanthpur"]
    nrr = client.get(f"/api/hospitals/{NRR}/profile").get_json()
    assert nrr["overview"]["emergency"] is None and nrr["overview"]["ambulance"]["available"] is None


def test_emergency_finder_puts_close_real_hospitals_first(client, directory):
    res = client.post("/api/maps/emergency-finder", json={"emergency_type": "cardiac", "lat": 13.0674701, "lng": 77.5043645, "radius_km": 50})
    rows = res.get_json()["hospitals"]
    # Eskay (1.6 km) states cardiology and critical care, Sapthagiri (0.4 km) cardiology only.
    assert {rows[0]["id"], rows[1]["id"]} == {"blr-eskay-hospital", SAPTHAGIRI}
    assert next(h for h in rows if h["id"] == SAPTHAGIRI)["phone"] == "+91 96069 97351"
    real = [h["is_mock_data"] for h in rows]
    assert real == sorted(real)  # simulated demo hospitals only after every real one
    assert all(h["emergency_status"] == "24x7" for h in rows)


def test_live_map_results_do_not_repeat_a_known_place(client, directory, data, monkeypatch):
    fortis = next(p for p in data["facilities"] if p["id"] == "blr-fortis-hospital-yeshwanthpur")
    osm_id = next(s["record_id"] for s in fortis["sources"] if s["source"] == "openstreetmap")
    live = {
        "id": "osm-way-1", "osm_id": osm_id, "name": "People Tree Hospitals", "facility_category": "multispecialty", "facility_type": "Hospital",
        "address": "x", "latitude": fortis["latitude"], "longitude": fortis["longitude"], "phone": "", "emergency_24x7": False,
        "specialties": [], "distance_km": 5.8, "source_label": "OpenStreetMap",
    }
    other = {**live, "id": "osm-node-2", "osm_id": "node/2", "name": "Some Other Clinic"}
    monkeypatch.setattr(osm_service, "search_overpass_facilities", lambda **_: {"mode": "overpass_live", "facilities": [dict(live), dict(other)], "error": None})
    rows = client.get(f"{NEARBY}&radius_km=10&include_mock=false").get_json()["hospitals"]
    assert "osm-way-1" not in {h["id"] for h in rows} and "osm-node-2" in {h["id"] for h in rows}


def test_directory_summary(client, directory, data):
    res = client.get("/api/maps/directory").get_json()
    assert res["imported"] and res["total"] == len(data["facilities"]) and res["within_3_km"] >= 30
    assert {c["key"]: c["count"] for c in res["categories"]}["pharmacy"] == 25
    assert res["centre"]["latitude"] == 13.0674701 and "not verified" in res["notice"]


# ---- ambulance operators ---------------------------------------------------------------------------


def test_operators_are_listed_without_vehicles(client, directory):
    body = client.get(f"/api/ambulance/operators?{CENTRE}").get_json()
    rows = body["operators"]
    assert rows[0]["phone"] == "108" and "108 or 112" in body["notice"]
    assert all(o["vehicles"] is None and o["live_gps"] is None and o["source_url"] and o["checked_at"] == "2026-12-12" for o in rows)
    distances = [o["distance_km"] for o in rows[1:] if o["distance_km"] is not None]
    assert distances == sorted(distances) and "Eskay" in rows[1]["name"]
    kaveri = next(o for o in rows if o["id"] == "amb-kaveri")
    assert kaveri["phone"] is None and kaveri["distance_km"] is None and "no phone number" in kaveri["phone_note"]
    assert client.get("/api/ambulance/operators?lat=999&lng=1").status_code == 422
    with get_db_session() as db:
        listed = {p.id for p in db.query(AmbulanceProvider).filter(AmbulanceProvider.listing_source.is_not(None))}
        assert db.query(AmbulanceUnit).filter(AmbulanceUnit.provider_id.in_(listed)).count() == 0


def test_nobody_can_register_a_vehicle_in_a_listed_operators_name(client, directory):
    driver = _hdr(client, "demo.driver@example.org")
    res = client.post("/api/ambulance/register", headers=driver, json={"vehicle_number": "KA 99 ZZ 0001", "provider_id": "amb-karnataka-108"})
    assert res.status_code == 403 and res.get_json()["error_code"] == "FORBIDDEN_OWNERSHIP"


def test_admin_analytics_do_not_count_pharmacies_as_hospitals(client, directory, data):
    res = client.get("/api/admin/analytics", headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL)).get_json()
    count = next(r["count"] for r in res["hospitals_by_state"] if r["state"] == "Karnataka")
    assert count < len(data["facilities"])
    with get_db_session() as db:
        assert db.query(HospitalSpecialty).filter(HospitalSpecialty.hospital_id == SAPTHAGIRI, HospitalSpecialty.is_verified.is_(True)).count() == 0


def test_listed_places_are_not_waiting_for_verification(client, directory):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    overview = client.get("/api/admin/overview", headers=admin).get_json()
    waiting = {h["id"] for h in overview["pending_facilities"]}
    assert not waiting & set(directory["new"]) and not [i for i in waiting if i.startswith("hfr-hosp-")]
    assert overview["analytics"]["listed_places"] == 218 and overview["analytics"]["listed_ambulance_services"] == 16
    with get_db_session() as db:
        listed = db.query(AmbulanceProvider).filter(AmbulanceProvider.listing_source.is_not(None)).first().id
    assert listed not in {p["id"] for p in overview["pending_providers"]}
    refused = client.patch(f"/api/ambulance/providers/{listed}/verify", json={"decision": "verified"}, headers=admin)
    assert refused.status_code == 409 and refused.get_json()["error_code"] == "LISTED_ONLY"
    # A hospital is verified only with evidence
    assert client.post(f"/api/hfr/hospitals/{NRR}/verify", json={"decision": "verified"}, headers=admin).status_code == 422
