# SMARTCARE — Sourced Nationwide Hospital Registry

## Data integrity

SMARTCARE does not generate hospital or staff profiles. Imported records require a source-provided record identifier and a record- or dataset-level HTTPS source URL. Importing a record makes it source-listed or pending; it does not verify the facility, its services, a doctor’s credentials, or employment affiliation.

The target of 1,000 hospitals and 50 staff per hospital is a reporting goal only. Missing records are not synthesized. The six existing demonstration facilities and their old sample staff rows are preserved in the database, labelled `SIMULATED`, excluded from genuine facility/staff counts, and not returned as public staff profiles.

## Existing architecture

- Flask routes: `backend/app/routes/hfr_routes.py`, `backend/app/routes/nationwide_routes.py`, `backend/app/routes/admin_routes.py`.
- SQLAlchemy entities: existing `Hospital`, `HospitalDepartment`, `HospitalService`, `Doctor`, `HospitalSource`, `HospitalSourceRecord`, `HospitalImportBatch`, and verification entities are reused. `HospitalStaff` represents sourced non-doctor personnel; `VerificationHistory` records evidence-backed status changes.
- Frontend: `web/src/pages/HospitalDiscoveryPage.jsx`, `web/src/pages/HospitalProfilePage.jsx`, and `web/src/components/NationwideImportDashboard.jsx`.
- PostgreSQL migration: [`backend/migrations/008_sourced_hospital_staff_verification.sql`](../backend/migrations/008_sourced_hospital_staff_verification.sql). This project has no active Alembic environment. Existing databases and records must not be dropped or reseeded.
- SQLite development initializes ORM tables and adds missing columns through `backend/app/db/session.py`.

## Database setup

For PostgreSQL, back up the existing database and apply migration 008 before deploying the matching code:

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f backend\migrations\008_sourced_hospital_staff_verification.sql
```

For SQLite, start the Flask app using the configured existing `DATABASE_URL`; `init_hfr_db()` creates missing tables and safely adds missing columns. Do not remove the database file. Keep application startup/seeding idempotent and do not run a reset or destructive seed operation.

The schema distinguishes:

- Facility verification from source listing and ABDM registry membership.
- Professional credential verification from hospital affiliation verification.
- Public profile availability from either verification result.
- Source-provided record identifiers and URLs from SMARTCARE’s internal primary keys.

## Authorized source access

| Source | Access requirements and limits |
|---|---|
| ABDM Health Facility Registry | Approved ABDM Sandbox/production access and backend client credentials. Search is authenticated and paginated; unrestricted bulk access is not assumed. See [`abdm_hfr_integration.md`](./abdm_hfr_integration.md). A submitted HFR ID remains a claim until a successful live HFR request confirms it. |
| OGD India (`data.gov.in`) | Register for an API key and use a specific published resource ID. The backend aggregator uses `DATA_GOV_IN_API_KEY` and `DATA_GOV_IN_RESOURCE_ID`; obey resource pagination, rate limits, and the Government Open Data License-India. CSV/JSON upload must retain the source row ID and resource URL. |
| State/UT directories and NHA/PM-JAY | Import only an official published or explicitly authorized dataset/feed. An empanelment listing is not proof of HFR registration or clinical capability. Retain the source URL/record ID and follow its license and rate limits. |
| Hospital websites/submissions | Use public professional information from an official domain or an authorized hospital submission. Staff contact details are not imported. Submitted content remains pending until evidence is reviewed. |
| NMC / State Medical Councils | The Indian Medical Register and applicable State Council lookups are used only where access is permitted. No unrestricted bulk API is assumed. Credential evidence and hospital affiliation evidence must be reviewed separately. |
| OpenStreetMap | Community-contributed ODbL data may be source-listed with attribution; it is not facility verification. Comply with ODbL and the relevant service’s usage policy. |

Never put OGD or ABDM credentials in frontend variables, mobile resources, API responses, logs, or checked-in files. Keep them in the backend environment/secret manager.

## Environment and API configuration

- `DATABASE_URL`: existing PostgreSQL or SQLite database connection.
- `DATA_GOV_IN_API_KEY` and `DATA_GOV_IN_RESOURCE_ID`: required only when using the authorized OGD API aggregation path. The file importer does not need these credentials but still requires row-level provenance.
- ABDM: `ABDM_HFR_MODE`, `ABDM_CLIENT_ID`, `ABDM_CLIENT_SECRET`, `ABDM_GATEWAY_BASE_URL`, `ABDM_SESSION_PATH`, `ABDM_HFR_BASE_URL`, `ABDM_HFR_SEARCH_PATH`, `ABDM_CM_ID`; optional request controls are `ABDM_RATE_LIMIT_PER_MIN` and `ABDM_TIMEOUT_SECONDS`. Sandbox values and setup steps are in the ABDM guide.

The OGD service request is `GET https://api.data.gov.in/resource/{DATA_GOV_IN_RESOURCE_ID}` with `api-key`, `format=json`, and pagination parameters. The importer does not bypass source authorization or fetch arbitrary bulk datasets.

## Import and review workflow

1. Obtain data from an authorized source and retain its exact resource/profile URL and source record ID.
2. Log in as a super administrator. Preview CSV/JSON records first; invalid PIN codes, coordinates, states, source URLs, and missing provenance are rejected.
3. Review duplicate warnings. A source-record identity is idempotent; unverified HFR ID claims are not treated as canonical IDs or used to merge facilities.
4. Commit the import. Directory rows remain `Source listed`; submissions remain `Pending verification`.
5. To verify a facility, provide an HTTPS evidence reference. `ABDM registered` additionally requires a successful authorized HFR request that matches the facility ID.
6. Import staff only against a genuine non-simulated SMARTCARE hospital. Staff rows require source IDs/URLs and remain pending. A super administrator must separately attach evidence for staff identity, professional credential, and affiliation status.
7. Public doctor/staff profiles require a declared public profile and source provenance. The public API omits registration numbers, staff phone/email, and unsourced legacy demo profiles.

## APIs

| Endpoint | Access | Purpose |
|---|---|---|
| `GET /api/hospitals` and `GET /api/hospitals/search` | Public | Paginated search and filters; verification statuses are evidence-aware. |
| `GET /api/hospitals/{id}` | Public | Facility details, provenance, departments, sourced public staff, and verification state. |
| `GET /api/hospitals/states`, `GET /api/hospitals/districts` | Public | State/UT and district filters. |
| `GET /api/hfr/hospitals/search` | Public | HFR discovery with separate verified, unverified, and simulated counts. |
| `POST /api/admin/hospitals/import` | Super admin | Preview/commit sourced CSV or JSON facility rows. |
| `POST /api/admin/staff/import` | Super admin | Preview/commit sourced staff rows. |
| `PATCH /api/admin/hospitals/{id}/verify` | Super admin | Evidence-backed facility verification; HFR status needs a live matching request. |
| `PATCH /api/admin/staff/{doctor\|staff}/{id}/verify` | Super admin | Evidence-backed staff identity, credential, or affiliation review. |
| `GET /api/admin/hospital-data/summary` | Super admin | Facility/staff metrics, sources, import history, failed imports, and staff coverage gaps. |
| `GET /api/admin/hospitals/import-history`, `/coverage`, `/outdated` | Super admin | Import audit history, state/UT breakdown, and refresh queue. |

## Actual import report

Read-only inspection of `backend\storage\smartcare_hfr.db` found:

| Metric | Actual count |
|---|---:|
| Facility records | 6 |
| Genuine, source-backed facilities | 0 |
| Evidence-verified genuine facilities | 0 |
| Unverified/pending genuine facilities | 0 |
| Simulated facilities | 6 |
| Sourced staff records | 0 |
| Legacy demo doctor rows (not sourced staff) | 7 |
| Verified sourced professional credentials | 0 |
| Import batches | 0 |

No external dataset or staff roster was imported as part of this implementation. The local database’s schema predates the new sourced-staff tables/columns and is upgraded additively by the existing SQLite initialization path on application startup. The system’s admin summary API is the source of truth for later imports; it excludes simulated rows from sourced-staff and source-backed facility counts. Do not claim nationwide coverage or the 1,000/50 targets until authorized imports have actually completed and been checked.

## Validation

From `backend\`, run:

```powershell
python -m pytest -q tests\test_nationwide_hospitals.py tests\test_abdm_hfr.py
```

From `web\`, run:

```powershell
npm run build
```
