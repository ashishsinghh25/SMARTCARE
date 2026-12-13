# SMARTCARE — Stage 6 Report: Ambulance & Real-Time GPS Tracking

_Date: 2026-12-11. Backup taken first: `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_2143_before_stage6.zip`
(7,992 files, zip test OK, database snapshot integrity ok)._

## 1. What changed, in plain words

**Real GPS tracking for ambulance bookings** (this builds on the existing booking flow, Leaflet map and Socket.IO;
it is not a new app).
- **Driver.**
  - A new button: "Start Trip & Share Location".
  - The browser asks for location permission, then the phone sends a *fresh* GPS fix every 3–5 seconds: position,
    accuracy, speed (when the phone knows it), direction and the time of the fix.
  - Sharing stops by itself when the trip is completed or cancelled.
  - The driver sees a warning for permission denied, GPS unavailable, slow GPS or weak signal, and the patient is
    told too.
- **Patient.**
  - A "Live Tracking" button appears once a verified driver accepts.
  - The map shows the pickup point, the hospital and the moving ambulance marker. The marker glides between real
    fixes, and a circle shows how accurate the GPS is.
  - Below the map: remaining distance and ETA, driver and vehicle, a "Call driver" button, the booking status and a
    GPS signal indicator.
  - If the connection drops, a visible **"Reconnecting…"** message appears and the app re-joins automatically.
  - "Share tracking with an emergency contact" creates a link that expires after 4 hours and never shows the pickup
    address, pickup coordinates or phone numbers.
- **Hospital staff** see the same live view for bookings coming to their hospital.
- **Eleven tracking states** are shown:
  - Waiting for driver, Driver assigned, GPS permission required, Live tracking;
  - Location stale (no fix for 30 s), Connection lost (no fix for 2 min);
  - Arrived at pickup, Patient picked up, Arrived at hospital, Completed, Cancelled.
- **Routes are never invented.**
  - With the OpenStreetMap router (OSRM) on, the real road route is drawn.
  - Without it, a grey dashed straight line is drawn, labelled **"APPROXIMATE: straight-line distance, not a road
    route"**.
  - The old fallback drew a made-up curved "road" with a made-up alternative. That was removed everywhere.

**Privacy.**
- Live positions go only to the patient who booked, the assigned driver, the destination hospital's staff and super
  admins.
- The old SOS tracking room and its "public link" used to open for anyone who knew the trip ID. Both now need a
  sign-in or the patient's signed share link.

**Demo kept separate from real.**
- The old "Prototype SOS Simulator" is now clearly **DEMO TRACKING / DEMO GPS**.
- It only uses demo ambulances and demo hospitals. It never moves a real ambulance and never sends a demo emergency
  to a real hospital.
- It used to invent a hospital position next to the patient when no hospital matched. That is fixed.
- Simulation is refused for anything that is not a demo session.

**Honest demo fleet.**
- The seeded demo provider, driver and 4 ambulances were marked "verified". They are now "simulated demo".
- This fix is exact-match, touches demo records only, and is safe to run again.
- Demo drivers and providers can no longer be marked verified.
- Ambulance location updates no longer invent a speed of 36 km/h when none is sent.
- Demo units always carry the DEMO label. Real units can never be given simulated positions.

## 2. Tests and checks (all run, none faked)

| Check | Result |
|---|---|
| New tests `backend/tests/test_stage6_tracking.py` (9) | **9 passed**. They cover the owner's list: real GPS updates, driver authorisation, booking ownership, several bookings at once (each patient only gets their own updates), Socket.IO reconnection, permission denied, stale and lost GPS, completion and cancellation, demo/real separation. They also cover the rate limit (41st update in a minute → 429), share links and the demo fleet relabel. |
| Full backend suite | **133 passed** (124 before + 9 new). Four older tests were updated because the behaviour changed on purpose: straight-line fallback route, signed share links, demo SOS never takes a real unit, demo driver not verifiable. |
| Frontend build | OK (only the usual "large bundle" warning) |
| Start on a **copy** of the real database (port 5060, my process only) | Migrations 0003 → 0005 applied. 0 errors in the log. **14/14** live checks passed. Accounts 11 before / 11 after; **0 of the 4 non-demo accounts changed**. Demo fleet now `simulated_demo`. Your own running server was not touched. |

## 3. Files

**New**
- `backend/app/services/ambulance_tracking_service.py`: states, stale detection, routes, share links
- `backend/alembic/versions/0005_ambulance_tracking_fields.py`: add-only, nullable columns; no data changed
- `backend/tests/test_stage6_tracking.py`
- `web/src/components/LiveBookingTracker.jsx`: live tracking panel (patient, hospital, shared link)
- `web/src/pages/SharedBookingTrackPage.jsx`: page at `/track/booking/<token>`

**Changed**
- Backend:
  - `app/routes/emergency_routes.py`
  - `app/db/models.py`
  - `app/db/demo_identity.py`
  - `app/db/hfr_seed.py`
  - `app/services/osm_service.py`
- Frontend:
  - `web/src/components/AmbulanceDriverDashboard.jsx`
  - `AmbulanceBookingPanel.jsx`
  - `HospitalAmbulanceBookings.jsx`
  - `LiveAmbulanceMap.jsx`
  - `web/src/pages/LiveTrackPage.jsx`
  - `web/src/dashboards/PatientDashboard.jsx`
  - `web/src/App.jsx`
- Tests updated:
  - `test_master_enhancements.py`
  - `test_google_maps.py`
  - `test_phase2_to_7_full.py`
  - `test_hospital_ambulance_integration.py`
- Docs:
  - `docs/api_documentation.md`
  - `docs/database_migrations.md`
  - `docs/openstreetmap_integration.md`

## 4. What you need to do

Restart the backend once, so the Stage 5 and Stage 6 code runs. Until you do, the new profile and tracking screens
will show errors, because the browser already has the new screens but the old backend is still running.

```powershell
# in the window where the backend runs: press Ctrl+C, then
cd "D:\DTI PROJECT\backend"
python run.py
```

On that start your live database moves to version 0005: new empty columns, plus the demo-only relabels. This exact
step was tested on a copy first. The backup is `D:\SMARTCARE_BACKUPS\db_only_2026-12-11_2121_before_stage5_startup`,
plus the full zip above.

**To try real tracking yourself**, you need genuine data. The demo data on purpose can never be used for a real
booking. As Super Admin:
1. Add a genuine hospital with coordinates and verify it.
2. Verify a driver account and give that driver an ambulance.
3. Open the driver dashboard on a phone (location only works over HTTPS or on `localhost`) and press
   "Start Trip & Share Location".

## 5. Known limitations (honest list)

- **This is a college prototype, not an emergency dispatch service.** Every screen says so and points to 112.
- **Location in the browser only.** Browsers pause location sharing when the screen is locked or the tab is in the
  background. A real service needs a native app; the Android app is frozen until you approve changes.
- **The ETA is an estimate.** With OSRM it is OSRM's road ETA without live traffic. Without OSRM it is
  straight-line distance at 30 km/h, labelled APPROXIMATE.
- **The rate limiter is in memory**, so it works with one server process only. Noted for Stage 10.
- **Drivers still see every waiting booking**, not only those in their zone or hospital. That needs zone data the
  project does not have yet.
- **Share links can't be withdrawn early.** They expire after 4 hours, and stop showing the ambulance once the trip
  ends.
- **The animated marker is visual only.** It glides for under a second between two real fixes; no in-between point
  is stored or sent.
