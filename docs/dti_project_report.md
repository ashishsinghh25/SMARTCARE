# SMARTCARE – DTI Engineering Project Report

## 1. Project Introduction
**SMARTCARE** (*"One Platform. Complete Healthcare. Smarter Decisions."*) is a full-stack AI-powered healthcare ecosystem built for **Android (Kotlin + Jetpack Compose)** and **Web (React.js + Tailwind CSS)**, unified by a **Python Flask + Flask-SocketIO** backend and **one SQL database** (SQLite for development, PostgreSQL online).

## 2. Problem Statement & Proposed Solution
Healthcare journeys are fragmented across hospital directories, disconnected doctor booking portals, unindexed lab reports, uncoordinated ambulance dispatch, and opaque benefits. SMARTCARE unifies patient care, verified provider management, emergency coordination, multilingual AI guidance, and consent-based ABHA workflows into one role-secured system.

## 3. System & Database Architecture
- **Frontend**: React.js (Web) and Kotlin Jetpack Compose (Android), sharing identical REST (`/api/*`) and Socket.IO endpoints, plus Light & Dark themes.
- **Backend**: Modular Flask Blueprints (`auth`, `patients`, `hospitals`, `records`, `ai`, `benefits`, `appointments`, `payments`, `telemedicine`, `emergency`, `ecosystem`, `admin`, `system`) with JWT sign-in and role checks on every request.
- **Database**: one SQL database with 40 tables (SQLAlchemy, versioned with Alembic). Live ambulance positions are stored there and sent to the right people over Socket.IO. Health records are stored as encrypted files. The first version used a Firebase-style store next to SQL; both were merged without losing records.

## 4. Implementation Methodology & Data Honesty
Built in ten stages (audit, foundation, security, dashboards, hospitals, ambulance, labs and pharmacy, records and AI, remaining features, testing and deployment) with strict separation between `LIVE INTEGRATION`, `VERIFIED PROVIDER DATA`, `USER-ENTERED DATA`, `SIMULATED DEMONSTRATION DATA` (visibly tagged `DEMO / SIMULATED`, `TEST MODE`, `DEMONSTRATION OFFER`), and `UNAVAILABLE / NOT CONNECTED`.

## 5. Testing & Results
396 automated backend tests (`pytest`) verify registration guards, double-booking prevention, Razorpay signature checks, encrypted vault access revocation, AI emergency red-flag escalation, ABHA consent workflows, SOS ambulance dispatch, and the live demonstration with 20 simulated ambulances that a patient can book and follow on real roads. Complete user journeys were also tested in a real browser on phone, tablet and laptop sizes. The results are in `SMARTCARE_FINAL_REPORT.md`.

## 6. Limitations & Future Scope
- **Limitations**: External paid APIs (ABDM, Google Gemini, live Razorpay, e-mail and SMS) are not connected; the app shows DEMO or NOT_CONFIGURED for them. Video calls need a relay server on some networks. The app is a prototype, not certified healthcare software and not an emergency service.
- **Future Scope**: Direct hospital HMS HL7/FHIR HL7v2 integration, wearable vitals streaming, and multilingual speech models fine-tuned on regional medical terminology.

## 7. Conclusion
SMARTCARE demonstrates how modular full-stack engineering, cloud security rules, and responsible AI guardrails can make healthcare discovery, records, and emergency response more accessible and transparent.
