# SMARTCARE — Progress Log

This file is the hand-over point if work is interrupted. Read it first, then continue from **Exact next action**.

_Last updated: 2026-12-13, evening (new design, bookable demo ambulances and the 218 places are online; 2026-12-14: administrator online)_

## Resume point (read this first)
**Completed:** Stages 1–9, each with a report `SMARTCARE_STAGE{2..9}_REPORT.md`; real healthcare directory
(`SMARTCARE_REAL_DIRECTORY_REPORT.md`); UI redesign (`SMARTCARE_UI_REDESIGN_REPORT.md`); Stage 10 preparation
(`SMARTCARE_STAGE10_REPORT.md`); live fleet demonstration; complete test round; second round: 20 bookable
demo ambulances, operations dashboard, stored roads, new design of the start page and all dashboards.
Results of the test round: `SMARTCARE_FINAL_REPORT.md`.

**The owner's full brief** (sections 1-31) is saved in `docs/master_brief.md`.

**Online:**
- GitHub: private repository `ashishsinghh25/SMARTCARE`, branch `main`
- Neon: project `cool-butterfly-19505131`, branch `production`
- Render: `https://smartcare-api-8yo3.onrender.com`, updates itself after every push to `main`
- Vercel: `https://smartcare-tan.vercel.app` (team `smartcare5`, project `smartcare`), updates itself after every push to `main`.
  The other Vercel addresses of the project ask for a Vercel sign-in.

**Live fleet demonstration:** `services/demo_fleet_service.py`, `services/demo_fleet_live.py` (live messages), `routes/demo_fleet_routes.py`, road data in
`backend/data/demo_fleet/` (made by `scripts/build_demo_fleet_routes.py`), `components/DemoFleetMap.jsx`,
`dashboards/patient/FleetDemo.jsx`, `dashboards/AmbulanceOperations.jsx`, `dashboards/DemoFleetPanel.jsx`. Operator account:
`demo.fleet@example.org` (demo hospital staff with the extra right to run the demo fleet). Positions are calculated from the clock when somebody
asks. Own collections `demo_fleet` and `demo_fleet_bookings`, never mixed with real vehicles.

**Roads:** the free OSRM servers do not answer from Render. `services/local_roads.py` finds the way on stored OpenStreetMap roads
(`backend/data/roads/`, 11 km around the university, rebuilt with `scripts/build_local_roads.py`). `LOCAL_ROADS_ENABLED=false` switches it off.

**Design:** dark by default, light with the button in the header. Shared parts: `components/Sections.jsx`, `DashboardShell.jsx`,
`PublicHeader.jsx`, `Avatar.jsx`, colours in `styles/index.css`. Photo licences: page `/about`. Ratings, opening times and doctor photos of
the owner's picture were not copied, because no real data exists for them.

**Slides:** `presentation/` (not on GitHub: names and SRNs of the team), new version `SMARTCARE_DTI_Team4_v2.pptx` rebuilt with `.tools/ppt/build_v2.js`.

**Needs the owner:**
- Render, Environment: save a copy of `VAULT_ENCRYPTION_KEY` (`CORS_ORIGINS` is set since 2026-12-13)
- decision about the Android app: it pre-fills an old demo e-mail (Android must not be changed without approval)

**Live DB:** at migration 0006 since the directory import (2026-12-12 17:07); 224 hospitals rows = 218 real + 6 demo; all 11 accounts unchanged. The next start of the app adds the 11 demo catalogue records of Stage 7.

**Tests remaining:**
- Real Gemini, Tesseract and S3 storage (tested only with stand-ins so far).
- The web app has no automated UI tests in the project (the browser checks were run from outside the project).
- A video call between two different networks, and real payments.

**Exact next step:** see "Exact next action" at the end of this file.

**Live data safety:** `backend/storage/smartcare_hfr.db` is written only by the owner's running app. Stage 4-5 checks ran on DB copies in the session scratchpad. Tests use temporary databases.

## Ground rules (from the owner's master prompt)
- Work stage by stage (2 → 10) without waiting between stages; stop only for risky, paid or irreversible actions (deploying, creating accounts, pushing to GitHub, deleting source data).
- Never delete or overwrite existing user data. `backend/storage/dev_firestore.json` is read-only (import source).
- Android is frozen (no changes without approval).
- Demo data: fictional names, example.org e-mails, non-dialable phones, no fabricated government/council IDs, classification SIMULATED_DEMO, never shown as verified.

## Backups
| When | File | Verified |
|---|---|---|
| 2026-12-11 15:17 (before Stage 2) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_1517_before_stage2.zip` (24.6 MB, 8,562 entries incl. node_modules) | Entry count = disk (7,920 files + 641 dirs + root); SHA-256 of both databases, both JSON stores and 2 source files match |
| 2026-12-11 16:30 (before Stage 3) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_1630_before_stage3.zip` (24.8 MB, 8,595 entries) | Entry count verified |
| 2026-12-11 17:18 (before the Stage 3 real-data startup) | `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_1718_before_stage3_startup\` (`smartcare_hfr.db` 634,880 B, `dev_firestore.json` 25,055 B) | SHA-256 equal to the live files at copy time |
| 2026-12-11 20:21 (before Stage 4) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2021_before_stage4.zip` (24.3 MB) | 7,970 file entries = files on disk; DB entry 638,976 B |
| 2026-12-11 20:40 (before the Stage 4 real-data startup) | `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2040_before_stage4_startup\` | SHA-256 equal to the live files |
| 2026-12-11 21:21 (before the first Stage 5 start of the live DB) | `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2121_before_stage5_startup\smartcare_hfr.db` | SQLite online backup; integrity ok; 11 users; alembic 0003 |
| 2026-12-11 21:43 (before Stage 6) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2143_before_stage6.zip` (24.6 MB) | 7,992 files = entries; zip test OK; DB via online backup, integrity ok, 11 users |
| 2026-12-12 14:40 (before Stage 7) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_1440_before_stage7.zip` | 8,001 files = entries; zip test OK; DB integrity ok, 11 users |
| 2026-12-12 15:06 (before the UI redesign) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_1506_before_ui_redesign.zip` | zip test OK; DB integrity ok |
| 2026-12-12 17:06 (before the directory import) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_1706_before_directory_import.zip` | 8,048 files = entries; zip test OK; DB integrity ok, 11 users |
| 2026-12-12 20:57 (before Stage 8) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_2057_before_stage8.zip` | 8,056 files = entries; zip test OK; DB integrity ok, 12 users |
| 2026-12-12 21:49 (after Stage 8) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_2149_after_stage8.zip` | 8,076 files = entries; zip test OK; DB integrity ok, 12 users |
| 2026-12-13 09:22 (before Stage 9) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-13_0922_before_stage9.zip` | 8,077 files = entries; zip test OK; DB integrity ok, 12 users |
| 2026-12-13 10:43 (after Stage 9) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-13_1043_after_stage9.zip` | 8,095 files = entries; zip test OK; DB integrity ok, 12 users |
| 2026-12-13 11:28 (before deployment) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-13_1128_before_deployment.zip` | 8,104 files = entries; zip test OK; DB integrity ok, 12 users |
| 2026-12-11 20:52 (before Stage 5) | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2052_before_stage5.zip` (24.5 MB) | 7,978 entries = files on disk; zip test OK. The owner's server was running, so the DB was copied with SQLite's online backup (integrity "ok", 10 users). Script: `backup_project.py` in the session scratchpad |

The code is in the PRIVATE repository `https://github.com/ashishsinghh25/SMARTCARE`, branch `main` (uploaded 2026-12-13).
Git is installed inside the project: `D:\DTI PROJECT\Git\cmd\git.exe` (ignored by `.gitignore`). Commits use GitHub's anonymous noreply address. Never upload databases, `.env` or `storage/`.

## Stage status
| Stage | Status |
|---|---|
| 1 Audit | Done — `SMARTCARE_PROJECT_AUDIT.md` |
| 2 Foundation | **Done** (report: `SMARTCARE_STAGE2_REPORT.md`) |
| 3 Auth & security | **Done** (report: `SMARTCARE_STAGE3_REPORT.md`) |
| 4 Dashboards | **Done** (report: `SMARTCARE_STAGE4_REPORT.md`) |
| 5 Hospitals & doctors | **Done** (report: `SMARTCARE_STAGE5_REPORT.md`) |
| 6 Ambulance & maps | **Done** (report: `SMARTCARE_STAGE6_REPORT.md`) |
| 7 Diagnostics & pharmacy | **Done** (report: `SMARTCARE_STAGE7_REPORT.md`) |
| Real healthcare directory (extra request) | **Done** (report: `SMARTCARE_REAL_DIRECTORY_REPORT.md`) |
| UI/UX redesign (extra request) | **Done** (report: `SMARTCARE_UI_REDESIGN_REPORT.md`) |
| 8 Records & AI | **Done** (report: `SMARTCARE_STAGE8_REPORT.md`) |
| 9 Remaining features | **Done** (report: `SMARTCARE_STAGE9_REPORT.md`) |
| 10 Testing & deployment | Tests **done**; server and database online; website: see `SMARTCARE_FINAL_REPORT.md` |

## Stage 2 checklist
- [x] Full dated ZIP backup (verified)
- [x] `settings.py`: storage paths anchored to `backend/`; APP_ENV/IS_PRODUCTION; production refuses missing/placeholder/short secrets, debug, SQLite, JSON store
- [x] Alembic configured (`backend/alembic.ini`, `backend/alembic/`), baseline `0001_baseline` (37 tables) + `0002_document_store`
- [x] New tables: `app_documents`, `legacy_import_runs`, `seed_markers`
- [x] `app/db/demo_identity.py`: fictional identities + exact-match corrections
- [x] `app/db/migrations.py` (init_database: stamp legacy DBs, upgrade head)
- [x] `app/db/hfr_seed.py` section-by-section seeder (+ session.py delegation)
- [x] `seed_service.py` section markers + fictional names
- [x] SQL document store (`app/services/document_store.py`) + backend switch in `firebase_service.py`
- [x] Legacy JSON importer/verifier + CLI `backend/scripts/migrate_legacy_json_store.py`
- [x] Error handlers, `run.py` debug via env, `wsgi.py`, Procfile, requirements; auth routes/middleware no longer
      turn every database error into "503 temporarily unavailable" (central handler classifies it)
- [x] Mock HFR / aggregation catalogues renamed to fictional identities (+ tests updated)
- [x] Tests: 70 passed (33 existing + 37 new in `backend/tests/test_stage2_foundation.py`); frontend build OK;
      real-data migration `verified_exact_match` (46 docs + 5 realtime paths); startup check OK on port 5056
- [x] Docs: README, `.env.example`, `.gitignore`, `docs/database_migrations.md`, `docs/version_control_setup.md`

## Stage 3 checklist
- [x] Full dated ZIP backup + DB-only backup before the real-data startup
- [x] SQL `users` = single source of truth for accounts (`user_service`); store `users` docs no longer written or read
- [x] Seven roles: patient, doctor, hospital_admin, ambulance_driver, diagnostic_admin, pharmacy_admin, super_admin;
      Super Admin cannot self-register; `scripts/create_super_admin.py` creates one privately
- [x] Alembic `0003_role_model` (data only): hospital_staff + sub-role ambulance_driver → ambulance_driver (reversible)
- [x] Central `access_control` module: ownership for appointments, payments, refunds, prescriptions, lab bookings,
      trips, tracking sessions, ambulances, records, emergency QR; hospital ID linking (store `hosp-1` ↔ SQL `hfr-hosp-1`)
- [x] JWT `jti` + logout revocation; authenticated Socket.IO joins (fleet, booking, WebRTC rooms)
- [x] Rate limiting (login, register, OTP, ABHA, benefits, AI, public maps); shared `otp_service` (HMAC, TTL,
      attempt lock; codes only in OTP_DEMO_MODE, else 503)
- [x] Upload validation (type allow-list, magic bytes, size, safe filenames, server-decided MIME); 16 MB request cap;
      security headers; CORS from settings
- [x] Payments priced by the server and tied to doctor + booking; refunds owner/admin only
- [x] GPS source labels (`simulated_demo` default); GPS pushes only for ambulances the caller may operate
- [x] Demo accounts moved to `demo.<role>@example.org` + `+9100000900xx`; demo lab/pharmacy/driver accounts added;
      no public Super Admin; exact-match corrections on demo-tagged rows only
- [x] Frontend: role-based route guards, driver/diagnostics/pharmacy routes, registration for the new roles
- [x] Tests: 102 passed (70 existing + 32 new in `backend/tests/test_stage3_security.py`); frontend build OK;
      real-data startup OK; the 3 non-demo accounts are byte-for-byte unchanged
- [x] Docs: README, `.env.example`, `docs/database_migrations.md`, `docs/dti_ppt_and_demo_script.md`

## Known issues (open)
- Drivers see every waiting booking (no hospital/zone scoping yet; needs zone data). Browser GPS pauses when the
  driver's screen is locked (a native app would be needed; Android is frozen).
- Later: changing e-mail/phone needs a verified OTP flow; role changes are deliberately not offered in the UI.
- Later: JWT kept in browser localStorage; rate limiter is in-memory, so `render.yaml` starts exactly one worker.
- Payments stay TEST MODE: `test_verified_sig` is accepted only when PAYMENT_MODE is not live. Live mode checks the order,
  the signature and the webhook signature, but was never tried with a real Razorpay account.
- Android (frozen) pre-fills the old `patient@smartcare.in` e-mail, which no longer logs in — needs owner approval.
- Local DB only: the old `user-admin-1` super admin still has the public demo password locally (its e-mail was moved
  to `legacy.demo.superadmin@example.org`); production refuses to start a super admin with the public password.
- Online, file uploads answer 503 STORAGE_NOT_CONFIGURED until S3-compatible storage is set up (Render's disk is temporary).
- Root folder `D:\DTI PROJECT\storage\` is an older copy of the data (not used by the app any more); left untouched.

## Requirements added by the owner during Stage 2 (do in the stage noted)
- **Stage 5 — Complete hospital profile system:** every hospital card opens a detailed profile page with tabs
  Overview · Doctors · Departments · Facilities · Staff · Location · Reviews. Show name, logo, address, city, state,
  PIN, phone, e-mail, website, opening hours, map + directions, departments/specialisations, doctors (qualifications,
  experience, fees, availability), staff directory with designations, facilities, emergency/ICU/diagnostic services,
  bed & ambulance availability **only when real data exists**, verification status, source, last verified date,
  appointment + ambulance booking buttons. Hospital admins manage their own hospital. Simulated hospitals show
  **SIMULATED DEMO DATA** and are never shown as verified. Data must come from the backend/database (no hard-coded
  frontend details). Existing page to extend: `web/src/pages/HospitalProfilePage.jsx`.
- **Stage 6 — Real-time ambulance GPS tracking module** (extend the existing SQL booking flow, `AmbulanceBookingPanel.jsx`,
  `AmbulanceBookingMap.jsx`, `AmbulanceDriverDashboard.jsx`, `LiveAmbulanceMap.jsx`, booking/driver Socket.IO rooms in
  `emergency_routes.py`; no new app):
  - Patient: "Live Tracking" button after assignment; Leaflet/OSM map with pickup, live ambulance, destination; animated
    marker; remaining distance, ETA, driver + vehicle, booking status; auto-update; visible *reconnecting* state.
  - Driver: Start Trip / Start Sharing Location; Geolocation API permission; send lat, lng, accuracy, speed, timestamp
    every 3–5 s while active; stop on completion/cancel; handle denied/unavailable GPS and poor signal; never fabricate.
  - Backend: authenticated GPS update + tracking endpoints; driver must be assigned to the booking; latest position +
    timestamp stored in SQL; broadcast only to the owning patient, assigned driver and permitted hospital staff; never
    to public rooms; rate limiting, validation, stale-location detection.
  - Routing: configurable OSRM; real route when routing succeeds; straight-line estimate clearly labelled approximate;
    never invent routes/coordinates/ETAs; no Google Maps requirement.
  - Tracking states: WAITING_FOR_DRIVER, DRIVER_ASSIGNED, GPS_PERMISSION_REQUIRED, LIVE_TRACKING, LOCATION_STALE,
    CONNECTION_LOST, ARRIVED_AT_PICKUP, PATIENT_PICKED_UP, ARRIVED_AT_HOSPITAL, COMPLETED, CANCELLED.
  - DEMO TRACKING mode for presentations: simulated marker only in demo mode, never mixed with real GPS, visible DEMO label.
  - UI: large map, ambulance marker + route, driver card, ETA + distance, status, call driver, share tracking /
    emergency contact, GPS signal indicator. State clearly: college prototype, not an emergency dispatch service; call 112.
  - Tests: real GPS updates, driver authorisation, booking ownership, multiple simultaneous bookings, Socket.IO
    reconnection, permission denied, stale GPS, completion + cancellation, demo-mode separation.
- **Stage 3 — demo accounts:** move demo logins to example.org e-mails and non-dialable phones (currently
  `*@smartcare.in` and +91 98765 4321x), add demo Diagnostic/Pharmacy/Driver accounts, no public Super Admin credentials.
- **Stage 5 — fake government IDs:** seeded hospitals still carry real-format ABDM HFR facility IDs (`IN29100001xx`);
  replace with non-government demo identifiers and introduce GENUINE_VERIFIED / GENUINE_UNVERIFIED / SIMULATED_DEMO.

## Stage 4 plan (in progress)
Backup: `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2021_before_stage4.zip`; 7,970 file entries,
matching the disk count; DB included.
Master prompt sources: §4 role system, §5 patient dashboard, §7 doctor dashboard, §9 driver dashboard,
§22 admin dashboards, §28 Stage 4.
- [x] Shared UI, written but not yet build-checked:
  - `web/src/components/StatusViews.jsx`: useApiResource, SectionState, ActionMessage, PlannedModule, ErrorBoundary,
    NotFoundPage
  - `AccountProfilePanel.jsx`
  - App.jsx: crash guard per route, 404, `/dashboard` redirect, "server unreachable" retry
  - api.js: session-ended event and `apiDownload`
  - AuthContext: sessionNotice, updateUser; LoginPage shows why the session ended
- [x] Doctor dashboard → `web/src/dashboards/DoctorDashboard.jsx` (old function removed from RoleDashboards.jsx)
- [x] Hospital dashboard:
  - per-part loading errors + Retry; My Account tab
  - REMOVED made-up capacity defaults ("18 ICU / 42 General Beds", ICU 20/8, ventilators 6, trauma "Level-1")
  - backend validates capacity numbers (was a 500 error)
- [x] Super Admin dashboard: per-part errors + Retry, verify buttons report failures; new tabs Users & Roles,
      Audit Logs, System & Integrations, My Account (`web/src/dashboards/AdminPanels.jsx`)
- [x] Backend (done; 10 tests in `backend/tests/test_stage4_dashboards.py` pass):
  - `PATCH /api/appointments/<id>/respond` (accept/reject/complete): own doctor, managing hospital admin, super admin
  - `GET /api/records/shared-with-me`: records shared by active consent, no file contents
  - `PATCH /api/auth/profile`: name and language only; e-mail, phone and role are refused
  - `GET /api/admin/users` (phones masked), `PATCH /api/admin/users/<id>/status` (reason required, audited; own
    account and super admins protected), `GET /api/admin/audit-logs`
  - Benefit moderation now validates its status and is audited
  - "rejected" added to the inactive appointment statuses (no care relationship)
- [x] Checked the "verified doctor reverts to pending after login" bug: fixed since Stage 3 (single user store);
      regression test added
- [x] Patient dashboard:
  - the 13 data sources load independently (was all-or-nothing)
  - 8 buttons without error handling now show errors (`guard`)
  - vault download checks for errors
  - ABHA box no longer pre-filled with a made-up ABHA ID
  - new tab "My Profile & History" (`PatientHistoryPanel.jsx`): medical profile + emergency contacts, booking
    history, payment history
- [x] Diagnostic / Pharmacy dashboards: per-section loading/error/retry, My Account tab, honest Stage 7 list
- [x] Driver dashboard: already handles errors; left for the Stage 6 GPS rebuild
- [x] Emergency contacts validated (name/relation/phone, ≤120 chars each)
- [x] Tests: 114 passed (102 + 12 in `test_stage4_dashboards.py`); compileall OK; frontend build OK (1,694 modules)
- [x] DB-only backup `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2040_before_stage4_startup\` (SHA-256 verified);
      real-data startup on port 5058: 17/17 checks, no errors logged; the 3 non-demo accounts are unchanged
- [x] Report `SMARTCARE_STAGE4_REPORT.md`. **Stage 4 DONE.**

## Stage 5 plan (DONE)
Live data found (read-only check):
- SQL `hospitals`: 6 rows, all `is_mock_data`, all marked verified, with fake `IN29…` HFR IDs (identifiers
  table says "verified") and "NABH Accredited (Mock …)" labels
- SQL `doctors`: 7, all verified; store `hospitals` hosp-1..3 verified; `doctor_profiles` doc-1 verified
- The owner's server was running during Stage 5 (PID 2348 + vite): do not stop it; test on copies of the DB.

Steps:
- [x] A. Honesty (backend done; UI label for demo accounts still to do in C):
  - `app/services/data_classification.py` (classify, label_document, is_bookable_doctor, refusal error)
  - `demo_identity._simulated_hospital_corrections` + store corrections: exact-match, demo-only, idempotent
    (fake HFR IDs → `DEMO-HFR-HOSP-n` references, verified → `simulated_demo`, mock NABH labels removed,
    store hosp-1..3 lose the invented registration numbers/ratings, doc-1 not verified)
  - Seeds (`hfr_seed.py`, `seed_service.py`) now write the honest values
  - Booking uses `is_bookable_doctor` (verified OR labelled demo); verification endpoints (doctor, store
    hospital, SQL hospital, staff) refuse simulated records (`SIMULATED_RECORD_NOT_VERIFIABLE`); admin
    pending lists exclude demo records; disease map / treatment catalogue list demo treatments separately
  - Hospital search/detail: classification fields, no ABDM ID / accreditation for demo hospitals,
    unknown ICU capacity is null (not 0), demo capacity labelled "SIMULATED DEMO VALUES"
  - Tests: `tests/test_stage5_hospitals.py` (4) + 2 updated expectations; those 3 files: 11 passed
- [x] D (partly). `/api/doctors` filters: q, speciality, hospital_id, city, state, max_fee, mode,
      available_only, verification; labels + `is_bookable` (SQL directory doctors not added yet)
- [x] B. `GET /api/hospitals/<id>/profile` (`app/services/hospital_profile_service.py`): either ID; overview,
      doctors (no duplicates, demo doctors labelled + bookable), departments, facilities, staff, location
      (OSM + Google directions links), reviews ("not available yet"), actions (appointment / ambulance).
      `PATCH /api/hospitals/<id>/profile`: own hospital only; opening hours + phone/email/website/logo
      (contact locked on demo hospitals). Alembic `0004_hospital_profile_fields` (add-only, nullable):
      hospitals.opening_hours/logo_url; hospital_staff.staff_role/contact/employment_status/data_classification.
      Applies to the live DB only when the owner restarts the backend (AUTO_MIGRATE).
- [x] G. `/admin/hospital-dashboard` finds the hospital via `managed_hospital_ids` (both IDs)
- Tests: `test_stage5_hospitals.py` 7 passed
- [x] C. `HospitalProfilePage.jsx` rewritten on the profile API: tabs Overview · Doctors · Departments ·
      Facilities · Staff · Location · Reviews; booking form kept (fixed: store doctors' fee was read from the
      wrong field; header crashed while loading); admin "Edit hospital details" for own hospital; demo account
      shows "simulated demo account" (AccountProfilePanel, admin user table). Build OK (1,694 modules).
- [x] D. Doctor discovery filters (name, specialty, hospital, city, state, fee, mode, availability, verification) + bookable flag; invalid filters give 422
- [x] E. `backend/scripts/generate_demo_hospitals.py`: deterministic, idempotent, DRY RUN by default,
      `--apply`, `--hospitals N` (≤2000), `--staff-per-hospital M` (≤100), `--start`; all SIMULATED_DEMO
      (names "(DEMO 0001)", example.org, +91-00000-…, no government IDs); never runs automatically
- [x] F. Imports: CSV/JSON preview, duplicate detection, rejected-row report and history already existed.
      Added Excel (.xlsx) via a stdlib reader (`app/utils/xlsx_reader.py`, no new package): multipart upload
      or `raw_base64` JSON; admin import page accepts .xlsx. CSV upload now strips an Excel BOM.
- Tests: `test_stage5_hospitals.py` 9 passed (generator + Excel import added)
- [x] H. Tests (124 pass), build OK, real-data check on a DB copy 14/14 with 0 non-demo accounts changed, scale test 1,000 x 50, report written

## Stage 6 plan (DONE)
Requirements: see "Stage 6 - Real-time ambulance GPS tracking module" above + master prompt (ambulance/maps).
- [x] Backup `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2143_before_stage6.zip` (7,992 files = entries,
      zip test OK, DB snapshot integrity ok, 11 users)
- [x] Backend:
  - Alembic `0005_ambulance_tracking_fields` (add-only, nullable): sessions gps_status / gps_status_at /
    last_location_at; location_updates accuracy_m / device_timestamp / speed_reported
  - `app/services/ambulance_tracking_service.py`: 11 tracking states, stale after 30 s / lost after 120 s,
    OSRM/ORS road route or a straight line labelled APPROXIMATE, signed share links
  - `emergency_routes.py`:
    - GPS push: accuracy, fix time, rate limit 40/min, 409 TRACKING_ENDED
    - new endpoints: `GET /ambulance/bookings/<id>/tracking`, `POST .../gps-status`, `POST .../share`,
      `GET /ambulance/track/shared/<token>`
    - legacy SOS is DEMO only: demo units and demo hospitals, no invented hospital point
    - trip share link and trip socket room need a token
    - generic GPS: allow-list; demo units are always DEMO; genuine units never get simulated GPS; no invented speed
  - Demo fleet (prov-mock-1, drv-1, amb-1..4) relabelled `simulated_demo` (seed + exact-match correction);
    drivers/providers of demo data cannot be verified (409)
  - `osm_service` route fallback: straight line labelled APPROXIMATE (was an invented curved "corridor")
- [x] Tests: `tests/test_stage6_tracking.py` (9) pass; 4 older tests updated for the intended changes
- [x] Frontend: `LiveBookingTracker.jsx` (patient "Live Tracking" button, hospital view, shared page
      `/track/booking/:token`), driver dashboard GPS (3-5 s fixes, permission denied/unavailable/weak signal,
      auto-stop), LiveAmbulanceMap (animated marker, accuracy circle, signal colours, approximate route style),
      LiveTrackPage/PatientDashboard use share links + tokens. Build OK.
- [x] Full suite 133 passed; DB copy start 14/14 (0003→0005, demo fleet relabelled, 0 non-demo accounts changed,
      0 errors); docs (API, migrations, OSM); report `SMARTCARE_STAGE6_REPORT.md`. **Stage 6 DONE.**

## Stage 7 plan (DONE)
Requirements: master prompt sections 11, 12, 21, 22. No database migration is needed (document store).
- [x] Backend, 20 tests in `backend/tests/test_stage7_partners.py` pass:
  - `app/routes/diagnostics_routes.py`, `pharmacy_routes.py`, `partner_admin_routes.py` (lab/pharmacy endpoints moved
    out of `ecosystem_routes.py`, same URLs)
  - `app/services/partner_service.py` (listing, privacy, input checks, notifications), `prescription_rules.py`,
    `vault_service.py` (encryption shared with `records_routes.py`)
  - Bug fixed: verifying a hospital now verifies its administrator's SQL account
  - Demo catalogue seed `docs.demo_partner_catalogue.v1` (4 tests, 7 medicines, lab slots)
- [x] Screens: diagnostic dashboard, pharmacy dashboard, patient "Lab Tests" and "Pharmacy" tabs, Super Admin
      "Labs & Pharmacies" tab
- [x] Full suite, frontend build, start on a DB copy, browser click-through, docs, `SMARTCARE_STAGE7_REPORT.md`

## UI redesign plan (DONE)
Brief: `docs/ui_redesign_brief.md` (includes the reference image in words and what cannot be copied honestly).
- [x] 1. Full backup
- [x] 2. Design system: colours (light + dark), typography, sidebar, top bar, shared cards and charts
- [x] 3. Patient dashboard home and all patient tabs
- [x] 4. Hospital discovery, hospital details, doctor discovery
- [x] 5. Ambulance and emergency screens, booking panel, live tracker, shared tracking pages
- [x] 6. Doctor, hospital admin, super admin, lab, pharmacy, driver dashboards; landing and login pages
- [x] 7. Dark theme check on every screen; 8. phone check on every screen
- [x] 9. Full tests, DB-copy start, browser click-through; 10. fixes and report

Found and fixed during the redesign (tell the owner): the demo hospital's dashboard could show a non-demo person's
appointment details, and `/api/hospitals` exposed staff invite codes. Real hospitals that used an invite code should get a new one.

Also fixed while redesigning the dashboards: live connection refused on any address not listed in CORS_ORIGINS (would have
broken live tracking after deployment); times shown 5.5 hours wrong; hospital names could run script inside map pop-ups;
dark map tiles came from an unknown third-party site (removed); a hospital could not see drivers who joined with its staff
code; a hospital without a map position could never receive an ambulance (form now asks for it); account theme was written
back to the account at every login.

## Stage 9 plan (DONE)
Requirements: `docs/master_brief.md` sections 16-21. No new database migration: everything new is in `app_documents`.
- [x] Full backup
- [x] Server: online consultations (`services/consultation_service.py`, `routes/telemedicine_routes.py`), emergency ID
      (`services/emergency_id_service.py`), blood donors (`routes/blood_routes.py`), insurance (`routes/insurance_routes.py`),
      offers and ABHA (`routes/benefits_routes.py`), reminders (`services/reminder_service.py`), admin alerts, ambulance
      messages, a hospital can ask to manage its listed entry, new review after a verified hospital changes its name
- [x] 40 tests: `backend/tests/test_stage9_features.py`
- [x] Screens: `VideoVisits.jsx`, `EmergencyId.jsx`, `EmergencyIdPage.jsx` (/emergency), `BloodDonors.jsx`,
      `PatientInsurance.jsx`, `PatientCare.jsx` (ABHA, offers, medicines), `OfferCheck.jsx` (own offers), hospital claim form,
      admin review item, "mark all as read", help texts
- [x] Browser checks: video call with two browsers, all new pages on desktop, phone and dark
- [x] Whole test suite, start on a copy of the live database, security review
- [x] `SMARTCARE_STAGE9_REPORT.md`, docs, backup after Stage 9
- Password reset: added on 2026-12-20 (see "Forgot password" under Exact next action).

## Stage 10 plan (preparation done, deployment open)
Requirements: `docs/master_brief.md` sections 24, 25, 27, 28.
- [x] PostgreSQL rules without PostgreSQL: all tests passed on SQLite made as strict (text lengths, number types, foreign keys)
      and with rows in reversed order; the migrations generate valid PostgreSQL commands (40 tables)
- [x] Visitor address behind Render's proxy (`CLIENT_IP_HEADER`), `/api/health/live`, `/api/health/ready`, connection settings
- [x] Sign-in limits count only wrong passwords; demo accounts cannot be locked by others; `REGISTRATIONS_PER_HOUR`
- [x] The local JSON store is never copied into an online database by itself
- [x] Nonsense input: 16,408 requests to every address, 0 crashes (77 addresses before); `check_json_body`
- [x] Smaller website files: first file 1,013 kB -> 398 kB; "The server is waking up" message
- [x] `render.yaml`, `web/vercel.json`, `backend/constraints.txt` (exact tested versions)
- [x] Test like online (production mode, website and server on different addresses, Vercel's rules): video call 38/38, other
      pages 56/56, hospital request 13/13, full working day 47/47, waking up
- [x] Environment template (`.env.example`)
- [x] Docs: deployment guide (GitHub, Neon, Render, Vercel), architecture, database, testing; final checklist
- [x] Final test run, start on a copy of the live database, `SMARTCARE_STAGE10_REPORT.md`, backup
- [x] GitHub: 250 files uploaded to the owner's private repository; scanned before for keys and private account data (none)
- [x] Neon: project `SMARTCARE` = `cool-butterfly-19505131` (org `org-plain-hall-11493059`, free plan, Singapore, PostgreSQL 18).
      The owner signed up with GOOGLE, not GitHub. An older project `little-wildflower-49190456` is not used.
  - Everything is inside the project folder: command-line tool `.tools\neon.cmd` (always with
    `--config-dir "D:\DTI PROJECT\.tools\neon-config" --no-analytics`), skills `.claude\skills`, MCP setting `.mcp.json` (no key)
  - `neon.ts`, `package.json` (two helper packages), `.neon` (project IDs), `.env.local` (address with password, ignored by Git,
    NOT read by SMARTCARE). Never create `D:\DTI PROJECT\.env` with a DATABASE_URL: the local app would switch to Neon.
  - Branch `test` (deleted by Neon on 2026-12-20) for tests; its address is in `backend\storage\neon_test.env`. Branch
    `production` is still empty: Render fills it at its first start.
  - Auth and Realtime were switched on when the project was created; SMARTCARE does not use them. Neon AI Gateway needs a payment
    card. Neon Auth and Functions would be a second login and a second server, so they are not connected (owner decides).
- [x] OWNER: accounts on Render and Vercel
- [x] PostgreSQL check on the Neon branch `test`
- [x] Ambulance demonstration, complete test round
- [x] Server on Render with the last version, website on Vercel, `SMARTCARE_FINAL_REPORT.md`
- [x] OWNER: `CORS_ORIGINS` in Render
- [x] Import of the 218 real places into the online database (safety branch `before-places-import` in Neon, deleted by Neon on 2026-12-27)
- [x] Check of the public website with sign-in: 55 of 55 after the new design
- [x] OWNER: private super admin online (2026-12-14). Database password changed in Neon and Render on the same day, because it had been pasted into a chat
- [ ] OWNER: copy of `VAULT_ENCRYPTION_KEY`

## Forgot password (2026-12-20)
- One-time links (256-bit token, only its SHA-256 stored in the document collection `password_resets`, 30 minutes,
  used once, a new link cancels the older one). A reset raises `password_version` in the account; every sign-in token
  carries it as `pwv`, so all older sessions end. Old tokens without `pwv` stay valid until someone resets.
- Ways to get a link: a Super Admin in Users and roles (reason required, audit log, the account is told in the app), or by
  e-mail through Brevo's web API when `BREVO_API_KEY` and `MAIL_FROM_EMAIL` are set (Render's free plan blocks SMTP).
  Without them the request page says NOT_CONFIGURED and points to the administrator. Never for demo accounts or Super Admins.
- Files: `backend/app/services/password_reset_service.py`, `email_service.py`, `auth_routes.py`, `admin_routes.py`,
  `auth_middleware.py`, `integration_status.py`, `settings.py`, `tests/test_password_reset.py` (12 tests);
  `web/src/components/AuthShell.jsx`, `pages/LoginPage.jsx`, `ForgotPasswordPage.jsx`, `ResetPasswordPage.jsx`, `App.jsx`,
  `dashboards/AdminPanels.jsx`; guide `docs/deployment_guide.md`. No database migration.
- Tests: 408 of 408 backend tests; browser test on a throw-away database 19 of 19 plus 5 of 5. Real local DB unchanged (12 accounts).

## Bottom line and AI (2026-12-20)
- Every page ends with "Just a student DTI project · Made by SNPSU students, Bangalore · 26CSE14" (`ProjectCredit` in
  `web/src/components/PublicFooter.jsx`, used by PublicFooter, AuthShell, DashboardShell and the error/404 screens).
- Owner set `AI_PROVIDER=gemini` and `GEMINI_API_KEY` in Render (free Gemini plan). The assistant's privacy note says that
  Google may keep questions on the free plan. Emergency words are still answered by fixed rules first.
- Three fixes were needed before Gemini answered online: the client was closed before the call (RuntimeError);
  gemini-2.5-flash is retired (404), so the server now picks the best Flash model of the key itself (gemini-3.8-flash);
  Google stopped after 20 s (504), so the server now allows 60 s and asks Gemini 3 for low thinking.
- Checked online 2026-12-20: English, Hindi and Kannada answers from gemini-3.8-flash, 30 to 52 seconds each (slow);
  emergency words still give 112 without the AI. Status page: AI assistant LIVE.
- Owner: "its too slow", and later the page showed "Looking for an answer" with no answer. Online, Google answered
  503 (model overloaded) and 504 (no answer within 60 s). Changes (not yet online when written):
  - Gemini Flash is asked for "minimal" thinking (others "low"); a model that refuses a level gets the next one.
  - When the model says busy (500, 503) or limit reached (429) within 15 s, one other model of the key is asked;
    a slow failure is not repeated. The model list is asked from Google once per server start.
  - New `POST /api/ai/chat/stream`: lines of JSON while Gemini writes, then the whole answer (it replaces the words;
    the guide's answer when Gemini breaks halfway). `/api/ai/chat` is unchanged for other apps.
  - The assistant page shows the question at once and Gemini's words as they arrive; status shows the time taken.
  - Default `GEMINI_MODEL` is now gemini-3.8-flash (no 404 detour after every server start).
  - Tests: 425 passed; browser test with a slow stand-in for Gemini 15/15 (first words after 2.4 s).
- Online since push 9477f1a (2026-12-20): Gemini answered in 8, 11 and 22 seconds (before: 39 to 60). Google sends
  the whole answer within about a second after a wait, so the wait is Google's, not the writing. Several questions
  within a minute gave 429 (free per-minute limit); one minute later Gemini answered again. Emergency still 112 at once.
- Owner: "makeit faster". Google's pages: gemini-3.8-flash refuses "minimal" thinking (so every question was sent
  twice), and gemini-3.5-flash-lite is Google's "fastest" model (minimal thinking, free plan). Changes:
  default model gemini-3.5-flash-lite, and the model list ranks Flash-Lite first; a refused thinking level is
  remembered; Gemini 3 models keep their own temperature; the same question in the same language is answered
  from the server's memory for 6 hours (at most 200 answers, never stored). Tests: 430 passed.
- Online since push 2e38607 (2026-12-20), gemini-3.5-flash-lite: English 2.9 s and 4.3 s, Kannada 3.3 s, a repeated
  question 0.2 s from memory, emergency 112 at once (0.3 s). Before: 8 to 22 s, and 39 to 60 s before that.

## Exact next action
Nothing is half finished. Forgot password, the bottom line and the AI note are online (2026-12-20).
Open for the owner: the points under "Needs the owner". Possible next work, only if the owner wants it:
online storage for uploaded records, a Brevo account for reset e-mails, the old e-mail in the Android app.

## Server awake, install as an app, Continue with Google (2026-12-26)

- Owner set up an UptimeRobot monitor on `/api/health/live` every 5 minutes (that route never touches the database,
  so Neon still sleeps). Checked 2026-12-26: the server answered in 0.6 s after days without our visits.
- Install as an app: `web/public/manifest.webmanifest`, icons (any, maskable, Apple), `web/public/sw.js` (keeps no copy
  of the site; only `offline.html` with 112 and 108). "Install app" button in the top bar from 400 px, in the phone
  menus below that; shown only when Chrome or Edge offers to install. Edge reported no installability errors.
- Continue with Google (patients only): `POST /api/auth/google` checks Google's signed ID token (signature, audience
  GOOGLE_CLIENT_ID, issuer, expiry, verified e-mail) with google-auth (already installed with google-genai).
  New e-mail: new patient account; existing patient: signed in; staff, admins, demo and closed accounts: refused;
  an address linked to another Google account: refused. `GET /api/auth/google/config` tells the page whether to
  show Google's button. CSP allows only Google's sign-in addresses. Needs the owner's GOOGLE_CLIENT_ID in Render.
- Tests: 441 passed; browser tests: install 16/16 + offline 3/3; Google 14/14 (Google's real button loads under the
  real security headers; the sign-in flow with a stand-in for Google's button).
- Online since push 2e2bfbb (2026-12-26): owner's GOOGLE_CLIENT_ID is read by the server; live sign-in page shows Google's
  button with no security-rule errors; Edge: live site installable, Install app button shown. A real Google sign-in
  is left to the owner (needs a real Google account).
- Google button matches the site (owner asked "UI should match"): our own button, same size, shape and font as
  "Sign in", Google's light and dark button colours and the standard G. It opens Google's account chooser with
  Google's token client (scope "openid email profile"); the server checks the access token with Google
  (`tokeninfo`: audience must be our GOOGLE_CLIENT_ID and not expired; `userinfo`: same account, verified e-mail).
  The old ID-token path still works. Register shows "Sign up with Google" for patients only.
- Tests: 451 passed (Google 21/21); browser 16/16 (same width, height and corners as Sign in in light and dark,
  real Google window opens under the live security headers, closing it shows no error, phone width fits).
