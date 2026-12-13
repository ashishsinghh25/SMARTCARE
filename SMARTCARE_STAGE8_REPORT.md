# SMARTCARE Stage 8: health records and AI (report)

Finished on 2026-12-12. Requirements: `docs/master_brief.md`, sections 13, 14, 15 and 25.

## What you can do now

**Health records** (patient, "Health Records")
- Share one record with one doctor for a week, a month, three months, a year, or until you stop it.
- See who can open your records, and stop sharing with one click.
- See the access history: who added, shared or opened a record, and when. You also get a message when a doctor opens one.
- Delete a record together with its file.

**AI assistant** (patient, "AI Assistant")
- Ask a health question, or tap one of the examples.
- Emergency signs (chest pain, trouble breathing and so on) are found by fixed rules in 7 languages and show "Call 112". A person in a mental crisis gets the Tele-MANAS number 14416.
- Every answer says where it comes from: SMARTCARE's own texts, or Google Gemini if you connect it later.

**Lab report check** (same page)
- Choose a saved record, a PDF or text file, or paste the text.
- The result has three separate parts: what the report says, the comparison, and the explanation.
- A value is called above, below or within the range only if the report itself prints a range. Otherwise it says "Not compared".
- Earlier checks are kept. You can download them as a PDF or delete them.

**System status** (patient and super admin)
- Each service shows LIVE, DEMO, NOT CONFIGURED or ERROR.
- LIVE now means that a real request worked. A saved key alone is never enough.
- The super admin has a "Check now" button.

## Problems found and fixed

| Problem | Fix |
|---|---|
| The report check compared values with general ranges that were not in the report. | Only printed ranges are used. Older saved checks no longer show such comparisons. |
| Sharing a record twice made two permissions. Stopping one left the other active. | There is one permission per doctor and record, and stopping ends it fully. |
| Record files used a key made from the general server key. | There is a separate key, `VAULT_ENCRYPTION_KEY`. Files saved earlier can still be opened. |
| On Render's free plan, uploaded files would be lost at every restart. | Files can go to online storage (S3). Without it, uploads are refused in production instead of being lost. |
| The public map status page could show what somebody searched for. | Only the kind of error is stored. |
| In live payment mode, one paid order could have confirmed a second booking, and messages from Razorpay were not checked. | Both are checked now. Payments are still in test mode. |
| The website replaced some server errors with "Unable to connect". | The real reason is shown. |

## Checks

| Check | Result |
|---|---|
| All backend tests (46 of them are new) | 229 of 229 passed |
| Stage 8 in a real browser: upload, share, doctor opens, check, PDF, stop, delete, assistant, status | 38 of 38 passed |
| Changed pages on a phone | 13 of 13 passed |
| Changed pages in dark mode, including readable contrast | 19 of 19 passed |
| All patient, doctor and admin pages on a computer screen | 36 of 36 passed |
| Start on a copy of your real database | 11 of 11 passed, 0 of 12 accounts changed |
| Website build | Works. No secret keys in the website files. |

I also broke several safeguards on purpose to see whether the tests notice. One new test did not, because its search never ran. I corrected that test, and it now detects the fault.

## Not connected yet

These parts are ready, but they need an account or a program from you. Nothing pretends to work without it.

| Part | What is needed | Until then |
|---|---|---|
| Gemini answers | `AI_PROVIDER=gemini` and `GEMINI_API_KEY` | SMARTCARE's own short texts in English |
| Reading photos of reports | The free program Tesseract | PDF files with text, text files and pasted text work |
| Online file storage | An S3-compatible account (Stage 10) | Files are stored encrypted on this computer |

Gemini, Tesseract and real online storage were tested only with stand-ins, not with the real services.

## Known limits

- One account can sign in at most 10 times in 10 minutes. After that the server asks you to wait. This protects against password guessing, so it can also happen when you test a lot.
- A scanned PDF that contains only pictures cannot be read. The app says so.
- The report reader knows about 50 common tests. Others are read only if the line clearly shows a unit and a range. Always compare with the original report.
- The live place search showed ERROR during the last checks. Two of the three public map servers were down. SMARTCARE's own list of places still works.
- Benefit codes can still be redeemed by any verified hospital, not only by the one that issued them. This is planned for Stage 9.

## Try it

Folder `D:\DTI PROJECT\backend` in one PowerShell window:

```powershell
cd "D:\DTI PROJECT\backend"
python -m pip install -r requirements.txt
python run.py
```

Folder `D:\DTI PROJECT\web` in a second window:

```powershell
cd "D:\DTI PROJECT\web"
npm run dev
```

Open `http://localhost:5173`, sign in as `demo.patient@example.org` with `SmartCare@2026`, and open Health Records. If the app was already running, stop it with Ctrl+C first and start it again.

## Main files

New:
- `backend/app/services/`: `object_storage.py`, `report_parser.py`, `report_pdf.py`, `ai_service.py`, `ocr_service.py`, `integration_health.py`, `integration_status.py`
- `backend/tests/test_stage8_records_ai.py`
- `web/src/dashboards/patient/HealthRecords.jsx`, `web/src/dashboards/patient/Assistant.jsx`, `web/src/components/ConnectedServices.jsx`

Changed:
- `backend/app/routes/`: `records_routes.py`, `ai_routes.py`, `system_routes.py`, `payment_routes.py`, `pharmacy_routes.py`, `diagnostics_routes.py`
- `backend/app/`: `config/settings.py`, `utils/security.py`, `services/vault_service.py`, `services/osm_service.py`, `__init__.py`
- `web/src/`: `dashboards/PatientDashboard.jsx`, `dashboards/DoctorDashboard.jsx`, `dashboards/AdminPanels.jsx`, `dashboards/patient/PatientCare.jsx`, `services/api.js`
- `.env.example`, `README.md`, `backend/requirements.txt`

No database migration was needed.
