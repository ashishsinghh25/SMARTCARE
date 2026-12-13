# SMARTCARE Stage 9: remaining features (report)

Finished on 2026-12-13. Requirements: `docs/master_brief.md`, sections 16 to 21.

## What you can do now

**Online visits** (patient "Online Visits", doctor "Online visits")
- The patient enters a waiting room and tests camera and microphone. The doctor sees who is waiting and starts the call.
- Both can mute, switch off the camera and send messages. Messages are not stored. Nothing is recorded.
- After a page reload or a short break, the call connects again by itself.
- The patient can leave a phone number in the room in case video does not work. The doctor sees it only while the room is open.
- Only the patient and the doctor of that appointment can enter.

**Emergency QR code** (patient, "Emergency Services")
- The patient chooses what the card shows: blood group, allergies, illnesses, contacts.
- The patient also chooses who can open it: only medical staff, or everybody who scans it.
- The code can be renewed or switched off. The patient gets a message each time somebody opens the card.

**Blood donors** (patient, doctor and driver)
- Register as a donor, pause, or leave the list completely.
- Ask for blood. Matching donors get a message and can accept or say no.
- Names and phone numbers are shared only after a donor accepts.
- There is a link to the official government blood bank portal, eRaktKosh.

**Insurance** (patient)
- Keep policies and claims, attach your own health records, and use a checklist for a claim.
- Every entry is marked as typed by you, not checked by an insurer.

**ABHA and offers**
- ABHA linking is a practice version and says so. You choose which records would be shared, and you can end the link.
- Hospitals, labs and pharmacies can suggest offers. A super admin approves them first.

**Medicines and messages**
- A medicine can have several times a day and an end date. Each dose can be taken or skipped.
- Reminders for medicines and appointments appear as messages in the app. There is also "Mark all as read".

**Hospitals from the real directory**
- A hospital account can ask to manage its listed entry. A super admin checks the request.

## Problems found and fixed

| Problem | Fix |
|---|---|
| Video visits had a server part but no screen. Every click could also open another room for the same appointment. | There is a full video page, and one room per appointment. |
| Every doctor, hospital or driver account could open every emergency card, also the demo accounts with their public password. | Demo accounts can open only demo cards. |
| The emergency card could not be switched off or limited by the patient. | The patient decides what it shows and who opens it. |
| Nobody could register as a blood donor, and requests reached no one. | Both work now. |
| The insurance page invented a policy summary when none was given. | Only what the patient typed is stored and shown. |
| Any verified hospital could accept any offer code, also an expired one. | Only the provider of the offer can accept it, and only while it is valid. |
| Medicine reminders were saved, but never shown. | They appear at the right time while the app is open. |
| Older tests used fixed dates and would have started to fail within days. | They now use dates relative to today. |
| A damaged emergency link would have shown an empty page. | It says that the code does not exist. |

## Checks

| Check | Result |
|---|---|
| All backend tests (40 of them are new) | 269 of 269 passed |
| Video call with two separate browsers and a fake camera | 38 of 38 passed |
| All other new pages in a real browser | 57 of 57 passed |
| Hospital request and the driver's blood page | 13 of 13 passed |
| New pages on a phone, light and dark | 33 of 33 passed |
| Older scenario: a full day from sign-up to a finished ambulance trip | 47 of 47 passed |
| Older scenario: health records and AI | 38 of 38 passed |
| Start on a copy of your real database | 28 of 28 requests as expected, 0 of 12 accounts changed |
| Website build | Works. No secret keys in the website files. |

At its first start, the new version adds one demo donor and completes three other demo entries (two offers, one donor). Nothing else in your data changes.

I also removed 18 safety rules on purpose to see whether the tests notice. They caught 15. Two of the others are protected by a second rule. The last one was a real gap: no test checked that hidden allergies stay hidden. I added that test, and it now catches the fault.

## Not connected yet

| Part | What is needed | Until then |
|---|---|---|
| Video on every network | A relay server (TURN), `WEBRTC_TURN_...` in `.env` | Works on simple networks. Otherwise messages and a phone number. |
| ABHA | Official ABDM access and tests | Practice version, marked DEMO |
| E-mail, SMS and push messages | An account with such a service | Messages inside the app |

The video call was tested on one computer only. I could not test two people on different networks.

## Known limits

- Reminders are created only while somebody has the app open. They do not wake a phone.
- "Forgot password" does not exist yet, because it needs e-mail or SMS.
- The server must run as one single process. The waiting room and the sign-in limit are kept in its memory.
- The website file is large (about 1 MB, 282 kB compressed). Splitting it is part of Stage 10.

## Try it

Folder `D:\DTI PROJECT\backend` in one PowerShell window:

```powershell
cd "D:\DTI PROJECT\backend"
python run.py
```

Folder `D:\DTI PROJECT\web` in a second window:

```powershell
cd "D:\DTI PROJECT\web"
npm run dev
```

If the app was already running, stop it with Ctrl+C first and start it again. The steps for a video visit are in `docs/user_manual.md`, section 4.

## Main files

New:
- `backend/app/services/`: `consultation_service.py`, `emergency_id_service.py`, `reminder_service.py`
- `backend/app/routes/`: `blood_routes.py`, `insurance_routes.py`
- `backend/tests/test_stage9_features.py`
- `web/src/components/`: `VideoVisits.jsx`, `EmergencyId.jsx`, `BloodDonors.jsx`
- `web/src/pages/EmergencyIdPage.jsx`, `web/src/dashboards/patient/PatientInsurance.jsx`

Changed:
- `backend/app/routes/`: `telemedicine_routes.py`, `ecosystem_routes.py`, `patient_routes.py`, `auth_routes.py`, `benefits_routes.py`, `appointment_routes.py`, `emergency_routes.py`, `hfr_routes.py`, `admin_routes.py`
- `backend/app/`: `__init__.py`, `config/settings.py`, `db/demo_identity.py`, `utils/validation.py`, `services/partner_service.py`, `services/integration_status.py`, `services/seed_service.py`
- `backend/tests/`: `conftest.py` and six older test files (dates only)
- `web/src/`: `App.jsx`, `services/api.js`, `pages/LoginPage.jsx`, the dashboards of all roles, `components/OfferCheck.jsx`, `components/PartnerUI.jsx`, `components/NotificationBell.jsx`
- `.env.example`, `README.md`, `docs/user_manual.md`, `docs/api_documentation.md`, `docs/abdm_hfr_integration.md`

No database migration was needed.
