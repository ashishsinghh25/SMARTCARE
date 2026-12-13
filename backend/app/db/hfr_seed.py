"""Section-by-section seed of reference data and clearly labelled demo data (SQL registry).

Why sections: the previous seeder stopped as soon as the first demo hospital existed, so everything
added to it later (ambulance fleet, hospital locations, services) never reached older databases.

Two kinds of sections:
* ``ensure`` (reference data such as Indian states/districts and diseases): inserts any missing row by
  primary key on every start. Never updates or deletes.
* ``once`` (demo data): runs a single time per database and records a row in ``seed_markers``. If the
  section's rows already exist from an older seed, it is recorded as recognised without inserting
  anything, so a demo row that someone deliberately deleted is not brought back.

Every demo record is fictional (see app/db/demo_identity.py) and flagged is_mock_data=True.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy.exc import SQLAlchemyError

from app.db.demo_identity import (
    DEMO_ACCOUNTS_BY_ID,
    DEMO_DRIVER_LICENSE,
    DEMO_FLEET_NAME,
    DEMO_FLEET_PHONE,
    DEMO_HOSPITALS,
    DEMO_REFERENCE_AUTHORITY,
    DEMO_REFERENCE_TYPE,
    SIMULATED_STATUS,
    SIMULATED_VERIFICATION_NOTE,
    apply_demo_identity_corrections,
    demo_hospital_reference,
    demo_vehicle_number,
)
from app.db.india_locations_data import INDIA_STATES_AND_UTS, resolve_state_entry
from app.db.models import (
    AmbulanceDriver,
    AmbulanceLocation,
    AmbulanceProvider,
    AmbulanceUnit,
    Disease,
    DiseaseSpecialtyMapping,
    Doctor,
    Hospital,
    HospitalAdmin,
    HospitalApiSyncLog,
    HospitalDepartment,
    HospitalEmergencyService,
    HospitalFacility,
    HospitalFacilityIdentifier,
    HospitalLocation,
    HospitalPlaceId,
    HospitalService,
    HospitalSource,
    HospitalSpecialty,
    HospitalSyncLog,
    HospitalTreatment,
    HospitalVerification,
    IndiaLocation,
    SeedMarker,
)

logger = logging.getLogger(__name__)


class SectionSkipped(Exception):
    """Raised by a section when a dependency is missing; the section is retried on the next start."""


# ---------------------------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------------------------

DISEASES = [
    ("dis-cad", "Coronary Artery Disease", "I25.1", "Cardiology", "Narrowing of coronary arteries requiring medical or interventional management."),
    ("dis-stroke", "Acute Ischaemic Stroke", "I63.9", "Neurology", "Sudden cerebral blood flow blockage requiring emergency thrombolysis."),
    ("dis-trauma", "Polytrauma & Complex Fractures", "T07", "Orthopaedics & Trauma", "Multi-system accidental trauma requiring surgical fixation and ICU stabilization."),
    ("dis-ckd", "Chronic Kidney Disease (ESRD)", "N18.6", "Nephrology", "Renal replacement therapy and vascular access management."),
    ("dis-dengue", "Severe Dengue / Thrombocytopenia", "A97.1", "Internal Medicine", "Vector-borne viral illness requiring platelet and fluid monitoring."),
    ("dis-mat", "High-Risk Pregnancy & Delivery", "O09", "Obstetrics & Gynaecology", "Complicated perinatal care with NICU backup."),
]

DISEASE_SPECIALTY_MAPPINGS = [
    ("dsm-1", "dis-cad", "Cardiology", "Coronary interventions & cardiac evaluation."),
    ("dsm-2", "dis-cad", "Critical Care", "Acute coronary syndrome stabilization."),
    ("dsm-3", "dis-stroke", "Neurology", "Acute stroke thrombolysis & neurovascular triage."),
    ("dsm-4", "dis-stroke", "Emergency Medicine", "Golden-hour stroke emergency stabilization."),
    ("dsm-5", "dis-trauma", "Orthopaedics", "Fracture fixation & musculoskeletal trauma."),
    ("dsm-6", "dis-trauma", "Emergency Medicine", "Polytrauma resuscitation."),
    ("dsm-7", "dis-ckd", "Nephrology", "Renal replacement & dialysis management."),
    ("dsm-8", "dis-dengue", "General Medicine", "Febrile illness & platelet monitoring."),
    ("dsm-9", "dis-dengue", "Critical Care", "Dengue shock syndrome ICU care."),
    ("dsm-10", "dis-mat", "Obstetrics & Gynaecology", "High-risk obstetric & perinatal care."),
]

HOSPITAL_SOURCES = [
    dict(
        id="src-abdm-hfr",
        source_key="abdm_hfr",
        display_name="ABDM Health Facility Registry (HFR)",
        source_tier="official_registry",
        auth_type="oauth_client_credentials",
        rate_limit_per_min=30,
        cache_ttl_seconds=300,
        license_notes="Requires ABDM Sandbox/Production clientId & clientSecret; governed by NHA ABDM data policy.",
    ),
    dict(
        id="src-google-places",
        source_key="google_places",
        display_name="Google Places API (Hospital Directory)",
        source_tier="public_directory",
        auth_type="server_api_key",
        rate_limit_per_min=40,
        cache_ttl_seconds=600,
        license_notes="Requires GOOGLE_MAPS_SERVER_KEY; display Google attribution and do not store prohibited bulk exports.",
    ),
    dict(
        id="src-nha-pmjay",
        source_key="nha_pmjay",
        display_name="National Health Authority (NHA / PM-JAY Resources)",
        source_tier="official_registry",
        auth_type="authorized_feed",
        rate_limit_per_min=20,
        cache_ttl_seconds=900,
        license_notes="Uses NHA-published empaneled hospital feeds or authorized NHA endpoint.",
    ),
    dict(
        id="src-ogd-dir",
        source_key="ogd_directory",
        display_name="Authorized Healthcare Provider Directories (OGD / data.gov.in)",
        source_tier="public_directory",
        auth_type="api_key",
        rate_limit_per_min=30,
        cache_ttl_seconds=900,
        license_notes="Open Government Data India API (requires DATA_GOV_IN_API_KEY) under Government Open Data License.",
    ),
    dict(
        id="src-nabh",
        source_key="nabh_accreditation",
        display_name="NABH Accreditation Directory",
        source_tier="accreditation_body",
        auth_type="authorized_feed",
        rate_limit_per_min=20,
        cache_ttl_seconds=1800,
        license_notes="Accreditation verification against permitted NABH directory feed.",
    ),
    dict(
        id="src-website",
        source_key="official_website",
        display_name="Official Hospital Websites (Permitted Schema.org / FHIR)",
        source_tier="hospital_website",
        auth_type="opt_in_robots_compliant",
        rate_limit_per_min=10,
        cache_ttl_seconds=1800,
        license_notes="Reads only explicitly permitted domains with robots.txt compliance & Schema.org JSON-LD.",
    ),
]

# ---------------------------------------------------------------------------------------------
# Demo hospitals (fictional identities; clinical structure kept from the original seed)
# Doctors: (name, qualification, specialty, experience_years, fee_inr, linked_user_id)
# Fictional doctors deliberately have NO council registration number and NO HPR id.
# ---------------------------------------------------------------------------------------------


def _demo_hospital(index: int, **extra: Any) -> dict[str, Any]:
    ident = DEMO_HOSPITALS[index]
    return {
        "id": ident.sql_id,
        "name": ident.sql_name,
        "address": ident.sql_address,
        "phone": ident.phone,
        "email": ident.email,
        "website": ident.website,
        "emergency_phone": ident.emergency_phone,
        **extra,
    }


DEMO_HFR_HOSPITALS: list[dict[str, Any]] = [
    _demo_hospital(
        1,
        facility_type="Multi-Specialty Hospital",
        ownership_type="Private",
        state="Karnataka",
        district="Bengaluru Urban",
        city="Bengaluru",
        pincode="560099",
        latitude=12.9611,
        longitude=77.6387,
        registered_specialties=["Cardiology", "Neurology", "Emergency Medicine", "Critical Care"],
        legacy_hospital_id="hosp-1",
        admin_user_id="user-hospital-1",
        departments=[
            ("Cardiac Sciences", "Dr. Vikram Rao", "Block A, Level 2", True),
            ("Emergency & Trauma", "Dr. Karthik Menon", "Ground Floor ER", True),
            ("Neurosciences", "Dr. Nandini Iyer", "Block B, Level 3", True),
        ],
        treatments=[
            ("dis-cad", "Primary Coronary Angioplasty (PTCA)", "Emergency stenting for acute myocardial infarction.", 125000, 210000, "Stent brand upgrade, prolonged ICU stay beyond 48 hrs"),
            ("dis-stroke", "IV Thrombolysis (Stroke Protocol)", "Clot-dissolving therapy within the golden 4.5-hour window.", 48000, 85000, "Mechanical thrombectomy consumables"),
        ],
        doctors=[
            ("Dr. Vikram Rao", "MD, DM (Cardiology)", "Cardiology", 14, 800, "user-doctor-1"),
            ("Dr. Nandini Iyer", "MD, DM (Neurology)", "Neurology", 11, 900, None),
        ],
        facilities=[
            ("Cardiac Cath Lab", "equipment", 2, True, "24x7 primary angioplasty ready"),
            ("Intensive Care Unit (ICU)", "icu", 40, True, "Multipara telemetry & ventilators"),
            ("Licensed Blood Bank", "blood_bank", 1, True, "Component separation available"),
            ("64-Slice CT & 1.5T MRI", "diagnostic", 2, True, "Round-the-clock emergency imaging"),
        ],
        emergency=(True, "Level-1", 40, 12, 24, 14, True, True),
    ),
    _demo_hospital(
        2,
        facility_type="General & Trauma Hospital",
        ownership_type="Trust",
        state="Karnataka",
        district="Bengaluru Urban",
        city="Bengaluru",
        pincode="560001",
        latitude=12.9716,
        longitude=77.5892,
        registered_specialties=["Orthopaedics", "General Surgery", "Emergency Medicine", "Nephrology"],
        legacy_hospital_id="hosp-2",
        admin_user_id=None,
        departments=[
            ("Orthopaedics & Trauma", "Dr. Arvind Kulkarni", "Trauma Wing", True),
            ("Renal & Dialysis Unit", "Dr. Meenakshi S", "Block C, Level 1", False),
        ],
        treatments=[
            ("dis-trauma", "ORIF Fracture Fixation", "Internal orthopaedic fixation with titanium plates/nails.", 55000, 115000, "Custom implants and post-op physiotherapy"),
            ("dis-ckd", "Maintenance Haemodialysis Session", "4-hour bicarbonate dialysis with RO water.", 2200, 3800, "AV fistula surgery or dialyzer reuse kit"),
        ],
        doctors=[("Dr. Arvind Kulkarni", "MS (Ortho), DNB", "Orthopaedics", 16, 650, None)],
        facilities=[
            ("Trauma ICU", "icu", 22, True, "Dedicated orthopaedic trauma monitoring"),
            ("Haemodialysis Stations", "equipment", 16, True, "Hep-B/C isolated bays"),
            ("Blood Storage Center", "blood_bank", 1, True, "Cross-matching 24x7"),
        ],
        emergency=(True, "Level-2", 22, 7, 18, 6, True, True),
    ),
    _demo_hospital(
        3,
        facility_type="Tertiary Care Hospital",
        ownership_type="Private",
        state="Karnataka",
        district="Bengaluru Urban",
        city="Bengaluru",
        pincode="560017",
        latitude=12.9592,
        longitude=77.6480,
        registered_specialties=["Cardiology", "Neurology", "Obstetrics & Gynaecology", "Critical Care"],
        legacy_hospital_id="hosp-3",
        admin_user_id=None,
        departments=[
            ("Stroke & Neuro-ICU", "Dr. Rohan Deshmukh", "Tower 1, Level 4", True),
            ("Neonatology & NICU", "Dr. Priya Nair", "Tower 2, Level 2", True),
        ],
        treatments=[
            ("dis-mat", "High-Risk LSCS & NICU Stabilization", "Emergency caesarean section with Level-3 NICU support.", 68000, 120000, "Prolonged NICU ventilator days"),
            ("dis-dengue", "Severe Dengue ICU Monitoring", "Fluid resuscitation & single-donor platelet transfusion.", 18000, 42000, "Additional blood components"),
        ],
        doctors=[("Dr. Priya Nair", "MD, DGO (OB-GYN)", "Obstetrics & Gynaecology", 12, 750, None)],
        facilities=[
            ("Level-3 NICU", "icu", 18, True, "Neonatal ventilators & warmers"),
            ("3T MRI & Biplane Cath Lab", "diagnostic", 2, True, "Neuro-interventional imaging"),
            ("24x7 Blood Bank", "blood_bank", 1, True, "Single-donor apheresis"),
        ],
        emergency=(True, "Level-1", 34, 9, 20, 11, True, True),
    ),
    _demo_hospital(
        4,
        facility_type="Government Medical College Hospital",
        ownership_type="Government",
        state="Delhi",
        district="New Delhi",
        city="New Delhi",
        pincode="110029",
        latitude=28.5672,
        longitude=77.2100,
        registered_specialties=["Emergency Medicine", "General Medicine", "Orthopaedics", "Cardiology"],
        legacy_hospital_id=None,
        admin_user_id=None,
        departments=[
            ("Apex Trauma & Burns", "Dr. Sanjay Gupta", "Trauma Block", True),
            ("Internal Medicine", "Dr. Rekha Verma", "OPD Block B", True),
        ],
        treatments=[
            ("dis-dengue", "Public Dengue Fever Ward & Platelet Support", "Government protocol fluid & platelet management.", 0, 1500, "Subsidized / free under public scheme"),
            ("dis-trauma", "Emergency Trauma Stabilization", "24x7 public trauma bay resuscitation & ortho fixation.", 0, 5000, "Implants billed at govt rate"),
        ],
        doctors=[("Dr. Sanjay Gupta", "MS (General Surgery)", "Emergency Medicine", 18, 0, None)],
        facilities=[
            ("Public Trauma ICU", "icu", 60, True, "Government subsidized critical care"),
            ("Regional Blood Bank", "blood_bank", 1, True, "24x7 component bank"),
        ],
        emergency=(True, "Level-1", 60, 14, 45, 18, True, True),
    ),
    _demo_hospital(
        5,
        facility_type="Government Teaching Hospital",
        ownership_type="Government",
        state="Maharashtra",
        district="Mumbai",
        city="Mumbai",
        pincode="400012",
        latitude=19.0022,
        longitude=72.8419,
        registered_specialties=["Cardiology", "Nephrology", "Neurology", "General Surgery"],
        legacy_hospital_id=None,
        admin_user_id=None,
        departments=[("Cardiology & CVTS", "Dr. Mahesh Joshi", "Main Building, 3rd Floor", True)],
        treatments=[
            ("dis-cad", "Subsidized Coronary Angiography", "Diagnostic coronary angiogram under public health cover.", 2500, 12000, "Contrast & cath consumables"),
        ],
        doctors=[("Dr. Mahesh Joshi", "MD, DM (Cardiology)", "Cardiology", 15, 50, None)],
        facilities=[
            ("MICU & ICCU", "icu", 48, True, "24x7 cardiac monitoring"),
            ("Civic Blood Bank", "blood_bank", 1, True, "Whole blood & platelets"),
        ],
        emergency=(True, "Level-1", 48, 8, 35, 12, True, True),
    ),
    _demo_hospital(
        6,
        facility_type="Government Specialty Hospital",
        ownership_type="Government",
        state="Tamil Nadu",
        district="Chennai",
        city="Chennai",
        pincode="600003",
        latitude=13.0818,
        longitude=80.2755,
        registered_specialties=["Emergency Medicine", "Stroke Unit", "Nephrology", "Cardiology"],
        legacy_hospital_id=None,
        admin_user_id=None,
        departments=[("Stroke & Emergency", "Dr. Kavitha Subramanian", "Tower Block", True)],
        treatments=[
            ("dis-stroke", "Public Acute Stroke Care", "CT brain + emergency thrombolysis protocol.", 0, 4500, "Eligible under CMCHIS / AB-PMJAY"),
        ],
        doctors=[("Dr. Kavitha Subramanian", "MD, DM (Neurology)", "Neurology", 13, 0, None)],
        facilities=[
            ("Neuro ICU", "icu", 30, True, "24x7 stroke monitoring"),
            ("CT & Blood Bank", "diagnostic", 2, True, "Emergency triage ready"),
        ],
        emergency=(True, "Level-1", 30, 10, 28, 9, True, True),
    ),
]

DEMO_HOSPITAL_IDS = [h["id"] for h in DEMO_HFR_HOSPITALS]
EMERGENCY_CAPABLE_SPECIALTIES = {"Cardiology", "Emergency Medicine", "Critical Care", "Stroke Unit", "Orthopaedics"}

# (unit id, ambulance type, station area, driver user id, driver id, lat, lng, heading)
DEMO_FLEET_UNITS = [
    ("amb-1", "ALS (Advanced Life Support)", "Indiranagar 100ft Rd", "user-staff-1", "drv-1", 12.9720, 77.6320, 45),
    ("amb-2", "BLS (Basic Life Support)", "MG Road / Cubbon", None, None, 12.9660, 77.6010, 90),
    ("amb-3", "Cardiac ICU Mobile Unit", "Domlur / HAL Airport Rd", None, None, 12.9605, 77.6442, 310),
    ("amb-4", "Rapid Trauma Responder", "Koramangala 4th Block", None, None, 12.9352, 77.6245, 15),
]


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _add_missing(db, model, row_id: str, **fields: Any) -> int:
    if db.get(model, row_id) is not None:
        return 0
    db.add(model(id=row_id, **fields))
    return 1


def _any_exists(db, model, ids: list[str]) -> bool:
    return db.query(model.id).filter(model.id.in_(ids)).first() is not None


def run_seed_section(
    key: str,
    apply: Callable[[Any], int],
    *,
    once: bool,
    already_present: Optional[Callable[[Any], bool]] = None,
) -> dict[str, Any]:
    """Run one seed section in its own transaction. Failures are logged and reported, not hidden."""
    from app.db.session import get_db_session

    try:
        with get_db_session() as db:
            if once:
                if db.get(SeedMarker, key) is not None:
                    return {"section": key, "status": "already_applied", "inserted": 0}
                if already_present is not None and already_present(db):
                    db.add(
                        SeedMarker(
                            section=key,
                            status="existing_rows_recognised",
                            rows_inserted=0,
                            note="Rows from an earlier seed were found; nothing was inserted.",
                        )
                    )
                    return {"section": key, "status": "existing_rows_recognised", "inserted": 0}
            inserted = apply(db)
            if once:
                db.add(SeedMarker(section=key, status="seeded", rows_inserted=inserted, note=""))
            return {"section": key, "status": "seeded" if inserted else "up_to_date", "inserted": inserted}
    except SectionSkipped as skipped:
        logger.warning("Seed section %s skipped: %s", key, skipped)
        return {"section": key, "status": "skipped", "inserted": 0, "reason": str(skipped)}
    except SQLAlchemyError as exc:
        logger.exception("Seed section %s failed; the remaining sections still run.", key)
        return {"section": key, "status": "error", "inserted": 0, "error": f"{type(exc).__name__}: {getattr(exc, 'orig', exc)}"}


# ---------------------------------------------------------------------------------------------
# Section implementations
# ---------------------------------------------------------------------------------------------


def _seed_india_locations(db) -> int:
    existing = {row_id for (row_id,) in db.query(IndiaLocation.id).all()}
    existing_pairs = {(s, d) for (s, d) in db.query(IndiaLocation.state_name, IndiaLocation.district_name).all()}
    inserted = 0
    for st in INDIA_STATES_AND_UTS:
        for d_code, d_name in st["districts"]:
            row_id = f"ind-{st['state_lgd_code']}-{d_code}"
            if row_id in existing or (st["state_name"], d_name) in existing_pairs:
                continue
            db.add(
                IndiaLocation(
                    id=row_id,
                    state_name=st["state_name"],
                    state_lgd_code=st["state_lgd_code"],
                    is_union_territory=st["is_union_territory"],
                    district_name=d_name,
                    district_lgd_code=d_code,
                )
            )
            existing_pairs.add((st["state_name"], d_name))
            inserted += 1
    return inserted


def _seed_diseases(db) -> int:
    return sum(
        _add_missing(db, Disease, did, name=name, icd10_code=icd, category=cat, description=desc)
        for did, name, icd, cat, desc in DISEASES
    )


def _seed_disease_map(db) -> int:
    inserted = 0
    for mid, did, sname, note in DISEASE_SPECIALTY_MAPPINGS:
        if db.get(Disease, did) is None:
            continue
        inserted += _add_missing(db, DiseaseSpecialtyMapping, mid, disease_id=did, specialty_name=sname, relevance_note=note)
    return inserted


def _seed_sources(db) -> int:
    inserted = 0
    existing_keys = {key for (key,) in db.query(HospitalSource.source_key).all()}
    for src in HOSPITAL_SOURCES:
        if src["source_key"] in existing_keys or db.get(HospitalSource, src["id"]) is not None:
            continue
        db.add(HospitalSource(**src))
        inserted += 1
    return inserted


def _district_code(state: str, district: str) -> tuple[str, str]:
    st_meta = resolve_state_entry(state)
    if not st_meta:
        return "", ""
    for dc, dn in st_meta["districts"]:
        if dn.lower() == district.lower():
            return st_meta["state_lgd_code"], dc
    return st_meta["state_lgd_code"], ""


def _seed_demo_hospitals(db) -> int:
    now = _now()
    inserted = 0
    for idx, item in enumerate(DEMO_HFR_HOSPITALS, start=1):
        if db.get(Hospital, item["id"]) is not None:
            continue
        place_id = f"ChIJ_SMARTCARE_MOCK_{idx}"
        # Stage 5: simulated hospitals get no HFR facility ID (a government identifier), so only the
        # demo place ID can clash.
        clash = db.query(Hospital.id).filter(Hospital.google_place_id == place_id).first()
        if clash is not None:
            logger.warning("Demo hospital %s not seeded: identifier already used by hospital %s", item["id"], clash[0])
            continue
        st_code, d_code = _district_code(item["state"], item["district"])
        db.add(
            Hospital(
                id=item["id"],
                hfr_facility_id=None,
                google_place_id=place_id,
                name=item["name"],
                facility_type=item["facility_type"],
                ownership_type=item["ownership_type"],
                address=item["address"],
                state=item["state"],
                district=item["district"],
                city=item["city"],
                pincode=item["pincode"],
                latitude=item["latitude"],
                longitude=item["longitude"],
                phone=item["phone"],
                email=item["email"],
                website=item["website"],
                registered_specialties=item["registered_specialties"],
                # Simulated data is never verified and carries no accreditation claim.
                verification_status=SIMULATED_STATUS,
                is_verified=False,
                source_type="abdm_hfr_mock",
                is_mock_data=True,
                data_origin_tier="official_registry_mock",
                accreditation_info={},
                field_sources={
                    "name": {"source": "abdm_hfr", "tier": "official_registry_mock", "updated_at": now.isoformat()},
                    "address": {"source": "abdm_hfr", "tier": "official_registry_mock", "updated_at": now.isoformat()},
                    "specialties": {"source": "abdm_hfr", "tier": "official_registry_mock", "updated_at": now.isoformat()},
                    "treatments": {"source": "hospital_submitted", "tier": "hospital_verified", "updated_at": now.isoformat()},
                },
                legacy_hospital_id=item["legacy_hospital_id"],
                state_lgd_code=st_code,
                district_lgd_code=d_code,
                nationwide_status="MOCK",
                appointment_available=False,
                last_sync_at=now,
            )
        )
        db.flush()
        inserted += 1
        inserted += _add_missing(
            db,
            HospitalFacilityIdentifier,
            f"ident-{idx}",
            hospital_id=item["id"],
            identifier_type=DEMO_REFERENCE_TYPE,
            identifier_value=demo_hospital_reference(item["id"]),
            issuing_authority=DEMO_REFERENCE_AUTHORITY,
            is_primary=False,
            verified_status="not_applicable",
        )
        for s_idx, spec in enumerate(item["registered_specialties"]):
            inserted += _add_missing(
                db,
                HospitalSpecialty,
                f"spec-{idx}-{s_idx}",
                hospital_id=item["id"],
                specialty_name=spec,
                specialty_code=f"DEMO-{spec[:4].upper()}",
                source_type=SIMULATED_STATUS,
                is_verified=False,
            )
        dept_ids = []
        for d_idx, (dname, head, floor, is24) in enumerate(item["departments"]):
            did = f"dept-{idx}-{d_idx}"
            dept_ids.append(did)
            inserted += _add_missing(
                db,
                HospitalDepartment,
                did,
                hospital_id=item["id"],
                name=dname,
                head_doctor_name=head,
                floor_or_wing=floor,
                is_24x7=is24,
                data_source="hospital_submitted",
            )
        db.flush()
        for t_idx, (dis_id, tname, summary, cmin, cmax, excl) in enumerate(item["treatments"]):
            inserted += _add_missing(
                db,
                HospitalTreatment,
                f"trt-{idx}-{t_idx}",
                hospital_id=item["id"],
                disease_id=dis_id if db.get(Disease, dis_id) is not None else None,
                department_id=dept_ids[0] if dept_ids else None,
                treatment_name=tname,
                procedure_summary=summary,
                estimated_min_cost_inr=cmin,
                estimated_max_cost_inr=cmax,
                exclusions=excl,
                verification_status=SIMULATED_STATUS,
                data_source="hospital_submitted",
            )
        for doc_idx, (dname, qual, spec, exp, fee, uid) in enumerate(item["doctors"]):
            inserted += _add_missing(
                db,
                Doctor,
                f"hfr-doc-{idx}-{doc_idx}",
                hospital_id=item["id"],
                user_id=uid,
                hpr_id=None,
                full_name=dname,
                medical_registration_number="",
                qualification=qual,
                specialty=spec,
                experience_years=exp,
                consultation_fee_inr=fee,
                is_verified=False,  # fictional doctor: never verified
            )
        for f_idx, (fname, cat, cap, avail, notes) in enumerate(item["facilities"]):
            inserted += _add_missing(
                db,
                HospitalFacility,
                f"fac-{idx}-{f_idx}",
                hospital_id=item["id"],
                facility_name=fname,
                category=cat,
                capacity_count=cap,
                is_available=avail,
                notes=notes,
                data_source="hospital_submitted",
            )
        em24, tlevel, icu_t, icu_a, er_t, vent_a, bb, amb = item["emergency"]
        inserted += _add_missing(
            db,
            HospitalEmergencyService,
            f"emg-svc-{idx}",
            hospital_id=item["id"],
            emergency_24x7=em24,
            trauma_level=tlevel,
            icu_beds_total=icu_t,
            icu_beds_available=icu_a,
            emergency_beds_total=er_t,
            ventilators_available=vent_a,
            blood_bank_available=bb,
            ambulance_available=amb,
            emergency_phone=item["emergency_phone"],
        )
        inserted += _add_missing(
            db,
            HospitalVerification,
            f"ver-{idx}",
            hospital_id=item["id"],
            hfr_facility_id=None,
            verification_status=SIMULATED_STATUS,
            abdm_registry_match=False,
            reviewed_by_user_id=None,
            review_notes=SIMULATED_VERIFICATION_NOTE,
            verified_at=None,
        )
        if item.get("admin_user_id"):
            inserted += _add_missing(
                db,
                HospitalAdmin,
                f"hadm-{idx}",
                hospital_id=item["id"],
                user_id=item["admin_user_id"],
                full_name="Meera Nair (Hospital Admin)",
                email=DEMO_ACCOUNTS_BY_ID["user-hospital-1"].email,
                phone=DEMO_ACCOUNTS_BY_ID["user-hospital-1"].phone,
                designation="Medical Superintendent / Admin",
            )
    return inserted


def _any_demo_hospital(db) -> bool:
    return _any_exists(db, Hospital, DEMO_HOSPITAL_IDS)


def _seed_demo_geo(db) -> int:
    inserted = 0
    for idx, item in enumerate(DEMO_HFR_HOSPITALS, start=1):
        hospital = db.get(Hospital, item["id"])
        if hospital is None:
            continue
        if hospital.latitude is not None and hospital.longitude is not None:
            has_location = db.query(HospitalLocation.id).filter(HospitalLocation.hospital_id == hospital.id).first()
            if has_location is None:
                inserted += _add_missing(
                    db,
                    HospitalLocation,
                    f"hloc-{idx}",
                    hospital_id=hospital.id,
                    formatted_address=f"{hospital.address}, {hospital.city}, {hospital.state} {hospital.pincode}",
                    latitude=hospital.latitude,
                    longitude=hospital.longitude,
                    geocoding_source="mock_seeded",
                )
        place_id = f"ChIJ_SMARTCARE_MOCK_{idx}"
        if db.query(HospitalPlaceId.id).filter(HospitalPlaceId.google_place_id == place_id).first() is None:
            inserted += _add_missing(
                db,
                HospitalPlaceId,
                f"gpid-{idx}",
                hospital_id=hospital.id,
                google_place_id=place_id,
                place_types=["hospital", "health", "point_of_interest"],
                rating=None,
                user_ratings_total=0,
                business_status="OPERATIONAL",
            )
        for s_idx, spec in enumerate(item["registered_specialties"]):
            inserted += _add_missing(
                db,
                HospitalService,
                f"hsvc-{idx}-{s_idx}",
                hospital_id=hospital.id,
                service_name=f"{spec} Care",
                specialty_category=spec,
                is_emergency_capable=spec in EMERGENCY_CAPABLE_SPECIALTIES,
                is_verified=False,
                source="hospital_submitted",
            )
    return inserted


def _any_demo_geo(db) -> bool:
    n = len(DEMO_HFR_HOSPITALS)
    return (
        _any_exists(db, HospitalLocation, [f"hloc-{i}" for i in range(1, n + 1)])
        or _any_exists(db, HospitalPlaceId, [f"gpid-{i}" for i in range(1, n + 1)])
        or db.query(HospitalService.id).filter(HospitalService.id.like("hsvc-%")).first() is not None
    )


def _seed_sync_logs(db) -> int:
    inserted = _add_missing(
        db,
        HospitalApiSyncLog,
        "sync-seed-1",
        hospital_id=None,
        sync_type="initial_mock_seed",
        abdm_mode="mock",
        request_id="seed-init-0001",
        endpoint_called="local://mock-hfr-directory",
        http_status=200,
        records_fetched=len(DEMO_HFR_HOSPITALS),
        status="mock_fallback",
        error_message="Mock HFR directory initialized (no live ABDM credentials configured).",
        duration_ms=12,
    )
    inserted += _add_missing(
        db,
        HospitalSyncLog,
        "aggr-seed-1",
        source_key="abdm_hfr",
        sync_trigger="initial_seed",
        mode_used="mock",
        query_params={"scope": "pan-india-seed"},
        records_discovered=len(DEMO_HFR_HOSPITALS),
        records_imported=len(DEMO_HFR_HOSPITALS),
        duplicates_flagged=0,
        records_failed=0,
        status="mock_fallback",
        error_message="Development mock aggregation seed loaded.",
        duration_ms=15,
    )
    return inserted


def _any_sync_log(db) -> bool:
    return _any_exists(db, HospitalApiSyncLog, ["sync-seed-1"]) or _any_exists(db, HospitalSyncLog, ["aggr-seed-1"])


def _seed_demo_fleet(db) -> int:
    base_hospital = db.get(Hospital, "hfr-hosp-1")
    if base_hospital is None or not base_hospital.is_mock_data:
        raise SectionSkipped("demo hospital hfr-hosp-1 is not present yet")
    now = _now()
    inserted = _add_missing(
        db,
        AmbulanceProvider,
        "prov-mock-1",
        owner_user_id="user-hospital-1",
        organization_name=DEMO_FLEET_NAME,
        provider_type="hospital_ems",
        registration_number="DEMO-EMS-01",
        contact_phone=DEMO_FLEET_PHONE,
        city="Bengaluru",
        state="Karnataka",
        verification_status=SIMULATED_STATUS,  # demo data is never verified (Stage 6)
        is_verified=False,
        is_mock_data=True,
    )
    license_taken = db.query(AmbulanceDriver.id).filter(AmbulanceDriver.license_number == DEMO_DRIVER_LICENSE).first()
    if license_taken is None:
        inserted += _add_missing(
            db,
            AmbulanceDriver,
            "drv-1",
            user_id="user-staff-1",
            hospital_id="hfr-hosp-1",
            full_name="Ramesh Gowda",
            phone=DEMO_ACCOUNTS_BY_ID["user-staff-1"].phone,
            license_number=DEMO_DRIVER_LICENSE,
            verification_status=SIMULATED_STATUS,
            is_verified=False,
        )
    db.flush()
    driver_exists = db.get(AmbulanceDriver, "drv-1") is not None
    for aid, atype, area, duid, did, alat, alng, hdg in DEMO_FLEET_UNITS:
        plate = demo_vehicle_number(aid)
        if db.query(AmbulanceUnit.id).filter(AmbulanceUnit.vehicle_number == plate).first() is None:
            inserted += _add_missing(
                db,
                AmbulanceUnit,
                aid,
                vehicle_number=plate,
                ambulance_type=atype,
                station_area=area,
                hospital_id="hfr-hosp-1",
                driver_id=did if (did and driver_exists) else None,
                equipment=["AED", "Oxygen", "Monitor"],
                is_available=True,
                provider_id="prov-mock-1",
                service_provider_name=DEMO_FLEET_NAME,
                contact_phone=DEMO_FLEET_PHONE,
                current_lat=alat,
                current_lng=alng,
                last_gps_update=now,
                verification_status=SIMULATED_STATUS,
                is_verified=False,
                is_mock_data=True,
            )
        if db.query(AmbulanceLocation.id).filter(AmbulanceLocation.ambulance_id == aid).first() is None:
            inserted += _add_missing(
                db,
                AmbulanceLocation,
                f"aloc-{aid}",
                ambulance_id=aid,
                vehicle_number=plate,
                driver_user_id=duid,
                latitude=alat,
                longitude=alng,
                speed_kmh=0.0,
                heading_deg=hdg,
                gps_source="simulated_demo",
                gps_label="DEMO / SIMULATED",
                is_available=True,
            )
    return inserted


def _any_demo_fleet(db) -> bool:
    unit_ids = [u[0] for u in DEMO_FLEET_UNITS]
    return (
        _any_exists(db, AmbulanceProvider, ["prov-mock-1"])
        or _any_exists(db, AmbulanceDriver, ["drv-1"])
        or _any_exists(db, AmbulanceUnit, unit_ids)
        or _any_exists(db, AmbulanceLocation, [f"aloc-{u}" for u in unit_ids])
    )


def seed_hfr_database() -> dict[str, Any]:
    """Seed reference + demo data section by section. Safe to run on every start."""
    from app.db.session import init_hfr_db

    init_hfr_db()
    sections = [
        run_seed_section("reference.india_locations.v1", _seed_india_locations, once=False),
        run_seed_section("reference.diseases.v1", _seed_diseases, once=False),
        run_seed_section("reference.disease_specialty_map.v1", _seed_disease_map, once=False),
        run_seed_section("reference.hospital_sources.v1", _seed_sources, once=False),
        run_seed_section("demo.hfr_hospitals.v1", _seed_demo_hospitals, once=True, already_present=_any_demo_hospital),
        run_seed_section("demo.hfr_hospital_geo.v1", _seed_demo_geo, once=True, already_present=_any_demo_geo),
        run_seed_section("demo.seed_sync_logs.v1", _seed_sync_logs, once=True, already_present=_any_sync_log),
        run_seed_section("demo.ambulance_fleet.v1", _seed_demo_fleet, once=True, already_present=_any_demo_fleet),
    ]
    corrections: list[dict[str, Any]] = []
    try:
        corrections = apply_demo_identity_corrections(sql=True, documents=False)
    except SQLAlchemyError:
        logger.exception("Demo identity corrections (SQL) failed")
        sections.append({"section": "demo.identity_corrections.sql", "status": "error", "inserted": 0})
    for result in sections:
        if result["status"] in {"seeded", "existing_rows_recognised", "skipped", "error"}:
            logger.info("Seed section %s: %s (%s rows)", result["section"], result["status"], result["inserted"])
    return {"sections": sections, "identity_corrections": corrections}
