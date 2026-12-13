# SMARTCARE — Stage 4 Report: Dashboards, Navigation & Error Handling

_Date: 2026-12-11. Nothing was deployed or pushed, and no external account was created. The Android app was not touched._

## 1. What Stage 4 did, in plain words

Every role already had a dashboard. Stage 4 fixed how they **behave**: they now load reliably, show clear errors, and never invent data.

| Problem before | Now |
|---|---|
| The **patient dashboard** loaded 13 things at once. If **one** failed, it showed nothing. | Each part loads on its own. Failed parts are listed with a **Retry** button; everything else still shows. |
| Many buttons ignored errors (e.g. "Request OTP" when OTP is switched off): the user saw nothing happen. | Every action shows its error message. |
| A failed file download saved the server's error text as if it were your file. | Downloads check the response first and show an error instead. |
| The doctor dashboard could not accept or reject appointments, and showed no error when loading failed. | New doctor workspace: **Accept / Reject (with a reason) / Mark completed**, prescription pad, **records patients shared with you**, My Account. |
| The hospital admin screen came **pre-filled with invented capacity** ("18 ICU / 42 General Beds Available", 20 ICU beds, 6 ventilators). One click would publish fake numbers. | The fields start empty. Only numbers the hospital types are saved, and a blank box means "not reported", never 0. |
| The patient ABHA box was pre-filled with a made-up ABHA ID. | It is empty, with a placeholder. |
| The Super Admin could not manage users or read the full audit log. | New tabs: **Users & Roles** (search, suspend/reactivate with a reason), **Audit Logs** (filter by action), **System & Integrations**. |
| A screen crash gave a blank white page; unknown addresses showed nothing. | A friendly "This screen could not be displayed" page with Reload/Home, and a **404 page**. |
| An expired or signed-out session showed "Incorrect email or password". | You are signed out cleanly and the login page says **why** (expired / signed out / account suspended). |
| If the server was down, a signed-in user was sent to the login page. | A "Cannot reach the SMARTCARE server" message with **Try again**. |
| Users could not edit their own name or language. | **My Account** on every dashboard. E-mail and phone stay locked until a verified OTP change flow exists. |

## 2. Each dashboard now

| Role | What it has |
|---|---|
| Patient | All earlier modules, plus **My Profile & History**: medical profile and emergency contacts (feed the Emergency QR ID), booking history (with rejection reasons), payment history |
| Doctor | Appointments (accept / reject / complete), prescriptions, shared records (download is audited), My Account |
| Hospital Admin | Earlier operations screen, now with per-part errors + Retry, honest empty capacity fields, appointment status, My Account |
| Ambulance Driver | Unchanged (already handles errors). It is rebuilt with live GPS in Stage 6. |
| Diagnostic Admin | Test bookings with loading/error/Retry, My Account, and an honest list of what comes in Stage 7 |
| Pharmacy Admin | My Account and an honest list of what comes in Stage 7 (no fake data) |
| Super Admin | Verification & audits (buttons now report failures), nationwide import, aggregation, **Users & Roles**, **Audit Logs**, **System & Integrations**, My Account |

## 3. New backend endpoints (all checked on the server, never only in the browser)

| Endpoint | Who | Notes |
|---|---|---|
| `PATCH /api/appointments/<id>/respond` | the appointment's own doctor, that hospital's admin, Super Admin (verified accounts) | `accept`, `reject` (reason required, slot freed), `complete`. Patient gets a notification; audited. |
| `GET /api/records/shared-with-me` | doctor, hospital admin | Only records shared through an **active** consent; no file contents or OCR text |
| `PATCH /api/auth/profile` | everyone | Name and language only; e-mail, phone, role and verification are refused |
| `GET /api/admin/users` | Super Admin | Search/filter/pages of 25–200; phone numbers masked (only last 4 digits) |
| `PATCH /api/admin/users/<id>/status` | Super Admin | Suspend/reactivate with a reason. A suspended user's open sessions stop at once; nothing is deleted. Your own account and other Super Admins cannot be changed here. |
| `GET /api/admin/audit-logs` | Super Admin | Latest entries, filter by action |

Server-side fixes: hospital capacity numbers are validated (a bad value caused a 500 error, now a clear 422). Emergency contacts accept only name/relation/phone (≤120 characters each). Benefit moderation accepts only approved/rejected/pending and is audited. A doctor-rejected appointment no longer counts as a care relationship.

The §7 bug "verified doctors revert to pending after login" was already fixed by Stage 3's single user store. A regression test now proves it.

## 4. Files

**Created:**
- `web/src/components/StatusViews.jsx`: per-section loading/error/Retry, crash guard, 404 page
- `web/src/components/AccountProfilePanel.jsx`: My Account
- `web/src/dashboards/DoctorDashboard.jsx`
- `web/src/dashboards/AdminPanels.jsx`: users, audit logs, system status
- `web/src/dashboards/PatientHistoryPanel.jsx`
- `backend/tests/test_stage4_dashboards.py`: 12 tests

**Modified (backend):**
- `app/routes/appointment_routes.py`, `records_routes.py`, `auth_routes.py`, `admin_routes.py`, `hfr_routes.py`
- `app/services/access_control.py`, `app/utils/validation.py`

**Modified (web):**
- `App.jsx`, `services/api.js`, `context/AuthContext.jsx`, `pages/LoginPage.jsx`
- `dashboards/RoleDashboards.jsx` (old doctor screen moved out; hospital and super admin fixes), `dashboards/PatientDashboard.jsx`, `dashboards/PartnerDashboards.jsx`

**Docs:** `SMARTCARE_PROGRESS.md`, this report. The Stage 3 report was also corrected: a hospital admin **can** verify doctors, but only at their own hospital.

## 5. Test results (run, not assumed)

| Check | Result |
|---|---|
| Backend tests | **114 passed** (102 earlier + 12 new) |
| `python -m compileall app` | OK |
| Frontend production build | OK (1,694 modules). The only warning is the known 749 kB bundle, for Stage 10 |
| Real-database startup (port 5058) | 17/17 checks passed; no errors in the server log |
| Your data | The 3 non-demo accounts are unchanged (fingerprints identical). No schema change and no migration in this stage |

## 6. Commands (PowerShell)

Run the tests. Folder: `D:\DTI PROJECT\backend`
```powershell
cd "D:\DTI PROJECT\backend"
python -m pytest -q
```

Run the app: two windows.
```powershell
# Window 1 (backend):
cd "D:\DTI PROJECT\backend"
python run.py
```
```powershell
# Window 2 (website):
cd "D:\DTI PROJECT\web"
npm run dev
```
Then open the address Vite prints (usually http://localhost:5173) and sign in with a demo account from the README.

## 7. Known limitations

- Changing your e-mail or phone needs a verified OTP flow (not built). The screen says so.
- Super Admin "role management" is view + suspend/reactivate. Changing someone's role is deliberately not offered: it is a privilege-escalation risk and needs a reviewed process.
- Lab and pharmacy organisation verification, catalogues, inventory and orders come in Stage 7.
- The integration status list still labels some services LIVE just because a key or flag is set, and still mentions the old Firebase emulator. Fixing this honestly is Stage 8 ("Integration status").
- Legacy SOS trip tracking joins its Socket.IO room without a login token. It is replaced by the authenticated booking flow in Stage 6.
- The hospital admin overview finds the admin's hospital through the legacy document only (Stage 5 unifies hospitals).
- A doctor rejecting a paid appointment does not refund automatically. The patient is told to ask the hospital, whose admin (or the Super Admin) issues the refund.
- The web app has no automated browser tests yet (Stage 10).

## 8. Backups

- `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2021_before_stage4.zip` (whole project; 7,970 files, matches disk)
- `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2040_before_stage4_startup\` (database + JSON store, SHA-256 verified)
