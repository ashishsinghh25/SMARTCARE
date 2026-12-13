# SMARTCARE database and migrations

## One database for everything

All SMARTCARE data now lives in **one SQL database**:

| Where | Database | Set by |
|---|---|---|
| Your computer | SQLite file `backend/storage/smartcare_hfr.db` | default (no setting needed) |
| Production (Render) | PostgreSQL on Neon | `DATABASE_URL` environment variable |

There are two kinds of tables:

* **Relational tables** (`users`, `hospitals`, `doctors`, `ambulances`, `appointments`, …), defined in `backend/app/db/models.py`.
* **`app_documents`**: the app's document collections (appointment documents, patient profiles, notifications, audit logs, ambulance positions, …). These used to live in the JSON file `backend/storage/dev_firestore.json`, which disappears on every Render restart. The code still uses the same `firebase_gw.store` calls; only the storage behind them changed.

`DOCUMENT_STORE_BACKEND=json` switches the document collections back to the JSON file. It is kept **only as a fallback** and production refuses to start with it.

## Schema changes: Alembic

The schema is managed by Alembic (`backend/alembic/`):

| Revision | What it does |
|---|---|
| `0001_baseline` | The 37 tables that existed before Stage 2 |
| `0002_document_store` | Adds `app_documents`, `legacy_import_runs`, `seed_markers` |
| `0003_role_model` | Data only, no schema change. An account with role `hospital_staff` and sub-role `ambulance_driver` gets the role `ambulance_driver` and the marker `role_migrated_from: hospital_staff`. `downgrade` reverses it exactly. |
| `0004_hospital_profile_fields` | Add-only, nullable columns (Stage 5): `hospitals.opening_hours` (JSON), `hospitals.logo_url`; `hospital_staff.staff_role`, `contact`, `employment_status`, `data_classification`. Columns that already exist are skipped. No row is changed. `downgrade` drops the columns. |
| `0005_ambulance_tracking_fields` | Add-only, nullable columns (Stage 6): `ambulance_tracking_sessions.gps_status`, `gps_status_at`, `last_location_at`; `location_updates.accuracy_m`, `device_timestamp`, `speed_reported`. Columns that already exist are skipped. No row is changed. `downgrade` drops the columns. |
| `0006_ambulance_operators` | Add-only, nullable columns on `ambulance_providers` for real ambulance services listed from public sources: website, service area, address, position, 24-hour flag, linked hospital, phone note, evidence, source link, date checked. No row is changed. `downgrade` drops the columns. |

At startup (`AUTO_MIGRATE=true`, the default) the server:

1. **Empty database** → creates every table with `alembic upgrade head`.
2. **Older database without Alembic** (created by the previous `create_all()` code) → adds only the missing tables and columns, marks the database as `0001_baseline` (a "stamp") and upgrades it. **No row is changed or deleted.**
3. **Alembic database** → applies any new migrations (nothing to do if it is current).

Useful commands (PowerShell, run in `D:\DTI PROJECT\backend`):

```powershell
cd "D:\DTI PROJECT\backend"
python -m alembic current             # which revision the database is at
python -m alembic history             # list of migrations
python -m alembic upgrade head        # apply migrations by hand (if AUTO_MIGRATE=false)
python -m alembic -x db_url=postgresql://user:pw@host/db upgrade head --sql   # preview PostgreSQL SQL without connecting
```

### Adding a migration later

1. Change the model in `backend/app/db/models.py`.
2. Generate a draft: `python -m alembic revision --autogenerate -m "short description"`.
3. **Read the generated file** in `backend/alembic/versions/` before using it. Autogenerate can miss renames, and it can propose dropping a column; never accept a drop of real data without a backup and a reason.
4. Run the tests: `python -m pytest -q`. The test `test_fresh_database_is_created_by_migrations_matching_models` fails if the models and the migrations disagree.

## The one-time JSON → SQL import

`backend/scripts/migrate_legacy_json_store.py` copies the old JSON store into `app_documents`.

Safety rules built into it:

* The JSON file is opened **read-only**. It is never written, moved or deleted.
* Documents are copied with the same IDs and fields, in the same order.
* Nothing already in SQL is overwritten. A document that exists with different content is reported as a *conflict* and left as it is.
* Each import is recorded in `legacy_import_runs` with the file's SHA-256 fingerprint, so the same file is never imported twice.
* Output shows collection names, counts and IDs only, never record contents.

```powershell
cd "D:\DTI PROJECT\backend"
python scripts\migrate_legacy_json_store.py            # 1. dry run: shows what would happen, writes nothing
python scripts\migrate_legacy_json_store.py --apply    # 2. migrate schema, import, verify
python scripts\migrate_legacy_json_store.py --verify   # 3. compare every JSON document with SQL again
python scripts\migrate_legacy_json_store.py --status   # schema revision + import history
```

Verification results:

| Result | Meaning |
|---|---|
| `verified_exact_match` | every JSON document is in SQL, identical |
| `verified_with_later_changes` | every document is in SQL; some were changed afterwards by the app (normal after logins or edits) |
| `failed_missing_documents` | something is missing; the command exits with code 1. Do not delete the JSON file. |

When the server starts with `DOCUMENT_STORE_BACKEND=sql` and `LEGACY_JSON_AUTO_IMPORT=true`, it runs the same import automatically, once.

**Keep `dev_firestore.json` and the backups** until the owner explicitly approves removing them.

### Import performed on 2026-12-11 (local database)

* Source: `backend/storage/dev_firestore.json`, SHA-256 `176C11B3…1C1CA3`, 25,055 bytes. Unchanged after the import.
* 46 documents in 17 collections, plus 5 realtime paths, all inserted; 0 conflicts. Result: `verified_exact_match`.
* Relational tables: every existing row count is unchanged. All 8 `users` rows are identical to the backup.
* Backup taken before the change: `D:\SMARTCARE_BACKUPS\SMARTCARE_full_backup_2026-12-11_1517_before_stage2.zip`.

## Demo data seeding

`backend/app/db/hfr_seed.py` (relational) and `backend/app/services/seed_service.py` (documents) run at startup when `SEED_DEMO_DATA=true`. They work section by section:

* **Reference sections** (Indian locations, diseases, specialty mapping, data sources) add any rows that are missing.
* **Demo sections** (demo hospitals, map data, demo ambulance fleet, demo accounts' documents) run once. Completion is recorded in `seed_markers` / `_seed_markers`. A section added in a later version is still applied to an older database. A demo row you deleted on purpose is **not** recreated.
* A failing section is logged with its error and reported; it is not hidden, and the other sections still run.

Demo **login accounts** (Stage 3) are created only in the SQL `users` table, which is the single source of truth for accounts. There are six, one per role: patient, doctor, hospital admin, ambulance driver, diagnostic admin and pharmacy admin, at `demo.<role>@example.org`. No Super Admin is seeded: create one privately with `python scripts\create_super_admin.py --email ...`.

All demo hospitals, doctors, ambulances, labs and pharmacies use **fictional** names, `example.org` e-mail addresses, non-dialable `+91-00000-…` phone numbers, `DEMO-…` vehicle and licence numbers, and no registration numbers (`backend/app/db/demo_identity.py`). Records seeded earlier with real institution names were corrected field by field. A field is corrected only if it still holds the exact old seeded value, and only on records marked as demo data.

For production, set `SEED_DEMO_DATA` deliberately. The seed adds a small, fixed demo set, never thousands of rows.

## Restoring from a backup

The full-project backups are ZIP files in `D:\SMARTCARE_BACKUPS\`. To restore only the database:

1. Stop the backend (Ctrl+C in its window).
2. Rename the current database first; do not delete it: `Rename-Item "D:\DTI PROJECT\backend\storage\smartcare_hfr.db" smartcare_hfr.before_restore.db`
3. Extract the old file:
   `tar -x -f "D:\SMARTCARE_BACKUPS\<backup>.zip" -C "D:\restore_tmp" "DTI PROJECT/backend/storage/smartcare_hfr.db"` (create `D:\restore_tmp` first), then copy it into `backend\storage\`.
