# SMARTCARE: final test report

State: 13 December 2026. SMARTCARE is a student prototype. It is not certified healthcare software and not an emergency service. In an emergency in India, call 112.

## Result in short

- All checks of the last complete test round passed. The table below shows every part of the app.
- 14 problems were found in this round, and all 14 are fixed.
- After this round the website got its new design and the demo ambulances that a patient can book and follow. These parts were tested separately: see "Second round" below.
- Some services are simulated, or need an account that does not exist yet. They are listed below, and the app labels them too.
- Online: the public website https://smartcare-tan.vercel.app works with the server and the database, and shows the 218 real places near the university. All 55 checks of the public website passed on 13 December 2026, after the last update.

## Every part of the app

"Issues fixed" counts the problems of this last test round, each one once. Problems from earlier stages are in the stage reports.

| Module | Result | Issues fixed | Remaining issues |
|---|---|---|---|
| Patient dashboard | PASS | 0 | None found |
| Doctor dashboard | PASS | 0 | None found |
| Hospital admin | PASS | 3 | None found |
| Super admin | PASS | 1 | None found |
| Authentication | PASS | 0 | "Forgot password" added on 2026-12-20: a Super Admin makes a one-time reset link; e-mail delivery is ready but NOT_CONFIGURED until a Brevo key is set |
| Hospital discovery | PASS | 1 | The live search for more places depends on free public servers. They were down during the last check. The 218 saved places still work. |
| Doctor discovery | PASS | 0 | Only the five fictional demo doctors can be booked, until real doctors register |
| Appointments | PASS | 0 | None found |
| Payments | PASS (test mode) | 1 | No real payment was ever made or tested |
| Ambulance booking | PASS | 2 | Every verified driver sees every waiting booking, because there are no service areas yet |
| Live tracking | PASS | 3 | The driver's phone stops sending its position when the screen is locked |
| Health records | PASS | 0 | Online, uploading files is switched off until online storage is set up |
| AI assistant | PASS (own health texts) | 0 | No AI service is connected. Reading photos of reports is not connected either. |
| Analytics | PASS | 1 | None found |
| Maps | PASS | 0 | OpenStreetMap is used. Google Maps shows only single places, because there is no Google key. |
| Responsive design | PASS | 0 | Checked in one browser engine (Microsoft Edge) at phone, tablet, laptop and desktop size, not on real phones |
| Security | PASS | 1 | Sign-in keys are kept in the browser. An independent security check was not done. |

## Numbers

| | |
|---|---|
| Tests executed in the last round | 1107 |
| Passed | 1107 |
| Failed | 0 |
| Problems found | 14 |
| Problems fixed | 14 |
| Program files changed or added | 33 (3 of them are tests) |

| Test | Checks | Passed |
|---|---|---|
| Automatic tests of the server | 372 | 372 |
| Every page of every role, on 5 screen types, light and dark | 370 | 370 |
| Accounts: sign-up, sign-in, booking, test payment, move, cancel, all roles | 62 | 62 |
| One full working day, from sign-up to the finished ambulance trip | 47 | 47 |
| Live ambulance demonstration | 57 | 57 |
| Health records, sharing, report check, assistant | 39 | 39 |
| Emergency code, blood donors, insurance, offers, medicines | 56 | 56 |
| Video call between two browsers | 38 | 38 |
| Hospital asks to manage its entry | 13 | 13 |
| Charts compared with the stored data | 20 | 20 |
| Phone and dark pages of stage 9 | 33 | 33 |

All tests used fictional people and copies of the database. No real ambulance, hospital or patient was involved.

### Public website, checked on 13 December 2026

These 55 checks were made after the second round and are not part of the numbers above. Only the demo accounts were used.

| Check | Result |
|---|---|
| New start page: real hospitals, demo doctors, free times, ambulances that move | Passed |
| Sign-in through the form, all 18 patient pages | Passed |
| Dashboards of doctor, hospital, driver, lab and pharmacy | Passed |
| Phone size, live connection | Passed |
| Demo ambulance: book, follow, operator sees the trip, cancel, history | Passed |
| The way of the ambulance follows roads (20 of 20 at 4 pickup points) | Passed |
| A patient cannot open the administrator page, records need a sign-in | Passed |
| Public hospital list near the university | Passed |

Uploading a file is refused online with a clear message, because online file storage is not set up. Not tested online: the video call between two people, and the administrator's pages, because no administrator exists there yet.

## Problems found and fixed

| Problem | Fix |
|---|---|
| **A hospital that signed itself up could save a script instead of its website address.** Patients saw it as a link. | Only `http` and `https` addresses are accepted and shown. |
| **Every signed-in patient could see the position, trip and phone number of a genuine ambulance that was on its way to somebody else.** | Only verified drivers and hospital staff see ambulances on a trip. |
| Publishing the number of free beds changed the label of a demo hospital from "simulated" to "verified". Its departments were labelled verified too. | The entries of a demo hospital always stay simulated. |
| The demo ambulance stayed occupied after the emergency demonstration had ended by itself. | It is free again at the end. |
| 9 server addresses crashed when a text was sent as a number or a list. | They answer which field is wrong. A new test sends 8 kinds of wrong input to every address. |
| Doctors, departments and other parts added during the registration of a hospital were not checked. | Every part is checked like the main form. |
| The address that receives payment messages crashed on odd messages. | It refuses them. |
| Live messages of the wrong shape caused errors on the server. | They are ignored. |
| A wrong arrival time crashed the status of a trip. | The server asks for a number. |
| The lowest price of a treatment could be higher than the highest price. | The server refuses it. |
| Trying a found hospital record again crashed on wrong corrections. | The server says what is wrong. |
| On the ambulance map, labels covered ambulances and the pickup point. | Names lie under the ambulances, and the map leaves room for the legend. |
| The waiting message said "Please wait 3363 seconds". | It says "about 57 minutes". |
| The administrator's chart counted days in London time. A booking at 2 in the morning appeared on the day before. | It counts by Indian days. |

New in this round: the live demonstration with simulated ambulances on real roads around Sapthagiri NPS University. Every vehicle is marked DEMO GPS.

## Second round: new design and demo ambulances

Made on 13 December 2026, after the test round above.

### What is new

- **Demo ambulances:** 20 simulated ambulances in 10 areas around the university. A patient gives a pickup point, chooses an ambulance, confirms, and follows it on the map. The position is new every 2 seconds. Only the patient who booked sees the trip.
- **Ambulance operations:** a dashboard for the demo fleet operator and the super admin: start, pause, reset, test bookings, vehicles and trips. Other users are refused by the server.
- **Own way finding:** the roads within 11 km of the university are stored on the server (OpenStreetMap, 88,699 pieces of road). The server finds the way itself.
- **New design:** start page and all dashboards have the same look, in dark and light.
- **Four more demo doctors** with drawn pictures, marked SIMULATED DEMO.

### What was tested

| Test | Checks | Passed |
|---|---|---|
| Automatic tests of the server (all, with 24 new ones) | 396 | 396 |
| Demo ambulances in a real browser: booking, live map, every step, operator, two patients at once, phone, tablet, laptop | 79 | 79 |
| New start page, 320 to 1920 pixels wide, dark and light | 70 | 70 |
| Every page of every role: phone, dark | 87 | 87 |
| Every page of every role: laptop, light | 87 | 87 |
| Every page of every role: laptop, dark | 73 | 73 |

Eight page checks failed at the first try and passed when they were repeated: the red telephone number was too pale in the light design (repaired), a test account was missing, and the test expected an old text (both were mistakes of the test). The tablet size of all dashboards was checked in the first round, not again after the new design. The ambulance pages were.

### Problems found and fixed

| Problem | Fix |
|---|---|
| **Online, the way of every demo ambulance was a straight line across houses.** The free road services do not answer the server at Render. | The server keeps the roads itself. Online, all 20 tested ways now follow roads. |
| The red telephone number was hard to read in the light design. | Darker red |
| Two labels on the ambulance map covered each other. | They stand in one row that can wrap. |
| On very small phones the top line was too wide. | Smaller logo below 360 pixels |

### Limits

- Travel times are calculated from the type of road. They know nothing about traffic.
- Outside the 11 km the online server has no roads. The app then shows a straight line and says so.
- There is no Google Maps key. The moving map is OpenStreetMap. The button "Google Maps" shows Google's own route without the moving ambulance.

## Connected services

| Service | Status |
|---|---|
| Database (SQLite on the computer, PostgreSQL on Neon online) | Works |
| Maps (OpenStreetMap) | Works |
| Roads and arrival times (stored OpenStreetMap roads near the university, OSRM elsewhere) | Works. OSRM does not answer the online server. |
| Messages inside the app | Works |
| Live updates (Socket.IO) | Works |
| Live search for more places (OpenStreetMap Overpass) | Connected. The free public servers were down during the last check. |

### They need an account or a key

| Service | What is missing |
|---|---|
| AI answers (Google Gemini) | An API key |
| Reading photos of reports (Tesseract) | The program on the server |
| Real payments (Razorpay) | An approved business account |
| ABHA and the official hospital register (ABDM) | Approval by the National Health Authority |
| Video calls on difficult networks | A relay server (TURN). Without it, the room offers messages and a phone number. |
| E-mail and SMS | A sending service |
| Files online | S3-compatible storage |
| Firebase | A Firebase project. It is optional: the app does not need it. |

### Simulated, and labelled in the app

- 6 demo hospitals with their doctors and staff
- 20 demo ambulances with their drivers, positions and trips
- Payments (test mode, no real money)
- ABHA linking (practice version) and demo offers
- The demo lab and the demo pharmacy with their price lists

The 218 healthcare places near the university are real. They come from public sources and are marked as not verified.

## Limits

- The video call was tested between two browsers on one computer, not between two different networks.
- Very slow database connections were tried once. The app worked, but some pages needed several seconds.
- The free server sleeps after 15 minutes without visitors and needs about one minute to wake up.
- The server runs as one process. That is enough for a class, not for thousands of visitors.
- The Android app was not changed and not tested in this round. Its sign-in page still shows an old demo e-mail.

## Run the app on your computer

You need two PowerShell windows. Keep both open.

Window 1, the server:

```powershell
cd "D:\DTI PROJECT\backend"
python run.py
```

Window 2, the website:

```powershell
cd "D:\DTI PROJECT\web"
npm run dev
```

Open `http://localhost:5173`. Sign in as `demo.patient@example.org` with the password `SmartCare@2026`. The other demo accounts are in `docs/user_manual.md`. Press Ctrl+C in both windows to stop.

Run all server tests (about 7 minutes):

```powershell
cd "D:\DTI PROJECT\backend"
python -m pytest -q
```

## Changed files

First round:

- Server: `backend/app/__init__.py`; `routes/` `admin`, `aggregation`, `demo_fleet` (new), `emergency`, `hfr`, `hospital`, `maps`, `nationwide`, `payment`, `telemedicine`; `services/` `data_classification`, `demo_fleet_service` (new), `directory_import_service`, `hospital_profile_service`, `integration_status`, `partner_service`; `utils/` `rate_limit`, `validation`; `scripts/build_demo_fleet_routes.py` (new); `data/demo_fleet/` (new)
- Website: `components/` `DemoFleetMap` (new), `LiveAmbulanceMap`, `PartnerUI`; `dashboards/` `DemoFleetPanel` (new), `PatientDashboard`, `SuperAdminDashboard`, `patient/FleetDemo` (new), `patient/PatientEmergency`; `pages/HospitalProfilePage`
- Tests: `test_demo_fleet.py` (new), `test_stage10_full_round.py` (new), `conftest.py`
- Documents: this report, `SMARTCARE_PROGRESS.md`, `SMARTCARE_STAGE10_REPORT.md` and the guides in `docs/`

Second round:

- Server: `routes/` `demo_fleet_routes`, `telemedicine_routes`; `services/` `demo_fleet_service`, `demo_fleet_live` (new), `local_roads` (new), `osm_service`, `ambulance_tracking_service`, `consultation_service`, `integration_status`, `seed_service`; `models/schemas`, `db/demo_identity`, `config/settings`; `data/demo_fleet/`, `data/roads/` (new); `scripts/build_demo_fleet_routes`, `scripts/build_local_roads` (new)
- Website: `pages/LandingPage`, `pages/AboutPage` (new); `components/` `Sections`, `Avatar`, `PublicHeader`, `PublicFooter`, `DashboardShell`, `DemoFleetMap`, `DemoFleetParts` and others; `dashboards/AmbulanceOperations` (new), `dashboards/DemoFleetPanel`, `dashboards/patient/FleetDemo`, `dashboards/patient/PatientHome`; `hooks/useDemoFleet` (new); `assets/home/` (new)
- Tests: `test_demo_fleet.py`, `test_local_roads.py` (new), `test_stage5_hospitals.py`
- Database: no new tables or columns
