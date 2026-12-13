# SMARTCARE – DTI Presentation (PPT) & Live Demonstration Script

## Part A: 12-Slide PPT Presentation Structure
1. **Title Slide**: SMARTCARE – *One Platform. Complete Healthcare. Smarter Decisions.* (B.E. CSE DTI Project)
2. **Problem Statement**: Fragmented hospitals, unread lab reports, slow emergency coordination, disconnected records.
3. **Objectives**: Unified 7-role platform, verified discovery, AI/OCR assistance, ABHA Benefits Hub, Dark/Light UX.
4. **System Architecture**: Android (Kotlin/Compose) + Web (React/Tailwind) -> Flask + Socket.IO -> one SQL database (SQLite / PostgreSQL) + encrypted files + OpenStreetMap.
5. **Role-Based Registration & Security**: Patient, Doctor, Hospital, Driver, Lab, Pharmacy, Super Admin. The server checks role and ownership on every request.
6. **Smart Hospital Discovery & Capability Matrix**: Treatment offered vs. Equipment vs. Specialist vs. Capacity.
7. **AI Health Assistant & OCR Report Analyzer**: Multilingual (7+ Indian languages), red-flag SOS escalation, reference-range flagging.
8. **ABHA & Benefits Hub**: Consent-based ABDM linking (never image-only verification), Benefits Wallet & QR codes.
9. **Appointments, Razorpay & WebRTC Telemedicine**: Atomic slot reservation + backend HMAC payment verification.
10. **Emergency SOS & Ambulance Tracking**: Road-ETA dispatch + `DEMO / SIMULATED` vs `REAL ANDROID GPS`.
11. **Data Honesty & Integration Dashboard**: 5-tier classification preventing fabricated live metrics.
12. **Testing, Limitations & Future Scope**: 294 automated tests, honest service status (LIVE / DEMO / NOT CONFIGURED), and next steps.

---

## Part B: Live Demonstration Script (Step-by-Step)
1. **Show Light & Dark Theme Toggle** across Login, Registration, and Dashboards.
2. **Show 3-Card Registration Screen** (*Patient*, *Doctor*, *Hospital*) + Staff Invite flow; explain why Doctors/Hospitals start as `PENDING VERIFICATION`.
3. **Log in as Sample Patient** (`demo.patient@example.org` / `SmartCare@2026`):
   - Inspect **Hospitals & Cost** (point out `VERIFIED` and `UNAVAILABLE / NOT CONNECTED` live capacity honesty).
   - Run **AI & Report OCR** with sample Hemoglobin/HbA1c values (`LOW`/`HIGH` flags + disclaimer) and trigger a chest-pain emergency red-flag alert.
   - Link **ABHA (practice version, marked DEMO)** and claim an offer into the **Benefits Wallet**.
   - Book a doctor appointment using **TEST MODE** Razorpay verification and observe double-booking protection.
   - Trigger **Emergency SOS** -> show assigned `DEMO / SIMULATED` ambulance + matched hospital.
4. **Log in as Ambulance Driver (`demo.driver@example.org`)** -> send a GPS ping (labelled `DEMO GPS`) -> complete the trip.
5. **Log in as Super Admin** with the private account you created using `backend\scripts\create_super_admin.py` (there is no public Super Admin login) -> verify pending providers and inspect the security `audit_logs`.

All demo accounts use the password `SmartCare@2026` and contain fictional data only: `demo.doctor@`, `demo.hospital@`, `demo.lab@` and `demo.pharmacy@example.org`.

## Part C: Low-Cost Physical Demonstration Concept (Optional for Faculty Review)
- Display an **ESP32 / smartphone GPS beacon** or **printed Emergency Health QR ID card** alongside the Android & Web dashboards: scanning the printed QR ID card opens the authorized minimized emergency snapshot (`name`, `blood_group`, `allergies`, `emergency_contacts`) without exposing full medical records. Clearly label physical demo props as educational prototypes.
