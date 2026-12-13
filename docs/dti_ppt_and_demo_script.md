# SMARTCARE: DTI presentation (PPT) and live demonstration script

The finished slides are in the folder `presentation` on the computer of the team (not on GitHub, because they contain names and SRNs). Do not add statistics or survey results without a source.

## Part A: slides

### 1. Title
- **SMARTCARE**: One platform. Complete healthcare. Smarter decisions.
- Design Thinking and Innovation project, B.E. CSE, 1st year
- Sapthagiri NPS University
- [Team members and USNs] | [Guide's name]

### 2. The problem
- Hospitals, doctors, labs, pharmacies and ambulances all work separately
- Patients carry paper reports and lose them
- Lab reports are hard to understand
- In an emergency, people do not know which ambulance or hospital is nearest

### 3. Who we designed for (Empathize)
- Patients: want quick booking and all records in one place
- Doctors: want the patient's history before the visit
- Hospitals: want organised appointments and staff
- Ambulance drivers: want a clear pickup point
- What people told us: [2 or 3 real answers from people you asked]

### 4. Problem statement (Define)
- Patients need one safe and simple place to find care, keep their records and get help in an emergency, because today these services are not connected.

### 5. Our solution (Ideate)
- One website for 8 types of users: patient, doctor, hospital, staff, ambulance driver, lab, pharmacy, super admin
- Each user gets their own dashboard
- Works on phone, tablet and laptop, in light and dark mode

### 6. Main features
- Find hospitals and doctors, book appointments
- Online video consultation
- Encrypted health records and lab report checker
- Lab tests and medicine orders
- Blood donors, insurance, and an emergency ID with QR code
- AI health assistant

### 7. Live ambulance demonstration
- 20 simulated ambulances move on real roads around our university
- The patient chooses one, confirms, and follows it live: new position every 2 seconds
- The map shows the route, the arrival time and each step of the trip
- The operator sees all ambulances and trips, and can pause or reset
- Clearly marked DEMO GPS: no real ambulance is contacted

### 8. How it works (Prototype)
- Website: React and Tailwind CSS
- Server: Python Flask, with live updates through Socket.IO
- Database: SQLite on the laptop, PostgreSQL online
- Maps: OpenStreetMap. Our own server finds the way on its roads
- Picture: User -> Website -> Server -> Database

### 9. Safety and privacy
- Passwords are never stored as readable text
- Health records are encrypted
- One patient cannot open another patient's records
- The server checks every user's permission on each request
- Simulated data is always labelled

### 10. Real hospital data
- 218 real healthcare places within 10 km of our university
- Sources: OpenStreetMap, Overture Maps and the websites of the hospitals
- Missing information stays empty, we never invent it

### 11. Testing (Test)
- 396 automated tests of the server
- 79 checks of booking and following a demo ambulance
- Complete user journeys tested in a real browser
- Tested on phone, tablet and laptop sizes
- A problem we found and fixed: online, the ambulances drove in straight lines across houses, because the free road service did not answer our server. Now our server keeps the roads itself

### 12. Limitations
- A student prototype, not a real emergency service
- Payments run in test mode, no real money
- The AI assistant uses our own health texts, because no paid AI service is connected yet
- Hospital beds are not live data from hospitals

### 13. Future scope
- Connect to ABDM, India's digital health system
- Work with real hospitals and ambulance services
- Full AI answers in English and 6 Indian languages
- Health data from smart watches

### 14. Thank you
- SMARTCARE: one platform, complete healthcare
- Website: smartcare-tan.vercel.app
- Questions?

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
4. **Demo ambulance, live** (still as the sample patient):
   - Open **Ambulance Tracking**, press **Book ambulance** or choose a pickup point, for example Sapthagiri NPS University.
   - Choose an ambulance in the list and press **Confirm demo booking**. Show the blue way, the minutes and the kilometres.
   - In a second browser window, log in as `demo.fleet@example.org`: **Ambulance operations** shows the same trip. Press **Start test bookings** to show many trips at once.
   - Say aloud: the vehicles are simulated, in a real emergency we call 112.
5. **Log in as Ambulance Driver (`demo.driver@example.org`)** -> send a GPS ping (labelled `DEMO GPS`) -> complete the trip.
6. **Log in as Super Admin** with the private account you created using `backend\scripts\create_super_admin.py` (there is no public Super Admin login) -> verify pending providers and inspect the security `audit_logs`.

All demo accounts use the password `SmartCare@2026` and contain fictional data only: `demo.doctor@`, `demo.hospital@`, `demo.lab@`, `demo.fleet@` and `demo.pharmacy@example.org`.

## Part C: Low-Cost Physical Demonstration Concept (Optional for Faculty Review)
- Display an **ESP32 / smartphone GPS beacon** or **printed Emergency Health QR ID card** alongside the Android & Web dashboards: scanning the printed QR ID card opens the authorized minimized emergency snapshot (`name`, `blood_group`, `allergies`, `emergency_contacts`) without exposing full medical records. Clearly label physical demo props as educational prototypes.
