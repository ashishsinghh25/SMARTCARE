# SMARTCARE — Stage 3 Report: Authentication, Roles & Security

_Date: 2026-12-11. Stage 3 work only. Nothing was deployed or pushed anywhere, and no external account was created._

## 1. What Stage 3 did, in plain words

| Before Stage 3 | After Stage 3 |
|---|---|
| User accounts were stored in **two places** (SQL table and a JSON-style document). They could drift apart. | Accounts live only in the SQL `users` table (one source of truth). |
| 5 roles. An ambulance driver was a "staff member with a sub-role". | 7 roles: patient, doctor, hospital_admin, ambulance_driver, diagnostic_admin, pharmacy_admin, super_admin. |
| Anyone could try to register as Super Admin, and a public Super Admin password was in the README. | Super Admin **cannot** be registered from the website and has no public login. You create one privately with a script (section 5). |
| Many endpoints only checked that you were logged in, not whether the data was **yours**. | Central ownership checks (`app/services/access_control.py`) for appointments, payments, refunds, prescriptions, lab bookings, ambulance trips, tracking, records and emergency QR. |
| Logout only deleted the token in the browser. | Each token has an ID (`jti`); logout puts it on a revoked list, so a stolen token stops working. |
| No limit on login or OTP attempts. | Rate limits on login, registration, OTP, ABHA linking, benefits, AI chat and public map APIs (HTTP 429 when exceeded). |
| OTP codes were returned in every response. | OTPs are hashed, expire after 5 minutes, and lock after 5 wrong tries. Codes appear only in **OTP demo mode**; otherwise the API says 503 "OTP delivery not configured". |
| Any file could be uploaded under any name. | Only PDF/PNG/JPG/TXT, checked by their real content (magic bytes), max 15 MB, cleaned file names, server-chosen file type. Requests over 16 MB get 413. |
| Socket.IO rooms (ambulance fleet, video calls) could be joined without a login. | Joining these rooms needs a valid token and the right role. |
| The browser decided the payment amount. | The server prices the payment from the doctor's fee and ties it to the booking. A payment cannot be reused. |
| GPS points had no source label. | Every GPS point is labelled `real_android_gps`, `browser_gps` or `simulated_demo` (default: **DEMO GPS**). |
| Demo logins used `@smartcare.in` addresses and real-looking phone numbers. | Demo logins use `demo.<role>@example.org` and non-dialable numbers `+910000090001…6`. |
| The website showed every dashboard to every logged-in user. | Each dashboard route checks the role and sends you to your own dashboard otherwise. |

## 2. Demo accounts (all fictional — SIMULATED DEMONSTRATION DATA)

Password for all: `SmartCare@2026`

| Role | E-mail | Opens |
|---|---|---|
| Patient | `demo.patient@example.org` | `/dashboard/patient` |
| Doctor | `demo.doctor@example.org` | `/dashboard/doctor` |
| Hospital Admin | `demo.hospital@example.org` | `/dashboard/hospital` |
| Ambulance Driver | `demo.driver@example.org` | `/dashboard/driver` |
| Diagnostic Centre Admin | `demo.lab@example.org` | `/dashboard/diagnostics` |
| Pharmacy Admin | `demo.pharmacy@example.org` | `/dashboard/pharmacy` |

There is **no** public Super Admin. The old `admin@smartcare.in`, `patient@smartcare.in` and similar logins no longer work (they return 401).

## 3. Behaviour changes you will notice (and why)

1. **Doctor verification is scoped.** A hospital admin can verify only doctors affiliated with their own hospital; a Super Admin can verify any doctor. Hospital verification is Super Admin only. Before, a hospital admin could approve any doctor anywhere.
2. **Ambulance units:** a driver can register only their own unit. A hospital admin can register units only for hospitals they manage. Other staff cannot register units.
3. **Cancel/reschedule an appointment:** only the patient who booked it, the doctor, or the managing hospital admin can do this.
4. **OTP and ABHA linking** answer *503 OTP_DELIVERY_NOT_CONFIGURED* when `OTP_DEMO_MODE` is off, because no real SMS/e-mail provider is connected. Faking a delivery would be dishonest.
5. **Unverified labs and pharmacies** are hidden from public lists.
6. **Payments** need a `doctor_id`. The amount comes from the server, never from the browser.
7. **Live tracking sessions** can be started only for your own ambulance trip.
8. **Medical records** can be shared only with real doctor or hospital-admin accounts.
9. **The demo patient now sees 0 appointments.** Before, it wrongly saw 1 appointment that belongs to a different (non-demo) patient. That was a privacy bug, now fixed.

## 4. Files

**Created (backend):**
- `app/services/otp_service.py`: shared, hashed, rate-limited OTP handling
- `app/utils/file_validation.py`: upload checks and safe file names
- `app/utils/validation.py`: shared profile field checks
- `alembic/versions/0003_role_model.py`: data-only migration (driver role), reversible
- `scripts/create_super_admin.py`: private Super Admin creation
- `tests/test_stage3_security.py`: 32 new security tests

**Created (frontend):**
- `web/src/dashboards/PartnerDashboards.jsx`: Diagnostic and Pharmacy dashboards. The diagnostic one lists bookings only; the pharmacy one is a placeholder (full versions in Stage 7).

**Modified (backend):**
- `app/routes/`: `auth_routes.py`, `maps_routes.py`, `patient_routes.py`, `records_routes.py`, `ai_routes.py`, `benefits_routes.py`, `payment_routes.py`, `emergency_routes.py`
- `app/services/`: `access_control.py`, `seed_service.py`, plus the user service and rate limiter used by the routes
- `app/db/`: `demo_identity.py`, `hfr_seed.py`
- Tests: `tests/conftest.py`, and the e-mail and patch-target updates in the existing test files

**Modified (frontend):**
- `web/src/`: `context/AuthContext.jsx`, `App.jsx`, `services/api.js`
- `web/src/pages/`: `RegisterPage.jsx`, `LoginPage.jsx`, `LandingPage.jsx`, `HospitalProfilePage.jsx`
- `web/src/dashboards/`: `RoleDashboards.jsx`, `PatientDashboard.jsx`

**Docs:** `README.md`, `.env.example`, `docs/database_migrations.md`, `docs/dti_ppt_and_demo_script.md`, `SMARTCARE_PROGRESS.md`

**Not touched:** the Android app, `backend/storage/dev_firestore.json`, and the old `D:\DTI PROJECT\storage\` folder.

## 5. Commands (PowerShell)

Run the tests. Folder: `D:\DTI PROJECT\backend`
```powershell
cd "D:\DTI PROJECT\backend"
python -m pytest -q
```

Start the backend. Folder: `D:\DTI PROJECT\backend`
```powershell
cd "D:\DTI PROJECT\backend"
python run.py
```

Start the website. Folder: `D:\DTI PROJECT\web`
```powershell
cd "D:\DTI PROJECT\web"
npm run dev
```

Create your private Super Admin. Folder: `D:\DTI PROJECT\backend`. The password is typed hidden and must have 12 or more characters.
```powershell
cd "D:\DTI PROJECT\backend"
python scripts\create_super_admin.py --email you@your-domain.example --name "Your Name"
# change its password later:
python scripts\create_super_admin.py --email you@your-domain.example --reset-password
```

## 6. Test results (run, not assumed)

| Check | Result |
|---|---|
| Backend test suite | **102 passed** (70 earlier + 32 new) |
| `python -m compileall app` | OK |
| Frontend production build (Vite) | OK: 1,689 modules. The only warning is a 718 kB JS chunk (Stage 10) |
| Real-data startup (port 5057) | Migration `0002 → 0003` applied, demo corrections applied, 2 new demo accounts created, 0 errors |
| Live checks on that server | Health 200 with security headers. All 6 demo logins 200 with correct roles. Old `@smartcare.in` login 401. Super Admin registration 403. Patient on admin API 403. Token after logout 401 `TOKEN_REVOKED` |
| Your existing data | The 3 non-demo accounts are **unchanged** (row fingerprints identical before/after). `dev_firestore.json` unchanged |

## 7. Known limitations (honest list)

- No password-reset flow yet.
- The login token is kept in the browser's `localStorage`. A safer cookie-based setup is a later hardening step.
- The rate limiter keeps its counters in memory, so the server must run with **one** worker (as the Procfile does).
- Payments are **TEST MODE**. The test signature `test_verified_sig` is accepted when `PAYMENT_MODE` is not `live`. The webhook does not verify signatures, but it also changes nothing.
- Benefit redemption is not yet limited to the provider that issued the benefit (Stage 8).
- Drivers see every waiting ambulance booking. Hospital/zone scoping comes in Stage 6.
- Demo hospitals are still marked "verified" and carry real-format HFR IDs. Fixing this is planned for Stage 5.
- The Android app still pre-fills `patient@smartcare.in`, which no longer logs in. Changing Android needs your approval.
- On your **local** database only, the old demo Super Admin (`user-admin-1`, e-mail now `legacy.demo.superadmin@example.org`) still has the public demo password. Production refuses to start with a Super Admin that uses the public password.

## 8. Backups made for this stage

- `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_1630_before_stage3.zip` (whole project)
- `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_1718_before_stage3_startup\` (database + JSON store, taken just before the first real-data run)
