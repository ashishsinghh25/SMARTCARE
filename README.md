# SMARTCARE
### *One Platform. Complete Healthcare. Smarter Decisions.*

SMARTCARE is a full-stack AI-powered healthcare ecosystem built for **Android (Kotlin + Jetpack Compose + Material 3)** and **Web (React.js + Tailwind CSS)**, powered by a **Python Flask + Flask-SocketIO** backend with one SQL database (SQLite on your computer, PostgreSQL online). Firebase is optional and switched off by default. It is a student project for demonstration, not a certified medical system.

## Folder Structure
- `android/` — Native Kotlin + Jetpack Compose Android app (Material 3 Light & Dark themes, Fused Location Provider foreground GPS service, 3-card registration, SOS & Patient dashboard)
- `web/` — React.js + Vite + Tailwind CSS responsive web application (Light & Dark themes, dashboards for seven roles, all healthcare modules)
- `backend/` — Python Flask REST API + Flask-SocketIO real-time server (`routes/`, `services/`, `models/`, `middleware/`, `utils/`, `config/`, `tests/`)
- `firebase/` — Cloud Firestore security rules (`firestore.rules`), composite indexes (`firestore.indexes.json`), Storage rules (`storage.rules`), and Realtime Database rules (`database.rules.json`)
- `docs/` — Architecture, Database Design, API Reference, Testing Guide, [User Manual](docs/user_manual.md), DTI Project Report & PPT/Demo Script

## Quick Start (Windows PowerShell)
1. **Backend** (`http://localhost:5000`):
   ```powershell
   cd "D:\DTI PROJECT\backend"
   python -m pip install -r requirements.txt
   python -m pytest -q          # run the tests
   python run.py                # start the API (Ctrl+C to stop)
   ```
   Data is stored in `backend/storage/smartcare_hfr.db` (SQLite) no matter which folder you start from. The schema is upgraded automatically with Alembic. See [docs/database_migrations.md](docs/database_migrations.md).
2. **Web** (`http://localhost:5173`):
   ```powershell
   cd "D:\DTI PROJECT\web"
   npm install
   npm run dev
   ```
3. **Android**: Open `android/` in Android Studio and Run on Emulator (`10.0.2.2:5000`).

**Put it online for free** (GitHub, Neon, Render, Vercel): follow [docs/deployment_guide.md](docs/deployment_guide.md). Online, the server refuses to start without three strong, different keys (`SECRET_KEY`, `JWT_SECRET_KEY`, `VAULT_ENCRYPTION_KEY`) or with SQLite.

**Version control**: Git setup and safety checks are in [docs/version_control_setup.md](docs/version_control_setup.md).

## Online video visits
Video runs directly between the two browsers (WebRTC). On one computer or a simple home network it works without any setup. Many mobile and office networks also need a relay server (TURN): put its address and login into the `WEBRTC_TURN_...` lines of `.env` (see `.env.example`). Until then System Status shows `NOT_CONFIGURED`, and the room offers messages and a phone number instead. Browsers allow camera and microphone only on `localhost` or on an `https://` address.

## Demo ambulances: book one and follow it
20 simulated ambulances drive on real roads around Sapthagiri NPS University. **They are not real vehicles, and a booking sends no medical help. In an emergency in India, call 112.**
1. Start the simulation: sign in as `demo.fleet@example.org`. It normally runs already (the button says **Pause**). If not, choose **Start**.
2. Book: sign in as `demo.patient@example.org`, open **Ambulance Tracking**, choose **Book ambulance** or a pickup point, choose an ambulance, then **Confirm demo booking**.
3. Follow it: the map moves every 2 seconds and shows the route, the arrival time and every step until the hospital.

Details: [docs/user_manual.md](docs/user_manual.md), section 5. Addresses for programs: [docs/api_documentation.md](docs/api_documentation.md).

## Pictures of hospitals
The cards show the place of each hospital on the map. To show your own photo of a hospital instead, put it into `web/src/assets/hospitals/` (see the README there). Use only photos that you took or may use.

## Nationwide Hospital & Staff Registry
SMARTCARE supports provenance-backed hospital and public staff imports without generating records. Review [the sourced hospital registry guide](docs/nationwide_hospital_database.md) before importing: each record needs an authorized source URL and source-provided ID, imports remain unverified until separately reviewed, and ABDM/NMC/State Council access may require authorization. The current six sample facilities remain labelled `SIMULATED`; no genuine nationwide dataset is bundled or implied.

Imports accept CSV, Excel (.xlsx, first worksheet, first row = column names) and JSON, always with a preview (dry run), duplicate warnings and a list of rejected rows first.

Every hospital and doctor carries one of three labels: `GENUINE_VERIFIED` (verified with evidence), `GENUINE_UNVERIFIED` (real but not verified yet) or `SIMULATED_DEMO` (fictional). Simulated records are never shown as verified, carry no government IDs, and cannot be verified by anyone.

### Optional: more simulated demo hospitals
A controlled script adds fictional, clearly labelled demo hospitals and staff (names `... (DEMO 0001)`, `example.org` e-mails, non-dialable `+91-00000-...` numbers). It never runs on its own and is a dry run unless you add `--apply`:
```powershell
cd "D:\DTI PROJECT\backend"
python scripts\generate_demo_hospitals.py --hospitals 20 --staff-per-hospital 10          # dry run: only prints
python scripts\generate_demo_hospitals.py --hospitals 20 --staff-per-hospital 10 --apply  # writes
```
Running it again adds nothing new (it skips records that exist). Do not run it against the public production database unless you want demo rows there.

## Demonstration Accounts (Password: `SmartCare@2026`)
These accounts are fictional (`SIMULATED DEMONSTRATION DATA`): `example.org` e-mails and non-dialable phone numbers.
- Patient: `demo.patient@example.org`
- Doctor: `demo.doctor@example.org`
- Hospital Admin: `demo.hospital@example.org`
- Ambulance Driver: `demo.driver@example.org`
- Diagnostic Centre Admin: `demo.lab@example.org`
- Pharmacy Admin: `demo.pharmacy@example.org`
- Operator of the demo ambulances: `demo.fleet@example.org` (controls only the simulated ambulances)

Five fictional doctors can be booked as the patient: Dr. Vikram Rao (cardiology, also online visits), Dr. Priya Sharma (cardiology), Dr. Rohan Mehta (neurology), Dr. Aishwarya Nair (dermatology) and Dr. Vivek Reddy (general medicine). They are marked SIMULATED DEMO, and their portraits are drawings.

There is **no public Super Admin account**. Create your own private one (the password is typed hidden and never stored in a file):
```powershell
cd "D:\DTI PROJECT\backend"
python scripts\create_super_admin.py --email you@your-domain.example --name "Your Name"
```
Use `--reset-password` with the same e-mail to change its password later.
