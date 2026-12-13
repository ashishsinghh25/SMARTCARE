"""Idempotent demo seed for the document collections (users, profiles, hospitals, ambulances, ...).

Sections run once per document store. Their markers are stored in the document store itself (collection
`_seed_markers`), so markers always travel with the data they describe. A store that already contains a
section's documents (for example data imported from the legacy JSON file) is recognised and left alone.

Every seeded record is fictional and tagged data_classification = 'SIMULATED DEMONSTRATION DATA'.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import or_

from app.db.demo_identity import (
    DEMO_ACCOUNTS,
    DEMO_EMERGENCY_CONTACTS,
    DEMO_HOSPITALS,
    DEMO_LAB_ADMIN_ID,
    DEMO_LAB_BENEFIT_PROVIDER,
    DEMO_LAB_NAME,
    DEMO_PASSWORD,
    DEMO_PHARMACY_ADMIN_ID,
    DEMO_PHARMACY_NAME,
    DEMO_PHARMACY_PHONE,
    DEMO_DOC_SOURCE,
    SIMULATED_STATUS,
    apply_demo_identity_corrections,
    demo_vehicle_number,
)
from app.db.models import UserAccount
from app.db.session import get_db_session
from app.models.schemas import DATA_SIMULATED, DATA_VERIFIED_PROVIDER
from app.services.document_store import SEED_MARKER_COLLECTION
from app.services.firebase_service import firebase_gw
from app.utils.security import hash_password

logger = logging.getLogger(__name__)

def _ensure_doc(collection: str, doc_id: str, data: dict[str, Any]) -> int:
    if firebase_gw.store.get_doc(collection, doc_id):
        return 0
    firebase_gw.store.set_doc(collection, doc_id, data)
    return 1


def _run_doc_section(key: str, refs: list[tuple[str, str]], apply: Callable[[], int]) -> dict[str, Any]:
    store = firebase_gw.store
    if store.get_doc(SEED_MARKER_COLLECTION, key):
        return {"section": key, "status": "already_applied", "inserted": 0}
    marker = {"section": key, "applied_at": datetime.now(timezone.utc).isoformat()}
    if any(store.get_doc(collection, doc_id) for collection, doc_id in refs):
        store.set_doc(SEED_MARKER_COLLECTION, key, {**marker, "status": "existing_documents_recognised", "inserted": 0})
        return {"section": key, "status": "existing_documents_recognised", "inserted": 0}
    inserted = apply()
    store.set_doc(SEED_MARKER_COLLECTION, key, {**marker, "status": "seeded", "inserted": inserted})
    return {"section": key, "status": "seeded", "inserted": inserted}


# ---------------------------------------------------------------------------------------------
# Demo login accounts (SQL users table only: it is the single source of truth since Stage 3)
# ---------------------------------------------------------------------------------------------


def _seed_demo_users() -> int:
    """Create each missing demo account (app/db/demo_identity.DEMO_ACCOUNTS). Never a super admin.

    Existing accounts are never modified here (old seeded identities are corrected separately, by
    exact match, in demo_identity). An account is skipped if its e-mail or phone is already used.
    """
    inserted = 0
    with get_db_session() as db:
        missing = [a for a in DEMO_ACCOUNTS if db.get(UserAccount, a.user_id) is None]
        if not missing:
            return 0
        password_hash = hash_password(DEMO_PASSWORD)
        for account in missing:
            clash = (
                db.query(UserAccount.id)
                .filter(or_(UserAccount.email == account.email, UserAccount.phone == account.phone))
                .first()
            )
            if clash is not None:
                logger.warning("Demo account %s not created: its e-mail or phone is already in use", account.user_id)
                continue
            extra: dict[str, Any] = {"data_classification": DATA_SIMULATED}
            if account.hospital_id:
                extra["hospital_id"] = account.hospital_id
            if account.staff_subrole:
                extra["staff_subrole"] = account.staff_subrole
            db.add(
                UserAccount(
                    id=account.user_id,
                    email=account.email,
                    phone=account.phone,
                    password_hash=password_hash,
                    full_name=account.full_name,
                    role=account.role,
                    approved_roles=[account.role],
                    verification_status="verified",
                    is_verified=True,
                    is_active=True,
                    preferred_language=account.preferred_language,
                    theme_preference="system",
                    extra_data=extra,
                )
            )
            db.flush()
            inserted += 1
    return inserted


# ---------------------------------------------------------------------------------------------
# Document sections
# ---------------------------------------------------------------------------------------------


def _seed_patient_profile() -> int:
    inserted = _ensure_doc(
        "patient_profiles",
        "user-patient-1",
        {
            "user_id": "user-patient-1",
            "date_of_birth": "1995-06-15",
            "gender": "Male",
            "blood_group": "O+",
            "allergies": ["Penicillin", "Dust Mites"],
            "medical_history": "Seasonal allergic rhinitis. Appendectomy (2018).",
            "existing_conditions": ["Mild Hypertension"],
            "emergency_contacts": DEMO_EMERGENCY_CONTACTS,
            "address": "42 Indiranagar 100ft Road, Bengaluru",
            "city": "Bengaluru",
            "abha_id": "",  # no made-up ABHA address (a government health ID)
            "emergency_qr_token": "SC-QR-DEMO-001",
            "emergency_qr_enabled": True,
            "data_classification": DATA_SIMULATED,
        },
    )
    inserted += _ensure_doc(
        "emergency_qr_tokens",
        "SC-QR-DEMO-001",
        {
            "token": "SC-QR-DEMO-001",
            "patient_user_id": "user-patient-1",
            "is_active": True,
            "shared_fields": ["name", "blood_group", "allergies", "emergency_contacts", "critical_notes"],
            "name": "Aarav Sharma",
            "blood_group": "O+",
            "allergies": ["Penicillin", "Dust Mites"],
            "emergency_contacts": DEMO_EMERGENCY_CONTACTS,
            "critical_notes": "Mild Hypertension",
            "data_classification": DATA_SIMULATED,
        },
    )
    return inserted


def _doc_hospital(index: int, **extra: Any) -> dict[str, Any]:
    ident = DEMO_HOSPITALS[index]
    return {
        "id": ident.doc_id,
        "name": ident.doc_name,
        "address": ident.doc_address,
        "city": ident.city,
        "phone": ident.phone_compact,
        "email": ident.email,
        "emergency_services": True,
        # Simulated demo data is never verified (Stage 5) and has no registration number or rating.
        "verification_status": SIMULATED_STATUS,
        "is_verified": False,
        "registration_number": "",
        "rating": None,
        "source": DEMO_DOC_SOURCE,
        "data_classification": DATA_SIMULATED,
        **extra,
    }


def _seed_hospitals() -> int:
    hospitals = [
        _doc_hospital(
            1,
            admin_user_id="user-hospital-1",
            hospital_type="Multi-Specialty",
            lat=12.9611,
            lng=77.6387,
            specialties=["Cardiology", "Neurology", "Emergency Medicine", "Critical Care"],
            treatments_offered=["Coronary Angiography", "2D Echo", "Emergency Trauma Triage"],
            facilities=["24x7 Emergency Room", "Cath Lab", "Radiology", "Blood Bank"],
            invite_code="HOSP1-STAFF-2026",
        ),
        _doc_hospital(
            2,
            admin_user_id=None,
            hospital_type="Trauma & General",
            lat=12.9716,
            lng=77.5892,
            specialties=["Orthopaedics", "General Surgery", "Emergency Medicine", "Paediatrics"],
            treatments_offered=["Fracture Fixation", "Appendectomy", "Dialysis"],
            facilities=["24x7 Emergency Room", "Dialysis", "Laboratory Services"],
            invite_code="HOSP2-STAFF-2026",
        ),
        _doc_hospital(
            3,
            admin_user_id=None,
            hospital_type="Tertiary Care & Trauma",
            lat=12.9592,
            lng=77.6480,
            specialties=["Cardiology", "Stroke Unit", "Emergency Medicine", "Trauma Surgery"],
            treatments_offered=["Thrombolysis", "Primary Angioplasty", "Neuro Trauma Care"],
            facilities=["Level-1 Trauma Bay", "24x7 Stroke Unit", "Cath Lab", "ICU"],
            invite_code="HOSP3-STAFF-2026",
        ),
    ]
    return sum(_ensure_doc("hospitals", h["id"], h) for h in hospitals)


def _seed_doctor() -> int:
    inserted = _ensure_doc(
        "doctor_profiles",
        "doc-1",
        {
            "id": "doc-1",
            "user_id": "user-doctor-1",
            "hospital_id": "hosp-1",
            "hospital_name": DEMO_HOSPITALS[1].doc_name,
            "full_name": "Dr. Vikram Rao",
            "medical_registration_number": "",
            "qualifications": "MD, DM (Cardiology)",
            "speciality": "Cardiology",
            "experience_years": 14,
            "consultation_fee": 800,
            "in_person_enabled": True,
            "online_enabled": True,
            "verification_status": SIMULATED_STATUS,
            "is_verified": False,
            "languages": ["English", "Hindi", "Kannada"],
            "data_classification": DATA_SIMULATED,
        },
    )
    inserted += _ensure_doc(
        "doctor_schedules",
        "sched-doc-1",
        {
            "doctor_id": "doc-1",
            "days": [0, 1, 2, 3, 4, 5],
            "slots": ["09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "16:00", "16:30"],
            "is_active": True,
        },
    )
    return inserted


# Four more fictional doctors of the demo hospital, so that choosing between specialities can be shown. They have
# no account (the hospital answers their appointments), therefore no online visits, and no registration number.
# (id, name, speciality, qualifications, years, fee, languages, days, times)
DEMO_DOCTORS = [
    ("doc-2", "Dr. Vivek Reddy", "General Medicine", "MBBS, MD (General Medicine)", 9, 400, ["English", "Hindi", "Telugu", "Kannada"], [0, 1, 2, 3, 4, 5], ["09:30", "10:00", "10:30", "11:00", "17:00", "17:30"]),
    ("doc-3", "Dr. Aishwarya Nair", "Dermatology", "MBBS, MD (Dermatology)", 7, 600, ["English", "Malayalam", "Hindi"], [0, 1, 2, 3, 4, 5], ["10:00", "10:30", "11:00", "15:00", "15:30"]),
    ("doc-4", "Dr. Rohan Mehta", "Neurology", "MBBS, DM (Neurology)", 12, 900, ["English", "Hindi", "Kannada"], [0, 1, 2, 3, 4, 5], ["11:00", "11:30", "12:00", "16:00"]),
    ("doc-5", "Dr. Priya Sharma", "Cardiology", "MBBS, DM (Cardiology)", 11, 850, ["English", "Hindi"], [0, 1, 2, 3, 4, 5], ["09:00", "09:30", "10:00", "14:00", "14:30"]),
]


def _seed_more_doctors() -> int:
    inserted = 0
    for doc_id, name, speciality, qualifications, years, fee, languages, days, slots in DEMO_DOCTORS:
        inserted += _ensure_doc(
            "doctor_profiles",
            doc_id,
            {
                "id": doc_id,
                "user_id": None,
                "hospital_id": "hosp-1",
                "hospital_name": DEMO_HOSPITALS[1].doc_name,
                "full_name": name,
                "medical_registration_number": "",
                "qualifications": qualifications,
                "speciality": speciality,
                "experience_years": years,
                "consultation_fee": fee,
                "in_person_enabled": True,
                "online_enabled": False,
                "verification_status": SIMULATED_STATUS,
                "is_verified": False,
                "languages": languages,
                "data_classification": DATA_SIMULATED,
            },
        )
        inserted += _ensure_doc("doctor_schedules", f"sched-{doc_id}", {"doctor_id": doc_id, "days": days, "slots": slots, "is_active": True})
    return inserted


DEMO_DOC_AMBULANCES = [
    ("amb-1", "user-staff-1", "Ramesh Gowda", "Anitha Rao (EMT-P)", "ALS (Advanced Life Support)", "Indiranagar 100ft Rd", ["Defibrillator", "Transport Ventilator", "12-Lead ECG", "Oxygen"], 12.9720, 77.6320, 45),
    ("amb-2", None, "Kiran Kumar", "Suresh B (EMT-B)", "BLS (Basic Life Support)", "MG Road / Cubbon", ["AED", "Oxygen Cylinder", "Trauma Splint Kit"], 12.9660, 77.6010, 90),
    ("amb-3", None, "Prakash Shetty", "Dr. Kavya M (ER Resident)", "Cardiac ICU Mobile Unit", "Domlur / HAL Airport Rd", ["Multipara Monitor", "Syringe Pump", "Defibrillator", "Ventilator"], 12.9605, 77.6442, 310),
    ("amb-4", None, "Manjunath N", "Deepak V (Trauma EMT)", "Rapid Trauma Responder", "Koramangala 4th Block", ["Spinal Immobilizer", "AED", "Oxygen", "Hemorrhage Kit"], 12.9352, 77.6245, 15),
]


def _seed_ambulances() -> int:
    inserted = 0
    for aid, duid, driver, paramedic, atype, area, equipment, lat, lng, heading in DEMO_DOC_AMBULANCES:
        inserted += _ensure_doc(
            "ambulances",
            aid,
            {
                "id": aid,
                "driver_user_id": duid,
                "driver_name": driver,
                "paramedic_name": paramedic,
                "vehicle_number": demo_vehicle_number(aid),
                "ambulance_type": atype,
                "station_area": area,
                "equipment": equipment,
                "lat": lat,
                "lng": lng,
                "speed_kmh": 0,
                "heading_deg": heading,
                "is_available": True,
                "current_trip_id": None,
                "gps_source": "simulated_demo",
                "gps_label": "DEMO / SIMULATED",
                "data_classification": DATA_SIMULATED,
            },
        )
        if firebase_gw.store.rtdb_get(f"ambulance_locations/{aid}") is None:
            firebase_gw.store.rtdb_set(
                f"ambulance_locations/{aid}",
                {"lat": lat, "lng": lng, "gps_source": "simulated_demo", "updated_at": "seed"},
            )
    return inserted


def _seed_benefits() -> int:
    benefits = [
        {
            "id": "ben-1",
            "provider_id": DEMO_HOSPITALS[1].doc_id,
            "provider_name": DEMO_HOSPITALS[1].doc_name,
            "provider_type": "hospital",
            "title": "20% Off Preventive Cardiac Screening Package",
            "description": "Includes ECG, Fasting Blood Sugar, Lipid Profile, and Physician Review.",
            "category": "preventive_checkup",
            "eligibility_requirements": "Open to registered SMARTCARE patients; optional ABHA linkage.",
            "requires_abha": False,
            "terms": "Valid once per patient on scheduled appointments. Not combinable with other offers.",
            "valid_until": (date.today() + timedelta(days=90)).isoformat(),
            "status": "approved",
            "offer_label": "DEMONSTRATION OFFER",
            "data_classification": DATA_SIMULATED,
        },
        {
            "id": "ben-2",
            "provider_id": "lab-1",
            "provider_name": DEMO_LAB_BENEFIT_PROVIDER,
            "provider_type": "laboratory",
            "title": "Flat Rs. 250 Off Complete Blood & HbA1c Test",
            "description": "Applicable at participating diagnostic partner centres with verified ABHA ID link.",
            "category": "diagnostic_offer",
            "eligibility_requirements": "Requires verified ABHA consent link in SMARTCARE.",
            "requires_abha": True,
            "terms": "Subject to partner verification at sample collection.",
            "valid_until": (date.today() + timedelta(days=60)).isoformat(),
            "status": "approved",
            "offer_label": "DEMONSTRATION OFFER",
            "data_classification": DATA_SIMULATED,
        },
    ]
    return sum(_ensure_doc("benefits", b["id"], b) for b in benefits)


def _seed_ecosystem() -> int:
    inserted = _ensure_doc(
        "laboratories",
        "lab-1",
        {
            "id": "lab-1",
            "name": DEMO_LAB_NAME,
            "address": "12th Main, Indiranagar, Bengaluru",
            "city": "Bengaluru",
            "home_collection": True,
            "admin_user_id": DEMO_LAB_ADMIN_ID,
            "verification_status": SIMULATED_STATUS,
            "is_verified": False,
            "data_classification": DATA_SIMULATED,
        },
    )
    inserted += _ensure_doc(
        "diagnostic_tests",
        "test-1",
        {
            "id": "test-1",
            "lab_id": "lab-1",
            "lab_name": DEMO_LAB_NAME,
            "test_name": "Complete Blood Count (CBC)",
            "published_price": 400,
            "turnaround_hours": 6,
            "data_classification": DATA_SIMULATED,
        },
    )
    inserted += _ensure_doc(
        "pharmacies",
        "pharm-1",
        {
            "id": "pharm-1",
            "name": DEMO_PHARMACY_NAME,
            "address": "80ft Road, Indiranagar, Bengaluru",
            "city": "Bengaluru",
            "phone": DEMO_PHARMACY_PHONE,
            "is_24x7": True,
            "admin_user_id": DEMO_PHARMACY_ADMIN_ID,
            "verification_status": SIMULATED_STATUS,
            "is_verified": False,
            "data_classification": DATA_SIMULATED,
        },
    )
    inserted += _ensure_doc(
        "blood_donors",
        "donor-1",
        {
            "id": "donor-1",
            "user_id": "user-patient-1",
            "blood_group": "O+",
            "city": "Bengaluru",
            "is_available": True,
            "contact_consent": True,
            "data_classification": DATA_SIMULATED,
        },
    )
    return inserted


# Stage 9: two more demo accounts are donors, so that a blood request can be tried between demo accounts.
# (donor id, account, group, city, PIN code)
DEMO_DONORS = [("donor-2", "user-doctor-1", "O+", "Bengaluru", "560038"), ("donor-3", "user-driver-1", "B+", "Bengaluru", "560034")]


def _seed_donors() -> int:
    phones = {a.user_id: a.phone for a in DEMO_ACCOUNTS}
    return sum(
        _ensure_doc(
            "blood_donors",
            donor_id,
            {
                "id": donor_id,
                "user_id": user_id,
                "blood_group": group,
                "city": city,
                "pincode": pincode,
                "contact_phone": phones.get(user_id),
                "is_available": True,
                "contact_consent": True,
                "data_classification": DATA_SIMULATED,
            },
        )
        for donor_id, user_id, group, city, pincode in DEMO_DONORS
        if user_id in phones
    )


# Stage 7: a small fictional catalogue for the demo lab and the demo pharmacy. Names say DEMO, makers
# and prices are invented. (id, name, category, price, hours, home collection, sample, preparation)
DEMO_TESTS = [
    ("test-2", "Urine Routine Examination (DEMO)", "urine", 150, 6, True, "Urine", "Collect the first morning sample."),
    ("test-3", "Fasting Blood Sugar (DEMO)", "blood", 120, 4, True, "Blood", "Do not eat for 8 hours before the test."),
    ("test-4", "Chest X-Ray (DEMO)", "imaging", 500, 24, False, "", "Remove metal objects."),
    ("test-5", "Resting ECG (DEMO)", "ecg", 300, 2, False, "", "Rest for 10 minutes before the test."),
]
DEMO_LAB_SLOTS = {"days": [0, 1, 2, 3, 4, 5], "times": ["08:00", "09:00", "10:00", "11:00", "16:00", "17:00"], "capacity": 3, "closed_dates": []}
# (id, name, ingredients, form, strength, pack, price, stock, prescription needed)
DEMO_MEDICINES = [
    ("pmed-demo-1", "DEMO Paracetamol", "Paracetamol", "tablet", "500 mg", "10 tablets", 20, 120, False),
    ("pmed-demo-2", "DEMO ORS Sachet", "Oral Rehydration Salts", "sachet", "21 g", "1 sachet", 22, 80, False),
    ("pmed-demo-3", "DEMO Vitamin C", "Ascorbic Acid", "tablet", "500 mg", "15 tablets", 35, 60, False),
    ("pmed-demo-4", "DEMO Adhesive Bandage", "Adhesive Bandage", "device", "", "20 strips", 40, 4, False),
    ("pmed-demo-5", "DEMO Amoxicillin", "Amoxicillin", "capsule", "500 mg", "10 capsules", 95, 50, True),
    ("pmed-demo-6", "DEMO Metformin", "Metformin", "tablet", "500 mg", "15 tablets", 45, 70, True),
    ("pmed-demo-7", "DEMO Amlodipine", "Amlodipine", "tablet", "5 mg", "15 tablets", 50, 0, True),
]


def _seed_partner_catalogue() -> int:
    inserted = 0
    store = firebase_gw.store
    lab, pharmacy = store.get_doc("laboratories", "lab-1"), store.get_doc("pharmacies", "pharm-1")
    if lab and lab.get("data_classification") == DATA_SIMULATED:
        if not lab.get("slot_config"):
            store.set_doc("laboratories", "lab-1", {"slot_config": DEMO_LAB_SLOTS}, merge=True)
        for doc_id, name, category, price, hours, home, sample, preparation in DEMO_TESTS:
            inserted += _ensure_doc(
                "diagnostic_tests",
                doc_id,
                {
                    "id": doc_id,
                    "lab_id": "lab-1",
                    "lab_name": DEMO_LAB_NAME,
                    "test_name": name,
                    "category": category,
                    "published_price": price,
                    "turnaround_hours": hours,
                    "home_collection_available": home,
                    "sample_type": sample,
                    "preparation": preparation,
                    "is_active": True,
                    "data_classification": DATA_SIMULATED,
                },
            )
    if pharmacy and pharmacy.get("data_classification") == DATA_SIMULATED:
        for doc_id, name, generic, form, strength, pack, price, stock, needs_rx in DEMO_MEDICINES:
            inserted += _ensure_doc(
                "pharmacy_medicines",
                doc_id,
                {
                    "id": doc_id,
                    "pharmacy_id": "pharm-1",
                    "name": name,
                    "generic_name": generic,
                    "form": form,
                    "strength": strength,
                    "pack_size": pack,
                    "manufacturer": "Fictional Demo Manufacturer",
                    "price_inr": price,
                    "stock_quantity": stock,
                    "low_stock_threshold": 5,
                    "prescription_required": needs_rx,
                    "is_active": True,
                    "data_classification": DATA_SIMULATED,
                },
            )
    return inserted


def _seed_welcome_notification() -> int:
    return _ensure_doc(
        "notifications",
        "notif-1",
        {
            "id": "notif-1",
            "user_id": "user-patient-1",
            "category": "system",
            "title": "Welcome to SMARTCARE",
            "body": "Explore Hospital Discovery, AI Assistant, Emergency SOS, and the ABHA Benefits Hub.",
            "is_read": False,
            "data_classification": DATA_VERIFIED_PROVIDER,
        },
    )


def seed_demo_data() -> dict[str, Any]:
    """Idempotent development/demo seed for the document collections. Safe to run on every start."""
    sections = [{"section": "sql.demo_accounts", "status": "ensured", "inserted": _seed_demo_users()}]
    sections.append(
        _run_doc_section(
            "docs.demo_patient_profile.v1",
            [("patient_profiles", "user-patient-1"), ("emergency_qr_tokens", "SC-QR-DEMO-001")],
            _seed_patient_profile,
        )
    )
    sections.append(_run_doc_section("docs.demo_hospitals.v1", [("hospitals", f"hosp-{i}") for i in (1, 2, 3)], _seed_hospitals))
    sections.append(_run_doc_section("docs.demo_doctor.v1", [("doctor_profiles", "doc-1"), ("doctor_schedules", "sched-doc-1")], _seed_doctor))
    sections.append(_run_doc_section("docs.demo_doctors.v2", [("doctor_profiles", d[0]) for d in DEMO_DOCTORS], _seed_more_doctors))
    sections.append(_run_doc_section("docs.demo_ambulances.v1", [("ambulances", a[0]) for a in DEMO_DOC_AMBULANCES], _seed_ambulances))
    sections.append(_run_doc_section("docs.demo_benefits.v1", [("benefits", "ben-1"), ("benefits", "ben-2")], _seed_benefits))
    sections.append(
        _run_doc_section(
            "docs.demo_ecosystem.v1",
            [("laboratories", "lab-1"), ("diagnostic_tests", "test-1"), ("pharmacies", "pharm-1"), ("blood_donors", "donor-1")],
            _seed_ecosystem,
        )
    )
    sections.append(
        _run_doc_section(
            "docs.demo_partner_catalogue.v1",
            [("diagnostic_tests", DEMO_TESTS[0][0]), ("pharmacy_medicines", DEMO_MEDICINES[0][0])],
            _seed_partner_catalogue,
        )
    )
    sections.append(_run_doc_section("docs.demo_donors.v1", [("blood_donors", d[0]) for d in DEMO_DONORS], _seed_donors))
    sections.append(_run_doc_section("docs.welcome_notification.v1", [("notifications", "notif-1")], _seed_welcome_notification))
    corrections = apply_demo_identity_corrections(sql=False, documents=True)
    for result in sections:
        if result["status"] in {"seeded", "existing_documents_recognised"} or result.get("inserted"):
            logger.info("Demo seed section %s: %s (%s inserted)", result["section"], result["status"], result["inserted"])
    return {"sections": sections, "identity_corrections": corrections}
