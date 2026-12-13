# SMARTCARE — Stage 5 Report: Hospitals & Doctors

_Date: 2026-12-11 · Backup before this stage: `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2052_before_stage5.zip`
· Database-only backup before the first Stage 5 start: `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2121_before_stage5_startup\`_

## 1. What changed, in plain words

**Honest labels everywhere.** Every hospital and doctor now has one of three labels:

| Label | Meaning |
|---|---|
| `GENUINE_VERIFIED` | A real hospital or doctor whose verification has evidence on record |
| `GENUINE_UNVERIFIED` | Real, but not verified yet |
| `SIMULATED_DEMO` | Fictional demo data. **Never** shown as verified |

The six seeded demo hospitals used to say "verified", carried government-format ABDM HFR IDs (`IN2910000101`…) and "NABH Accredited (Mock)" labels. Now:
- they are `simulated_demo`;
- the fake IDs are replaced by `DEMO-HFR-HOSP-1`… references (type `SMARTCARE_DEMO_REFERENCE`, "not a government ID");
- they carry no accreditation;
- the three document copies lost their invented registration numbers (`KA-BLR-10x`) and star ratings.

The demo doctor is no longer "verified" either. Demo doctors can still take **demo** bookings, clearly labelled, because "bookable in the demo" and "verified" are now separate questions.

**Nobody can verify fake data.** Verifying a simulated doctor, hospital or staff member is refused with `SIMULATED_RECORD_NOT_VERIFIABLE`. Simulated records no longer appear in the Super Admin's "pending verification" lists.

**Complete hospital profile page.** Every hospital card opens `/hospitals/<id>`. Both kinds of ID work (`hosp-1` or `hfr-hosp-1`). The page has tabs:

| Tab | What it shows |
|---|---|
| Overview | Opening hours; emergency, ICU and blood bank; specialties; treatments with indicative costs |
| Doctors | Qualifications, experience, fee, availability, label and a Book button |
| Departments | The hospital's departments |
| Facilities | Facilities and services |
| Staff | Staff ID, name, role, department, designation, contact, status and label |
| Location | Map, route and travel time, Google Maps and OpenStreetMap links |
| Reviews | Says honestly that reviews are not available yet; no fake ratings |

The page also has:
- appointment and ambulance buttons;
- a yellow **SIMULATED DEMO DATA** notice on demo hospitals.

ICU and bed numbers appear only when a row exists, and always say where they came from: "SIMULATED DEMO VALUES" or "Reported by the hospital". Unknown capacity is now shown as unknown, not as `0`.

**Hospital admins edit their own hospital.** The hospital admin sees **Edit hospital details** on the hospital they manage, and nowhere else. They can edit:
- opening hours;
- phone, e-mail, website and logo, for real hospitals only.

The demo hospital's fictional contact details are locked, because the demo admin password is public.

**Doctor search filters.** `/api/doctors` can filter by:
- name or speciality;
- hospital, city and state;
- maximum fee;
- online or in-person;
- "has a schedule";
- verification.

**Excel import.** Hospital imports now accept `.xlsx` as well as CSV and JSON. They keep the same preview (dry run), duplicate warnings and rejected-row report. No new package was installed: a small built-in reader is used, with size limits.

**Controlled demo generator.** `backend/scripts/generate_demo_hospitals.py` adds N fictional hospitals × M staff, all labelled `SIMULATED_DEMO`. It behaves like this:
- It only prints what it would do unless you add `--apply`.
- It skips records that already exist.
- It never runs on its own.

**Mock data feeds cleaned.** The development "mock" HFR registry and the aggregation feeds no longer contain government-format IDs or accreditation claims. A mock record can no longer change or relabel a real hospital.

**Bugs fixed on the way:**
- The old profile page crashed while loading (it read the hospital before it existed).
- Booking a document doctor from the profile page skipped payment, because the fee field name was wrong.
- The hospital admin dashboard only found hospitals through the old document link.
- CSV uploads saved by Excel broke the first column name (byte-order mark).
- Hospital search loaded related rows one hospital at a time.

## 2. Tests and checks (all run, none faked)

| Check | Result |
|---|---|
| Full backend suite | **124 passed** (114 before + 10 new in `tests/test_stage5_hospitals.py`); 2 older tests updated to the honest labels |
| `compileall` | OK |
| Frontend build (Vite) | OK, 1,694 modules (only the known large-bundle warning) |
| Real-data start on a **copy** of your database (port 5059) | Migration `0004` applied; 87 demo-only corrections; **14/14** live checks passed; 0 errors in the log |
| Your accounts on that copy | 11 before / 11 after; **0 non-demo accounts changed** |
| Scale test on another copy | 1,000 demo hospitals × 50 staff generated in 10.8 s. Running it again added 0. Search over 1,006 hospitals: 1.45 s → **0.18 s** after batching; profile with 50 staff: 0.03 s |

Your running app (backend PID 2348 and the Vite dev server) was not stopped or touched. The only server I started (PID 6756, on the copy) was stopped.

## 3. Files

**New**
- `backend/app/services/data_classification.py`: the three labels, and who may be booked or verified
- `backend/app/services/hospital_profile_service.py`: the unified profile
- `backend/app/utils/xlsx_reader.py`: the Excel reader
- `backend/alembic/versions/0004_hospital_profile_fields.py`: adds 6 empty columns, no other change; skips columns that already exist
- `backend/scripts/generate_demo_hospitals.py`
- `backend/tests/test_stage5_hospitals.py`
- `SMARTCARE_STAGE5_REPORT.md`

**Changed (backend)**
- `app/db/demo_identity.py`: Stage 5 constants, plus the exact-match, demo-only corrections
- `app/db/hfr_seed.py`, `app/services/seed_service.py`: honest seeds
- `app/db/models.py`: new columns
- `app/routes/hospital_routes.py`:
  - profile GET and PATCH;
  - doctor filters;
  - labels;
  - verify refusal.
- `app/routes/appointment_routes.py`: bookable = verified or labelled demo
- `app/routes/admin_routes.py`:
  - verify refusals;
  - pending lists;
  - dashboard via managed IDs;
  - Excel upload.
- `app/routes/hfr_routes.py`:
  - labels;
  - capacity label;
  - no IDs or accreditation on demo hospitals;
  - batched search.
- `app/routes/aggregation_routes.py`, `app/routes/nationwide_routes.py`: demo treatments listed separately and labelled
- `app/routes/ecosystem_routes.py`: cost estimator keeps demo doctors, labelled
- `app/services/hospital_aggregation_service.py`, `app/services/abdm_hfr_service.py`: mock feeds without IDs or accreditation; never touch real hospitals
- `app/services/nationwide_import_service.py`: `xlsx` format
- `tests/test_hospital_aggregation.py`, `tests/test_nationwide_hospitals.py`: expectations

**Changed (frontend)**
- `web/src/pages/HospitalProfilePage.jsx`: rewritten with tabs (booking, route and map logic kept)
- `web/src/pages/HospitalDiscoveryPage.jsx`: demo treatment hospitals shown separately
- `web/src/components/AccountProfilePanel.jsx`, `web/src/dashboards/AdminPanels.jsx`: demo accounts show "simulated demo account"
- `web/src/components/NationwideImportDashboard.jsx`: `.xlsx` upload

**Docs:** `README.md`, `docs/database_migrations.md`, `docs/api_documentation.md`, `SMARTCARE_PROGRESS.md`

## 4. What you need to do

**Restart the backend once.** Your running backend still has the old code, so the new profile page shows an error until you do. Run this in the backend window:
```powershell
# in the window where the backend runs: press Ctrl+C, then
cd "D:\DTI PROJECT\backend"
python run.py
```

On that start, two things happen automatically, exactly as tested on the copy:
1. Your database gets the add-only migration `0004`.
2. The 6 demo hospitals and the demo doctor are relabelled `SIMULATED_DEMO`.

Real accounts and real records are not touched. The backup above lets you undo it.

**Try it:**
- Open http://localhost:5173/hospitals/hosp-1. Check that it shows the tabs and the yellow demo notice.
- Sign in as `demo.hospital@example.org` and open the same page to see **Edit hospital details**.

**Optional checks:**
```powershell
cd "D:\DTI PROJECT\backend"
python -m pytest -q                                                    # expect 124 passed
python scripts\generate_demo_hospitals.py --hospitals 5 --staff-per-hospital 5   # dry run, writes nothing
```

## 5. Known limitations (honest list)

**No real data yet**
- No real hospital data is bundled. All 6 seeded hospitals, and anything the generator makes, are fictional.
- Real hospitals arrive only through authorized imports (CSV, Excel or JSON with a source URL) or a live ABDM connection, which needs credentials.

**Not available yet**
- **Reviews:** not built. The tab says so instead of showing fake stars.
- **Live bed availability feed:** there is none. Capacity is what a hospital admin reports, or labelled demo values.

**Ambulances (Stage 6)**
- Profile pages offer ambulance booking only for verified real hospitals.
- The demo ambulance fleet is still marked "verified" internally. Stage 6 fixes this together with real-time GPS tracking.

**Doctors**
- The doctor search list (`/api/doctors`) covers SMARTCARE doctor accounts.
- Imported directory doctors appear on their hospital's profile, but not in that list yet.

**Excel**
- Only the first worksheet is read, and formulas are not recalculated.
- Old `.xls` files are not supported; save them as `.xlsx` or CSV.
- The sourced staff import still takes CSV or JSON only.

**Demo hospital opening hours**
- Anyone using the public demo hospital admin login can change the demo hospital's opening hours.
- The text is limited to short time values; contact details stay locked.

**Search size**
- Hospital search reads all hospitals, then filters. That is fine for a few thousand.
- Much larger national datasets need database-side filtering (planned for the deployment stage).
