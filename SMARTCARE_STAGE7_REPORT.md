# SMARTCARE — Stage 7 Report: Diagnostics & Pharmacy

_Date: 2026-12-12. Backup taken first: `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-12_1440_before_stage7.zip`
(8,001 files, zip test OK, database integrity ok)._

## 1. What changed, in plain words

**Lab tests (patient tab "Lab Tests")**
- Search by test, centre, city, category or home collection, and see prices.
- Book a date and time. A full or closed day offers the next free day. Two people cannot take the same last place.
- Follow the booking, cancel it, and download the report. The report also lands in the Health Vault.

**Diagnostic centre dashboard** (it only listed bookings before)
- Confirm or decline bookings, mark the sample as collected, upload reports, see the history.
- Manage tests and prices, weekly opening slots, the centre profile, analytics and notifications.

**Pharmacy (patient tab "Pharmacy (Demo)")**
- Search medicines, see availability, fill a basket, place a **demo** order, follow or cancel it, ask a pharmacy a question.
- Every order says: no payment is taken and nothing is delivered.

**Pharmacy dashboard** (it was an empty placeholder before)
- Orders, prescription checks, medicines and stock, enquiries, profile, analytics and notifications.

**Prescription safeguards (checked by the server, not only by the screen)**
1. Every medicine needs a prescription unless all its ingredients are on a short basic list (for example paracetamol, ORS).
2. The patient chooses a SMARTCARE prescription or uploads one, and agrees to share it.
3. A SMARTCARE prescription must belong to the patient, be at most 180 days old and name the medicine.
4. The pharmacist must open the prescription and confirm four checks before approving it. Only then can the order be accepted.
5. The rule is checked again when the order is accepted. Controlled medicines cannot be listed or ordered at all.

**Super Admin tab "Labs & Pharmacies"**
- Verify an organisation (needs its registration number and an HTTPS link to evidence) or refuse it with a reason.
- Patients see an organisation only after that. Demo organisations can never be verified.

**Privacy**
- The demo passwords are public. So the demo lab and the demo pharmacy never see names, notes, addresses or prescriptions of
  accounts that are not demo accounts.
- A lab sees phone, gender, date of birth and address only if the patient agreed, only while the booking is open, and every
  look is written to the audit log. A pharmacy never sees the diagnosis.

**Bug fixed:** when a Super Admin verified a hospital, its administrator's account stayed "pending", because the result was
written to an old copy of the account that nothing reads.

## 2. Tests and checks (all run)

| Check | Result |
|---|---|
| New tests `backend/tests/test_stage7_partners.py` | 21 passed |
| Full backend suite | 153 passed (one more test was added afterwards and passed with its file) |
| Frontend build | OK; warning: the main file is 852 kB (to be split) |
| Start on a COPY of the real database | 17/17 checks, 0 errors logged |
| Accounts on that copy, before and after | 11 and 11; 0 of the 4 non-demo accounts changed |
| Screens clicked through in a real (hidden) Edge browser | 32/32, no console errors, phone width included |

## 3. Files

New:
- Backend: `app/routes/diagnostics_routes.py`, `app/routes/pharmacy_routes.py`, `app/routes/partner_admin_routes.py`,
  `app/services/partner_service.py`, `app/services/prescription_rules.py`, `app/services/vault_service.py`,
  `tests/test_stage7_partners.py`
- Web: `components/PartnerUI.jsx`, `dashboards/DiagnosticDashboard.jsx`, `dashboards/PharmacyDashboard.jsx`,
  `dashboards/PatientLabTests.jsx`, `dashboards/PatientPharmacy.jsx`

Changed:
- Backend: `app/__init__.py`, `routes/ecosystem_routes.py` (lab and pharmacy parts moved out, same addresses),
  `routes/records_routes.py` (shares the encryption helper), `routes/telemedicine_routes.py` (prescription notification),
  `routes/admin_routes.py` (bug fix), `services/seed_service.py`, `db/demo_identity.py`
- Web: `dashboards/PartnerDashboards.jsx`, `PatientDashboard.jsx`, `RoleDashboards.jsx`, `AdminPanels.jsx`

## 4. What happens to your real database
No migration. At the next start, 11 fictional catalogue records are added (4 tests, 7 medicines), the demo lab gets opening
slots, and the demo lab and pharmacy are marked "simulated demo". Real accounts are not touched.

## 5. How to run it
Terminal 1, folder `D:\DTI PROJECT\backend`:
```powershell
cd "D:\DTI PROJECT\backend"
python run.py
```
Terminal 2, folder `D:\DTI PROJECT\web`:
```powershell
cd "D:\DTI PROJECT\web"
npm run dev
```
Open `http://localhost:5173`. Demo logins: `demo.patient@example.org`, `demo.lab@example.org`, `demo.pharmacy@example.org`.

## 6. Limits
- The medicine lists are a small, cautious prototype set, not the legal drug schedules. A pharmacist must replace them before
  any real use.
- The server cannot read an uploaded prescription. The pharmacist decides.
- No payment for tests or orders, and no real delivery.
- The dashboards show the first organisation linked to an account; an account normally has one.
