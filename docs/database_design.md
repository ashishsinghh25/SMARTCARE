# SMARTCARE: database design

## One database

All data is in one SQL database: the file `backend/storage/smartcare_hfr.db` (SQLite) on your computer, and PostgreSQL (Neon) online. The same program works with both.

There are 40 tables. They come in two kinds.

### 1. Tables with fixed columns

| Topic | Main tables |
|---|---|
| Accounts | `users` |
| Hospitals | `hospitals`, `hospital_departments`, `hospital_specialties`, `hospital_treatments`, `hospital_facilities`, `hospital_emergency_services`, `hospital_staff`, `doctors` |
| Where hospital data comes from | `hospital_sources`, `hospital_source_records`, `hospital_verification`, `verification_history`, `hospital_import_batches` |
| Ambulances | `ambulance_providers`, `ambulance_drivers`, `ambulances`, `ambulance_bookings`, `ambulance_booking_events` |
| Live tracking | `ambulance_tracking_sessions`, `location_updates` |
| Lists | `india_locations`, `diseases`, `disease_specialty_mappings` |

### 2. Documents

The table `app_documents` holds records whose fields differ a lot. Each row has a collection name, an ID, and the content as JSON.

| Topic | Collections |
|---|---|
| People | `patient_profiles`, `doctor_profiles`, `family_profiles`, `notifications` |
| Care | `appointments`, `consultations`, `prescriptions`, `payments` |
| Health records | `medical_records`, `consent_records`, `report_analyses`, `emergency_qr_tokens` |
| Labs and pharmacies | `laboratories`, `diagnostic_tests`, `lab_bookings`, `pharmacies`, `pharmacy_medicines`, `pharmacy_orders`, `pharmacy_enquiries` |
| Benefits and insurance | `abha_connections`, `benefits`, `benefit_claims`, `benefit_wallet`, `insurance_documents` |
| Blood donors | `blood_donors`, `blood_requests` |
| Administration | `audit_logs`, `doctor_verifications`, `hospital_verification`, `hospital_claims` |

## Why documents in an SQL database?

The first version of SMARTCARE kept these records in a JSON file that imitated Google Firestore. It was separate from the SQL database, and the two did not match. The records were moved into SQL without losing anything, and the program around them could stay the same. The details are in `database_migrations.md`.

## Files

Health records are not in the database. They are encrypted and stored in a folder locally, or in S3-compatible storage online. The database only knows their name, owner and size.

## Rules

- Each appointment time, lab time and ambulance can be taken only once, even if two people click at the same moment.
- Every change of the tables has a number (migration). At the start, the server brings an older database up to date. It only adds. It never deletes data.
- Times are stored in UTC and shown in local time.
- Important actions are written to `audit_logs`: who did what, and when.

## What happened to Firebase?

The folder `firebase/` still contains the rules of the first version. They are kept as a possible option, but Firebase is switched off and holds no data.
