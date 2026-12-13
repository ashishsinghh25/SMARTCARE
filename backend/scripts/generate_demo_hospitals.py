"""Generate clearly labelled SIMULATED demo hospitals and staff (master prompt: optional demo target).

Nothing here is real. Every hospital and staff record this script writes is:
- named "... (DEMO 0001)" / "... (DEMO)", with e-mails on example.org, non-dialable phone numbers
  (+91-00000-...), street lines tagged "(DEMO ADDRESS)" and no government-format IDs at all;
- stored with is_mock_data = True, source_type "smartcare_demo_generator",
  verification_status "simulated_demo" and data_classification SIMULATED_DEMO, so every API and page
  labels it SIMULATED DEMO DATA and it can never be marked verified;
- placed at a random point near a real city centre (the coordinates are simulated, not a real site).

It is deterministic (the same numbers give the same records) and idempotent (records that already
exist are skipped, nothing is updated or deleted). It never runs on its own: you run it by hand.
The default is a DRY RUN that only prints what it would add; add --apply to write.

Run from the backend folder:

    cd "D:\\DTI PROJECT\\backend"
    python scripts\\generate_demo_hospitals.py --hospitals 20 --staff-per-hospital 10
    python scripts\\generate_demo_hospitals.py --hospitals 20 --staff-per-hospital 10 --apply

Limits: at most 2000 hospitals and 100 staff per hospital per run. Uses DATABASE_URL like the app.
Do not run it against the public production database unless you really want demo rows there.
"""
from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

MAX_HOSPITALS = 2000
MAX_STAFF = 100
SOURCE_KEY = "smartcare_demo"
SOURCE_TYPE = "smartcare_demo_generator"
SIMULATED_DEMO = "SIMULATED_DEMO"

# Real city centres (public knowledge) used only as map anchors; each hospital is offset randomly.
CITIES = [
    ("Bengaluru", "Karnataka", "Bengaluru Urban", "560001", 12.9716, 77.5946),
    ("Mysuru", "Karnataka", "Mysuru", "570001", 12.2958, 76.6394),
    ("Chennai", "Tamil Nadu", "Chennai", "600001", 13.0827, 80.2707),
    ("Coimbatore", "Tamil Nadu", "Coimbatore", "641001", 11.0168, 76.9558),
    ("Hyderabad", "Telangana", "Hyderabad", "500001", 17.3850, 78.4867),
    ("Mumbai", "Maharashtra", "Mumbai", "400001", 19.0760, 72.8777),
    ("Pune", "Maharashtra", "Pune", "411001", 18.5204, 73.8567),
    ("New Delhi", "Delhi", "New Delhi", "110001", 28.6139, 77.2090),
    ("Jaipur", "Rajasthan", "Jaipur", "302001", 26.9124, 75.7873),
    ("Lucknow", "Uttar Pradesh", "Lucknow", "226001", 26.8467, 80.9462),
    ("Kolkata", "West Bengal", "Kolkata", "700001", 22.5726, 88.3639),
    ("Bhubaneswar", "Odisha", "Khordha", "751001", 20.2961, 85.8245),
    ("Ahmedabad", "Gujarat", "Ahmedabad", "380001", 23.0225, 72.5714),
    ("Kochi", "Kerala", "Ernakulam", "682001", 9.9312, 76.2673),
    ("Guwahati", "Assam", "Kamrup Metropolitan", "781001", 26.1445, 91.7362),
    ("Bhopal", "Madhya Pradesh", "Bhopal", "462001", 23.2599, 77.4126),
    ("Patna", "Bihar", "Patna", "800001", 25.5941, 85.1376),
    ("Chandigarh", "Chandigarh", "Chandigarh", "160017", 30.7333, 76.7794),
]
# Invented name parts (no real institution names).
NAME_A = ["Amrapali", "Chandrika", "Deepanjali", "Hemavati", "Kaveri", "Mandakini", "Neelagiri", "Pushpaka",
          "Saranga", "Tamarind", "Udayagiri", "Vasundhara", "Yamuna Vale", "Zarina", "Bakul", "Gulmohar"]
NAME_B = ["Care Centre", "General Hospital", "Multispecialty Hospital", "Community Hospital", "Medical Centre",
          "Health Campus", "Clinic & Nursing Home", "Children's Hospital"]
FACILITY_TYPES = ["General Hospital", "Multi-Specialty Hospital", "Community Health Centre", "Nursing Home"]
OWNERSHIP = ["Private", "Trust", "Government", "Cooperative"]
SPECIALTIES = ["General Medicine", "Paediatrics", "Cardiology", "Orthopaedics", "Obstetrics & Gynaecology",
               "Emergency Medicine", "ENT", "Dermatology", "Nephrology", "Neurology", "General Surgery"]
FACILITIES = [("Pharmacy", "pharmacy"), ("Pathology Lab", "diagnostic"), ("X-Ray", "diagnostic"),
              ("ICU", "icu"), ("Blood Storage", "blood_bank"), ("Operation Theatre", "equipment"),
              ("Physiotherapy", "equipment"), ("Ultrasound", "diagnostic")]
FIRST = ["Aarohi", "Bhavesh", "Charu", "Devansh", "Esha", "Farhan", "Gauri", "Harish", "Ishita", "Jatin",
         "Kavya", "Lokesh", "Meghna", "Nikhil", "Ojas", "Pallavi", "Qasim", "Ritika", "Sahil", "Tanvi",
         "Uday", "Vidya", "Wasim", "Yamini", "Zubin"]
LAST = ["Acharya", "Bhat", "Chawla", "Desai", "Fernandes", "Gill", "Hegde", "Iyer", "Joshi", "Kulkarni",
        "Menon", "Nair", "Pillai", "Rao", "Sethi", "Thakur", "Verma", "Yadav"]
ROLES = [
    ("Doctor", ["Consultant", "Resident Medical Officer", "Duty Doctor"]),
    ("Nurse", ["Staff Nurse", "Nursing Supervisor", "ICU Nurse"]),
    ("Technician", ["Lab Technician", "Radiology Technician", "OT Technician"]),
    ("Pharmacist", ["Pharmacist"]),
    ("Front Office", ["Receptionist", "Billing Executive"]),
    ("Administration", ["Hospital Administrator", "Records Officer"]),
    ("Support", ["Ward Assistant", "Ambulance Coordinator"]),
]
EMPLOYMENT = ["Full-time", "Full-time", "Full-time", "Part-time", "Visiting", "On leave"]


def hospital_id(index: int) -> str:
    return f"demo-hosp-{index:04d}"


def staff_id(index: int, number: int) -> str:
    return f"demo-staff-{index:04d}-{number:03d}"


def demo_phone(code: int) -> str:
    """+91-00000-xxxxx: no Indian phone number starts with 00000, so it cannot be dialled."""
    return f"+91-00000-{code % 100000:05d}"


def build_hospital(index: int) -> dict:
    rnd = random.Random(f"smartcare-demo-hospital-{index}")
    city, state, district, pincode, lat, lng = CITIES[(index - 1) % len(CITIES)]
    name = f"{rnd.choice(NAME_A)} {rnd.choice(NAME_B)} (DEMO {index:04d})"
    specialties = rnd.sample(SPECIALTIES, k=rnd.randint(3, 5))
    return {
        "id": hospital_id(index),
        "name": name,
        "facility_type": rnd.choice(FACILITY_TYPES),
        "ownership_type": rnd.choice(OWNERSHIP),
        "address": f"Plot {index} (DEMO ADDRESS), Sector {rnd.randint(1, 40)}",
        "city": city,
        "state": state,
        "district": district,
        "pincode": pincode,
        "latitude": round(lat + rnd.uniform(-0.06, 0.06), 6),
        "longitude": round(lng + rnd.uniform(-0.06, 0.06), 6),
        "phone": demo_phone(80000 + index),
        "email": f"demo-hospital-g{index:04d}@example.org",
        "website": f"https://example.org/smartcare-demo/generated-{index:04d}",
        "specialties": specialties,
        "facilities": rnd.sample(FACILITIES, k=rnd.randint(3, 5)),
        "emergency_24x7": rnd.random() < 0.6,
        "icu_total": rnd.choice([0, 4, 6, 8, 12, 20]),
    }


def build_staff(index: int, count: int, departments: list[str]) -> list[dict]:
    out = []
    for number in range(1, count + 1):
        rnd = random.Random(f"smartcare-demo-staff-{index}-{number}")
        role, designations = rnd.choice(ROLES)
        out.append(
            {
                "id": staff_id(index, number),
                "full_name": f"{rnd.choice(FIRST)} {rnd.choice(LAST)} (DEMO)",
                "staff_role": role,
                "designation": rnd.choice(designations),
                "department": rnd.choice(departments) if role in {"Doctor", "Nurse", "Technician"} else "Administration",
                "contact": demo_phone(70000 + (index * 37 + number) % 10000),
                "employment_status": rnd.choice(EMPLOYMENT),
            }
        )
    return out


def ensure_source(db) -> bool:
    from app.db.models import HospitalSource

    if db.query(HospitalSource).filter(HospitalSource.source_key == SOURCE_KEY).first() is not None:
        return False
    db.add(
        HospitalSource(
            id="src-smartcare-demo",
            source_key=SOURCE_KEY,
            display_name="SMARTCARE simulated demo generator (fictional data)",
            source_tier="simulated_demo",
            auth_type="none",
            is_enabled=False,  # never used for imports or sync
            license_notes="Fictional records generated by scripts/generate_demo_hospitals.py. Not real facilities or people.",
        )
    )
    return True


def generate(db, hospitals: int, staff_per_hospital: int, start: int = 1, apply: bool = False) -> dict:
    from app.db.demo_identity import SIMULATED_STATUS
    from app.db.models import Hospital, HospitalDepartment, HospitalEmergencyService, HospitalFacility, HospitalLocation, HospitalStaff

    now = datetime.now(timezone.utc)
    summary = {"hospitals_new": 0, "hospitals_existing": 0, "staff_new": 0, "staff_existing": 0, "source_created": False}
    if apply:
        summary["source_created"] = ensure_source(db)
        db.flush()
    for index in range(start, start + hospitals):
        item = build_hospital(index)
        exists = db.get(Hospital, item["id"]) is not None
        if exists:
            summary["hospitals_existing"] += 1
        else:
            summary["hospitals_new"] += 1
            if apply:
                db.add(
                    Hospital(
                        id=item["id"],
                        hfr_facility_id=None,
                        google_place_id=None,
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
                        registered_specialties=item["specialties"],
                        verification_status=SIMULATED_STATUS,
                        is_verified=False,
                        source_type=SOURCE_TYPE,
                        is_mock_data=True,
                        accreditation_info={},
                        field_sources={"all_fields": {"source": SOURCE_TYPE, "tier": "simulated_demo", "updated_at": now.isoformat()}},
                        data_origin_tier="simulated_demo",
                        nationwide_status="MOCK",
                        appointment_available=False,
                        last_sync_at=now,
                    )
                )
                db.flush()
                for d_idx, spec in enumerate(item["specialties"]):
                    db.add(HospitalDepartment(id=f"{item['id']}-dept-{d_idx}", hospital_id=item["id"], name=spec, head_doctor_name="", floor_or_wing="", is_24x7=spec == "Emergency Medicine", data_source=SOURCE_TYPE))
                for f_idx, (fname, cat) in enumerate(item["facilities"]):
                    db.add(HospitalFacility(id=f"{item['id']}-fac-{f_idx}", hospital_id=item["id"], facility_name=fname, category=cat, capacity_count=0, is_available=True, notes="Simulated demo facility", data_source=SOURCE_TYPE))
                if item["emergency_24x7"]:
                    db.add(
                        HospitalEmergencyService(
                            id=f"{item['id']}-emg",
                            hospital_id=item["id"],
                            emergency_24x7=True,
                            trauma_level="Basic",
                            icu_beds_total=item["icu_total"],
                            icu_beds_available=item["icu_total"] // 2,
                            emergency_beds_total=item["icu_total"] + 4,
                            ventilators_available=item["icu_total"] // 4,
                            blood_bank_available=False,
                            ambulance_available=False,
                            emergency_phone=demo_phone(90000 + index),
                        )
                    )
                db.add(
                    HospitalLocation(
                        id=f"{item['id']}-loc",
                        hospital_id=item["id"],
                        formatted_address=f"{item['address']}, {item['city']}, {item['state']} {item['pincode']}",
                        latitude=item["latitude"],
                        longitude=item["longitude"],
                        geocoding_source="simulated_demo",
                    )
                )
        existing_staff = {
            sid for (sid,) in db.query(HospitalStaff.id).filter(HospitalStaff.hospital_id == item["id"], HospitalStaff.id.like(f"demo-staff-{index:04d}-%"))
        } if exists else set()
        for person in build_staff(index, staff_per_hospital, item["specialties"]):
            if person["id"] in existing_staff:
                summary["staff_existing"] += 1
                continue
            summary["staff_new"] += 1
            if apply:
                db.add(
                    HospitalStaff(
                        id=person["id"],
                        hospital_id=item["id"],
                        source_key=SOURCE_KEY,
                        source_record_id=person["id"],
                        source_url="",
                        full_name=person["full_name"],
                        designation=person["designation"],
                        department=person["department"],
                        qualification="",
                        professional_registration_number="",
                        staff_verification_status="unverified",
                        professional_credential_status="not_applicable",
                        affiliation_verification_status="unverified",
                        public_profile_status="public",
                        staff_role=person["staff_role"],
                        contact=person["contact"],
                        employment_status=person["employment_status"],
                        data_classification=SIMULATED_DEMO,
                    )
                )
        if apply and index % 50 == 0:
            db.flush()
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hospitals", type=int, default=10, help=f"how many demo hospitals (1-{MAX_HOSPITALS})")
    parser.add_argument("--staff-per-hospital", type=int, default=10, help=f"staff per hospital (0-{MAX_STAFF})")
    parser.add_argument("--start", type=int, default=1, help="first demo hospital number (default 1)")
    parser.add_argument("--apply", action="store_true", help="write to the database (default: dry run)")
    args = parser.parse_args(argv)
    if not 1 <= args.hospitals <= MAX_HOSPITALS or not 0 <= args.staff_per_hospital <= MAX_STAFF or args.start < 1:
        print(f"--hospitals must be 1-{MAX_HOSPITALS}, --staff-per-hospital 0-{MAX_STAFF}, --start 1 or more.")
        return 2
    if args.start + args.hospitals - 1 > 9999:
        print("Demo hospital numbers stop at 9999.")
        return 2

    from app.db import session as db_session
    from app.db.migrations import init_database

    print(f"Database: {db_session.engine.url.render_as_string(hide_password=True)}")
    print("Mode: APPLY (writing)" if args.apply else "Mode: DRY RUN (nothing is written; add --apply to write)")
    init_database()
    with db_session.get_db_session() as db:
        summary = generate(db, args.hospitals, args.staff_per_hospital, args.start, apply=args.apply)
        if not args.apply:
            db.rollback()
    verb = "Added" if args.apply else "Would add"
    print(f"{verb} {summary['hospitals_new']} demo hospitals ({summary['hospitals_existing']} already present) and "
          f"{summary['staff_new']} demo staff ({summary['staff_existing']} already present).")
    print("All records are SIMULATED DEMO DATA (fictional) and are labelled so in the app.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
