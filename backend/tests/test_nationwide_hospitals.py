import io
import json


def _login_super_admin(client):
    res = client.post("/api/auth/login", json={"identifier": "test.superadmin@example.org", "password": "SmartCare@2026"})
    assert res.status_code == 200
    return res.get_json()["access_token"]


def test_india_states_and_districts_cover_all_28_states_and_8_uts(client):
    res = client.get("/api/hospitals/states")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total_states"] == 28
    assert data["total_union_territories"] == 8
    assert data["total_entries"] == 36

    # Check representative State & UT district lookups
    dist_bihar = client.get("/api/hospitals/districts?state=Bihar")
    assert dist_bihar.status_code == 200
    assert any(d["district_name"] == "Patna" for d in dist_bihar.get_json()["districts"])

    dist_ladakh = client.get("/api/hospitals/districts?state=Ladakh")
    assert dist_ladakh.status_code == 200
    names = {d["district_name"] for d in dist_ladakh.get_json()["districts"]}
    assert {"Leh", "Kargil"}.issubset(names)


def test_nationwide_csv_preview_import_duplicate_guard_and_verification(client):
    token = _login_super_admin(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Dry-run preview with 1 valid row, 1 invalid state row, 1 out-of-India coordinate row
    csv_payload = "\n".join(
        [
            "Hospital_Name,State,District,City,Address_Original_First_Line,Pincode,Telephone,Hospital_Care_Type,Hospital_Category,Specialties,source_record_id,source_url,latitude,longitude,hfr_facility_id",
            "Patna Public Heart Care,Bihar,Patna,Patna,Bailey Road Sector 4,800014,06122223344,Government,Tertiary Care Hospital,\"Cardiology;Emergency Medicine\",ogd-test-001,https://data.gov.in/resource/test-hospital-directory,25.6093,85.1235,UNVERIFIED-CLAIM-TEST",
            "Unknown Territory Clinic,Atlantis,Unknown,City,Main Rd,123456,,Private,Clinic,General Medicine,ogd-test-002,https://data.gov.in/resource/test-hospital-directory,,,",
            "Invalid Pin Hospital,Kerala,Ernakulam,Kochi,MG Road,560,04842350000,Private,Hospital,General Medicine,ogd-test-003,https://data.gov.in/resource/test-hospital-directory,,,",
        ]
    )

    preview = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={"source_name": "ogd_directory", "file_format": "csv", "raw_content": csv_payload, "dry_run": True},
    )
    assert preview.status_code == 200
    pdata = preview.get_json()
    assert pdata["dry_run"] is True
    assert pdata["imported_count"] == 1
    assert pdata["rejected_count"] == 2
    assert pdata["assigned_status"] == "Source listed"

    # 2. Commit import
    commit = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={"source_name": "ogd_directory", "file_format": "csv", "raw_content": csv_payload, "dry_run": False},
    )
    assert commit.status_code == 200
    cdata = commit.get_json()
    assert cdata["dry_run"] is False
    assert cdata["imported_count"] == 1
    assert cdata["batch_id"] is not None

    # 3. Search newly imported non-mock hospital across nationwide endpoint
    search = client.get("/api/hospitals?state=Bihar&district=Patna&include_mock=false")
    assert search.status_code == 200
    h_list = search.get_json()["hospitals"]
    assert len(h_list) >= 1
    hosp = next(h for h in h_list if h["name"] == "Patna Public Heart Care")
    assert hosp["nationwide_status"] == "Source listed"
    assert hosp["ownership_type"] == "Government"
    assert hosp["hfr_facility_id"] == "Not available"
    # Unsupplied beds must be honestly rendered as "Not available"
    assert hosp["bed_capacity"] == "Not available"

    map_results = client.get(
        "/api/maps/hospitals/nearby?lat=25.6093&lng=85.1235&radius_km=5&include_mock=false"
    )
    map_hospital = next(
        item for item in map_results.get_json()["hospitals"]
        if item["id"] == hosp["id"]
    )
    assert map_hospital["record_classification"] == "UNVERIFIED"
    assert map_hospital["is_verified"] is False
    assert map_hospital["hfr_facility_id"] is None

    mock_map_detail = client.get("/api/maps/hospitals/hfr-hosp-2").get_json()["hospital"]
    assert mock_map_detail["record_classification"] == "SIMULATED"
    assert mock_map_detail["is_verified"] is False
    assert mock_map_detail["hfr_facility_id"] is None

    # 4. Name-only collision in same state MUST NOT auto-merge without matching phone/address/PIN/HFR
    name_only_json = [
        {
            "name": "Patna Public Heart Care",
            "state": "Bihar",
            "district": "Gaya",
            "pincode": "823001",
            "address": "Different Campus Road, Gaya",
            "ownership_type": "Government",
            "source_record_id": "ogd-test-004",
            "source_url": "https://data.gov.in/resource/test-hospital-directory",
        }
    ]
    dup_preview = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={"source_name": "ogd_directory", "file_format": "json", "records": name_only_json, "dry_run": True},
    )
    assert dup_preview.status_code == 200
    dp = dup_preview.get_json()
    assert dp["imported_count"] == 1
    assert dp["updated_count"] == 0
    assert dp["duplicate_count"] == 1
    assert "NOT merged" in dp["preview"][0]["duplicate_warning"]

    # 5. Verification status rules: cannot claim ABDM registered without confirmed match
    bad_abdm = client.patch(
        f"/api/admin/hospitals/{hosp['id']}/verify",
        headers=headers,
        json={"nationwide_status": "ABDM registered", "abdm_registry_confirmed": False},
    )
    assert bad_abdm.status_code == 422

    # Valid independent Hospital verified transition
    ok_ver = client.patch(
        f"/api/admin/hospitals/{hosp['id']}/verify",
        headers=headers,
        json={
            "nationwide_status": "Hospital verified",
            "reviewer_notes": "Confirmed via state directory",
            "evidence_reference": "https://health.example.gov.in/hospitals/patna-public-heart-care",
        },
    )
    assert ok_ver.status_code == 200
    assert ok_ver.get_json()["nationwide_status"] == "Hospital verified"

    # 6. Check coverage, import history, outdated & single hospital lookup
    cov = client.get("/api/admin/hospitals/coverage", headers=headers)
    assert cov.status_code == 200
    cov_data = cov.get_json()
    assert cov_data["total_states"] == 28
    assert cov_data["total_union_territories"] == 8
    bihar_row = next(s for s in cov_data["states"] if s["state_name"] == "Bihar")
    assert bihar_row["hospital_verified_count"] >= 1

    prof = client.get(f"/api/hospitals/{hosp['id']}")
    assert prof.status_code == 200
    assert prof.get_json()["hospital"]["nationwide_status"] == "Hospital verified"
    claim = next(
        identifier
        for identifier in prof.get_json()["identifiers"]
        if identifier["identifier_type"] == "ABDM_HFR_CLAIM"
    )
    assert claim["verified_status"] == "pending_verification"


def test_specialties_and_verified_treatments_catalogues(client):
    spec_res = client.get("/api/specialties")
    assert spec_res.status_code == 200
    assert len(spec_res.get_json()["specialties"]) >= 1

    trt_res = client.get("/api/treatments")
    assert trt_res.status_code == 200
    treatments = trt_res.get_json()["treatments"]
    assert len(treatments) >= 1
    # Stage 5: seeded treatments belong to simulated hospitals and are labelled as such.
    assert all(t["is_simulated"] for t in treatments if t["is_mock_data"])
    assert all(t["verified_status"] != "verified" for t in treatments if t["is_simulated"])

    # Searching for an unoffered verified treatment returns empty, not assumed from specialty
    none_res = client.get("/api/hospitals?treatment=GammaKnifeRadiosurgeryNonexistent")
    assert none_res.status_code == 200
    assert none_res.get_json()["hospitals"] == []


def test_sourced_staff_import_and_evidence_separated_from_public_profile(client):
    token = _login_super_admin(client)
    headers = {"Authorization": f"Bearer {token}"}
    hospital_import = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={
            "source_name": "ogd_directory",
            "file_format": "json",
            "dry_run": False,
            "records": [
                {
                    "name": "Source-backed test facility",
                    "state": "Bihar",
                    "district": "Patna",
                    "city": "Patna",
                    "address": "Test record address",
                    "pincode": "800001",
                    "source_record_id": "ogd-test-staff-hospital",
                    "source_url": "https://data.gov.in/resource/test-hospital-directory",
                }
            ],
        },
    )
    assert hospital_import.status_code == 200
    result = client.get(
        "/api/hospitals?q=Source-backed%20test%20facility&include_mock=false&per_page=100"
    )
    hospital = next(
        item for item in result.get_json()["hospitals"]
        if item["name"] == "Source-backed test facility"
    )

    staff_import = client.post(
        "/api/admin/staff/import",
        headers=headers,
        json={
            "source_name": "nmc_registry",
            "file_format": "json",
            "hospital_id": hospital["id"],
            "dry_run": False,
            "records": [
                {
                    "source_record_id": "nmc-test-record-01",
                    "source_url": "https://nmc.example/registry/test-record-01",
                    "full_name": "Test Public Physician",
                    "designation": "Physician",
                    "department": "General Medicine",
                    "qualification": "MBBS",
                    "professional_registration_number": "TEST-REG-001",
                    "public_profile_status": "public",
                    "staff_type": "doctor",
                }
            ],
        },
    )
    assert staff_import.status_code == 200
    assert staff_import.get_json()["imported_count"] == 1, staff_import.get_json()
    profile = client.get(f"/api/hospitals/{hospital['id']}").get_json()
    assert profile["doctors"], profile
    doctor = profile["doctors"][0]
    assert doctor["full_name"] == "Test Public Physician"
    assert doctor["professional_credential_status"] == "pending"
    assert doctor["affiliation_verification_status"] == "pending"
    assert doctor["is_verified"] is False
    assert "medical_registration_number" not in doctor
    assert "phone" not in doctor and "email" not in doctor
    no_evidence = client.patch(
        f"/api/admin/staff/doctor/{doctor['id']}/verify",
        headers=headers,
        json={"verification_aspect": "professional_credential", "status": "verified"},
    )
    assert no_evidence.status_code == 422

    for aspect, url in (
        ("professional_credential", "https://nmc.example/registry/test-record-01"),
        ("affiliation", "https://hospital.example/staff/test-record-01"),
        ("staff_identity", "https://hospital.example/staff/test-record-01"),
    ):
        verified = client.patch(
            f"/api/admin/staff/doctor/{doctor['id']}/verify",
            headers=headers,
            json={
                "verification_aspect": aspect,
                "status": "verified",
                "evidence_reference": url,
            },
        )
        assert verified.status_code == 200

    verified_doctor = client.get(f"/api/hospitals/{hospital['id']}").get_json()["doctors"][0]
    assert verified_doctor["is_verified"] is True
    assert verified_doctor["professional_credential_status"] == "verified"
    assert verified_doctor["affiliation_verification_status"] == "verified"
    summary = client.get("/api/admin/hospital-data/summary", headers=headers).get_json()["metrics"]
    assert summary["source_backed_hospitals"] >= 1
    assert summary["total_sourced_staff"] >= 1
    assert summary["verified_professional_credentials"] >= 1
    assert summary["verified_hospital_affiliations"] >= 1


def test_hospital_import_requires_record_provenance(client):
    token = _login_super_admin(client)
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={
            "source_name": "ogd_directory",
            "file_format": "json",
            "dry_run": True,
            "records": [
                {
                    "name": "Untraceable test record",
                    "state": "Bihar",
                    "district": "Patna",
                    "address": "Test address",
                    "pincode": "800001",
                }
            ],
        },
    )
    assert response.status_code == 200
    result = response.get_json()
    assert result["imported_count"] == 0
    assert result["rejected_count"] == 1
    assert "source_url" in result["rejected_rows"][0]["reason"]

    failed = client.post(
        "/api/admin/hospitals/import",
        headers=headers,
        json={
            "source_name": "ogd_directory",
            "file_format": "json",
            "raw_content": "{invalid json",
            "dry_run": False,
        },
    )
    assert failed.status_code == 422
    assert failed.get_json()["batch_id"]
    summary = client.get("/api/admin/hospital-data/summary", headers=headers).get_json()["metrics"]
    assert summary["failed_import_batches"] == 1
