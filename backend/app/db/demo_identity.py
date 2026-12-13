"""Fictional identities for SMARTCARE demonstration data.

Earlier seed data paired the names of real Indian hospitals (and a real government pharmacy brand)
with invented phone numbers, e-mail addresses, doctors and prices. That must never appear on a public
site, even with a "(DEMO)" suffix. This module defines clearly fictional replacements:

* invented hospital names, always suffixed "(DEMO)" / "(DEMO, MOCK HFR)";
* e-mail addresses on example.org (reserved for documentation, RFC 2606);
* non-dialable phone numbers (+91 followed by 00000..., which no Indian number starts with);
* street lines tagged "(DEMO ADDRESS)" (the city/state/PIN are kept so maps still work).

`apply_demo_identity_corrections()` updates rows that were seeded with the old identities. It only
changes a field whose value is still exactly the old seeded value, and only on records marked as
demo/mock data, so anything a person edited is left alone. Since Stage 3 this includes the seeded
demo login accounts (fixed IDs such as user-patient-1, tagged as simulated data): their e-mail and
phone move to example.org / non-dialable numbers. Accounts of real people are never touched.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

logger = logging.getLogger(__name__)

SQL_NAME_SUFFIX = "(DEMO, MOCK HFR)"
DOC_NAME_SUFFIX = "(DEMO)"
DEMO_ADDRESS_TAG = "(DEMO ADDRESS)"


def demo_phone(code: str) -> str:
    """Display format used by the SQL registry, e.g. +91-00000-01100 (not a dialable number)."""
    return f"+91-00000-{code}"


def demo_phone_compact(code: str) -> str:
    """Compact format used by the legacy document collections, e.g. +910000001100."""
    return f"+9100000{code}"


@dataclass(frozen=True)
class DemoHospital:
    index: int
    base_name: str
    street: str
    locality: str
    city: str
    # Values that the old seed data used for the same record (only these exact values get replaced).
    legacy_sql_name: str
    legacy_sql_address: str
    legacy_sql_phone: str
    legacy_sql_email: str
    legacy_sql_website: str
    legacy_emergency_phone: str
    legacy_formatted_address: str
    legacy_doc_name: str = ""
    legacy_doc_address: str = ""
    legacy_doc_phone: str = ""
    legacy_doc_email: str = ""

    @property
    def sql_id(self) -> str:
        return f"hfr-hosp-{self.index}"

    @property
    def doc_id(self) -> str:
        return f"hosp-{self.index}"

    @property
    def sql_name(self) -> str:
        return f"{self.base_name} {SQL_NAME_SUFFIX}"

    @property
    def doc_name(self) -> str:
        return f"{self.base_name} {DOC_NAME_SUFFIX}"

    @property
    def phone_code(self) -> str:
        return f"0{self.index}{self.index}00"

    @property
    def phone(self) -> str:
        return demo_phone(self.phone_code)

    @property
    def phone_compact(self) -> str:
        return demo_phone_compact(self.phone_code)

    @property
    def emergency_phone(self) -> str:
        return demo_phone(f"0{self.index}{self.index}08")

    @property
    def email(self) -> str:
        return f"demo-hospital-{self.index}@example.org"

    @property
    def website(self) -> str:
        return f"https://example.org/smartcare-demo/hospital-{self.index}"

    @property
    def sql_address(self) -> str:
        return f"Plot {self.index} {DEMO_ADDRESS_TAG}, {self.street}"

    @property
    def doc_address(self) -> str:
        return f"Plot {self.index} {DEMO_ADDRESS_TAG}, {self.locality}, {self.city}"


DEMO_HOSPITALS: dict[int, DemoHospital] = {
    1: DemoHospital(
        index=1,
        base_name="Aranyaka Heart & Multispecialty Hospital",
        street="Bommasandra, Hosur Road",
        locality="Bommasandra",
        city="Bengaluru",
        legacy_sql_name="Narayana Multispecialty Care (MOCK HFR)",
        legacy_sql_address="258/A Bommasandra Industrial Area, Hosur Road",
        legacy_sql_phone="+91-80-4000-1100",
        legacy_sql_email="desk@narayana-demo.in",
        legacy_sql_website="https://smartcare-demo.local/narayana",
        legacy_emergency_phone="+91-80-4000-1108",
        legacy_formatted_address="258/A Bommasandra Industrial Area, Hosur Road, Bengaluru, Karnataka 560099",
        legacy_doc_name="Narayana Multispecialty Care (DEMO)",
        legacy_doc_address="258/A Bommasandra, Bengaluru",
        legacy_doc_phone="+918040001100",
        legacy_doc_email="desk@narayana-demo.in",
    ),
    2: DemoHospital(
        index=2,
        base_name="Tarangini Trust Trauma & General Hospital",
        street="Sampangi Rama Nagar",
        locality="Sampangi Rama Nagar",
        city="Bengaluru",
        legacy_sql_name="St. Martha's Trauma & General Hospital (MOCK HFR)",
        legacy_sql_address="Nrupathunga Road, Sampangi Rama Nagar",
        legacy_sql_phone="+91-80-4000-2200",
        legacy_sql_email="info@stmarthas-demo.in",
        legacy_sql_website="https://smartcare-demo.local/stmarthas",
        legacy_emergency_phone="+91-80-4000-2299",
        legacy_formatted_address="Nrupathunga Road, Sampangi Rama Nagar, Bengaluru, Karnataka 560001",
        legacy_doc_name="St. Martha's Trauma & General Hospital (DEMO)",
        legacy_doc_address="Nrupathunga Road, Bengaluru",
        legacy_doc_phone="+918040002200",
        legacy_doc_email="info@stmarthas-demo.in",
    ),
    3: DemoHospital(
        index=3,
        base_name="Meghavarna Acute Care & Cardiac Centre",
        street="HAL Old Airport Road",
        locality="HAL Old Airport Road",
        city="Bengaluru",
        legacy_sql_name="Manipal Acute Care & Cardiac Center (MOCK HFR)",
        legacy_sql_address="98 HAL Old Airport Road",
        legacy_sql_phone="+91-80-4000-3300",
        legacy_sql_email="er@manipal-demo.in",
        legacy_sql_website="https://smartcare-demo.local/manipal",
        legacy_emergency_phone="+91-80-4000-3311",
        legacy_formatted_address="98 HAL Old Airport Road, Bengaluru, Karnataka 560017",
        legacy_doc_name="Manipal Acute Care & Cardiac Center (DEMO)",
        legacy_doc_address="98 HAL Old Airport Road, Bengaluru",
        legacy_doc_phone="+918040003300",
        legacy_doc_email="er@manipal-demo.in",
    ),
    4: DemoHospital(
        index=4,
        base_name="Sahasra Public Medical Centre",
        street="Ansari Nagar, Ring Road",
        locality="Ansari Nagar",
        city="New Delhi",
        legacy_sql_name="Safdarjung Public Medical Center (MOCK HFR)",
        legacy_sql_address="Ansari Nagar East, Ring Road",
        legacy_sql_phone="+91-11-2670-7444",
        legacy_sql_email="ms@safdarjung-demo.gov.in",
        legacy_sql_website="https://smartcare-demo.local/safdarjung",
        legacy_emergency_phone="+91-11-2670-7400",
        legacy_formatted_address="Ansari Nagar East, Ring Road, New Delhi, Delhi 110029",
    ),
    5: DemoHospital(
        index=5,
        base_name="Saagarika Civic General Hospital",
        street="Parel",
        locality="Parel",
        city="Mumbai",
        legacy_sql_name="KEM Civic General Hospital (MOCK HFR)",
        legacy_sql_address="Acharya Donde Marg, Parel",
        legacy_sql_phone="+91-22-2410-7000",
        legacy_sql_email="dean@kem-demo.gov.in",
        legacy_sql_website="https://smartcare-demo.local/kem",
        legacy_emergency_phone="+91-22-2410-7001",
        legacy_formatted_address="Acharya Donde Marg, Parel, Mumbai, Maharashtra 400012",
    ),
    6: DemoHospital(
        index=6,
        base_name="Thennila Multispecialty Medical Centre",
        street="Park Town",
        locality="Park Town",
        city="Chennai",
        legacy_sql_name="Rajiv Gandhi Multispecialty Medical Center (MOCK HFR)",
        legacy_sql_address="EVR Periyar Salai, Park Town",
        legacy_sql_phone="+91-44-2530-5000",
        legacy_sql_email="info@rggh-demo.tn.gov.in",
        legacy_sql_website="https://smartcare-demo.local/rggh",
        legacy_emergency_phone="+91-44-2530-5108",
        legacy_formatted_address="EVR Periyar Salai, Park Town, Chennai, Tamil Nadu 600003",
    ),
}

# Seeded fictional doctors were given invented numbers in the format of real State Medical Council
# registrations and Healthcare Professional Registry (HPR) IDs. Fictional doctors must not carry
# fabricated government/council identifiers at all, so these are cleared (empty / NULL). The existing
# verification endpoint already refuses to verify a credential without a sourced registration number.
# id -> (legacy registration number, legacy HPR id)
LEGACY_DOCTOR_IDENTIFIERS: dict[str, tuple[str, str]] = {
    "hfr-doc-1-0": ("KMC-45892", "HPR-IN-99101"),
    "hfr-doc-1-1": ("KMC-51204", "HPR-IN-99102"),
    "hfr-doc-2-0": ("KMC-39021", "HPR-IN-99103"),
    "hfr-doc-3-0": ("KMC-44312", "HPR-IN-99104"),
    "hfr-doc-4-0": ("DMC-19882", "HPR-IN-88011"),
    "hfr-doc-5-0": ("MMC-66421", "HPR-IN-77210"),
    "hfr-doc-6-0": ("TNMC-72190", "HPR-IN-66120"),
}
LEGACY_DEMO_DOCTOR_PROFILE_REGISTRATION = "KMC-45892"  # document doctor_profiles/doc-1


# Demo ambulances used real-format Karnataka number plates and the demo driver a real-format licence
# number. Both are government-issued identifiers, so demo units/drivers get clearly fake values.
LEGACY_VEHICLE_NUMBERS: dict[str, str] = {
    "amb-1": "KA-01-AE-1081",
    "amb-2": "KA-01-AE-1082",
    "amb-3": "KA-01-AE-1083",
    "amb-4": "KA-01-AE-1084",
}


def demo_vehicle_number(unit_id: str) -> str:
    return f"DEMO-AMB-{unit_id.split('-')[-1].zfill(3)}"


DEMO_DRIVER_LICENSE = "DEMO-DL-0001"
LEGACY_DRIVER_LICENSE = "KA01-EMS-2026-01"

DEMO_FLEET_NAME = "Aranyaka EMS Fleet (DEMO)"
LEGACY_FLEET_NAME = "Narayana EMS Fleet (DEMO)"
DEMO_FLEET_PHONE = DEMO_HOSPITALS[1].emergency_phone
LEGACY_FLEET_PHONE = "+91-80-4000-1108"

DEMO_LAB_NAME = "Lumina Path Diagnostics & Pathology (DEMO)"
LEGACY_LAB_NAME = "Apex Diagnostics & Pathology (DEMO)"
DEMO_LAB_BENEFIT_PROVIDER = "Lumina Path Diagnostics (DEMO)"
LEGACY_LAB_BENEFIT_PROVIDER = "Apex Diagnostics (DEMO)"
DEMO_PHARMACY_NAME = "Tulsi Leaf Generic Pharmacy (DEMO)"
LEGACY_PHARMACY_NAME = "Jan Aushadhi & Care Pharmacy (DEMO)"
DEMO_PHARMACY_PHONE = demo_phone_compact("04433")
LEGACY_PHARMACY_PHONE = "+918042223333"

# --------------------------------------------------------------------------------------------
# Stage 5: simulated hospitals are never "verified" and carry no government IDs
# --------------------------------------------------------------------------------------------

# Status stored on simulated records instead of "verified" (see app/services/data_classification.py).
SIMULATED_STATUS = "simulated_demo"
# Simulated hospitals get a clearly fake reference instead of an ABDM HFR facility ID.
DEMO_REFERENCE_TYPE = "SMARTCARE_DEMO_REFERENCE"
DEMO_REFERENCE_AUTHORITY = "SMARTCARE simulated demo data (not a government ID)"
SIMULATED_VERIFICATION_NOTE = "Simulated demo hospital: fictional data, never verified."


def demo_hospital_reference(hospital_id: str) -> str:
    return f"DEMO-{hospital_id.upper()}"


# Values the old seed wrote (only these exact values are replaced).
LEGACY_HFR_FACILITY_IDS: dict[int, str] = {
    1: "IN2910000101",
    2: "IN2910000102",
    3: "IN2910000103",
    4: "IN0710000201",
    5: "IN2710000301",
    6: "IN3310000401",
}
LEGACY_IDENTIFIER_TYPE = "ABDM_HFR_ID"
LEGACY_IDENTIFIER_AUTHORITY = "ABDM HFR (Mock Sandbox Seed)"
LEGACY_VERIFICATION_NOTE = "Seeded mock verification record for development testing."
LEGACY_MOCK_ACCREDITATIONS = (
    {"nabh_status": "NABH Accredited (Mock Seed)", "source": "nabh_accreditation"},
    {"nabh_status": "Entry-Level Certified (Mock)", "source": "nabh_accreditation"},
)
LEGACY_SPECIALTY_SOURCE = "hfr_registry"
# Store documents hospitals/hosp-N: an invented registration number and a star rating with no reviews.
LEGACY_DOC_HOSPITAL_REGISTRATION: dict[int, str] = {1: "KA-BLR-101", 2: "KA-BLR-102", 3: "KA-BLR-103"}
LEGACY_DOC_HOSPITAL_RATING: dict[int, float] = {1: 4.8, 2: 4.5, 3: 4.7}
DEMO_DOC_SOURCE = "SMARTCARE simulated demo data"
LEGACY_DOC_HOSPITAL_SOURCE: dict[int, str] = {
    1: "Hospital Admin Registration (Demo)",
    2: "Public Directory Extract (Demo)",
    3: "Public Directory Extract (Demo)",
}

# --------------------------------------------------------------------------------------------
# Demo login accounts (master prompt section 23)
# --------------------------------------------------------------------------------------------

# Public password of the demo accounts. They hold only fictional data, so the password is
# published (README). There is deliberately NO demo super admin: a super admin is created
# privately with backend/scripts/create_super_admin.py.
DEMO_PASSWORD = "SmartCare@2026"


@dataclass(frozen=True)
class DemoAccount:
    user_id: str
    role: str
    full_name: str
    email: str
    phone_code: str
    legacy_email: str = ""
    legacy_phone: str = ""
    preferred_language: str = "en"
    hospital_id: str = ""
    staff_subrole: str = ""

    @property
    def phone(self) -> str:
        return demo_phone_compact(self.phone_code)


DEMO_ACCOUNTS: tuple[DemoAccount, ...] = (
    DemoAccount("user-patient-1", "patient", "Aarav Sharma", "demo.patient@example.org", "90001",
                legacy_email="patient@smartcare.in", legacy_phone="+919876543210"),
    DemoAccount("user-doctor-1", "doctor", "Dr. Vikram Rao", "demo.doctor@example.org", "90002",
                legacy_email="doctor@smartcare.in", legacy_phone="+919876543211"),
    DemoAccount("user-hospital-1", "hospital_admin", "Meera Nair (Hospital Admin)", "demo.hospital@example.org", "90003",
                legacy_email="hospital@smartcare.in", legacy_phone="+919876543212"),
    DemoAccount("user-staff-1", "ambulance_driver", "Ramesh Gowda (Ambulance & ER Coordinator)", "demo.driver@example.org", "90004",
                legacy_email="staff@smartcare.in", legacy_phone="+919876543213", preferred_language="kn", hospital_id="hosp-1"),
    DemoAccount("user-diagnostic-1", "diagnostic_admin", "Demo Lab Administrator", "demo.lab@example.org", "90005"),
    DemoAccount("user-pharmacy-1", "pharmacy_admin", "Demo Pharmacy Administrator", "demo.pharmacy@example.org", "90006"),
    # Runs the SIMULATED ambulances and nothing else: no hospital, no patients, no administration.
    DemoAccount("user-demo-fleet-1", "hospital_staff", "Demo Fleet Operator", "demo.fleet@example.org", "90007",
                staff_subrole="demo_fleet_operator"),
)
DEMO_ACCOUNTS_BY_ID = {a.user_id: a for a in DEMO_ACCOUNTS}

# The super admin seeded before Stage 3 (local databases only) keeps working locally, but its
# contact details are replaced: the old e-mail used a real domain and the phone looked dialable.
LEGACY_SUPER_ADMIN_ID = "user-admin-1"
LEGACY_SUPER_ADMIN_CONTACT = {
    "email": ("admin@smartcare.in", "legacy.demo.superadmin@example.org"),
    "phone": ("+919876543214", None),
}

DEMO_EMERGENCY_CONTACT_PHONE = demo_phone_compact("90011")
LEGACY_EMERGENCY_CONTACTS = [{"name": "Priya Sharma", "relation": "Spouse", "phone": "+919811122233"}]
DEMO_EMERGENCY_CONTACTS = [{"name": "Priya Sharma", "relation": "Spouse", "phone": DEMO_EMERGENCY_CONTACT_PHONE}]
# A made-up ABHA address is a fabricated government health ID: the demo patient has none.
LEGACY_DEMO_ABHA_ID = "aarav.sharma@sbx"

DEMO_LAB_ADMIN_ID = "user-diagnostic-1"
DEMO_PHARMACY_ADMIN_ID = "user-pharmacy-1"


# Real institution names that must not appear anywhere in seeded or mock data (checked by tests).
REAL_INSTITUTION_MARKERS = (
    "Narayana",
    "Martha",
    "Manipal",
    "Safdarjung",
    "KEM ",
    "Rajiv Gandhi",
    "Nizam",
    "Ruby Hall",
    "SMS ",
    "Amrita",
    "Sakra",
    "Bowring",
    "Lady Curzon",
    "Indira Gandhi",
    "Aster",
    "Jan Aushadhi",
    "Apex Diagnostics",
)


# --------------------------------------------------------------------------------------------
# Corrections for rows seeded before Stage 2
# --------------------------------------------------------------------------------------------


def _apply_field_changes(target: Any, changes: dict[str, tuple[str, str]], getter, setter) -> list[str]:
    changed = []
    for field, (legacy, new) in changes.items():
        if getter(target, field) == legacy and legacy != new:
            setter(target, field, new)
            changed.append(field)
    return changed


def _sql_corrections() -> list[dict[str, Any]]:
    from app.db.models import (
        AmbulanceDriver,
        AmbulanceLocation,
        AmbulanceProvider,
        AmbulanceUnit,
        Doctor,
        Hospital,
        HospitalAdmin,
        HospitalEmergencyService,
        HospitalLocation,
    )
    from app.db.session import get_db_session

    report: list[dict[str, Any]] = []
    get_attr = getattr
    set_attr = setattr

    with get_db_session() as db:
        for ident in DEMO_HOSPITALS.values():
            hospital = db.get(Hospital, ident.sql_id)
            if hospital is None or not hospital.is_mock_data:
                continue
            fields = _apply_field_changes(
                hospital,
                {
                    "name": (ident.legacy_sql_name, ident.sql_name),
                    "address": (ident.legacy_sql_address, ident.sql_address),
                    "phone": (ident.legacy_sql_phone, ident.phone),
                    "email": (ident.legacy_sql_email, ident.email),
                    "website": (ident.legacy_sql_website, ident.website),
                },
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "hospitals", "id": hospital.id, "fields": fields})

            emergency = db.get(HospitalEmergencyService, f"emg-svc-{ident.index}")
            if emergency is not None and emergency.hospital_id == hospital.id:
                fields = _apply_field_changes(
                    emergency,
                    {"emergency_phone": (ident.legacy_emergency_phone, ident.emergency_phone)},
                    get_attr,
                    set_attr,
                )
                if fields:
                    report.append({"table": "hospital_emergency_services", "id": emergency.id, "fields": fields})

            location = db.get(HospitalLocation, f"hloc-{ident.index}")
            if location is not None and location.hospital_id == hospital.id:
                new_formatted = f"{ident.sql_address}, {hospital.city}, {hospital.state} {hospital.pincode}"
                fields = _apply_field_changes(
                    location,
                    {"formatted_address": (ident.legacy_formatted_address, new_formatted)},
                    get_attr,
                    set_attr,
                )
                if fields:
                    report.append({"table": "hospital_locations", "id": location.id, "fields": fields})

        mock_hospital_ids = {
            h.id for h in db.query(Hospital).filter(Hospital.id.in_([i.sql_id for i in DEMO_HOSPITALS.values()])).all() if h.is_mock_data
        }
        for doctor_id, (legacy_reg, legacy_hpr) in LEGACY_DOCTOR_IDENTIFIERS.items():
            doctor = db.get(Doctor, doctor_id)
            if doctor is None or doctor.hospital_id not in mock_hospital_ids:
                continue
            fields = _apply_field_changes(
                doctor,
                {"medical_registration_number": (legacy_reg, ""), "hpr_id": (legacy_hpr, None)},
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "doctors", "id": doctor.id, "fields": fields})

        provider = db.get(AmbulanceProvider, "prov-mock-1")
        if provider is not None and provider.is_mock_data:
            fields = _apply_field_changes(
                provider,
                {
                    "organization_name": (LEGACY_FLEET_NAME, DEMO_FLEET_NAME),
                    "contact_phone": (LEGACY_FLEET_PHONE, DEMO_FLEET_PHONE),
                    # Stage 6: the demo fleet was seeded as verified; demo data is never verified.
                    "verification_status": ("verified", SIMULATED_STATUS),
                    "is_verified": (True, False),
                },
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "ambulance_providers", "id": provider.id, "fields": fields})

        for unit_id, legacy_plate in LEGACY_VEHICLE_NUMBERS.items():
            unit = db.get(AmbulanceUnit, unit_id)
            if unit is not None and unit.is_mock_data:
                fields = _apply_field_changes(
                    unit,
                    {
                        "service_provider_name": (LEGACY_FLEET_NAME, DEMO_FLEET_NAME),
                        "contact_phone": (LEGACY_FLEET_PHONE, DEMO_FLEET_PHONE),
                        "vehicle_number": (legacy_plate, demo_vehicle_number(unit_id)),
                        "verification_status": ("verified", SIMULATED_STATUS),
                        "is_verified": (True, False),
                    },
                    get_attr,
                    set_attr,
                )
                if fields:
                    report.append({"table": "ambulances", "id": unit.id, "fields": fields})
            location = db.get(AmbulanceLocation, f"aloc-{unit_id}")
            if location is not None and location.gps_source == "simulated_demo":
                fields = _apply_field_changes(
                    location,
                    {"vehicle_number": (legacy_plate, demo_vehicle_number(unit_id))},
                    get_attr,
                    set_attr,
                )
                if fields:
                    report.append({"table": "ambulance_locations", "id": location.id, "fields": fields})

        driver = db.get(AmbulanceDriver, "drv-1")
        if driver is not None and driver.hospital_id in mock_hospital_ids:
            fields = _apply_field_changes(
                driver,
                {
                    "license_number": (LEGACY_DRIVER_LICENSE, DEMO_DRIVER_LICENSE),
                    "verification_status": ("verified", SIMULATED_STATUS),
                    "is_verified": (True, False),
                },
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "ambulance_drivers", "id": driver.id, "fields": fields})
        if driver is not None and driver.user_id == "user-staff-1":
            fields = _apply_field_changes(
                driver,
                {"phone": (DEMO_ACCOUNTS_BY_ID["user-staff-1"].legacy_phone, DEMO_ACCOUNTS_BY_ID["user-staff-1"].phone)},
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "ambulance_drivers", "id": driver.id, "fields": fields})

        hospital_admin = db.get(HospitalAdmin, "hadm-1")
        if hospital_admin is not None and hospital_admin.user_id == "user-hospital-1" and hospital_admin.hospital_id in mock_hospital_ids:
            account = DEMO_ACCOUNTS_BY_ID["user-hospital-1"]
            fields = _apply_field_changes(
                hospital_admin,
                {"email": (account.legacy_email, account.email), "phone": (account.legacy_phone, account.phone)},
                get_attr,
                set_attr,
            )
            if fields:
                report.append({"table": "hospital_admins", "id": hospital_admin.id, "fields": fields})

        report.extend(_simulated_hospital_corrections(db, mock_hospital_ids))
        report.extend(_demo_user_corrections(db))
    return report


def _simulated_hospital_corrections(db, mock_hospital_ids: set[str]) -> list[dict[str, Any]]:
    """Stage 5: seeded demo hospitals stop claiming verification, HFR IDs and accreditation.

    Same rules as above: only the seeded rows of hospitals flagged is_mock_data, and only fields that
    still hold the exact value the old seed wrote.
    """
    from app.db.models import (
        Doctor,
        Hospital,
        HospitalFacilityIdentifier,
        HospitalService,
        HospitalSpecialty,
        HospitalTreatment,
        HospitalVerification,
    )

    report: list[dict[str, Any]] = []

    def note(table: str, row_id: str, fields: list[str]) -> None:
        if fields:
            report.append({"table": table, "id": row_id, "fields": fields})

    for ident in DEMO_HOSPITALS.values():
        if ident.sql_id not in mock_hospital_ids:
            continue
        hospital = db.get(Hospital, ident.sql_id)
        legacy_hfr = LEGACY_HFR_FACILITY_IDS.get(ident.index, "")
        fields = _apply_field_changes(
            hospital,
            {
                "is_verified": (True, False),
                "verification_status": ("verified", SIMULATED_STATUS),
                "hfr_facility_id": (legacy_hfr, None),
            },
            getattr,
            setattr,
        )
        if hospital.accreditation_info in LEGACY_MOCK_ACCREDITATIONS:
            hospital.accreditation_info = {}
            fields.append("accreditation_info")
        note("hospitals", hospital.id, fields)

        identifier = db.get(HospitalFacilityIdentifier, f"ident-{ident.index}")
        if (
            identifier is not None
            and identifier.hospital_id == hospital.id
            and identifier.identifier_type == LEGACY_IDENTIFIER_TYPE
            and identifier.identifier_value == legacy_hfr
            and identifier.issuing_authority == LEGACY_IDENTIFIER_AUTHORITY
        ):
            identifier.identifier_type = DEMO_REFERENCE_TYPE
            identifier.identifier_value = demo_hospital_reference(hospital.id)
            identifier.issuing_authority = DEMO_REFERENCE_AUTHORITY
            identifier.is_primary = False
            identifier.verified_status = "not_applicable"
            note("hospital_facility_identifiers", identifier.id, ["identifier_type", "identifier_value", "issuing_authority", "verified_status"])

        verification = db.get(HospitalVerification, f"ver-{ident.index}")
        if (
            verification is not None
            and verification.hospital_id == hospital.id
            and verification.verification_status == "verified"
            and verification.review_notes == LEGACY_VERIFICATION_NOTE
        ):
            verification.hfr_facility_id = None
            verification.verification_status = SIMULATED_STATUS
            verification.abdm_registry_match = False
            verification.reviewed_by_user_id = None
            verification.review_notes = SIMULATED_VERIFICATION_NOTE
            verification.verified_at = None
            note("hospital_verification", verification.id, ["verification_status", "hfr_facility_id", "abdm_registry_match", "verified_at"])

        for spec in db.query(HospitalSpecialty).filter(
            HospitalSpecialty.hospital_id == hospital.id, HospitalSpecialty.id.like(f"spec-{ident.index}-%")
        ):
            legacy_code = f"HFR-{(spec.specialty_name or '')[:4].upper()}"
            if spec.source_type == LEGACY_SPECIALTY_SOURCE and spec.specialty_code == legacy_code:
                spec.specialty_code = f"DEMO-{(spec.specialty_name or '')[:4].upper()}"
                spec.source_type = SIMULATED_STATUS
                spec.is_verified = False
                note("hospital_specialties", spec.id, ["specialty_code", "source_type", "is_verified"])

        for treatment in db.query(HospitalTreatment).filter(
            HospitalTreatment.hospital_id == hospital.id, HospitalTreatment.id.like(f"trt-{ident.index}-%")
        ):
            note(
                "hospital_treatments",
                treatment.id,
                _apply_field_changes(treatment, {"verification_status": ("verified", SIMULATED_STATUS)}, getattr, setattr),
            )

        for service in db.query(HospitalService).filter(
            HospitalService.hospital_id == hospital.id, HospitalService.id.like(f"hsvc-{ident.index}-%")
        ):
            note("hospital_services", service.id, _apply_field_changes(service, {"is_verified": (True, False)}, getattr, setattr))

    for doctor_id in LEGACY_DOCTOR_IDENTIFIERS:
        doctor = db.get(Doctor, doctor_id)
        if doctor is not None and doctor.hospital_id in mock_hospital_ids:
            note("doctors", doctor.id, _apply_field_changes(doctor, {"is_verified": (True, False)}, getattr, setattr))
    db.flush()
    return report


def _demo_user_corrections(db) -> list[dict[str, Any]]:
    """Move the seeded demo accounts to example.org e-mails and non-dialable phones.

    Only accounts that are tagged as simulated demo data, have the seeded ID AND still hold the
    exact old value are changed. Real users' accounts are never touched. A new value already used
    by another account is skipped (logged), never forced.
    """
    from app.db.models import UserAccount
    from app.models.schemas import DATA_SIMULATED

    report: list[dict[str, Any]] = []
    plans: list[tuple[str, dict[str, tuple[Any, Any]], str]] = [
        (a.user_id, {"email": (a.legacy_email, a.email), "phone": (a.legacy_phone, a.phone)}, a.role)
        for a in DEMO_ACCOUNTS
        if a.legacy_email or a.legacy_phone
    ]
    plans.append((LEGACY_SUPER_ADMIN_ID, LEGACY_SUPER_ADMIN_CONTACT, "super_admin"))
    for user_id, changes, expected_role in plans:
        row = db.get(UserAccount, user_id)
        if row is None or (row.extra_data or {}).get("data_classification") != DATA_SIMULATED:
            continue
        if expected_role == "super_admin" and row.role != "super_admin":
            continue
        fields = []
        for field, (legacy, new) in changes.items():
            if not legacy or getattr(row, field) != legacy:
                continue
            if new is not None:
                taken = db.query(UserAccount.id).filter(getattr(UserAccount, field) == new, UserAccount.id != row.id).first()
                if taken is not None:
                    logger.warning("Demo account %s: %s not changed, the new value is used by another account", user_id, field)
                    continue
            setattr(row, field, new)
            fields.append(field)
        if fields:
            db.flush()
            report.append({"table": "users", "id": user_id, "fields": fields})
    return report


def _document_corrections() -> list[dict[str, Any]]:
    from app.models.schemas import DATA_SIMULATED
    from app.services.firebase_service import firebase_gw

    store = firebase_gw.store
    report: list[dict[str, Any]] = []

    def dict_get(doc, field):
        return doc.get(field)

    def dict_set(doc, field, value):
        doc[field] = value

    def correct(collection: str, doc_id: str, changes: dict[str, tuple[str, str]]) -> None:
        doc = store.get_doc(collection, doc_id)
        if not doc or doc.get("data_classification") != DATA_SIMULATED:
            return
        updates: dict[str, Any] = {}
        fields = _apply_field_changes(doc, changes, dict_get, lambda d, f, v: updates.__setitem__(f, v))
        if fields:
            store.set_doc(collection, doc_id, updates, merge=True)
            report.append({"collection": collection, "id": doc_id, "fields": fields})

    for ident in DEMO_HOSPITALS.values():
        if not ident.legacy_doc_name:
            continue
        correct(
            "hospitals",
            ident.doc_id,
            {
                "name": (ident.legacy_doc_name, ident.doc_name),
                "address": (ident.legacy_doc_address, ident.doc_address),
                "phone": (ident.legacy_doc_phone, ident.phone_compact),
                "email": (ident.legacy_doc_email, ident.email),
                # Stage 5: simulated, so never verified; no invented registration number or rating.
                "is_verified": (True, False),
                "verification_status": ("verified", SIMULATED_STATUS),
                "registration_number": (LEGACY_DOC_HOSPITAL_REGISTRATION.get(ident.index), ""),
                "rating": (LEGACY_DOC_HOSPITAL_RATING.get(ident.index), None),
                "source": (LEGACY_DOC_HOSPITAL_SOURCE.get(ident.index), DEMO_DOC_SOURCE),
            },
        )

    first = DEMO_HOSPITALS[1]
    correct(
        "doctor_profiles",
        "doc-1",
        {
            "hospital_name": (first.legacy_doc_name, first.doc_name),
            "medical_registration_number": (LEGACY_DEMO_DOCTOR_PROFILE_REGISTRATION, ""),
            "is_verified": (True, False),
            "verification_status": ("verified", SIMULATED_STATUS),
        },
    )
    correct("benefits", "ben-1", {"provider_name": (first.legacy_doc_name, first.doc_name)})
    correct("benefits", "ben-2", {"provider_name": (LEGACY_LAB_BENEFIT_PROVIDER, DEMO_LAB_BENEFIT_PROVIDER)})
    # Stage 9: only the provider of an offer may accept its codes. Demo offers that ran out start again.
    correct("benefits", "ben-1", {"provider_id": (None, first.doc_id)})
    correct("benefits", "ben-2", {"provider_id": (None, "lab-1")})
    for offer_id in ("ben-1", "ben-2"):
        old_end = (store.get_doc("benefits", offer_id) or {}).get("valid_until") or ""
        if old_end < date.today().isoformat():
            correct("benefits", offer_id, {"valid_until": (old_end or None, (date.today() + timedelta(days=90)).isoformat())})
    demo_phone = next((a.phone for a in DEMO_ACCOUNTS if a.user_id == "user-patient-1"), None)
    correct("blood_donors", "donor-1", {"pincode": (None, "560038"), "contact_phone": (None, demo_phone)})
    for unit_id, legacy_plate in LEGACY_VEHICLE_NUMBERS.items():
        correct("ambulances", unit_id, {"vehicle_number": (legacy_plate, demo_vehicle_number(unit_id))})
    correct("laboratories", "lab-1", {"name": (LEGACY_LAB_NAME, DEMO_LAB_NAME)})
    correct("diagnostic_tests", "test-1", {"lab_name": (LEGACY_LAB_NAME, DEMO_LAB_NAME)})
    correct(
        "pharmacies",
        "pharm-1",
        {"name": (LEGACY_PHARMACY_NAME, DEMO_PHARMACY_NAME), "phone": (LEGACY_PHARMACY_PHONE, DEMO_PHARMACY_PHONE)},
    )
    # Stage 3: the demo lab / pharmacy get their demo administrators (only if no admin is set).
    correct("laboratories", "lab-1", {"admin_user_id": (None, DEMO_LAB_ADMIN_ID)})
    correct("pharmacies", "pharm-1", {"admin_user_id": (None, DEMO_PHARMACY_ADMIN_ID)})
    # Stage 7: state openly that they are simulated; the blood test gets its category.
    correct("laboratories", "lab-1", {"verification_status": (None, SIMULATED_STATUS)})
    correct("pharmacies", "pharm-1", {"verification_status": (None, SIMULATED_STATUS)})
    correct("diagnostic_tests", "test-1", {"category": (None, "blood")})
    # Stage 3: no dialable emergency-contact phone and no made-up ABHA address for the demo patient.
    correct(
        "patient_profiles",
        "user-patient-1",
        {"emergency_contacts": (LEGACY_EMERGENCY_CONTACTS, DEMO_EMERGENCY_CONTACTS), "abha_id": (LEGACY_DEMO_ABHA_ID, "")},
    )
    qr = store.get_doc("emergency_qr_tokens", "SC-QR-DEMO-001")
    if qr and qr.get("patient_user_id") == "user-patient-1" and qr.get("emergency_contacts") == LEGACY_EMERGENCY_CONTACTS:
        store.set_doc(
            "emergency_qr_tokens",
            "SC-QR-DEMO-001",
            {"emergency_contacts": DEMO_EMERGENCY_CONTACTS, "data_classification": DATA_SIMULATED},
            merge=True,
        )
        report.append({"collection": "emergency_qr_tokens", "id": "SC-QR-DEMO-001", "fields": ["emergency_contacts"]})
    return report


def apply_demo_identity_corrections(*, sql: bool = True, documents: bool = True) -> list[dict[str, Any]]:
    """Replace legacy real-institution identities on seeded demo records. Idempotent."""
    report: list[dict[str, Any]] = []
    if sql:
        report.extend(_sql_corrections())
    if documents:
        report.extend(_document_corrections())
    for item in report:
        where = item.get("table") or item.get("collection")
        logger.info("Demo identity corrected: %s/%s fields=%s", where, item["id"], ",".join(item["fields"]))
    return report
