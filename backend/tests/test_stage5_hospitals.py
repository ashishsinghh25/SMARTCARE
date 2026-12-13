"""Stage 5: honest hospital / doctor data (GENUINE_VERIFIED / GENUINE_UNVERIFIED / SIMULATED_DEMO).

Seeded demo hospitals carry no government-format IDs, never report "verified", cannot be verified by
anyone, and stay usable for demo bookings with a clear SIMULATED label. Older databases are corrected
in place, but only where a field still holds the exact old seeded value.
"""
from app.db.demo_identity import (
    DEMO_REFERENCE_TYPE,
    LEGACY_HFR_FACILITY_IDS,
    LEGACY_IDENTIFIER_AUTHORITY,
    LEGACY_MOCK_ACCREDITATIONS,
    LEGACY_VERIFICATION_NOTE,
    SIMULATED_STATUS,
    apply_demo_identity_corrections,
)
from app.db.models import Doctor, Hospital, HospitalFacilityIdentifier, HospitalSpecialty, HospitalVerification
from app.db.session import get_db_session
from app.services.firebase_service import firebase_gw
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL, day

PATIENT = "demo.patient@example.org"
HOSPITAL_ADMIN = "demo.hospital@example.org"


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_seeded_hospitals_are_simulated_without_government_ids(client):
    with get_db_session() as db:
        for index in range(1, 7):
            h = db.get(Hospital, f"hfr-hosp-{index}")
            assert h is not None and h.is_mock_data
            assert h.hfr_facility_id is None
            assert h.is_verified is False and h.verification_status == SIMULATED_STATUS
            assert h.accreditation_info not in LEGACY_MOCK_ACCREDITATIONS
            assert "nabh_certificate_no" not in (h.accreditation_info or {})  # no mock feed wrote one
            ident = db.get(HospitalFacilityIdentifier, f"ident-{index}")
            assert ident.identifier_type == DEMO_REFERENCE_TYPE and ident.identifier_value.startswith("DEMO-")
        assert db.query(Doctor).filter(Doctor.hospital_id.like("hfr-hosp-%"), Doctor.is_verified.is_(True)).count() == 0

    detail = client.get("/api/hfr/hospitals/hfr-hosp-1").get_json()
    hosp = detail["hospital"]
    assert hosp["data_classification_code"] == "SIMULATED_DEMO" and hosp["is_simulated"] is True
    assert hosp["is_verified"] is False and hosp["hfr_facility_id"] is None
    assert hosp["accreditation_info"] == {}
    assert all(i["identifier_type"] != "ABDM_HFR_ID" for i in detail["identifiers"])
    assert detail["emergency_services"]["capacity_label"].startswith("SIMULATED DEMO")

    search = client.get("/api/hfr/hospitals/search?per_page=50").get_json()
    for card in search["hospitals"]:
        if card["registry_info"]["is_mock_data"]:
            assert card["data_classification_code"] == "SIMULATED_DEMO"
            assert card["smartcare_verified_data"]["is_verified"] is False
            assert card["hfr_facility_id"] is None

    store_h = client.get("/api/hospitals/hosp-1").get_json()
    assert store_h["hospital"]["verification_badge"] == "SIMULATED DEMO"
    assert store_h["hospital"]["is_verified"] is False
    assert store_h["hospital"].get("registration_number", "") == ""
    assert store_h["doctors"] and all(d["is_simulated"] and d["is_bookable"] and not d["is_verified"] for d in store_h["doctors"])


def test_legacy_seed_values_are_corrected_only_when_exact(client):
    # Put the old seeded values back on hospital 2, and an admin-edited value on hospital 3.
    with get_db_session() as db:
        h2 = db.get(Hospital, "hfr-hosp-2")
        h2.is_verified = True
        h2.verification_status = "verified"
        h2.hfr_facility_id = LEGACY_HFR_FACILITY_IDS[2]
        h2.accreditation_info = dict(LEGACY_MOCK_ACCREDITATIONS[1])
        ident = db.get(HospitalFacilityIdentifier, "ident-2")
        ident.identifier_type, ident.identifier_value = "ABDM_HFR_ID", LEGACY_HFR_FACILITY_IDS[2]
        ident.issuing_authority, ident.verified_status, ident.is_primary = LEGACY_IDENTIFIER_AUTHORITY, "verified", True
        ver = db.get(HospitalVerification, "ver-2")
        ver.verification_status, ver.review_notes, ver.abdm_registry_match = "verified", LEGACY_VERIFICATION_NOTE, True
        spec = db.get(HospitalSpecialty, "spec-2-0")
        spec.specialty_code, spec.source_type, spec.is_verified = f"HFR-{spec.specialty_name[:4].upper()}", "hfr_registry", True
        db.get(Doctor, "hfr-doc-2-0").is_verified = True
        h3 = db.get(Hospital, "hfr-hosp-3")
        h3.accreditation_info = {"note": "edited by a person"}
    firebase_gw.store.set_doc("hospitals", "hosp-2", {"is_verified": True, "verification_status": "verified", "registration_number": "KA-BLR-102", "rating": 4.5}, merge=True)

    report = apply_demo_identity_corrections()
    changed = {(item.get("table") or item.get("collection"), item["id"]) for item in report}
    assert ("hospitals", "hfr-hosp-2") in changed and ("hospital_facility_identifiers", "ident-2") in changed
    assert ("hospital_verification", "ver-2") in changed and ("doctors", "hfr-doc-2-0") in changed

    with get_db_session() as db:
        h2 = db.get(Hospital, "hfr-hosp-2")
        assert (h2.is_verified, h2.verification_status, h2.hfr_facility_id, h2.accreditation_info) == (False, SIMULATED_STATUS, None, {})
        assert db.get(HospitalFacilityIdentifier, "ident-2").identifier_type == DEMO_REFERENCE_TYPE
        assert db.get(HospitalVerification, "ver-2").verification_status == SIMULATED_STATUS
        assert db.get(HospitalSpecialty, "spec-2-0").specialty_code.startswith("DEMO-")
        assert db.get(Doctor, "hfr-doc-2-0").is_verified is False
        # Not the old seeded value: left alone.
        assert db.get(Hospital, "hfr-hosp-3").accreditation_info == {"note": "edited by a person"}
    doc = firebase_gw.store.get_doc("hospitals", "hosp-2")
    assert (doc["is_verified"], doc["verification_status"], doc["registration_number"], doc["rating"]) == (False, SIMULATED_STATUS, "", None)

    # Idempotent: a second run changes nothing.
    assert apply_demo_identity_corrections() == []
    with get_db_session() as db:
        db.get(Hospital, "hfr-hosp-3").accreditation_info = {}


def test_simulated_records_can_never_be_verified(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    res = client.patch("/api/doctors/doc-1/verify", headers=admin)
    assert res.status_code == 409 and res.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"

    res = client.patch(
        "/api/admin/hospitals/hosp-1/verify",
        headers=admin,
        json={"nationwide_status": "Hospital verified", "evidence_reference": "https://example.org/evidence"},
    )
    assert res.status_code == 422 and res.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"

    for decision in ("verified", "rejected"):
        res = client.post(
            "/api/hfr/hospitals/hfr-hosp-1/verify",
            headers=admin,
            json={"decision": decision, "evidence_reference": "https://example.org/evidence"},
        )
        assert res.status_code == 422 and res.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"

    res = client.patch(
        "/api/admin/staff/doctor/hfr-doc-1-0/verify",
        headers=admin,
        json={"verification_aspect": "affiliation", "status": "verified", "evidence_reference": "https://example.org/e"},
    )
    assert res.status_code == 409 and res.get_json()["error_code"] == "SIMULATED_RECORD_NOT_VERIFIABLE"

    with get_db_session() as db:
        assert db.get(Hospital, "hfr-hosp-1").verification_status == SIMULATED_STATUS
    assert firebase_gw.store.get_doc("doctor_profiles", "doc-1")["is_verified"] is False

    overview = client.get("/api/admin/overview", headers=admin).get_json()
    assert all(not h.get("is_simulated") for h in overview["pending_hospitals"])
    assert all(not d.get("is_simulated") for d in overview["pending_doctors"])
    assert overview["analytics"]["simulated_hospitals"] >= 3


def test_doctor_discovery_filters_and_labels(client):
    listed = client.get("/api/doctors").get_json()["doctors"]
    demo = next(d for d in listed if d["id"] == "doc-1")
    assert demo["is_simulated"] and demo["is_bookable"] and demo["is_verified"] is False
    assert demo["data_classification_code"] == "SIMULATED_DEMO"

    assert [d["id"] for d in client.get("/api/doctors?verification=verified").get_json()["doctors"]] == [
        d["id"] for d in listed if d["data_classification_code"] == "GENUINE_VERIFIED"
    ]
    assert any(d["id"] == "doc-1" for d in client.get("/api/doctors?verification=simulated&city=Bengaluru").get_json()["doctors"])
    assert not any(d["id"] == "doc-1" for d in client.get("/api/doctors?max_fee=100").get_json()["doctors"])
    assert any(d["id"] == "doc-1" for d in client.get("/api/doctors?max_fee=800&mode=online").get_json()["doctors"])
    assert not any(d["id"] == "doc-1" for d in client.get("/api/doctors?city=Chennai").get_json()["doctors"])
    assert client.get("/api/doctors?max_fee=abc").status_code == 422
    assert client.get("/api/doctors?mode=teleport").status_code == 422

    # Demo booking still works with the simulated doctor.
    patient = _hdr(client, PATIENT)
    res = client.post("/api/appointments/reserve", headers=patient, json={"doctor_id": "doc-1", "appointment_date": day(80), "slot_time": "10:30"})
    assert res.status_code == 200, res.get_json()


def test_unified_profile_accepts_both_ids_and_is_honest(client):
    by_doc = client.get("/api/hospitals/hosp-1/profile")
    by_sql = client.get("/api/hospitals/hfr-hosp-1/profile")
    assert by_doc.status_code == 200 and by_sql.status_code == 200
    a, b = by_doc.get_json(), by_sql.get_json()
    assert a["hospital"]["store_id"] == b["hospital"]["store_id"] == "hosp-1"
    assert a["hospital"]["registry_id"] == b["hospital"]["registry_id"] == "hfr-hosp-1"

    h = a["hospital"]
    assert h["data_classification_code"] == "SIMULATED_DEMO" and h["is_verified"] is False
    assert h["verification_badge"] == "SIMULATED DEMO" and h["hfr_facility_id"] is None
    assert a["data_notice"].startswith("SIMULATED DEMO DATA")
    assert a["reviews"]["available"] is False and a["reviews"]["items"] == []
    assert a["overview"]["capacity"]["is_simulated"] is True
    assert a["overview"]["capacity"]["label"].startswith("SIMULATED DEMO")
    assert a["location"]["google_directions_url"].startswith("https://www.google.com/maps/dir/")
    assert a["actions"]["ambulance"]["available"] is False  # simulated: no real ambulance booking
    assert a["actions"]["appointment"]["available"] is True and a["actions"]["appointment"]["is_demo"] is True

    names = [d["full_name"] for d in a["doctors"]]
    assert names.count("Dr. Vikram Rao") == 1  # the same demo doctor is not listed twice
    assert all(d["is_simulated"] and not d["is_verified"] and d["registration_number"] == "" for d in a["doctors"])
    assert a["departments"] and a["facilities"]
    assert client.get("/api/hospitals/does-not-exist/profile").status_code == 404

    # Registry-only demo hospital (no linked document)
    c = client.get("/api/hospitals/hfr-hosp-5/profile").get_json()
    assert c["hospital"]["store_id"] is None and c["hospital"]["is_simulated"] is True
    assert c["doctors"] and all(d["is_simulated"] for d in c["doctors"])


def test_hospital_admin_edits_own_profile_only(client):
    admin = _hdr(client, HOSPITAL_ADMIN)
    hours = {"monday": "09:00-17:00", "sunday": "Closed", "emergency": "24x7"}
    res = client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"opening_hours": hours})
    assert res.status_code == 200, res.get_json()
    profile = client.get("/api/hospitals/hfr-hosp-1/profile").get_json()
    assert profile["hospital"]["opening_hours"] == hours

    # Demo hospital: fictional contact details are locked.
    res = client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"phone": "+91 98765 43210"})
    assert res.status_code == 422 and res.get_json()["error_code"] == "SIMULATED_CONTACT_LOCKED"
    # Not their hospital
    res = client.patch("/api/hospitals/hosp-2/profile", headers=admin, json={"opening_hours": hours})
    assert res.status_code == 403
    # Validation
    assert client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"opening_hours": {"funday": "x"}}).status_code == 422
    assert client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"opening_hours": {"monday": "<script>"}}).status_code == 422
    assert client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"name": "New"}).status_code == 422
    patient = _hdr(client, PATIENT)
    assert client.patch("/api/hospitals/hosp-1/profile", headers=patient, json={"opening_hours": hours}).status_code == 403
    # Clearing works
    assert client.patch("/api/hospitals/hosp-1/profile", headers=admin, json={"opening_hours": {}}).status_code == 200
    assert client.get("/api/hospitals/hosp-1/profile").get_json()["hospital"]["opening_hours"] is None


def test_hospital_dashboard_uses_managed_ids(client):
    admin = _hdr(client, HOSPITAL_ADMIN)
    body = client.get("/api/admin/hospital-dashboard", headers=admin).get_json()
    assert {"hosp-1", "hfr-hosp-1"} <= set(body["managed_hospital_ids"])
    assert body["hospital"]["id"] == "hosp-1" and body["hospital"]["is_simulated"] is True
    assert body["registry_hospital"]["id"] == "hfr-hosp-1"


def _generator():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "generate_demo_hospitals.py"
    spec = importlib.util.spec_from_file_location("generate_demo_hospitals", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_generator_is_dry_run_by_default_idempotent_and_labelled(client):
    from app.db.demo_identity import REAL_INSTITUTION_MARKERS
    from app.db.models import HospitalStaff

    gen = _generator()
    with get_db_session() as db:
        dry = gen.generate(db, 3, 4, start=9001, apply=False)
    assert dry["hospitals_new"] == 3 and dry["staff_new"] == 12
    with get_db_session() as db:
        assert db.get(Hospital, "demo-hosp-9001") is None  # dry run wrote nothing

    with get_db_session() as db:
        first = gen.generate(db, 3, 4, start=9001, apply=True)
    with get_db_session() as db:
        again = gen.generate(db, 3, 4, start=9001, apply=True)
    assert first["hospitals_new"] == 3 and first["staff_new"] == 12
    assert again["hospitals_new"] == 0 and again["staff_new"] == 0 and again["staff_existing"] == 12

    with get_db_session() as db:
        h = db.get(Hospital, "demo-hosp-9001")
        assert h.is_mock_data and not h.is_verified and h.verification_status == SIMULATED_STATUS and h.hfr_facility_id is None
        assert "(DEMO 9001)" in h.name and h.email.endswith("@example.org") and h.phone.startswith("+91-00000-")
        assert not any(marker in h.name for marker in REAL_INSTITUTION_MARKERS)
        staff = db.query(HospitalStaff).filter(HospitalStaff.hospital_id == "demo-hosp-9001").all()
        assert len(staff) == 4
        assert all(s.full_name.endswith("(DEMO)") and s.data_classification == "SIMULATED_DEMO" for s in staff)
        assert all(s.contact.startswith("+91-00000-") and s.professional_registration_number == "" for s in staff)

    profile = client.get("/api/hospitals/demo-hosp-9001/profile").get_json()
    assert profile["hospital"]["is_simulated"] is True and profile["hospital"]["is_verified"] is False
    assert len(profile["staff"]) == 4 and all(s["is_simulated"] for s in profile["staff"])
    assert {"role", "department", "designation", "contact", "employment_status", "hospital_id"} <= set(profile["staff"][0])

    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    staff_id = profile["staff"][0]["id"]
    res = client.patch(
        f"/api/admin/staff/staff/{staff_id}/verify",
        headers=admin,
        json={"verification_aspect": "staff_identity", "status": "verified", "evidence_reference": "https://example.org/e"},
    )
    assert res.status_code == 409


def _xlsx(rows):
    """Build a tiny .xlsx in memory: first row column names, shared + inline strings, a number."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    shared = []
    sheet_rows = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif c % 2:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
            else:
                shared.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
        sheet_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="H" sheetId="1" r:id="rId1"/></sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        zf.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}">' + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared) + "</sst>")
        zf.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    return buf.getvalue()


def test_excel_import_preview_and_error_report(client):
    import base64
    import io

    from app.utils.xlsx_reader import read_xlsx_rows

    header = ["Hospital_Name", "State", "District", "City", "Address_Original_First_Line", "Pincode", "Hospital_Category", "source_record_id", "source_url"]
    workbook = _xlsx(
        [
            header,
            ["Excel Valley Clinic", "Bihar", "Patna", "Patna", "Station Road", 800001, "Clinic", "xlsx-test-001", "https://data.gov.in/resource/test-hospital-directory"],
            ["Bad State Clinic", "Atlantis", "X", "Y", "Main Rd", 123456, "Clinic", "xlsx-test-002", "https://data.gov.in/resource/test-hospital-directory"],
        ]
    )
    rows, error = read_xlsx_rows(workbook)
    assert error is None and len(rows) == 2 and rows[0]["Pincode"] == "800001" and rows[0]["City"] == "Patna"
    assert read_xlsx_rows(b"not a zip")[1].startswith("The file is not a valid .xlsx")

    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    res = client.post(
        "/api/admin/hospitals/import",
        headers=admin,
        json={"source_name": "ogd_directory", "file_format": "xlsx", "raw_base64": base64.b64encode(workbook).decode(), "dry_run": True},
    )
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["dry_run"] is True and body["imported_count"] == 1 and body["rejected_count"] == 1
    assert body["rejected_rows"][0]["row_number"] and body["rejected_rows"][0]["reason"]

    # The same file as a multipart upload
    res = client.post(
        "/api/admin/hospitals/import",
        headers=admin,
        data={"file": (io.BytesIO(workbook), "hospitals.xlsx"), "source_name": "ogd_directory", "dry_run": "true"},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200 and res.get_json()["imported_count"] == 1
    bad = client.post("/api/admin/hospitals/import", headers=admin, json={"file_format": "xlsx", "raw_base64": "%%%", "dry_run": True})
    assert bad.status_code == 422


def test_mock_registry_and_feeds_never_store_government_ids(client):
    admin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    res = client.post("/api/hfr/sync", headers=admin, json={"state": "Telangana"})
    assert res.status_code == 200 and res.get_json()["is_mock_data"] is True
    with get_db_session() as db:
        mock_rows = db.query(Hospital).filter(Hospital.is_mock_data.is_(True)).all()
        assert mock_rows and all(h.hfr_facility_id is None for h in mock_rows)
        assert all(not h.is_verified for h in mock_rows)
        assert all("nabh_certificate_no" not in (h.accreditation_info or {}) for h in mock_rows)
        assert db.query(HospitalFacilityIdentifier).join(Hospital).filter(
            Hospital.is_mock_data.is_(True), HospitalFacilityIdentifier.identifier_type == "ABDM_HFR_ID"
        ).count() == 0


def test_the_four_more_demo_doctors_are_labelled_and_bookable(client):
    """They are fictional, can never be verified, take appointments, and the demo hospital sees these."""
    doctors = {d["id"]: d for d in client.get("/api/doctors").get_json()["doctors"]}
    assert {"doc-1", "doc-2", "doc-3", "doc-4", "doc-5"} <= set(doctors)
    for doctor_id in ("doc-2", "doc-3", "doc-4", "doc-5"):
        doctor = doctors[doctor_id]
        assert doctor["is_simulated"] is True and not doctor["is_verified"] and not doctor["online_enabled"]
        assert not doctor.get("medical_registration_number") and not doctor.get("rating")
    admin = _hdr(client, HOSPITAL_ADMIN)
    assert client.patch("/api/doctors/doc-5/verify", headers=admin).status_code >= 400
    assert firebase_gw.store.get_doc("doctor_profiles", "doc-5")["is_verified"] is False

    patient = _hdr(client, PATIENT)
    slot = {"doctor_id": "doc-5", "appointment_date": day(81), "slot_time": "09:30"}
    assert client.post("/api/appointments/reserve", headers=patient, json=slot).status_code == 200
    order = client.post("/api/payments/create-order", headers=patient, json={"doctor_id": "doc-5"}).get_json()["payment"]
    paid = client.post(
        "/api/payments/verify",
        headers=patient,
        json={"payment_id": order["id"], "razorpay_order_id": order["razorpay_order_id"], "razorpay_payment_id": "pay_test_1", "razorpay_signature": "test_verified_sig"},
    )
    assert paid.status_code == 200
    booked = client.post("/api/appointments/book", headers=patient, json={**slot, "visit_type": "in_person", "payment_id": order["id"]})
    assert booked.status_code == 201, booked.get_json()
    appointment = booked.get_json()["appointment"]
    assert appointment["doctor_name"] == "Dr. Priya Sharma"
    assert any(a["id"] == appointment["id"] for a in client.get("/api/appointments", headers=admin).get_json()["appointments"])
    assert client.patch(f"/api/appointments/{appointment['id']}/respond", headers=admin, json={"action": "accept"}).status_code == 200
    assert client.patch(f"/api/appointments/{appointment['id']}/cancel", headers=patient, json={}).status_code == 200
