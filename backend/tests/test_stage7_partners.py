"""Stage 7: diagnostic centres, pharmacies, prescription safeguards and organisation verification.

Uses the throw-away test database (conftest.py). All people and organisations are fictional.
"""
import io
import uuid
from datetime import timedelta

import pytest

from app.config.settings import settings
from app.services.firebase_service import firebase_gw
from app.services.partner_service import india_now
from app.services.prescription_rules import ingredients, is_controlled, may_sell_without_prescription, needs_prescription
from app.services.user_service import get_user
from conftest import TEST_PASSWORD, TEST_SUPER_ADMIN_EMAIL

PATIENT, DOCTOR = "demo.patient@example.org", "demo.doctor@example.org"
LAB_ADMIN, PHARMACY_ADMIN = "demo.lab@example.org", "demo.pharmacy@example.org"
PDF = b"%PDF-1.4\n% fictional test document\n%%EOF\n"
ALL_CHECKS = {"patient_matches": True, "doctor_details_present": True, "medicines_match": True, "date_valid": True}


def _hdr(client, identifier, password=TEST_PASSWORD):
    res = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['access_token']}"}


def _register(client, role, **extra):
    body = {"role": role, "full_name": f"Stage7 {role}", "email": f"s7-{uuid.uuid4().hex[:10]}@example.org", "password": "Stage7-Password-1", **extra}
    res = client.post("/api/auth/register", json=body)
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def _next_weekday(days_ahead=3):
    """A bookable day (Monday-Saturday) for the demo lab's slots."""
    day = india_now().date() + timedelta(days=days_ahead)
    return (day + timedelta(days=1) if day.weekday() == 6 else day).isoformat()


def _code(res):
    return res.status_code, (res.get_json() or {}).get("error_code")


def _prescription(medications, *, patient="user-patient-1", days_old=0):
    """A prescription as POST /prescriptions/create stores it (written directly to control its age)."""
    rx_id = f"rx-{uuid.uuid4().hex[:8]}"
    firebase_gw.store.set_doc(
        "prescriptions",
        rx_id,
        {
            "id": rx_id,
            "doctor_user_id": "user-doctor-1",
            "doctor_name": "Dr Demo",
            "patient_user_id": patient,
            "diagnosis_summary": "PRIVATE-DIAGNOSIS",
            "medications": [{"name": m} for m in medications],
            "created_at": (india_now() - timedelta(days=days_old)).isoformat(),
        },
    )
    return rx_id


def _order(client, hdr, items, **extra):
    body = {"pharmacy_id": "pharm-1", "items": [{"medicine_id": m, "quantity": q} for m, q in items], **extra}
    return client.post("/api/pharmacies/orders", headers=hdr, json=body)


def _stock(medicine_id):
    return firebase_gw.store.get_doc("pharmacy_medicines", medicine_id)["stock_quantity"]


# ---------------------------------------------------------------------------------------------
# Diagnostic centres
# ---------------------------------------------------------------------------------------------


def test_lab_discovery_is_labelled_and_hides_private_fields(client):
    data = client.get("/api/labs?q=urine").get_json()
    assert [t["id"] for t in data["tests"]] == ["test-2"]
    lab = data["laboratories"][0]
    assert lab["is_simulated"] and lab["is_verified"] is False and lab["verification_badge"] == "SIMULATED DEMO"
    assert not {"admin_user_id", "email", "registration_number", "slot_config"} & set(lab)
    assert {t["category"] for t in client.get("/api/labs?category=ecg").get_json()["tests"]} == {"ecg"}
    assert client.get("/api/labs?city=nowhere").get_json()["tests"] == []


def test_full_lab_booking_with_report_in_the_patients_vault(client):
    patient, lab = _hdr(client, PATIENT), _hdr(client, LAB_ADMIN)
    day = _next_weekday()
    slots = client.get(f"/api/labs/lab-1/slots?date={day}").get_json()
    assert slots["publishes_slots"] and {"time": "09:00", "available": 3} in slots["slots"]

    booked = client.post(
        "/api/labs/bookings",
        headers=patient,
        json={"lab_id": "lab-1", "test_id": "test-3", "booking_date": day, "slot_time": "09:00", "share_contact": True, "price_inr": 1},
    )
    assert booked.status_code == 201, booked.get_json()
    booking = booked.get_json()["booking"]
    assert booking["price_inr"] == 120  # the centre's price, never the browser's
    bid = booking["id"]
    assert {"time": "09:00", "available": 2} in client.get(f"/api/labs/lab-1/slots?date={day}").get_json()["slots"]

    def move(status, **extra):
        return client.patch(f"/api/lab-admin/bookings/{bid}/status", headers=lab, json={"status": status, **extra})

    def upload(content=PDF, name="report.pdf"):
        return client.post(f"/api/lab-admin/bookings/{bid}/report", headers=lab, data={"file": (io.BytesIO(content), name)}, content_type="multipart/form-data")

    assert _code(upload()) == (409, "INVALID_TRANSITION")  # nothing collected yet
    assert _code(move("processing")) == (409, "INVALID_TRANSITION")
    assert _code(move("rejected")) == (422, "VALIDATION_ERROR")  # a reason is needed
    assert move("confirmed").status_code == 200
    details = client.get(f"/api/lab-admin/bookings/{bid}/patient", headers=lab)
    assert details.status_code == 200 and details.get_json()["patient"]["phone"]
    assert move("sample_collected").status_code == 200
    assert _code(client.patch(f"/api/labs/bookings/{bid}/cancel", headers=patient)) == (409, "NOT_CANCELLABLE")
    assert _code(move("report_ready")) == (422, "REPORT_REQUIRED")  # no "ready" without a file
    assert _code(upload(b"<html></html>", "report.pdf")) == (422, "UPLOAD_REJECTED")
    done = upload()
    assert done.status_code == 201 and done.get_json()["booking"]["status"] == "report_ready"

    record_id = done.get_json()["booking"]["reports"][0]["record_id"]
    records = {r["id"]: r for r in client.get("/api/records", headers=patient).get_json()["records"]}
    assert records[record_id]["category"] == "lab_report" and records[record_id]["data_classification"] == "SIMULATED DEMONSTRATION DATA"
    path = f"/api/labs/bookings/{bid}/reports/{record_id}/download"
    for hdr in (patient, lab):
        res = client.get(path, headers=hdr)
        assert res.status_code == 200 and res.data == PDF and "attachment" in res.headers["Content-Disposition"]
    _, stranger = _register(client, "patient")
    assert client.get(path, headers=stranger).status_code == 404
    assert client.get(path, headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL)).status_code == 404

    assert move("completed").status_code == 200
    assert _code(client.get(f"/api/lab-admin/bookings/{bid}/patient", headers=lab)) == (403, "BOOKING_CLOSED")
    titles = [n["title"] for n in client.get("/api/notifications", headers=patient).get_json()["notifications"] if n.get("resource_id") == bid]
    assert "Your report is ready" in titles
    stats = client.get("/api/lab-admin/analytics", headers=lab).get_json()
    assert stats["by_status"]["completed"] >= 1 and len(stats["last_30_days"]) == 30


def test_slots_never_overbook_and_dates_are_checked(client):
    _, patient = _register(client, "patient")
    day = _next_weekday(10)

    def book(**extra):
        return client.post("/api/labs/bookings", headers=patient, json={"lab_id": "lab-1", "test_id": "test-1", "booking_date": day, **extra})

    results = [book(slot_time="16:00") for _ in range(4)]
    assert [r.status_code for r in results] == [201, 201, 201, 409]
    cancelled = results[0].get_json()["booking"]["id"]
    assert client.patch(f"/api/labs/bookings/{cancelled}/cancel", headers=patient).status_code == 200
    assert book(slot_time="16:00").status_code == 201  # the place is free again
    assert _code(book(slot_time="03:00")) == (409, "SLOT_NOT_AVAILABLE")
    assert book(booking_date="2020-01-01").status_code == 422
    assert book(booking_date="not-a-date").status_code == 422
    assert _code(book(home_collection=True)) == (422, "VALIDATION_ERROR")  # address and consent needed
    assert _code(client.post("/api/labs/bookings", headers=patient, json={"lab_id": "lab-1", "test_id": "test-4", "home_collection": True, "collection_address": "1 Demo St", "share_contact": True})) == (422, "HOME_COLLECTION_NOT_OFFERED")


def test_closed_day_suggests_the_next_free_day(client):
    sunday = india_now().date() + timedelta(days=1)
    while sunday.weekday() != 6:
        sunday += timedelta(days=1)
    data = client.get(f"/api/labs/lab-1/slots?date={sunday.isoformat()}").get_json()
    assert data["slots"] == [] and data["next_available_date"] == (sunday + timedelta(days=1)).isoformat()
    assert client.get(f"/api/labs/lab-1/slots?date={data['next_available_date']}").get_json()["next_available_date"] is None


def test_public_demo_lab_never_sees_personal_details_of_real_accounts(client):
    """The demo passwords are public, so a demo centre must not become a window into real accounts."""
    _, patient = _register(client, "patient")
    lab = _hdr(client, LAB_ADMIN)
    bid = client.post(
        "/api/labs/bookings", headers=patient, json={"lab_id": "lab-1", "test_id": "test-1", "share_contact": True, "patient_note": "PRIVATE-NOTE"}
    ).get_json()["booking"]["id"]
    res = client.get("/api/labs/bookings", headers=lab)
    row = next(b for b in res.get_json()["bookings"] if b["id"] == bid)
    assert "hidden" in row["patient_name"] and "PRIVATE-NOTE" not in res.get_data(as_text=True)
    assert not {"patient_user_id", "collection_address"} & set(row)
    assert _code(client.get(f"/api/lab-admin/bookings/{bid}/patient", headers=lab)) == (403, "DEMO_ORGANISATION_PRIVACY")


def test_lab_catalogue_belongs_to_its_centre(client):
    lab = _hdr(client, LAB_ADMIN)
    body = {"test_name": f"Demo Test {uuid.uuid4().hex[:6]}", "category": "Allergy", "published_price": 250, "turnaround_hours": 12}
    made = client.post("/api/lab-admin/centres/lab-1/tests", headers=lab, json=body)
    assert made.status_code == 201 and made.get_json()["test"]["category"] == "allergy" and made.get_json()["test"]["is_simulated"]
    test_id = made.get_json()["test"]["id"]
    assert _code(client.post("/api/lab-admin/centres/lab-1/tests", headers=lab, json=body)) == (409, "DUPLICATE")
    for bad in ({"published_price": -1}, {"published_price": "abc"}, {"published_price": float("nan")}, {"turnaround_hours": 1.5}, {"is_active": "no"}):
        assert client.patch(f"/api/lab-admin/tests/{test_id}", headers=lab, json=bad).status_code == 422, bad

    _, other = _register(client, "diagnostic_admin", organization_name="Other Centre")
    assert client.patch(f"/api/lab-admin/tests/{test_id}", headers=other, json={"published_price": 1}).status_code == 404
    assert client.post("/api/lab-admin/centres/lab-1/tests", headers=other, json=body).status_code == 404
    assert client.put("/api/lab-admin/centres/lab-1/slots", headers=other, json={"days": [0], "times": ["09:00"], "capacity": 1}).status_code == 404
    assert client.get("/api/lab-admin/centres", headers=_hdr(client, PATIENT)).status_code == 403

    assert client.patch(f"/api/lab-admin/tests/{test_id}", headers=lab, json={"is_active": False}).status_code == 200
    assert test_id not in {t["id"] for t in client.get("/api/labs").get_json()["tests"]}
    assert _code(client.post("/api/labs/bookings", headers=_hdr(client, PATIENT), json={"lab_id": "lab-1", "test_id": test_id})) == (422, "TEST_NOT_OFFERED")
    # The public demo sign-in cannot rename the demo centre or change its phone number.
    assert client.patch("/api/lab-admin/centres/lab-1", headers=lab, json={"name": "Real Hospital"}).status_code == 422
    assert client.patch("/api/lab-admin/centres/lab-1", headers=lab, json={"opening_hours": "Mon-Sat 8-18"}).status_code == 200
    for bad in ({"days": [7]}, {"times": ["25:00"]}, {"capacity": 0}):
        assert client.put("/api/lab-admin/centres/lab-1/slots", headers=lab, json={"days": [0], "times": ["09:00"], "capacity": 1, **bad}).status_code == 422


# ---------------------------------------------------------------------------------------------
# Super Admin verification
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("role,kind,public", [("diagnostic_admin", "lab", "/api/labs"), ("pharmacy_admin", "pharmacy", "/api/pharmacies")])
def test_partner_is_listed_only_after_super_admin_verification(client, role, kind, public):
    uid, admin = _register(client, role, organization_name=f"Stage7 {kind}", organization_registration_number="TEST-REG-1")
    superadmin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    key = "laboratories" if kind == "lab" else "pharmacies"
    org_id = firebase_gw.store.query(key, [("admin_user_id", "==", uid)])[0]["id"]

    def listed():
        return org_id in {o["id"] for o in client.get(public).get_json()[key]}

    url = f"/api/admin/partners/{kind}/{org_id}/verify"
    assert not listed()
    assert client.patch(url, headers=admin, json={"decision": "verify", "evidence_reference": "https://example.org/proof"}).status_code == 403
    assert _code(client.patch(url, headers=superadmin, json={"decision": "verify"})) == (422, "EVIDENCE_REQUIRED")
    assert client.patch(url, headers=superadmin, json={"decision": "reject"}).status_code == 422
    assert get_user(uid)["verification_status"] == "pending_verification"

    ok = client.patch(url, headers=superadmin, json={"decision": "verify", "evidence_reference": "https://example.org/proof"})
    assert ok.status_code == 200 and ok.get_json()["partner"]["verification_badge"] == "VERIFIED"
    assert listed() and get_user(uid)["verification_status"] == "verified"
    # A verified name cannot be swapped afterwards by the organisation itself.
    own = f"/api/lab-admin/centres/{org_id}" if kind == "lab" else f"/api/pharmacy-admin/pharmacies/{org_id}"
    assert client.patch(own, headers=admin, json={"name": "Another Name"}).status_code == 422

    assert client.patch(url, headers=superadmin, json={"decision": "reject", "reviewer_notes": "Evidence withdrawn"}).status_code == 200
    assert not listed() and get_user(uid)["is_verified"] is False


def test_simulated_partners_can_never_be_verified(client):
    superadmin = _hdr(client, TEST_SUPER_ADMIN_EMAIL)
    for kind, org_id in (("lab", "lab-1"), ("pharmacy", "pharm-1")):
        res = client.patch(f"/api/admin/partners/{kind}/{org_id}/verify", headers=superadmin, json={"decision": "verify", "evidence_reference": "https://example.org/x"})
        assert _code(res) == (409, "SIMULATED_RECORD_NOT_VERIFIABLE")


def test_verifying_a_hospital_also_verifies_its_administrators_account(client):
    """Regression: the status was written to an old copy of the account that nothing reads."""
    uid, _ = _register(client, "hospital_admin", hospital_name="Stage7 Hospital", hospital_registration_number="TEST-REG-2")
    hospital_id = firebase_gw.store.query("hospitals", [("admin_user_id", "==", uid)])[0]["id"]
    res = client.patch(
        f"/api/admin/hospitals/{hospital_id}/verify",
        headers=_hdr(client, TEST_SUPER_ADMIN_EMAIL),
        json={"nationwide_status": "Hospital verified", "evidence_reference": "https://example.org/hospital-proof"},
    )
    assert res.status_code == 200, res.get_json()
    assert get_user(uid)["verification_status"] == "verified"


# ---------------------------------------------------------------------------------------------
# Prescription rules
# ---------------------------------------------------------------------------------------------


def test_prescription_rules_default_to_needing_one():
    assert ingredients("Paracetamol 500mg + Caffeine 30 mg") == ["paracetamol", "caffeine"]
    assert may_sell_without_prescription("Paracetamol 500 mg", "tablet")
    assert not may_sell_without_prescription("Paracetamol", "injection")
    assert not may_sell_without_prescription("Paracetamol + Amoxicillin", "tablet")  # every ingredient counts
    assert not may_sell_without_prescription("Some Unknown Drug", "tablet")
    assert not may_sell_without_prescription("", "tablet")
    # A stored flag alone never removes the need for a prescription.
    assert needs_prescription({"generic_name": "Amoxicillin", "form": "capsule", "prescription_required": False})
    assert needs_prescription({"generic_name": "Paracetamol", "form": "tablet"})
    assert not needs_prescription({"generic_name": "Paracetamol", "form": "tablet", "prescription_required": False})
    assert is_controlled("Cough Syrup", "Codeine Phosphate") and not is_controlled("DEMO Paracetamol", "Paracetamol")


def test_pharmacy_cannot_list_unsafe_medicines(client):
    hdr = _hdr(client, PHARMACY_ADMIN)

    def add(**fields):
        body = {"name": f"DEMO Item {uuid.uuid4().hex[:6]}", "form": "tablet", "price_inr": 10, "stock_quantity": 5, **fields}
        return client.post("/api/pharmacy-admin/pharmacies/pharm-1/medicines", headers=hdr, json=body)

    assert add(generic_name="Alprazolam").status_code == 422
    assert add(generic_name="Azithromycin", prescription_required=False).status_code == 422
    made = add(generic_name="Azithromycin")  # nothing said -> prescription needed
    assert made.status_code == 201 and made.get_json()["medicine"]["prescription_required"] is True
    med_id = made.get_json()["medicine"]["id"]
    assert client.patch(f"/api/pharmacy-admin/medicines/{med_id}", headers=hdr, json={"prescription_required": False}).status_code == 422

    basic = add(generic_name="Paracetamol", prescription_required=False).get_json()["medicine"]
    assert basic["prescription_required"] is False
    # Turning a basic item into another drug brings the prescription rule back.
    changed = client.patch(f"/api/pharmacy-admin/medicines/{basic['id']}", headers=hdr, json={"generic_name": "Ciprofloxacin"})
    assert changed.get_json()["medicine"]["prescription_required"] is True
    assert client.patch(f"/api/pharmacy-admin/medicines/{basic['id']}", headers=hdr, json={"stock_change": -50}).status_code == 422
    assert client.patch(f"/api/pharmacy-admin/medicines/{basic['id']}", headers=hdr, json={"stock_change": 7}).get_json()["medicine"]["stock_quantity"] == 12
    _, other = _register(client, "pharmacy_admin", organization_name="Other Pharmacy")
    assert client.patch(f"/api/pharmacy-admin/medicines/{basic['id']}", headers=other, json={"price_inr": 1}).status_code == 404


def test_medicine_search_shows_availability_not_stock_numbers(client):
    data = client.get("/api/pharmacies/medicines?q=demo").get_json()
    by_id = {m["id"]: m for m in data["medicines"]}
    assert by_id["pmed-demo-5"]["prescription_required"] is True and by_id["pmed-demo-1"]["prescription_required"] is False
    assert by_id["pmed-demo-7"]["availability"] == "out_of_stock" and by_id["pmed-demo-4"]["availability"] == "low_stock"
    assert all("stock_quantity" not in m and m["is_simulated"] for m in data["medicines"])
    assert "DEMO ORDER" in data["order_notice"]
    assert "pmed-demo-7" not in {m["id"] for m in client.get("/api/pharmacies/medicines?in_stock=1").get_json()["medicines"]}


# ---------------------------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------------------------


def test_prescription_medicine_cannot_be_ordered_without_a_valid_prescription(client):
    patient = _hdr(client, PATIENT)
    amox = [("pmed-demo-5", 1)]
    assert _code(_order(client, patient, amox)) == (422, "PRESCRIPTION_REQUIRED")
    assert _code(_order(client, patient, [("pmed-demo-1", 1), *amox])) == (422, "PRESCRIPTION_REQUIRED")
    # The browser cannot switch the rule off.
    tricked = client.post(
        "/api/pharmacies/orders",
        headers=patient,
        json={"pharmacy_id": "pharm-1", "items": [{"medicine_id": "pmed-demo-5", "quantity": 1, "prescription_required": False}], "prescription_status": "approved"},
    )
    assert _code(tricked) == (422, "PRESCRIPTION_REQUIRED")
    good = _prescription(["Amoxicillin 500 mg, twice a day"])
    assert _code(_order(client, patient, amox, prescription_id=good)) == (422, "CONSENT_REQUIRED")
    assert _code(_order(client, patient, amox, prescription_id=_prescription(["Metformin 500 mg"]), share_prescription=True)) == (422, "PRESCRIPTION_DOES_NOT_COVER")
    assert _code(_order(client, patient, amox, prescription_id=_prescription(["Amoxicillin"], days_old=200), share_prescription=True)) == (422, "PRESCRIPTION_EXPIRED")
    someone_else = _prescription(["Amoxicillin"], patient="user-somebody-else")
    assert _order(client, patient, amox, prescription_id=someone_else, share_prescription=True).status_code == 404


def test_prescription_order_needs_an_opened_and_checked_prescription(client):
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, PHARMACY_ADMIN)
    before = _stock("pmed-demo-5")
    rx = _prescription(["Amoxicillin 500 mg capsules, 3 times a day"])
    placed = _order(client, patient, [("pmed-demo-5", 2)], prescription_id=rx, share_prescription=True)
    assert placed.status_code == 201, placed.get_json()
    order = placed.get_json()["order"]
    oid = order["id"]
    assert order["total_inr"] == 190 and order["is_demo_order"] and order["prescription_status"] == "pending_review"
    base = f"/api/pharmacy-admin/orders/{oid}"

    def status(value, **extra):
        return client.patch(f"{base}/status", headers=pharmacy, json={"status": value, **extra})

    def review(**body):
        return client.post(f"{base}/prescription-review", headers=pharmacy, json={"reviewer_name": "Demo Pharmacist", **body})

    assert _code(status("accepted")) == (409, "PRESCRIPTION_NOT_APPROVED")
    assert _code(status("completed")) == (409, "INVALID_TRANSITION")
    assert _code(review(decision="approve", checks=ALL_CHECKS)) == (409, "PRESCRIPTION_NOT_OPENED")
    seen = client.get(f"{base}/prescription", headers=pharmacy)
    assert seen.status_code == 200 and "Amoxicillin" in seen.get_data(as_text=True)
    assert "PRIVATE-DIAGNOSIS" not in seen.get_data(as_text=True)
    assert _code(review(decision="approve", checks={**ALL_CHECKS, "medicines_match": False})) == (422, "CHECKS_INCOMPLETE")
    assert review(decision="approve", checks=ALL_CHECKS).status_code == 200
    assert _stock("pmed-demo-5") == before  # stock moves only when the order is accepted
    assert status("accepted").status_code == 200 and _stock("pmed-demo-5") == before - 2
    for step in ("preparing", "ready", "completed"):
        assert status(step).status_code == 200
    assert _code(client.get(f"{base}/prescription", headers=pharmacy)) == (403, "ORDER_CLOSED")
    mine = next(o for o in client.get("/api/pharmacies/orders", headers=patient).get_json()["orders"] if o["id"] == oid)
    assert mine["status"] == "completed" and [t["status"] for t in mine["timeline"]][:3] == ["placed", "prescription_approved", "accepted"]
    stats = client.get("/api/pharmacy-admin/analytics", headers=pharmacy).get_json()
    assert stats["prescription_reviews"]["approved"] >= 1 and stats["by_status"]["completed"] >= 1


def test_uploaded_prescription_is_reviewed_and_refusal_closes_the_order(client):
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, PHARMACY_ADMIN)

    def upload(category):
        res = client.post("/api/records/upload", headers=patient, data={"file": (io.BytesIO(PDF), "rx.pdf"), "category": category}, content_type="multipart/form-data")
        return res.get_json()["record"]["id"]

    assert _code(_order(client, patient, [("pmed-demo-6", 1)], record_id=upload("lab_report"), share_prescription=True)) == (422, "NOT_A_PRESCRIPTION")
    oid = _order(client, patient, [("pmed-demo-6", 1)], record_id=upload("prescription"), share_prescription=True).get_json()["order"]["id"]
    base = f"/api/pharmacy-admin/orders/{oid}"
    approve = {"decision": "approve", "reviewer_name": "Demo Pharmacist", "checks": ALL_CHECKS}
    assert client.get(f"{base}/prescription", headers=pharmacy).status_code == 200
    assert _code(client.post(f"{base}/prescription-review", headers=pharmacy, json=approve)) == (409, "PRESCRIPTION_NOT_OPENED")  # the file itself was not opened
    file = client.get(f"{base}/prescription/file", headers=pharmacy)
    assert file.status_code == 200 and file.data == PDF
    _, other = _register(client, "pharmacy_admin", organization_name="Nosy Pharmacy")
    assert client.get(f"{base}/prescription/file", headers=other).status_code == 403  # unverified
    assert client.get(f"{base}/prescription/file", headers=patient).status_code == 403
    refused = client.post(f"{base}/prescription-review", headers=pharmacy, json={"decision": "reject", "reviewer_name": "Demo Pharmacist", "note": "Not readable"})
    assert refused.status_code == 200 and refused.get_json()["order"]["status"] == "rejected"
    assert _code(client.patch(f"{base}/status", headers=pharmacy, json={"status": "accepted"})) == (409, "INVALID_TRANSITION")


def test_rule_is_checked_again_when_the_order_is_accepted(client):
    """An item ordered as a basic item that now needs a prescription cannot slip through."""
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, PHARMACY_ADMIN)
    med = client.post(
        "/api/pharmacy-admin/pharmacies/pharm-1/medicines",
        headers=pharmacy,
        json={"name": f"DEMO Gel {uuid.uuid4().hex[:5]}", "generic_name": "Menthol", "form": "ointment", "price_inr": 30, "stock_quantity": 9, "prescription_required": False},
    ).get_json()["medicine"]
    oid = _order(client, patient, [(med["id"], 1)]).get_json()["order"]["id"]
    assert client.patch(f"/api/pharmacy-admin/medicines/{med['id']}", headers=pharmacy, json={"prescription_required": True}).status_code == 200
    assert _code(client.patch(f"/api/pharmacy-admin/orders/{oid}/status", headers=pharmacy, json={"status": "accepted"})) == (409, "PRESCRIPTION_REQUIRED")
    assert _stock(med["id"]) == 9


def test_stock_is_taken_once_and_returned_on_cancel(client):
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, PHARMACY_ADMIN)
    before = _stock("pmed-demo-1")
    first = _order(client, patient, [("pmed-demo-1", 3)]).get_json()["order"]
    assert first["prescription_status"] == "not_required"
    url = f"/api/pharmacy-admin/orders/{first['id']}/status"
    assert client.patch(url, headers=pharmacy, json={"status": "accepted"}).status_code == 200
    assert client.patch(url, headers=pharmacy, json={"status": "accepted"}).status_code == 409
    assert _stock("pmed-demo-1") == before - 3
    _, stranger = _register(client, "patient")
    assert client.patch(f"/api/pharmacies/orders/{first['id']}/cancel", headers=stranger).status_code == 404
    assert client.patch(f"/api/pharmacies/orders/{first['id']}/cancel", headers=patient).status_code == 200
    assert _stock("pmed-demo-1") == before
    assert client.patch(f"/api/pharmacies/orders/{first['id']}/cancel", headers=patient).status_code == 409
    assert _stock("pmed-demo-1") == before

    for items in ([("pmed-demo-7", 1)], [("pmed-demo-1", 11)], [("pmed-demo-1", 0)], [("pmed-demo-1", 1), ("pmed-demo-1", 1)], [("nope", 1)], []):
        assert _order(client, patient, items).status_code == 422, items
    assert _order(client, patient, [("pmed-demo-1", 1)], fulfilment="demo_delivery").status_code == 422  # needs an address


def test_demo_pharmacy_never_receives_prescriptions_of_real_accounts(client):
    uid, patient = _register(client, "patient")
    rx = _prescription(["Amoxicillin"], patient=uid)
    assert _code(_order(client, patient, [("pmed-demo-5", 1)], prescription_id=rx, share_prescription=True)) == (403, "DEMO_ORGANISATION_PRIVACY")
    placed = _order(client, patient, [("pmed-demo-1", 1)], fulfilment="demo_delivery", delivery_address="PRIVATE-ADDRESS")
    assert placed.status_code == 201
    listing = client.get("/api/pharmacy-admin/orders", headers=_hdr(client, PHARMACY_ADMIN))
    row = next(o for o in listing.get_json()["orders"] if o["id"] == placed.get_json()["order"]["id"])
    assert "hidden" in row["patient_name"] and "patient_user_id" not in row
    assert "PRIVATE-ADDRESS" not in listing.get_data(as_text=True)


def test_enquiry_is_answered_by_the_right_pharmacy(client):
    patient, pharmacy = _hdr(client, PATIENT), _hdr(client, PHARMACY_ADMIN)
    assert client.post("/api/pharmacies/enquiries", headers=patient, json={"pharmacy_id": "nope", "medicine_query": "x"}).status_code == 404
    eid = client.post("/api/pharmacies/enquiries", headers=patient, json={"pharmacy_id": "pharm-1", "medicine_query": "Do you have ORS?"}).get_json()["enquiry"]["id"]
    assert eid in {e["id"] for e in client.get("/api/pharmacy-admin/enquiries", headers=pharmacy).get_json()["enquiries"]}
    assert client.patch(f"/api/pharmacy-admin/enquiries/{eid}", headers=pharmacy, json={"available": True, "reply": "Yes"}).status_code == 200
    mine = next(e for e in client.get("/api/pharmacies/enquiries", headers=patient).get_json()["enquiries"] if e["id"] == eid)
    assert mine["status"] == "available" and mine["reply"] == "Yes"


def test_order_rate_limit(client, monkeypatch):
    _, patient = _register(client, "patient")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    codes = [_order(client, patient, []).status_code for _ in range(16)]
    assert codes[:15] == [422] * 15 and codes[15] == 429
