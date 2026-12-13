def _admin_headers(client):
    res = client.post("/api/auth/login", json={"identifier": "test.superadmin@example.org", "password": "SmartCare@2026"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def test_multi_source_discovery_dedup_compare_and_merge(client):
    hdr = _admin_headers(client)

    # 1. List all 6 configured sources
    s_res = client.get("/api/aggregation/sources", headers=hdr)
    assert s_res.status_code == 200
    keys = {s["source_key"] for s in s_res.get_json()["sources"]}
    assert {"abdm_hfr", "google_places", "nha_pmjay", "ogd_directory", "nabh_accreditation", "official_website"}.issubset(keys)

    # 2. Run multi-source discovery in Bengaluru
    disc = client.post(
        "/api/aggregation/discover",
        headers=hdr,
        json={"city": "Bengaluru", "state": "Karnataka", "sources": ["google_places", "nabh_accreditation", "nha_pmjay"]},
    )
    assert disc.status_code == 200
    body = disc.get_json()
    assert body["discovered"] >= 4
    assert body["duplicates_flagged"] >= 1

    # 3. Inspect duplicate flagged record via side-by-side compare and merge
    recs = client.get("/api/aggregation/records?status=duplicate_flagged", headers=hdr).get_json()["records"]
    assert len(recs) >= 1
    dup_id = recs[0]["id"]

    cmp_res = client.get(f"/api/aggregation/records/{dup_id}/compare", headers=hdr)
    assert cmp_res.status_code == 200
    assert cmp_res.get_json()["existing_hospital"] is not None

    merge_res = client.post(f"/api/aggregation/records/{dup_id}/import", headers=hdr, json={"mode": "merge"})
    assert merge_res.status_code == 200
    assert merge_res.get_json()["status"] == "merged"

    # 4. Import a genuinely new hospital -> MUST start as pending_review (not auto-verified)
    pend = client.get("/api/aggregation/records?status=pending_import", headers=hdr).get_json()["records"]
    assert len(pend) >= 1
    imp_res = client.post(f"/api/aggregation/records/{pend[0]['id']}/import", headers=hdr, json={"mode": "import_new"})
    assert imp_res.status_code == 200
    new_hosp_id = imp_res.get_json()["hospital_id"]

    detail = client.get(f"/api/hfr/hospitals/{new_hosp_id}").get_json()["hospital"]
    assert detail["is_verified"] is False
    # Stage 5: the development feeds are simulated, so the new hospital is labelled simulated demo data
    # (a genuine source would give "pending_review"); either way it is never auto-verified.
    assert detail["verification_status"] == "simulated_demo"
    assert detail["data_classification_code"] == "SIMULATED_DEMO"
    assert detail["hfr_facility_id"] is None and detail["accreditation_info"] == {}
    assert "name" in detail["field_sources"]

    # 5. Manual correction updates field_sources attribution
    corr = client.patch(
        f"/api/aggregation/hospitals/{new_hosp_id}/correct",
        headers=hdr,
        json={"phone": "+91-80-4999-0000"},
    )
    assert corr.status_code == 200
    detail2 = client.get(f"/api/hfr/hospitals/{new_hosp_id}").get_json()["hospital"]
    assert detail2["field_sources"]["phone"]["source"] == "manual_admin_correction"


def test_disease_specialty_separation_and_scheduled_sync(client):
    hdr = _admin_headers(client)

    # Disease lookup must separate verified treatment hospitals from specialty-only hospitals
    dm = client.get("/api/aggregation/disease-map?q=Coronary")
    assert dm.status_code == 200
    res = dm.get_json()["results"]
    assert len(res) >= 1
    cad = res[0]
    assert "Cardiology" in cad["mapped_specialties"]
    # Stage 5: the seeded hospitals are simulated, so their treatments are listed as demo data and
    # never as verified treatments.
    assert cad["verified_treatment_hospitals"] == []
    assert len(cad["simulated_treatment_hospitals"]) >= 1
    assert all("SIMULATED" in sh["notice"] for sh in cad["simulated_treatment_hospitals"])
    # Ensure specialty-only hospitals carry explicit non-verified disclaimer
    for sh in cad["related_specialty_only_hospitals"]:
        assert "NOT yet verified" in sh["notice"]

    # Scheduled sweep + sync logs check
    sched = client.post("/api/aggregation/schedule/run", headers=hdr)
    assert sched.status_code == 200
    logs = client.get("/api/aggregation/sync-logs", headers=hdr)
    assert logs.status_code == 200
    assert any(l["sync_trigger"] == "scheduled" for l in logs.get_json()["logs"])
