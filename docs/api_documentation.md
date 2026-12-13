# SMARTCARE – Flask REST & Socket.IO API Documentation

Base URL: `http://localhost:5000`

## Authentication (`/api/auth`)
- `POST /api/auth/register` — 3-card role registration (`patient`, `doctor`, `hospital_admin`) + `hospital_staff` (requires valid hospital `invite_code`). Blocks `super_admin` self-registration.
- `POST /api/auth/login` — Email/phone + password login returning JWT + user object.
- `GET /api/auth/profile` — Current authenticated user profile.
- `PATCH /api/auth/theme` — Persist `light`, `dark`, or `system`.
- `POST /api/auth/verify` — Request or confirm OTP (`dev_otp_preview` in simulated mode).

## Patients, Family & Emergency QR (`/api/patients`)
- `GET/PUT /api/patients/profile`, `GET/POST/DELETE /api/patients/family`
- `GET/PUT /api/patients/emergency-id` (`enabled`, `public_access`, `share` {blood_group, allergies, conditions, contacts}, `notes`), `POST /api/patients/emergency-id/regenerate` (the old code stops working)
- `POST /api/patients/emergency-id/lookup` {token}: the limited card for signed-in medical staff. `POST /api/patients/emergency-id/public` {token}: without sign-in, only if the patient allowed it (else 403 `SIGN_IN_REQUIRED`). The patient gets a message each time. The QR code opens `/emergency#<token>`: the part after `#` is never sent to a server log. `GET /api/patients/emergency-qr/<token>` still works for older clients.

## Hospitals & Doctors (`/api/hospitals`, `/api/doctors`)
- `GET /api/hospitals/nearby`, `GET /api/hospitals/compare`, `GET /api/hospitals/<id>`
- `POST /api/hospitals/<id>/departments`, `POST /api/hospitals/<id>/treatments`, `PUT /api/hospitals/<id>/availability`
- `GET /api/hospitals/<id>/profile` (Stage 5): one profile for either hospital ID (`hosp-*` or registry ID): overview, doctors, departments, facilities, staff, location (directions links), reviews (not available yet), actions; every record labelled `GENUINE_VERIFIED` / `GENUINE_UNVERIFIED` / `SIMULATED_DEMO`
- `PATCH /api/hospitals/<id>/profile` (hospital admin of that hospital, or Super Admin): `opening_hours`, `phone`, `email`, `website`, `logo_url` (contact details of simulated hospitals are locked)
- `GET /api/doctors` filters: `q`, `speciality`, `hospital_id`, `city`, `state`, `max_fee`, `mode` (online / in_person), `available_only`, `verification` (verified / simulated / unverified / any); each doctor has `is_bookable` and its classification
- `PATCH /api/doctors/<id>/verify` (refuses simulated doctors: 409 `SIMULATED_RECORD_NOT_VERIFIABLE`)

## Real healthcare directory and map search (`/api/maps`, public)
- `GET /api/maps/directory`: what the directory holds (centre, radius, counts per category, date checked, credits).
- `GET /api/maps/hospitals/nearby`: `lat` and `lng` required; `radius_km`, `q`, `specialty`, `emergency_only`, `verified_only`, `facility_category`, `include_mock`, `include_overpass`.
  - `facility_category`: `hospital`, `nursing_home`, `government`, `clinic`, `dental`, `diagnostic`, `pharmacy`, `multispecialty`, `emergency`, `all`. Anything else gives 422 `INVALID_CATEGORY`. Pharmacies and diagnostic centres appear only when asked for.
  - `emergency_status`: `24x7`, `department` (an emergency department is named, hours not stated), `none`, or null (not known). Unknown phone, address and website are null.
  - `include_overpass=true` also asks OpenStreetMap live. It can take up to 30 seconds. `service_degraded: true` means that the live search failed and nothing was found in the database.
- `GET /api/hfr/hospitals/search` and `GET /api/hospitals` accept `category` with the same values.
- `GET /api/hospitals/<id>/profile` also returns `directory` (sources with links, former names, date checked).

## Medical Vault, AI & OCR (`/api/records`, `/api/ai`)
- `GET /api/records`, `POST /api/records/upload`, `GET /api/records/<id>/download`, `POST /api/records/<id>/share`, `PATCH /api/records/consents/<id>/revoke`, `DELETE /api/records/<id>`
- `POST /api/ai/chat`, `POST /api/ai/voice`, `POST /api/ai/report/analyze`

## ABHA & Benefits Hub (`/api/abha`, `/api/benefits`)
- `GET /api/abha/status` (`parts` says for each part DEMO or NOT_CONFIGURED), `POST /api/abha/link`, `PUT /api/abha/records` {record_ids}, `POST /api/abha/revoke`. Practice version, see `abdm_hfr_integration.md`.
- `GET /api/benefits`, `POST /api/benefits/claim` (409 `ALREADY_CLAIMED`), `GET /api/benefits/wallet` (`state`: ready, used, expired)
- `POST /api/benefits/redeem` {claim_code}: only the provider of the offer (else 403 `NOT_YOUR_OFFER`)
- Providers: `GET/POST /api/benefits/offers`, `POST /api/benefits/offers/<id>/withdraw`. Patients see an offer after a Super Admin approved it.

## Appointments, Razorpay & WebRTC (`/api/appointments`, `/api/payments`, `/api/consultations`)
- `GET /api/slots/available`, `POST /api/appointments/reserve`, `POST /api/appointments/book`, `GET /api/appointments`, `PATCH /api/appointments/<id>/cancel`, `PATCH /api/appointments/<id>/reschedule`
- `POST /api/payments/create-order`, `POST /api/payments/verify`, `POST /api/payments/webhook`, `POST /api/payments/<id>/refund`, `GET /api/payments/history`
- `POST /api/prescriptions/create`, `GET /api/prescriptions`
- Online visits. The room belongs to an online appointment; only its patient and doctor can enter, from 15 minutes before until 4 hours after the visit (visits between two demo accounts: any time). A real patient is never connected to a demo doctor (403 `DEMO_ORGANISATION_PRIVACY`).
  - `GET /api/consultations` (visits, history, `video` status), `POST /api/consultations/create` {appointment_id}, `GET /api/consultations/<id>/join` (returns the connection servers)
  - `POST /api/consultations/<id>/start` (doctor; 409 `PATIENT_NOT_PRESENT`), `PUT /api/consultations/<id>/callback` (patient's phone number for this visit only), `POST /api/consultations/<id>/end`
  - Socket.IO, sent: `webrtc_join` {token, room_id}, `webrtc_signal` {room_id, type, call_id, sdp | candidate} (only after the doctor started), `webrtc_connected`, `consultation_message` (passed on, never stored), `webrtc_leave`. Received: `consultation_joined`, `consultation_state`, `webrtc_signal`, `consultation_message`, `consultation_ended`, `consultation_replaced`, `webrtc_error`.

## Emergency SOS & Live Tracking (`/api/emergency`, `/api/ambulance`, `/api/trip`)
- `GET /api/ambulance/available`, `PUT /api/ambulance/<id>/location`, `POST /api/emergency/request`, `GET /api/emergency/requests`, `PATCH /api/trip/<id>/status`
- `GET /api/ambulance/operators` (public; optional `lat`, `lng`): real ambulance services to call, with their source. No vehicles and no positions, because none are published.
- Socket.IO events: `join_trip_tracking`, `ambulance_location_update`
- Stage 6, real GPS tracking of SQL ambulance bookings (positions only from the assigned driver's device):
  - `PUT /api/ambulance/bookings/<id>/location` (assigned verified driver; max 40 per minute): `lat`, `lng`, optional `accuracy_m`, `speed_kmh`, `heading_deg`, `recorded_at` (ISO or epoch ms, at most 10 minutes old). Returns 409 `TRACKING_ENDED` after completion or cancellation.
  - `POST /api/ambulance/bookings/<id>/gps-status` (assigned driver): `sharing` / `permission_denied` / `unavailable` / `stopped`
  - `GET /api/ambulance/bookings/<id>/tracking` (owning patient, assigned driver, destination hospital admin/staff, super admin):
    - one of 11 states: WAITING_FOR_DRIVER, DRIVER_ASSIGNED, GPS_PERMISSION_REQUIRED, LIVE_TRACKING, LOCATION_STALE (after 30 s), CONNECTION_LOST (after 120 s), ARRIVED_AT_PICKUP, PATIENT_PICKED_UP, ARRIVED_AT_HOSPITAL, COMPLETED, CANCELLED
    - the last position with its accuracy and age
    - remaining distance and ETA: an OSRM/ORS road route, or a straight line labelled APPROXIMATE
  - `POST /api/ambulance/bookings/<id>/share` (owning patient) returns a signed link `/track/booking/<token>` that expires after 4 h. `GET /api/ambulance/track/shared/<token>` gives the read-only view, without pickup address, pickup coordinates or phone numbers.
  - Socket.IO: `join_ambulance_booking` {booking_id, token} → private room; events `ambulance_booking_location`, `ambulance_booking_update`, `ambulance_tracking_update`
- Legacy SOS (`POST /api/emergency/request`) is DEMO TRACKING only: simulated units and hospitals, labelled DEMO GPS. `GET /api/emergency/track/<trip_id>` and `join_trip_tracking` need the owner's signed share link (`POST /api/emergency/trip/<id>/share`) or a signed-in viewer allowed to see the trip.

## Live fleet demonstration (`/api/demo-fleet`)
Only simulated ambulances, marked SIMULATED_DEMO and DEMO GPS. They have their own collections (`demo_fleet`, `demo_fleet_bookings`) and never mix with real vehicles or bookings.
Operator = Super Admin or the demo account `demo.fleet@example.org`.
- `GET /api/demo-fleet/public` (no sign-in): the moving ambulances for the home page, without drivers and bookings
- `GET /api/demo-fleet/units/<id>/route` (no sign-in): the road that a free ambulance follows
- `GET /api/demo-fleet` (signed in): every vehicle with its place right now. A vehicle on somebody else's trip is listed without its position.
- `GET /api/demo-fleet/options`: pickup points and hospitals to choose from
- `POST /api/demo-fleet/nearby` {lat, lng}: free ambulances with road distance and arrival time
- `GET /api/demo-fleet/bookings`: own demonstrations; an operator sees all
- `POST /api/demo-fleet/bookings` (patient) {lat, lng, label, destination_id, ambulance_id}: books this vehicle, or the nearest free one
- `POST /api/demo-fleet/bookings/<id>/cancel` (owner or operator) {reason}
- `POST /api/demo-fleet/bookings/<id>/next-step` (operator)
- `POST /api/demo-fleet/test-bookings` (operator) {count}
- `POST /api/demo-fleet/control` (operator) {action}: enable, disable, start, pause, resume, reset
- `PATCH /api/demo-fleet/settings` (operator): size, radius_km, speed
- `PATCH /api/demo-fleet/units/<id>` (operator) {status}: available, out_of_service
- Socket.IO: `demo_fleet_watch` {token} and `demo_fleet_leave`; the server answers with `demo_fleet` every 2 seconds, made for this viewer only
- Positions are calculated from the clock when somebody asks. No program runs in the background.

## Care Ecosystem, Notifications & Admin (`/api/...`)
- `GET/POST /api/medicines/reminders` (`schedule_times` up to 8 a day, `start_date`, `end_date`), `POST /api/medicines/reminders/<id>/log` {status: taken | skipped}, `DELETE /api/medicines/reminders/<id>`
- `GET /api/notifications` (also writes reminders that are due: visits, medicines, insurance), `POST /api/notifications/read-all`, `PATCH /api/notifications/<id>/read`
- Blood donors (every signed-in role): `GET/PUT/DELETE /api/blood/donor-profile`, `GET /api/blood/donors?blood_group&compatible&city&pincode` (never names or numbers), `GET/POST /api/blood/requests`, `POST /api/blood/requests/<id>/answer` {action, share_contact}, `POST /api/blood/requests/<id>/close` {outcome}
- Insurance notebook (patient; entered by the user, never verified): `GET /api/insurance`, `POST/PUT/DELETE /api/insurance/policies[/<id>]`, `POST/PUT/DELETE /api/insurance/claims[/<id>]`
- Listed hospitals: `POST /api/hfr/hospitals/<id>/claim` (hospital administrator asks to manage the entry), `GET /api/hfr/hospital-claims/mine`, `POST /api/hfr/hospital-claims/<id>/decision` (Super Admin)
- Lab tests, patient: `GET /api/labs?q&city&category&home_collection`, `GET /api/labs/<id>/slots?date`, `GET/POST /api/labs/bookings`,
  `PATCH /api/labs/bookings/<id>/cancel`, `GET /api/labs/bookings/<id>/reports/<record_id>/download`
- Lab tests, centre administrator (`/api/lab-admin`): `GET /centres`, `PATCH /centres/<id>`, `PUT /centres/<id>/slots`, `POST /centres/<id>/tests`,
  `PATCH /tests/<id>`, `GET /bookings/<id>/patient` (consent, audited), `PATCH /bookings/<id>/status`, `POST /bookings/<id>/report`, `GET /analytics`
- Pharmacy, patient: `GET /api/pharmacies`, `GET /api/pharmacies/medicines?q&city&pharmacy_id&in_stock`, `GET/POST /api/pharmacies/orders` (demo orders),
  `PATCH /api/pharmacies/orders/<id>/cancel`, `GET/POST /api/pharmacies/enquiries`
- Pharmacy administrator (`/api/pharmacy-admin`): `GET /pharmacies`, `PATCH /pharmacies/<id>`, `POST /pharmacies/<id>/medicines`, `PATCH /medicines/<id>`
  (`stock_change` adds or removes stock), `GET /orders`, `GET /orders/<id>/prescription`, `GET /orders/<id>/prescription/file`,
  `POST /orders/<id>/prescription-review`, `PATCH /orders/<id>/status`, `GET /enquiries`, `PATCH /enquiries/<id>`, `GET /analytics`
- Super Admin: `GET /api/admin/partners`, `PATCH /api/admin/partners/<lab|pharmacy>/<id>/verify`
- Prescription errors: `PRESCRIPTION_REQUIRED`, `PRESCRIPTION_DOES_NOT_COVER`, `PRESCRIPTION_EXPIRED`, `PRESCRIPTION_NOT_OPENED`, `PRESCRIPTION_NOT_APPROVED`
- `GET /api/cost-estimator`
- `GET /api/admin/overview`, `GET /api/admin/analytics` (super admin: daily and per-status counts), `PATCH /api/admin/hospitals/<id>/verify`, `GET /api/admin/hospital-dashboard`, `POST /api/admin/benefits/moderate/<id>`, `GET /api/system/integrations`
