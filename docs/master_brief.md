<!-- The owner's master brief for SMARTCARE (sections 1-31), kept word for word so every stage can be checked against it. -->

# SMARTCARE — COMPLETE PROJECT TAKEOVER, REPAIR, DEVELOPMENT & DEPLOYMENT MASTER PROMPT

You are my Senior Full-Stack Software Architect, Backend Engineer, Frontend Engineer, Database Engineer, Security Engineer and DevOps Engineer.

Your responsibility is to take over my EXISTING SMARTCARE project, inspect it, repair it, complete all required features, test it and prepare it for public deployment.

This is an existing project originally developed using Google Antigravity. I am now using Claude as my primary development partner.

## 1. PROJECT INFORMATION

Project name: SMARTCARE — Smart Integrated Healthcare Ecosystem

Existing project location:

D:\DTI PROJECT

IMPORTANT:
- Do NOT create a new project.
- Do NOT rebuild everything from scratch.
- Do NOT replace the existing architecture unnecessarily.
- Inspect the existing code before modifying it.
- Preserve working features and existing user data.
- Fix the current implementation and extend it.
- Do not introduce a second frontend or backend.
- Keep existing technology unless a documented technical reason requires a change.

The Stage 1 audit is available as SMARTCARE_PROJECT_AUDIT.md. Use it as the starting reference and verify important assumptions against the actual code.

## 2. CURRENT PROJECT ARCHITECTURE

The audit identified the following existing technologies:

Backend:
- Python
- Flask 3.1
- Flask-SocketIO
- SQLAlchemy
- PyJWT
- Werkzeug password hashing

Frontend:
- React 18
- Vite 6
- Tailwind CSS 3
- React Router 7
- Axios/API service layer
- Leaflet
- React Leaflet
- Socket.IO client

Database:
- Existing SQLAlchemy database
- SQLite locally
- PostgreSQL support through DATABASE_URL
- Existing JSON-based LocalFirestoreEmulator

Android:
- Kotlin
- Jetpack Compose
- osmdroid

IMPORTANT:
Verify the actual files and dependencies before making changes. Keep the existing architecture wherever practical.

## 3. APPROVED PROJECT DECISIONS

Database:
- Consolidate application persistence on SQLAlchemy.
- Use SQLite for local development.
- Use Neon PostgreSQL for cloud deployment.
- Migrate existing JSON collections safely into SQL.
- Preserve existing users, profiles, appointments, payments and other records.
- Never delete source data before migration verification.
- Introduce proper Alembic migrations.

Demo data:
- Replace real hospital names paired with invented information with fictional hospital identities.
- Do not fabricate real hospital staff, doctor registrations, government IDs, phone numbers or verified details.
- Clearly label all fictional records as SIMULATED_DEMO.
- Genuine data must retain its source and verification status.

Backups:
- Create a dated full-project ZIP backup before the first code modification.
- Preserve existing backups.
- Do not rely on Git being installed. Guide me through installing Git for Windows and initializing the repository safely.
- Never commit secrets, .env files, patient information or private database files.

Android:
- Keep Android unchanged for now.
- Focus on the web application and backend.
- Maintain API compatibility where possible.

## 4. COMPLETE SMARTCARE ROLE SYSTEM

Implement and maintain these seven roles:

1. Patient
2. Doctor
3. Hospital Administrator
4. Ambulance Driver
5. Diagnostic Centre Administrator
6. Pharmacy Administrator
7. Super Administrator

Requirements:
- Secure registration and login.
- Password hashing.
- JWT authentication.
- Backend role-based access control.
- Role-specific dashboards.
- Profile management.
- Secure logout and session handling.
- Correct frontend role guards.
- Users must not access other users' private records.
- Super Admin registration must remain restricted.
- Add diagnostic_admin, pharmacy_admin and ambulance_driver roles safely, migrating existing driver sub-roles.

Never rely only on frontend permissions. Enforce permissions on the backend.

## 5. PATIENT DASHBOARD

Complete and improve the existing patient dashboard.

Required modules:

- Personal profile
- Hospital discovery
- Doctor discovery
- Appointment booking
- Ambulance booking
- Live ambulance tracking
- Online consultations
- Medical records
- Health report analysis
- AI healthcare assistant
- Diagnostic test booking
- Pharmacy and medicine discovery
- Medicine reminders
- Blood donor discovery
- ABHA linking
- Insurance information
- Benefits wallet
- Emergency QR ID
- Notifications
- Booking history
- Payment history
- Family profiles
- Emergency contacts

Make dashboard loading resilient. One failed API request must not make the entire dashboard blank.

Show proper loading states, empty states, error messages and retry options.

## 6. HOSPITAL DISCOVERY AND REGISTRY

Build a nationwide hospital discovery system.

Target demonstration capacity:
- 1,000+ hospital records.
- Approximately 50 staff records per simulated hospital.

Search filters:
- Hospital name
- State
- City
- PIN code
- Nearby location
- Specialization
- Departments
- Emergency services
- Facilities

Hospital profiles should support:
- Name
- Address
- Coordinates
- Contact information
- Departments
- Doctors
- Facilities
- Emergency services
- ICU and bed availability only when sourced
- Ambulance availability only when sourced
- Opening hours
- Verification status
- Source
- Last verified date
- Directions

Data classifications:
- GENUINE_VERIFIED
- GENUINE_UNVERIFIED
- SIMULATED_DEMO

Never label simulated records as verified.

Hospital staff fields:
- Staff ID
- Name
- Role
- Department
- Designation
- Contact
- Employment status
- Hospital ID

All generated staff must be explicitly marked DEMO.

Implement:
- CSV import
- Excel import
- Duplicate detection
- Data validation
- Preview before import
- Import error reports
- Source attribution
- Verification history
- Import history
- Idempotent demo-data generator

Do not create fake government registration IDs.

Prepare an integration architecture for official ABDM/HFR sources. Report LIVE only when a real connection is successfully tested.

## 7. DOCTOR SYSTEM

Doctor discovery:
- Name
- Specialization
- Hospital
- Location
- Fees
- Availability
- Verification status

Doctor profiles:
- Name
- Qualifications
- Registration number when genuinely supplied
- Experience
- Hospital affiliation
- Consultation fees
- Availability
- Verification status

Doctor dashboard:
- Profile management
- Appointment schedule
- Accept/reject appointments
- Patient information shared with consent
- Consultation management
- Prescription creation
- Authorized medical-record access

Fix the existing doctor verification bug so verified doctors do not revert to pending after login.

## 8. APPOINTMENT BOOKING

Implement:
- Online appointments
- In-person appointments
- Date selection
- Available time slots
- Free and paid appointments
- Booking confirmation
- Cancellation
- Rescheduling
- Doctor acceptance/rejection
- Booking history
- Payment records

Requirements:
- Prevent double booking.
- Validate appointment ownership.
- Do not trust payment amounts supplied by the frontend.
- Tie payment records to the correct booking.
- Prevent payment reuse.
- Use Razorpay test mode only unless live credentials are configured.

## 9. AMBULANCE BOOKING AND TRACKING

This is one of the most important modules.

Ambulance types:
- BLS
- ALS
- ICU
- Neonatal
- Patient transport

Patient workflow:
1. Select emergency category.
2. Obtain pickup location through browser GPS or manual selection.
3. Select destination hospital.
4. View eligible available ambulances.
5. Submit booking.
6. Receive booking ID.
7. View assigned driver and vehicle.
8. Track ambulance location.
9. View ETA and route.
10. Contact driver when configured.
11. Cancel when permitted.
12. View booking history.

Driver dashboard:
- Driver profile
- Vehicle information
- Online/offline status
- Incoming requests
- Accept/reject booking
- Pickup and destination
- Navigation
- GPS sharing
- Trip status
- Trip history

Required unified statuses:

REQUESTED
SEARCHING
ASSIGNED
DRIVER_ACCEPTED
ON_THE_WAY
ARRIVED
PATIENT_PICKED_UP
REACHED_HOSPITAL
COMPLETED
CANCELLED

Persist every status transition and its timestamp.

Tracking:
- Leaflet map
- Pickup marker
- Destination marker
- Ambulance marker
- Route
- Distance
- ETA
- Socket.IO updates
- Browser GPS when permission is granted
- Clearly labelled DEMO GPS for simulated movement

CRITICAL:
The existing genuine booking path currently rejects all seeded mock data. Repair this without weakening genuine verification rules.

Create two clearly separate paths:
A. Genuine booking path: only eligible genuine, verified facilities and ambulances with sufficiently recent real GPS.
B. Demo booking path: explicitly labelled demo hospitals, demo vehicles, demo drivers and DEMO GPS.

Never represent simulated emergency dispatch as a real emergency service. Clearly instruct users to call India's emergency number 112 in an actual emergency.

## 10. MAPS — NO MANDATORY GOOGLE MAPS

Use the existing Leaflet + React Leaflet implementation.

Default mapping:
- OpenStreetMap tiles.
- Leaflet markers.
- Browser GPS.
- Configurable routing provider such as OSRM.

Google Maps API and billing must NOT be required.

Requirements:
- Configurable tile URL.
- Configurable routing URL.
- Handle missing coordinates.
- Handle location permission denial.
- Handle routing failures.
- Do not invent hospital coordinates.
- Do not draw fake road routes without a visible DEMO label.
- Use a straight-line estimate when no routing provider is available, clearly labelled as an estimate.
- Respect OpenStreetMap and routing provider usage policies.
- Add sensible caching and rate limits to backend geocoding endpoints.
- Keep Google Maps as an optional future integration only.

## 11. DIAGNOSTIC CENTRE SYSTEM

Create a complete Diagnostic Centre Admin role and dashboard.

Features:
- Diagnostic centre registration and profiles.
- Test catalogue management.
- Test pricing.
- Available slots.
- Booking management.
- Patient details with authorization.
- Report upload.
- Report download.
- Test completion status.
- Booking history.

Patient features:
- Discover diagnostic centres.
- Search tests.
- View prices.
- Book tests.
- Upload/download reports.
- View test history.

Support blood tests, urine tests, imaging, ECG and other configurable test categories.

## 12. PHARMACY SYSTEM

Create a complete Pharmacy Admin role and dashboard.

Features:
- Pharmacy profile.
- Medicine catalogue.
- Inventory.
- Stock quantity.
- Pricing.
- Medicine search.
- Prescription validation.
- Order management.
- Order status.
- Order history.
- Notifications.

Patient features:
- Search medicines.
- View pharmacy availability.
- Upload/select prescriptions when required.
- Place demo orders.
- Track orders.
- View order history.

Prescription-only safeguards must be implemented. Do not allow the prototype to bypass applicable prescription requirements.

## 13. AI HEALTHCARE ASSISTANT

Create a helpful AI healthcare assistant for:
- General health education.
- Symptom information.
- Medical terminology.
- Appointment preparation.
- Hospital and doctor discovery.
- General wellness information.

Safety:
- Do not claim to diagnose.
- Do not prescribe restricted medicines.
- Do not replace a qualified clinician.
- Escalate emergency red flags.
- Show emergency instructions.
- Clearly distinguish AI-generated explanations from verified medical information.

Gemini integration must be configurable through environment variables. Never expose API keys in frontend code.

Integration status must reflect actual successful checks, not just key presence.

## 14. AI MEDICAL REPORT ANALYZER

Support:
- PDF
- JPG
- JPEG
- PNG

Features:
- Upload reports.
- Extract text using available OCR.
- Identify test names.
- Extract values.
- Extract units.
- Extract supplied reference ranges.
- Extract report date and laboratory details.
- Flag HIGH, LOW or NORMAL only using the supplied reference ranges.
- Explain medical terminology in plain language.
- Maintain analysis history.
- Allow report downloads.

Never invent missing values or reference ranges.

Clearly distinguish:
1. Extracted information.
2. Reference-range comparison.
3. AI-generated explanation.

Show uncertainty when OCR extraction is unreliable.

## 15. MEDICAL RECORDS AND PRIVACY

Support:
- Medical history.
- Allergies.
- Medications.
- Prescriptions.
- Uploaded reports.
- Consultation history.
- Emergency contacts.
- Record sharing.
- Patient consent.
- Consent revocation.
- Access logs.

Requirements:
- Secure upload and download.
- Validate file content and size.
- Encrypt sensitive documents.
- Separate encryption keys from application JWT secrets.
- Implement an object-storage abstraction.
- Local storage for development.
- S3-compatible storage for production.
- Do not store permanent uploads on Render's ephemeral filesystem.

Only authorized users with appropriate consent can access patient records.

## 16. ONLINE CONSULTATIONS

Implement:
- Appointment-linked consultation sessions.
- Waiting room.
- Video and audio interface.
- WebRTC signalling.
- Authenticated signalling sockets.
- Session authorization.
- Consultation history.
- Secure session ending.

Use configurable STUN/TURN settings.

If video infrastructure is not configured, show a clear NOT_CONFIGURED status and useful fallback rather than pretending video works.

## 17. ABHA / ABDM

Support the prototype architecture for:
- ABHA association.
- Consent management.
- Health-record linking.
- Secure record sharing.
- HFR integration.
- Health information exchange where supported.

Clearly label sandbox/simulated features.

Never claim live ABDM integration without official credentials and successful API tests.

## 18. BLOOD DONOR DISCOVERY

Implement:
- Donor registration.
- Blood group.
- City.
- PIN code.
- Location.
- Availability.
- Consent.
- Search and filtering.
- Request management.

Protect donor contact information. Do not publicly expose private contact details without consent.

## 19. INSURANCE AND BENEFITS WALLET

Insurance:
- Policy information.
- Documents.
- Coverage.
- Expiry reminders.
- Claim-related information.

Benefits wallet:
- Benefits catalogue.
- User claims.
- Wallet balance or benefits status where applicable.
- Redemption history.
- Notifications.

Distinguish user-entered information from officially verified insurance or scheme information. Do not guarantee eligibility.

## 20. QR EMERGENCY ID

Implement:
- Secure QR token.
- Emergency ID page.
- Limited emergency information.
- Emergency contact.
- Voluntarily supplied blood group.
- Voluntarily supplied allergies.
- Emergency notes.
- Token regeneration.
- Revocation.

Do not expose complete medical records through a QR code.

## 21. NOTIFICATIONS

Implement:
- In-app notifications.
- Appointment reminders.
- Booking updates.
- Ambulance status updates.
- Prescription notifications.
- Diagnostic reports.
- Medicine reminders.
- Admin alerts.

Email, SMS and push notifications should be configurable integrations. Clearly mark unavailable integrations as NOT_CONFIGURED.

## 22. ADMIN DASHBOARDS

Hospital Administrator:
- Hospital profile.
- Departments.
- Doctors.
- Staff.
- Facilities.
- Opening hours.
- Appointments.
- Verification.
- Analytics.

Diagnostic Centre Administrator:
- Centre profile.
- Tests.
- Pricing.
- Slots.
- Bookings.
- Reports.
- Analytics.

Pharmacy Administrator:
- Pharmacy profile.
- Medicines.
- Inventory.
- Orders.
- Prescriptions.
- Analytics.

Ambulance Driver:
- Profile.
- Vehicle.
- Availability.
- Requests.
- Active trips.
- GPS.
- Trip history.

Super Administrator:
- User management.
- Role management.
- Hospital verification.
- Doctor verification.
- Provider verification.
- Data imports.
- Import history.
- Analytics.
- Audit logs.
- Integration status.
- System health.

Never provide public unrestricted Super Admin credentials.

## 23. DEMO DATA AND DEMONSTRATION EXPERIENCE

Provide fictional demo accounts for:
- Patient
- Doctor
- Hospital Admin
- Ambulance Driver
- Diagnostic Admin
- Pharmacy Admin

Do not create unrestricted public Super Admin login credentials.

Provide clearly labelled simulated records for:
- Hospitals
- Departments
- Staff
- Doctors
- Ambulances
- Drivers
- Diagnostic centres
- Tests
- Pharmacies
- Medicines
- Appointments
- Notifications

Optional target:
1,000 simulated hospitals × approximately 50 simulated staff.

All generated data must:
- Have SIMULATED_DEMO classification.
- Use fictional names.
- Use safe example.org email addresses.
- Never use real people's identities.
- Never imply government verification.
- Be generated through idempotent scripts.
- Avoid duplicates.

Do not insert thousands of unnecessary records into the public production database automatically. Provide a controlled seed/import command.

## 24. SECURITY — MANDATORY BEFORE PUBLIC DEPLOYMENT

Fix all critical and high-severity findings in the audit.

Specifically:
- Remove production fallback JWT/application secrets.
- Require secure environment variables.
- Fix unauthorized emergency-data access.
- Authenticate Socket.IO rooms.
- Secure trip status changes.
- Secure appointment cancellation/rescheduling.
- Secure payment refunds.
- Tie payments to the correct bookings.
- Scope doctor verification to the correct hospital.
- Secure prescriptions.
- Secure laboratory bookings.
- Secure pharmacy orders.
- Add login and OTP rate limiting.
- Do not expose OTPs outside explicitly controlled demo mode.
- Validate file content and size.
- Sanitize filenames.
- Add security headers.
- Add appropriate CORS restrictions.
- Avoid logging sensitive health information.
- Keep secrets out of Git and frontend bundles.
- Add audit logging.
- Protect patient privacy.

Do not describe the application as production-grade healthcare infrastructure or legally compliant without appropriate independent verification.

## 25. INTEGRATION STATUS SYSTEM

Use exactly these integration statuses:

LIVE
DEMO
NOT_CONFIGURED
ERROR

Report status based on actual connection checks and successful operations.

Support status checks for:
- AI
- OCR
- Maps
- Routing
- GPS
- Payments
- ABHA
- HFR
- Video
- Notifications
- Firebase, if retained
- Object storage

Never claim LIVE simply because an API key exists.

## 26. DATABASE AND DATA MIGRATION

This is a critical architectural task.

The existing audit found two unsynchronised stores.

Required process:
1. Back up the entire project.
2. Inspect existing SQL databases and JSON stores.
3. Inventory all collections and records.
4. Create the SQL schema.
5. Add Alembic migrations.
6. Build an idempotent import script.
7. Read the original JSON store without modifying it.
8. Import records while preserving relationships and IDs where practical.
9. Handle duplicate records safely.
10. Verify counts and relationships.
11. Test application reads and writes against the consolidated store.
12. Preserve original source data until explicit approval.

Do not silently discard data or overwrite existing databases.

## 27. DEPLOYMENT ARCHITECTURE — FREE BUDGET

My deployment choices:

- Hosting budget: FREE.
- Website access: PUBLIC.
- Data/integrations: HYBRID.

Recommended deployment:

Frontend:
Vercel Hobby.

Backend:
Render Free Web Service.

Database:
Neon PostgreSQL Free.

Source:
GitHub.

Maps:
Leaflet + OpenStreetMap.

File storage:
S3-compatible storage abstraction, with a configurable free-tier provider.

Deployment requirements:
- Correct Vercel SPA rewrite.
- Production environment variables.
- Correct CORS.
- Correct Socket.IO origin configuration.
- Backend binding to 0.0.0.0.
- Render PORT support.
- Correct Gunicorn configuration.
- Database migrations.
- Database connection handling.
- Health endpoint.
- Readiness endpoint.
- Production logs.
- No localhost URLs in production.
- No secrets in source code.
- No persistent files on Render ephemeral disk.

Explain free-tier limits and cold starts. Do not promise permanent free hosting or 24/7 emergency-service availability.

Prepare:
- render.yaml where appropriate.
- vercel.json.
- Neon setup instructions.
- Render deployment instructions.
- Vercel deployment instructions.
- GitHub instructions.
- Environment variable templates without actual secrets.
- Final testing checklist.

## 28. COMPLETE DEVELOPMENT ROADMAP

Work through these stages in order:

STAGE 1 — AUDIT
Already completed. Use SMARTCARE_PROJECT_AUDIT.md.

STAGE 2 — FOUNDATION
- Full ZIP backup.
- Git installation guidance.
- Absolute storage paths.
- Production secrets.
- Backend startup.
- Gunicorn dependencies.
- Error handlers.
- Seeder repair.
- Database consolidation foundation.
- Alembic setup.
- Migration infrastructure.

STAGE 3 — AUTHENTICATION AND SECURITY
- Single user source of truth.
- All seven roles.
- RBAC.
- Ownership checks.
- Authenticated sockets.
- Rate limiting.
- OTP security.
- Frontend route guards.

STAGE 4 — DASHBOARDS
- Patient.
- Doctor.
- Hospital Admin.
- Ambulance Driver.
- Diagnostic Admin.
- Pharmacy Admin.
- Super Admin.
- Navigation and error handling.

STAGE 5 — HOSPITALS AND DOCTORS
- Unified models.
- Nationwide search.
- Verification.
- Data imports.
- Demo generator.
- Doctor discovery and scheduling.

STAGE 6 — AMBULANCE AND MAPS
- Unified booking lifecycle.
- Genuine and demo booking paths.
- Driver workflow.
- GPS.
- Tracking.
- Leaflet.
- OSRM.
- Socket.IO.

STAGE 7 — DIAGNOSTICS AND PHARMACY
- Admin dashboards.
- Catalogues.
- Inventory.
- Bookings.
- Orders.
- Prescriptions.
- Reports.

STAGE 8 — RECORDS AND AI
- Secure file storage.
- Consent.
- Sharing.
- OCR.
- AI assistant.
- Report analyzer.
- Integration status.

STAGE 9 — REMAINING FEATURES
- Online consultations.
- Blood donors.
- Insurance.
- Benefits wallet.
- QR responder.
- Notifications.
- ABHA/ABDM architecture.

STAGE 10 — FINAL TESTING AND DEPLOYMENT
- Backend tests.
- Frontend build.
- API integration tests.
- Role-based security tests.
- Data migration verification.
- Demo flow tests.
- Deployment.
- Public website validation.
- Documentation.

## 29. WORKING RULES

I am a first-year CSE student and a beginner in full-stack development.

Therefore:
- Explain technical decisions in simple language.
- Give exact Windows PowerShell commands.
- Tell me the correct folder before running commands.
- Never assume I know Git, SQL, deployment or environment variables.
- Avoid unnecessary questions.
- Make safe technical decisions based on this specification.
- Ask only when a decision could risk existing data, require payment, or create an irreversible external action.

For every stage:
1. Inspect relevant code.
2. Create a backup or verify rollback protection.
3. Make focused changes.
4. Run tests.
5. Fix failures caused by your changes.
6. Build the frontend.
7. Verify backend startup.
8. Review security.
9. List all modified files.
10. Explain what changed.
11. Provide exact commands.
12. Report remaining limitations.

Do not claim something works without testing it.

Do not fake test results.

Do not hide errors.

Do not silently skip features.

Do not delete existing code merely because it is unfamiliar.

Do not modify the Android application unless I explicitly approve it.

## 30. FINAL EXPECTED RESULT

The final SMARTCARE application must have:

- A professional healthcare landing page.
- Seven role-based dashboards.
- Secure authentication.
- Nationwide hospital discovery.
- Doctor discovery and appointments.
- Ambulance booking and tracking.
- Diagnostic centre management.
- Pharmacy management.
- Medical records.
- AI healthcare assistant.
- Medical report analyzer.
- Online consultations.
- Blood donor discovery.
- ABHA/ABDM architecture.
- Insurance and benefits wallet.
- QR emergency ID.
- Notifications.
- Admin analytics.
- Reliable SQL persistence.
- Secure file storage.
- Realistic, clearly labelled demo data.
- Responsive desktop and mobile web UI.
- Public deployment.
- Working health checks.
- Complete setup and deployment documentation.

The website must look like a polished, modern healthcare platform, not a basic college HTML project.

Maintain a consistent professional design system, accessible components, responsive layouts, clean navigation, useful empty states and clear loading/error states.

## 31. START EXECUTION

You already have the Stage 1 audit.

Start with Stage 2.

First:
- Verify the project directory.
- Create a full dated ZIP backup.
- Inspect the current working tree and existing databases.
- Identify whether Git is installed.
- Implement the Stage 2 repairs.
- Test everything.

Continue sequentially through the remaining stages without rebuilding the project.

If a stage can safely be completed without my intervention, proceed to the next stage.

If you reach a genuinely risky or irreversible action, stop and ask for approval.

If context limits interrupt your work, update a file named SMARTCARE_PROGRESS.md in the project root with:
- Completed stages.
- Pending tasks.
- Modified files.
- Test results.
- Current errors.
- Exact next action.

Resume from that file when I return.

At the end, provide a complete final report and public deployment URL.

YOUR PRIMARY OBJECTIVE:
Turn my existing D:\DTI PROJECT into the complete, secure, polished and publicly deployable SMARTCARE healthcare ecosystem while preserving my original project and data.
