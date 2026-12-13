# SMARTCARE — Hospital Data Aggregation & Automatic Import System

## 1. Overview & Source Governance
The **SMARTCARE Hospital Data Aggregation & Automatic Import System** collects facility metadata from six authorized healthcare data channels without violating external terms of service:

1. **ABDM Health Facility Registry (HFR)** — Official Gateway v3 + HFR v1.5 API when `ABDM_CLIENT_ID` & `ABDM_CLIENT_SECRET` are provided.
2. **Google Places API** — Official Places Text Search API when `GOOGLE_MAPS_SERVER_KEY` is provided (`AGGREGATION_MODE=live`).
3. **National Health Authority (NHA / PM-JAY)** — Authorized NHA endpoint adapter (`NHA_DIRECTORY_API_URL`).
4. **Authorized Healthcare Provider Directories (OGD / data.gov.in)** — Open Government Data API (`DATA_GOV_IN_API_KEY`, `DATA_GOV_IN_RESOURCE_ID`).
5. **NABH Accreditation Directory** — Authorized accreditation feed (`NABH_DIRECTORY_API_URL`).
6. **Official Hospital Websites** — Permitted Schema.org JSON-LD / FHIR endpoints with `robots.txt` compliance.

In development, when external credentials are unconfigured, every connector falls back to explicit **Mock Data Mode** (`is_mock_data=true`) and never presents mock facilities as live external data.

## 2. Database Tables (`002_hospital_aggregation.sql`)
Run after `001_abdm_hfr_postgresql.sql`:
```powershell
psql -U postgres -d smartcare -f backend/migrations/002_hospital_aggregation.sql
```
Tables added/extended:
- `hospitals` (extended with `accreditation_info`, `field_sources`, `data_origin_tier`)
- `hospital_sources`
- `hospital_source_records`
- `hospital_sync_logs`
- `disease_specialty_mappings`

## 3. Disease-to-Specialty Policy
`GET /api/aggregation/disease-map` matches diseases to medical specialties via `disease_specialty_mappings`, while **strictly separating** hospitals with verified `hospital_treatments` from hospitals that only possess a related specialty.

## 4. Admin Aggregation Workflow
Open **Super Admin Dashboard → Hospital Data Importer** (`web/src/components/HospitalAggregationConsole.jsx`) to:
- Discover & stage records by city, district, state, PIN, or name across all 6 sources
- Inspect flagged duplicates side-by-side (`Compare & Merge`)
- Import new facilities (`pending_review`, never auto-verified) or merge permitted fields with field-level source attribution
- Retry failed imports, perform manual corrections, run scheduled sync sweeps, and audit `hospital_sync_logs`
