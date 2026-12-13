# SMARTCARE — Stage 2 Report (Foundation)

_Date: 2026-12-11 · Status: **complete** · Next: Stage 3 (authentication, roles, security)_

## 1. Backup

| | |
|---|---|
| File | `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_1517_before_stage2.zip` (24.6 MB) |
| Taken | before any Stage 2 edit |
| Checked | 8,562 entries = every file and folder on disk; SHA-256 of both databases, both JSON stores and 2 source files match the originals |

No backup was overwritten. Git is not installed yet: see `docs/version_control_setup.md`.

## 2. What changed, in plain words

* **One database.** All data now lives in the SQL database: SQLite on your computer, PostgreSQL (Neon) in production. The app's document collections (appointments, profiles, notifications, …) were previously in a JSON file that Render deletes on every restart. They are now in a SQL table called `app_documents`. The app code that uses them did not need to change.
* **Fixed storage paths.** `./storage` used to point to different folders depending on where you started the server, and an old copy sits in `D:\DTI PROJECT\storage`. It now always means `backend\storage`.
* **Database migrations (Alembic).** Schema changes are versioned. Your existing database was recognised, completed with the missing tables and marked as version 1, without changing any row.
* **Safe production start.** In production the server refuses to start if the secret keys are missing, weak or placeholders, if debug mode is on, or if it would use SQLite or the JSON file. Debug mode is now off unless `FLASK_DEBUG=true`.
* **Gunicorn** start command (`backend/Procfile`, `backend/wsgi.py`) for Render. Gunicorn is installed only on Linux, because it does not run on Windows.
* **Honest errors.** Database errors now return the real reason: duplicate = 409, bad value = 400, missing migration = 500 "schema error", database down = 503. Each comes with an error ID that also appears in the server log. Previously, login and registration showed "temporarily unavailable" for every database problem.
* **Demo data seeding, section by section.** Missing demo sections are added to older databases, nothing is duplicated, and a demo row you deleted is not recreated. This is how the demo ambulance fleet, which had never been created in your database, now exists.
* **Fictional demo identities.** Demo hospitals were named after real hospitals (and a real government pharmacy brand), and the demo doctors had invented registration numbers. These are now fictional names, `example.org` e-mails, non-dialable `+91-00000-…` phone numbers and `DEMO-…` vehicle and licence numbers, with no registration numbers. Only demo records were changed, and only fields still holding the exact old seeded value.

## 3. Files

**Created**
- `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`
- `backend/alembic/versions/0001_baseline_schema.py`, `backend/alembic/versions/0002_document_store.py`
- `backend/app/db/migrations.py`, `backend/app/db/hfr_seed.py`, `backend/app/db/demo_identity.py`
- `backend/app/services/document_store.py`, `backend/app/services/legacy_store_migration.py`
- `backend/scripts/migrate_legacy_json_store.py`, `backend/wsgi.py`
- `backend/tests/test_stage2_foundation.py`
- `docs/database_migrations.md`, `docs/version_control_setup.md`
- `SMARTCARE_PROGRESS.md`, `SMARTCARE_STAGE2_REPORT.md`

**Modified**
- `backend/app/config/settings.py`, `backend/app/__init__.py`, `backend/run.py`, `backend/Procfile`, `backend/requirements.txt`
- `backend/app/db/models.py` (3 new tables appended), `backend/app/db/session.py` (seed code moved to `hfr_seed.py`)
- `backend/app/services/firebase_service.py` (chooses SQL or JSON store; JSON class unchanged), `seed_service.py`, `abdm_hfr_service.py`, `hospital_aggregation_service.py` (fictional mock catalogues)
- `backend/app/routes/auth_routes.py`, `backend/app/middleware/auth_middleware.py` (database errors go to the central handler)
- `backend/tests/conftest.py` (tests use a temporary database, never your real one), `test_abdm_hfr.py`, `test_location_initialization.py` (new demo names)
- `README.md`, `.env.example`, `.gitignore`

No frontend or Android file was changed.

## 4. Data migration (your local database)

| Step | Result |
|---|---|
| Dry run | 46 documents in 17 collections + 5 realtime paths to copy, 0 conflicts; database file unchanged (same SHA-256) |
| Apply | 46 documents + 5 realtime paths inserted; database marked at the baseline and upgraded to `0002_document_store` |
| Verify | `verified_exact_match`: 46/46 documents, 5/5 realtime paths |
| JSON source | `backend/storage/dev_firestore.json` unchanged (SHA-256 `176C11B3…1C1CA3`, 25,055 bytes) and kept |
| Existing rows | every existing table has the same number of rows as before: users 8, appointments 1, payments 1, Indian locations 331, hospitals 6, doctors 7 |
| User accounts | all 8 SQL user rows, including the 3 non-demo accounts, are byte-identical to the backup |

After the first server start, the verification says `verified_with_later_changes`. That is expected. It lists exactly 14 documents:
- 13 demo records that received fictional identities (3 hospitals, the demo doctor profile, 2 benefits, 4 ambulances, the lab, a test and the pharmacy);
- the demo patient's document, refreshed by a test login.

No non-demo document changed.

New rows added by the start (demo data that should always have existed): the demo ambulance fleet (1 provider, 1 driver, 4 ambulances, 4 positions) and hospital map data (6 locations, 6 place IDs, 24 services). The audit log has 2 new entries from the test logins.

## 5. Tests and checks

| Check | Result |
|---|---|
| Backend test suite | **70 passed** (33 existing + 37 new) |
| New tests cover | path anchoring, production refusal, error codes, SQL store behaves like the JSON store, migrations match the models, legacy database stamping keeps rows, PostgreSQL SQL renders, import is read-only / complete / one-time / never overwrites, startup auto-import, CLI, seeding backfill without duplicates or resurrection, fictional demo data, `wsgi` start, production start refused without secrets, Procfile |
| Real server start (port 5056) | health `healthy`, database connected, demo login works, profile and the migrated appointment visible, fictional hospital names served, unknown `/api` route gives a JSON 404, 0 errors in the log; server stopped afterwards |
| Frontend build | succeeds (built into a temporary folder; your `web/dist` was not touched) |

## 6. Remaining issues (not errors; scheduled)

- Stage 3: registration saves the user document before the SQL row; Socket.IO accepts any origin; demo logins still use `@smartcare.in` and dialable-looking phone numbers.
- Stage 5: demo hospitals are still marked "verified" with real-format HFR IDs and a "NABH Accredited (Mock Seed)" label.
- Stage 10: the main JavaScript file is large (712 kB); README text still describes Firebase as live.
- The old folder `D:\DTI PROJECT\storage\` is no longer used. It was left untouched and should only be removed with your approval.

## 7. How to run

Backend (PowerShell):
```powershell
cd "D:\DTI PROJECT\backend"
python -m pip install -r requirements.txt
python -m pytest -q
python run.py
```

Web:
```powershell
cd "D:\DTI PROJECT\web"
npm install
npm run dev
```

Database tools (folder `D:\DTI PROJECT\backend`):
```powershell
python scripts\migrate_legacy_json_store.py --status
python scripts\migrate_legacy_json_store.py --verify
python -m alembic current
```
