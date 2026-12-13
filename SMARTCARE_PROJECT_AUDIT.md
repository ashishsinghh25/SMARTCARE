# SMARTCARE — Project Audit (Stage 1)

**Date:** 2026-12-11
**Scope:** `D:\DTI PROJECT` (backend, web, android, firebase, docs, storage)
**Method:** Read the source, ran the backend test suite, built the web frontend (output sent to a temp folder, so the project was not touched), and opened both databases read-only.
**Changes made in this stage:** none. This file is the only new file.

---

## 0. Summary

| Check | Result |
|---|---|
| Backend tests (`python -m pytest`) | **33 passed, 0 failed** (12 test files) |
| Web production build (`vite build`) | **Succeeds** (single 712 kB JS chunk, so it needs code-splitting) |
| Frontend → backend API paths | **All ~100 calls map to an existing route.** No URL mismatches. |
| Git | **Not installed and not a repository.** No history and no rollback. |

The application is large and mostly compiles and runs. Its main problems are architectural, not syntax errors:

1. **Two databases hold overlapping, unsynchronised copies of the same data.**
   - A JSON-file "Firestore emulator" (`storage/dev_firestore.json`) holds most patient data: appointments, records, payments, profiles, prescriptions, trips and notifications.
   - SQLAlchemy (SQLite or Postgres) holds hospitals, the ambulance registry, users and mirror copies of some records.
   - The same entity often has different IDs in each store (`hosp-1` vs `hfr-hosp-1`).
   - **On Render, the JSON file is wiped on every restart or spin-down,** so most of the application cannot be deployed as it stands.
2. **The "real" ambulance booking flow can never succeed with the existing data.** It accepts only non-mock, verified hospitals and ambulances that have real GPS from the last 10 minutes. Every seeded record is mock.
3. **Several authorization gaps.** Any logged-in user can cancel or reschedule other people's appointments, read all emergencies, and change trip status. An **unauthenticated Socket.IO room broadcasts patient names and GPS coordinates.**
4. **Two of the seven required roles are missing.** There is no Diagnostic Admin or Pharmacy Admin role. About 8 features exist in the backend with no UI at all.
5. **Seed data uses real hospital names with made-up details.** Names like Narayana, Manipal, Safdarjung, KEM and Rajiv Gandhi GGH are paired with invented phone numbers, look-alike `gov.in` emails, doctors and prices. That is not acceptable on a public website, even with a "(DEMO)" suffix.

---

## 1. Existing architecture

### 1.1 Components

| Layer | Technology (actual, verified) | Entry point |
|---|---|---|
| Backend | Python (3.14 locally), Flask 3.1, Flask-SocketIO 5.7 (`async_mode="threading"`), SQLAlchemy 2.0, PyJWT, Werkzeug password hashing | `backend/run.py` (dev); `backend/Procfile` (gunicorn) |
| API | 17 Flask blueprints, ~147 route handlers, all under `/api/*` | `backend/app/__init__.py` |
| SQL persistence | 37 tables in `backend/app/db/models.py`; default `sqlite:///./storage/smartcare_hfr.db` (relative to the **current working directory**) or Postgres through `DATABASE_URL` | `backend/app/db/session.py` |
| Document persistence | `LocalFirestoreEmulator` saves all collections to a single JSON file and **rewrites the whole file on every write** | `backend/app/services/firebase_service.py` |
| Real-time | Socket.IO rooms for trips, bookings, fleet, driver queue and WebRTC signalling | `emergency_routes.py`, `telemedicine_routes.py` |
| Web | React 18, Vite 6, Tailwind 3, react-router 7, **Leaflet / react-leaflet 4**, socket.io-client, qrcode.react | `web/src/main.jsx` → `App.jsx` |
| Web API client | `web/src/services/api.js`; base `VITE_API_BASE_URL` (default `/api`, proxied by Vite to `127.0.0.1:5000`) | — |
| Android | Kotlin + Jetpack Compose, osmdroid (no Google key), OkHttp, Fused Location; API URL set via `SMARTCARE_API_URL` | `android/app/...` (not audited in depth; outside the Vercel/Render scope) |
| Firebase | Firestore, RTDB and Storage rules (2,300+ lines). **Not used at runtime:** `FIREBASE_MODE=simulated` | `firebase/` |
| Docs | 14 Markdown files in `docs/`. Several are **stale** (they say the web app uses the Google Maps JS API and Android uses maps-compose; neither is true) | `docs/` |

### 1.2 Roles that exist today

`patient`, `doctor`, `hospital_admin`, `hospital_staff` and `super_admin` (`backend/app/middleware/auth_middleware.py:13-19`).

- **Ambulance driver** is not a role. It is a *sub-role* of `hospital_staff` (`staff_subrole="ambulance_driver"`) and has its own UI component.
- **Diagnostic admin and pharmacy admin do not exist.**

### 1.3 Which store holds what (the central problem)

| Entity | JSON store (`dev_firestore.json`) | SQL | Who reads which |
|---|---|---|---|
| Users | ✔ (written at register and login) | ✔ `users` | Login reads SQL **then overwrites JSON**. `require_auth` reads JSON first. |
| Hospitals | ✔ 3 legacy (`hosp-1..3`) | ✔ 6 (`hfr-hosp-1..6`) plus imports | Discovery, profile and booking read SQL. Patient "Hospitals & ER", legacy SOS, hospital-admin dashboard and admin overview read JSON. |
| Doctors | ✔ `doctor_profiles` (1) | ✔ `doctors` (7) | Patient doctor search reads JSON. Hospital profile reads SQL. Doctor registration writes **JSON only**. |
| Ambulances | ✔ 4 (`amb-1..4`) | ✔ `ambulances` | Fleet view merges both. Bookings use SQL only. Legacy SOS uses JSON only. |
| Appointments / slots | ✔ (source of truth) | Mirror (`hospital_id` always `NULL`) | All reads come from JSON. |
| Payments | ✔ (source of truth) | Mirror written on verify only | JSON |
| Medical records, consents, report analyses, prescriptions, consultations, profiles, family, medicines, benefits, wallet, labs, pharmacies, blood donors, insurance, notifications, emergency requests/trips, tracking history, **audit logs** | ✔ **only** | ✘ | JSON |
| Ambulance bookings, booking events, tracking sessions, location updates, HFR registry, imports, verification history | ✘ | ✔ only | SQL |

Even with `FIREBASE_MODE=live`, data still goes to the local JSON file. `live_firestore` is created but **never used** (`firebase_service.py:202`), and only token verification switches to Firebase.

---

## 2. What works today

These were confirmed by passing tests, a successful build or a direct code trace:

- **Login, registration and logout** for patient, doctor, hospital admin and staff. Passwords are hashed with PBKDF2-SHA256 and sessions use HS256 JWTs. Super-admin self-registration is blocked.
- **Hospital discovery** (`/hospitals`): SQL registry plus live OpenStreetMap Overpass facilities; filters for state, district, specialty and emergency; a Leaflet map; OSRM routing. Simulated records carry a `SIMULATED` label.
- **Hospital profile page:** SQL detail (departments, treatments, facilities, emergency capacity) and in-person booking.
- **Doctor appointment booking:** slot reservation with a 10-minute hold, double-booking prevention, cancel and reschedule (with the authorization defects listed in §9).
- **Legacy "Prototype SOS Simulator":** assigns a demo ambulance, simulates GPS movement, shows a live map over Socket.IO, and provides a shareable `/track/:tripId` link that hides the patient's location. Clearly labelled "DEMO / SIMULATED", with a reminder to call 112.
- **Health Vault upload and download:** files are Fernet-encrypted on local disk, PDF text is extracted with pypdf, and the 15 MB limit is enforced.
- **AI assistant:** keyword triage with emergency red-flag escalation and disclaimers in 7 languages. Gemini is called only when configured.
- **Report analyzer:** pulls 8 lab markers from text and flags each one HIGH, LOW or NORMAL.
- **ABHA linking** (simulated OTP sandbox), **benefits list, claim, wallet and redeem.**
- **Emergency QR:** a token is generated and shown as a QR code; scanning it requires a clinician or staff login.
- **Medicine reminders, family profiles, in-app notifications.**
- **Super Admin:** overview, hospital and doctor verification, provider verification, nationwide CSV/JSON import with duplicate detection and provenance, source aggregation console, HFR connection test and sync logs.
- **Maps:** Leaflet with OSM tiles and attribution. The browser GPS hook (`useUserLocation`) handles permission errors honestly. OSM services send a User-Agent, Nominatim is throttled to 1 request per second, and responses are cached. **The web app has no Google Maps dependency.**
- **Ambulance booking state machine** (SQL): row-level atomic accept, event history, cancel and reject, live driver-GPS updates over Socket.IO. The code is good; the data needed to use it is missing (§3).

---

## 3. Broken features (with root cause)

| # | Symptom | Root cause | Location |
|---|---|---|---|
| B1 | **"Book Ambulance" always shows no hospitals and no ambulances.** Booking is impossible. | The options and create endpoints accept only `is_mock_data=False AND is_verified=True` hospitals, and units with real `browser_gps` from the last 10 minutes. Every seeded hospital and unit is mock. There is no clearly labelled DEMO path. | `emergency_routes.py:703-769`, `:813-821` |
| B2 | **The ambulance driver can never accept a booking.** | `accept` requires a non-mock, verified unit with recent real GPS. The seeded driver `drv-1` is linked only to mock units. | `emergency_routes.py:901-921` |
| B3 | **The ambulance registry is empty in the DB you actually run** (`backend/storage/smartcare_hfr.db`: 0 ambulances, 0 providers, 0 drivers, 0 hospital locations, 0 services). | `seed_hfr_database()` returns early once `hfr-hosp-1` exists (`session.py:117`). Seed sections added later never ran on databases created before them. | `backend/app/db/session.py:117` |
| B4 | **A verified doctor reverts to "pending" on next login.** | `PATCH /doctors/<id>/verify` updates only the JSON store. Login then copies the SQL user row (still `pending_verification`) over the JSON copy. | `hospital_routes.py:208-218`, `auth_routes.py:283-285` |
| B5 | **The patient dashboard goes completely blank if any one of 12 API calls fails.** | `loadDashboard` uses `Promise.all`, and only the notifications call has a `.catch`. | `web/src/dashboards/PatientDashboard.jsx:131-172` |
| B6 | **Vault download saves an error message as the "file".** | Raw `fetch` with no `res.ok` check. | `PatientDashboard.jsx:423-434` |
| B7 | **Doctor dashboard fails silently.** | `.catch(() => {})` on load, and `issueRx` has no try/catch. | `RoleDashboards.jsx:36-64` |
| B8 | **The hospital-admin dashboard shows two different hospitals.** | `/admin/hospital-dashboard` reads JSON `hosp-1`; `/hfr/my-hospital` reads SQL `hfr-hosp-1`. Edits made through one do not appear in the other. | `admin_routes.py:479-490`, `hfr_routes.py:655` |
| B9 | **Super-admin analytics undercount.** | They count JSON hospitals (3), not the SQL registry (6 plus imports). Ambulance bookings are not counted at all. | `admin_routes.py:65-92` |
| B10 | **Production server command is broken.** | The Procfile uses `gunicorn --worker-class eventlet`, but neither `gunicorn` nor `eventlet` is in `requirements.txt`. The app also hard-codes `async_mode="threading"`, which conflicts with eventlet. | `backend/Procfile`, `app/__init__.py:28` |
| B11 | **Two different databases depending on where you start the server.** | The SQLite and JSON paths are relative to the current directory. `storage/` (project root) and `backend/storage/` have already diverged. | `config/settings.py:78,83-84` |
| B12 | **All database errors appear as "temporarily unavailable" (HTTP 503).** | A global `SQLAlchemyError` handler maps even `IntegrityError` and programming bugs to an outage message. The generic 500 handler always says "authentication server error". | `app/__init__.py:38-44` |
| B13 | **Deep links return 404 after a refresh on Vercel.** | There is no `vercel.json` SPA rewrite. | `web/` |

---

## 4. Incomplete features (compared with the required list)

| Required feature | Backend | Web UI | State | Notes |
|---|---|---|---|---|
| Patient dashboard | ✔ | ✔ (10 tabs) | Working, fragile | B5 |
| Doctor dashboard | Partial | Minimal | **Incomplete** | Queue and prescriptions only. No schedule management, no view of shared records, no consultation join. |
| Hospital admin dashboard | ✔ | ✔ | Split data | B8 |
| Ambulance driver dashboard | ✔ | ✔ | **Unusable with demo data** | B2, B3 |
| Diagnostic admin dashboard | ✘ | ✘ | **Missing** | No role, no lab-owner model, no test catalogue management |
| Pharmacy admin dashboard | ✘ | ✘ | **Missing** | No role, inventory, catalogue or order handling |
| Super Admin dashboard | ✔ | ✔ | Working | B9 |
| Hospital discovery | ✔ | ✔ | Working | |
| Doctor discovery | Split | Patient tab only (JSON, 1 doctor) | **Incomplete** | SQL doctors (7) are visible only on hospital profiles |
| Appointment booking | ✔ | ✔ | Working, with security gaps | Payment amount is set by the client and a payment can be reused (§9) |
| Ambulance booking | ✔ | ✔ | **Broken** | B1 |
| Ambulance tracking | ✔ legacy + bookings | ✔ | Legacy works (simulated); booking tracking needs real GPS | Two parallel systems with different status vocabularies |
| Diagnostic centre management | List and book endpoints | ✘ | **Backend-only stub** | 1 seeded lab, 1 test |
| Pharmacy and medicine ordering | List and enquiry | ✘ | **Backend-only stub** | No ordering, cart, prescription check or fulfilment |
| Medical records | Upload, download, share, revoke, delete | Upload and download only | **Partial** | Share and consent have no UI; doctors cannot list records shared with them; files live on local disk |
| AI healthcare assistant | ✔ | ✔ | Demo (keyword) by default | Gemini optional; status label claims LIVE when only a key is present |
| AI medical report analyzer | ✔ | ✔ (text box only) | Working, basic | Image OCR needs the Tesseract binary (not on Render) |
| Online consultation | Create, join and end endpoints plus signalling sockets | ✘ | **Incomplete** | No video UI; signalling sockets are unauthenticated; no TURN server |
| ABHA / ABDM architecture | Simulated ABHA OTP; HFR client in mock or sandbox mode | ✔ | Demo | Live mode never exercised |
| Blood donor discovery | Search and request endpoints | ✘ | **Backend-only** | No donor self-registration; 1 seeded donor |
| Insurance | Stub (stores the text typed in, returns canned advice) | ✘ | **Backend-only stub** | |
| Benefits wallet | ✔ | ✔ | Working | |
| QR emergency ID | ✔ | QR shown | Partial | No responder scan page in the UI |
| Notifications | In-app only | ✔ | Partial | No email, SMS or push; FCM is declared but unused |
| Admin analytics | Basic counts | ✔ | Partial | B9 |
| Ambulance lifecycle (REQUESTED…CANCELLED) | Two vocabularies | — | **Mismatch** | Bookings: `requested→accepted→on_the_way→arrived→patient_picked_up→reached_hospital→completed`. Missing: SEARCHING, ASSIGNED, DRIVER_ACCEPTED. The legacy flow uses `en_route_to_*`. |
| ~1,000 simulated hospitals × 50 staff | ✘ | ✘ | **Missing** | Import exists, but there is no labelled demo generator |
| CSV/**Excel** import | CSV and JSON only | ✔ | Partial | No `.xlsx` support (no openpyxl) |
| Persistent object storage | ✘ | — | **Missing** | Local disk only |

---

## 5. Frontend ↔ backend connection problems

1. **Route paths match.** Every `apiFetch` path in `web/src` resolves to a registered Flask route.
2. **Data-source mismatches** (same screen type, different store): doctor search (JSON) vs hospital profile doctors (SQL); patient "Hospitals & ER" tab (`/hospitals/nearby`, JSON, 3 hospitals) vs discovery page (SQL plus OSM); hospital-admin dashboard (B8).
3. **Production wiring is missing:**
   - No `vercel.json`.
   - `VITE_API_BASE_URL` and `VITE_SOCKET_URL` must point at the Render URL.
   - `CORS_ORIGINS` defaults to localhost only.
   - Socket.IO uses `cors_allowed_origins="*"` while REST uses the allow-list, which is inconsistent.
4. **Role guard:** `Protected` in `App.jsx` checks only that someone is logged in. A patient can open `/dashboard/admin`; the backend refuses the data, so the page renders broken or empty. There is also no 404 route.
5. **Error handling:** some failures are swallowed (B5, B6, B7). The backend handlers in B12 make real bugs look like outages.
6. **Bundle size:** a single 712 kB chunk. Lazy-loading the dashboards would help the first load on a free host.

---

## 6. Database problems

| # | Problem | Impact |
|---|---|---|
| D1 | Two stores (§1.3), with JSON as the source of truth for most clinical data | **Data loss on Render**, inconsistent reads, duplicate IDs |
| D2 | The JSON store rewrites the entire file under a global lock on every write. `audit_logs` and `tracking_history` grow without limit (one row per simulated GPS step). | Slows down as data grows; risk of corruption on crash (mitigated by atomic rename) |
| D3 | Paths are relative to the working directory, so `storage/` and `backend/storage/` have diverged | Confusion about which data is "real" |
| D4 | The early-return seeder skips newer seed sections (B3) | Empty ambulance tables in the active DB |
| D5 | Schema evolution uses `create_all` plus an ad-hoc `ALTER TABLE ADD COLUMN` that drops NOT NULL, defaults, CHECK constraints, foreign keys and indexes. The 8 files in `backend/migrations/*.sql` are **never applied**. `alembic` is listed but not configured. | Schema drift between SQLite and Postgres; existing rows get NULLs in columns the code expects to be non-null |
| D6 | `AppointmentRecord.hospital_id` is always `None`; SQL mirrors are written only on some paths | SQL analytics are unreliable |
| D7 | `hospital_staff` exists as both a SQL table and a JSON collection with different shapes | Ambiguous |
| D8 | No SQLite → Postgres data migration tooling | Moving to Neon needs a dedicated, verified script |

**Existing data that must be preserved** (found in `backend/storage/`):
- **8 users.** 5 are demo accounts and **3 are not**; at least 2 appear to be real personal email addresses.
- 4 patient profiles, 1 appointment, 1 payment, 10 audit log entries, and the empty `vault/` folder.

The `storage/` folder at the project root is an older copy (5 demo users). Neither file will be overwritten; any migration will be read-only on the source plus a verified import.

---

## 7. Authentication and role problems

1. **Split user store.** `require_auth` trusts the JSON copy, but login overwrites it from SQL. Any change written to only one store is lost or inconsistent (B4).
2. **Hard-coded fallback secrets.** If `SECRET_KEY` or `JWT_SECRET_KEY` are unset, the app runs with publicly known default secrets (`settings.py:11-12`), and **anyone could forge an admin token**. The app must refuse to start in production without real secrets.
3. **Record encryption key is derived from `SECRET_KEY`.** Rotating the secret makes every stored medical file unreadable.
4. **OTP endpoint returns the OTP in the response** (`/api/auth/verify`), whatever the mode. OTP is also not tied to registration, so emails and phone numbers are never verified.
5. **No rate limiting** on login, registration or OTP, so brute-forcing passwords is possible.
6. **Tokens:** 24-hour JWTs in `localStorage`, with no refresh token, no revocation, and a logout that does not invalidate the token. Acceptable for a prototype; should be documented.
7. **No password reset flow.**
8. **Missing roles:** `diagnostic_admin` and `pharmacy_admin`. The ambulance driver is a sub-role, which complicates RBAC checks.
9. **Doctor verification is not scoped:** any verified hospital admin can verify any doctor in the country.
10. **No frontend role guard** (§5.4).

---

## 8. Missing or misreported integrations

The required vocabulary is **LIVE / DEMO / NOT_CONFIGURED / ERROR**. The current `/api/system/integrations` uses `LIVE INTEGRATION` and `SIMULATED DEMONSTRATION DATA`, decides LIVE from configuration flags alone (never from a real check), and leaves several services out.

| Integration | Current implementation | Currently reported | Actual status (default `.env`) | Gap |
|---|---|---|---|---|
| AI chat | Keyword router; Gemini when `AI_PROVIDER=gemini` and a key is set | SIMULATED or LIVE | DEMO | LIVE is claimed from key presence alone; failures silently fall back to the demo reply |
| OCR | pypdf (PDF text), pytesseract (images) | not reported | PDF: LIVE (local); images: NOT_CONFIGURED without Tesseract | Not reported |
| Map tiles | OSM public tiles; dark theme uses `basemap.queeniemella.cc` | not reported | LIVE | Tile URL is hard-coded; the dark-tile host is an unverified third party (review its terms); heavy public use must respect the OSMF tile policy |
| Routing / ETA | Public OSRM demo server; otherwise a synthetic curved "corridor" | LIVE when the flag is on | Unknown until called | The fallback draws a fake road-like curve (booking maps correctly hide it; discovery and the legacy SOS do not); the public OSRM server is not meant for production load |
| Geocoding | Nominatim (throttled), then city centroids | inside OSM | LIVE | Public map endpoints have no auth or rate limit, so the backend can be used as an open proxy |
| GPS | Browser geolocation; simulated for the demo | Labelled on the map | Mixed | Booking flow labels "REAL DRIVER BROWSER GPS"; demo flow "DEMO / SIMULATED". Needs a uniform **DEMO GPS** label. |
| Payments | Razorpay; test mode accepts the literal signature `test_verified_sig` | SIMULATED | DEMO | The client chooses the amount; one payment can be reused for many bookings; a live-mode order failure silently falls back to a fake order |
| ABHA / ABDM | Simulated OTP | SIMULATED | DEMO | — |
| HFR | Mock or sandbox client with rate limiting | Reported | DEMO | — |
| Video | WebRTC signalling only | not reported | **NOT_CONFIGURED** | No UI, no auth on signalling, no TURN server |
| Notifications | In-app collection | not reported | DEMO | No email, SMS or push |
| Firebase | Live mode verifies tokens only | Says "Connected to Firebase project" | **Misreported** | Data never goes to Firestore |
| Object storage | Local disk | not reported | **NOT_CONFIGURED** | Required for Render |
| Data.gov.in / NHA / NABH | Mock aggregation | Shown in the aggregation console | DEMO | — |
| Google Maps | `google_maps_service.py` (dead code, imported nowhere); optional Google Places source in aggregation | — | Optional | Safe to remove or keep as an optional module |

---

## 9. Security concerns

Severity: **Critical** = exploitable now or exposes patient data. **High** = significant. **Medium** = should fix before going public.

| Sev | Issue | Location |
|---|---|---|
| Critical | **Unauthenticated socket room `fleet:dispatch`** receives `new_emergency_dispatch` (patient name, pickup GPS, notes) and every ambulance location update. Anyone can join. | `emergency_routes.py:1536`, `:2075-2078` |
| Critical | Fallback JWT and app secrets are hard-coded (token forgery) | `config/settings.py:11-12` |
| Critical | `GET /api/emergency/requests` and `GET /api/emergency/trip/<id>`: **every non-patient role sees every emergency** (patient names, coordinates, notes) | `emergency_routes.py:1549-1596` |
| High | Appointment **cancel** is allowed for any non-patient role on any appointment; **reschedule** has no ownership check at all | `appointment_routes.py:289-355` |
| High | `GET /api/appointments`, `/api/prescriptions` and `/api/labs/bookings`: admins and staff of any hospital see **all** records | `appointment_routes.py:284`, `telemedicine_routes.py:107`, `ecosystem_routes.py:91` |
| High | Prescriptions can be written for any `patient_user_id` with no care relationship | `telemedicine_routes.py:76-96` |
| High | Any logged-in user can refund any payment | `payment_routes.py:130-139` |
| High | Payment amount comes from the client; a paid `payment_id` is not tied to an appointment and can be reused | `payment_routes.py:22`, `appointment_routes.py:166-171` |
| High | Any staff member can change any trip's status, control simulations, or toggle any ambulance's availability; any staff member can register units with arbitrary `driver_id` / `hospital_id` | `emergency_routes.py:1654-1729`, `:1892-2026` |
| High | WebRTC `webrtc_join` / `webrtc_signal` sockets have no authentication | `telemedicine_routes.py:112-124` |
| High | Seed data attributes invented phone numbers, prices and doctors to **real hospitals**, with look-alike `gov.in` emails, on a public site | `db/session.py:133-376`, `services/seed_service.py:211-281` |
| Medium | No rate limiting anywhere (auth, OTP, map proxy endpoints) | — |
| Medium | `/api/auth/verify` returns the OTP in plaintext | `auth_routes.py:360-370` |
| Medium | Uploads are fully read into memory before the size check; no `MAX_CONTENT_LENGTH`; the type check is by file extension only; the filename is echoed into `Content-Disposition` unsanitised | `records_routes.py:63-129` |
| Medium | Medical files stored on local disk with a key derived from `SECRET_KEY` | `records_routes.py:78-83`, `utils/security.py:40-42` |
| Medium | `run.py` always runs with `debug=True` (Werkzeug debugger allows remote code execution if exposed) | `backend/run.py:8` |
| Medium | Audit logs live in the JSON store (lost on Render, unbounded size) | `auth_middleware.py:22-43` |
| Medium | No security headers (CSP, X-Frame-Options and so on); JWT kept in `localStorage` | — |
| Low | Drivers see the pickup addresses of *all* waiting bookings nationwide | `emergency_routes.py:869-876` |

**What is already done well:** PBKDF2 password hashing; super-admin self-registration blocked; ownership checks on records, family profiles, notifications and medicine reminders; patient GPS hidden on public tracking links; atomic double-acceptance protection for bookings; honest "call 112" disclaimers.

---

## 10. Recommended repair roadmap

### 10.1 Decisions needed from you before Stage 2

1. **Persistence (recommended: consolidate on SQLAlchemy).**
   - Migrate every JSON-store collection into SQL tables: SQLite locally, Neon Postgres in production.
   - Write a **one-time, read-only-source import** from `backend/storage/dev_firestore.json`, so your existing 8 users, profiles, appointment and payment are preserved.
   - Introduce Alembic so schema changes are versioned.
   - The alternative of keeping the JSON store cannot work on Render. Real Firestore would add a second cloud database next to Neon.
2. **Rename seeded real institutions to clearly fictional names**, using `example.org` emails and non-dialable demo numbers (recommended; required for a public site).
3. **Backups.** Install Git for Windows so every stage becomes a commit (recommended). Until then, I will make a dated ZIP snapshot of the whole project before Stage 2.
4. **Android:** keep it frozen (it only needs its API URL changed) or include it in the repair? The deployment plan covers web only.

### 10.2 Repair sequence (maps to your Stages 2–10)

| Stage | Work | Main files |
|---|---|---|
| **2 — Critical fixes** | Make a snapshot. Make storage paths absolute (anchored to `backend/`). Fail fast in production on missing secrets. Fix the Procfile (`gunicorn -w 1 --threads N` with simple-websocket) and requirements. Fix the error handlers. Make the seeder backfill each section independently (fixes B3 without touching existing rows). Make `run.py` debug mode env-controlled. **Start the persistence consolidation** (new SQL models plus an import script; JSON store kept read-only as a fallback until verified). | `config/settings.py`, `app/__init__.py`, `run.py`, `Procfile`, `requirements.txt`, `db/session.py`, `db/models.py`, `services/firebase_service.py`, new `scripts/migrate_json_store.py`, Alembic setup |
| **3 — Auth and RBAC** | Single user source of truth; fix doctor verification (B4); add `diagnostic_admin`, `pharmacy_admin` and `ambulance_driver` roles (with a migration for the existing staff driver); scoped ownership checks for every High item in §9; authenticated sockets; rate limiting; OTP not returned when not in demo mode; frontend role-aware route guard and 404. | `auth_middleware.py`, `auth_routes.py`, `appointment_routes.py`, `telemedicine_routes.py`, `payment_routes.py`, `emergency_routes.py` (sockets), `web/src/App.jsx`, `AuthContext.jsx` |
| **4 — Dashboards and navigation** | Resilient loading (`Promise.allSettled` with per-panel errors); fix B6, B7, B8, B9; lazy-load dashboards. | `PatientDashboard.jsx`, `RoleDashboards.jsx`, `admin_routes.py` |
| **5 — Hospitals and doctors** | One hospital and one doctor model (SQL); doctor discovery across all verified and demo doctors; `GENUINE_VERIFIED / GENUINE_UNVERIFIED / DEMO` labels; fictional demo names; Excel import; generator for ~1,000 DEMO hospitals × 50 DEMO staff (clearly labelled, idempotent, removable). | `hospital_routes.py`, `hfr_routes.py`, `nationwide_import_service.py`, `seed_service.py`, new `scripts/generate_demo_registry.py` |
| **6 — Ambulance and maps** | Unified lifecycle (REQUESTED…CANCELLED); labelled DEMO booking path (demo hospitals, units and drivers, **DEMO GPS**) alongside the strict genuine path; retire or merge the legacy trip system; driver assignment by proximity and availability; configurable tile URL and OSRM URL; the fallback route becomes a labelled straight-line estimate; auth and rate limits on map proxy endpoints. | `emergency_routes.py`, `maps_routes.py`, `osm_service.py`, `AmbulanceBookingPanel.jsx`, `AmbulanceDriverDashboard.jsx`, `mapTiles.js` |
| **7 — Diagnostics and pharmacy** | Lab, test and booking models with a diagnostic admin dashboard; pharmacy, catalogue, inventory and order models with a pharmacy admin dashboard; patient UI for both (ordering labelled DEMO, with prescription-required checks). | new routes, models and dashboards |
| **8 — Records and AI** | Storage abstraction: local disk for development, S3-compatible store for production (Cloudflare R2, Backblaze B2 or Supabase Storage; check current free-tier terms). Separate encryption key. Share and consent UI plus a doctor "shared with me" view. Real integration status (LIVE / DEMO / NOT_CONFIGURED / ERROR from actual checks). Analyzer file upload. | `records_routes.py`, new `services/storage_service.py`, `ai_routes.py`, `system_routes.py` |
| **9 — Remaining features** | Video consultation UI (WebRTC with authenticated signalling); blood donor registration and UI; insurance UI; QR responder page; notification centre. | `telemedicine_routes.py`, `ecosystem_routes.py`, new web pages |
| **10 — Admin, testing, security, deployment** | Analytics from SQL; audit log in SQL; tests for every fixed defect; security headers; `vercel.json`; `render.yaml`; Neon setup guide; `/api/health` with DB and storage checks; update stale docs. | `admin_routes.py`, `tests/`, `web/vercel.json`, `render.yaml`, `docs/` |

### 10.3 Files that need correction (prioritised)

- **Backend core:** `backend/app/config/settings.py`, `backend/app/__init__.py`, `backend/run.py`, `backend/Procfile`, `backend/requirements.txt`, `backend/app/db/session.py`, `backend/app/db/models.py`, `backend/app/services/firebase_service.py`
- **Auth / RBAC:** `backend/app/middleware/auth_middleware.py`, `backend/app/routes/auth_routes.py`, `backend/app/models/schemas.py`
- **Authorization fixes:** `backend/app/routes/appointment_routes.py`, `payment_routes.py`, `telemedicine_routes.py`, `ecosystem_routes.py`, `hospital_routes.py`, `admin_routes.py`
- **Ambulance:** `backend/app/routes/emergency_routes.py`, `maps_routes.py`, `backend/app/services/osm_service.py`
- **Seeds:** `backend/app/services/seed_service.py`, `backend/app/db/session.py` (seed section)
- **Records / AI / status:** `backend/app/routes/records_routes.py`, `ai_routes.py`, `system_routes.py`
- **Web:** `web/src/App.jsx`, `web/src/context/AuthContext.jsx`, `web/src/dashboards/PatientDashboard.jsx`, `web/src/dashboards/RoleDashboards.jsx`, `web/src/components/AmbulanceBookingPanel.jsx`, `AmbulanceDriverDashboard.jsx`, `mapTiles.js`, plus new `web/vercel.json`
- **Docs:** `README.md`, `docs/master_deployment_and_testing.md`, `docs/architecture.md`, `docs/google_maps_integration.md` (stale)

### 10.4 Deployment compatibility (current state)

| Target | Ready? | Blockers |
|---|---|---|
| Vercel (web) | Mostly | `vercel.json` rewrite; `VITE_API_BASE_URL` and `VITE_SOCKET_URL` |
| Render (backend) | **No** | B10 start command; JSON store, SQLite and vault on an ephemeral disk; Python version not pinned (3.14 locally); Tesseract absent; secrets fail-open |
| Neon (Postgres) | Partially | SQL models work on Postgres via `DATABASE_URL`, but most data is not in SQL yet; no Alembic; no data migration script |
| GitHub | **No** | Git not installed; `.gitignore` is present and already excludes `.env`, `backend/storage/` and `node_modules`; the root `storage/` folder is **not** excluded |
