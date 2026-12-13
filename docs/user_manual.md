# SMARTCARE user manual

SMARTCARE is a student project for demonstration. It is not a certified medical system and not an emergency service. **In an emergency in India, call 112.**

## 1. Start the app

You need two PowerShell windows. Keep both open while you use the app.

**Window 1, the server** (folder `D:\DTI PROJECT\backend`):

```powershell
cd "D:\DTI PROJECT\backend"
python -m pip install -r requirements.txt
python run.py
```

**Window 2, the website** (folder `D:\DTI PROJECT\web`):

```powershell
cd "D:\DTI PROJECT\web"
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. To stop the app, press Ctrl+C in both windows.

The `install` commands are needed only the first time, or after an update.

## 2. Sign in

Use a demo account, or create your own on the registration page. The password of every demo account is `SmartCare@2026`.

| Role | E-mail |
|---|---|
| Patient | `demo.patient@example.org` |
| Doctor | `demo.doctor@example.org` |
| Hospital | `demo.hospital@example.org` |
| Ambulance driver | `demo.driver@example.org` |
| Lab | `demo.lab@example.org` |
| Pharmacy | `demo.pharmacy@example.org` |

After 10 wrong passwords for one account within 10 minutes, the server asks you to wait. This protects against password guessing.

There is no public super admin account. The README explains how to create your own.

## 3. What a patient can do

| Page | Use it to |
|---|---|
| Find Hospitals, Find Doctors | Search, compare and book |
| Appointments | See, pay for (test mode), move or cancel a booking |
| Online Visits | Meet a doctor by video in the waiting room |
| Emergency Services | Find the number 112, the nearest hospitals and your emergency QR code |
| Ambulance Tracking | Ask for an ambulance and follow it on the map |
| Blood Donors | Find donors, ask for blood, or become a donor |
| Health Records | Store files, share one with a doctor, and see who opened it |
| Lab Tests, Pharmacy | Book a test or order a medicine |
| Medicines & Family | Plan medicines and tick off each dose |
| Insurance | Keep policies and claims in one place |
| ABHA & Benefits | Try ABHA linking (practice version) and use offers |
| AI Assistant | Ask a health question or check a lab report |
| System Status | See which services are really connected |

## 4. Try a video visit

1. As the patient, open **Find Doctors** and book the demo doctor with **Online video**.
2. Open **Online Visits** and choose **Enter waiting room**. Allow camera and microphone.
3. Sign in as the doctor in a second browser, or in a private window. Open **Online visits** and choose **Open the room**.
4. The doctor chooses **Start the call**.

If the picture does not connect, use the messages or the phone number in the room. Some networks, above all mobile ones, need a relay server (TURN). It is not set up yet, and System Status says so.

## 5. Try the live ambulance demonstration

1. As the patient, open **Ambulance Tracking** and choose **Live fleet demonstration**.
2. Choose a pickup point from the list, or click on the map.
3. Choose **Request the nearest demo ambulance**. The map shows the route, the arrival time and every step until the hospital.

All ambulances on this page are simulated and marked DEMO GPS. Nobody is contacted. Your super admin can start, pause and reset the demonstration, and change the number of vehicles and the speed, under **Demo ambulances** in the admin dashboard.

## 6. Emergency QR code

1. As the patient, open **Emergency Services**.
2. Choose what the card shows, and who may open it: medical staff only, or everyone who scans it.
3. Save the picture and print it, or keep it on your phone.

You get a message each time somebody opens your card. After **Get a new code**, the old picture stops working.

## 7. What the labels mean

| Label | Meaning |
|---|---|
| LIVE | A real request to this service worked |
| DEMO | A practice version with invented data |
| NOT CONFIGURED | Needs an account or key that has not been entered yet |
| ERROR | Connected, but the last request failed |
| DEMO GPS | The position on the map is simulated |
| SIMULATED DEMO | An invented hospital, doctor or ambulance, only for showing the app |

## 8. Connect real services (optional)

Copy `.env.example` to `.env` in `D:\DTI PROJECT` and fill in what you have. The file explains every line. Never send `.env` to anybody and never upload it to GitHub.

## 9. Android app

1. Open Android Studio, choose **Open**, and select `D:\DTI PROJECT\android`.
2. Wait until Gradle has finished.
3. Start the server (window 1 above), then press **Run** with an emulator.

The Android app has fewer pages than the website. Its sign-in page still shows an old demo e-mail; type `demo.patient@example.org` instead.
