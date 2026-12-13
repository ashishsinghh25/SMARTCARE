# SMARTCARE ABDM Health Facility Registry (HFR)

## Existing integration

The Flask integration is implemented in:

- `backend/app/routes/hfr_routes.py` — public status and facility search; authenticated connection testing, synchronization, registration, and verification.
- `backend/app/services/abdm_hfr_service.py` — Gateway session token handling, HFR search requests, safe error handling, rate limiting, and sync audit records.
- `backend/app/config/settings.py` — backend-only environment configuration.

The six seeded demo facilities (`hfr-hosp-1` through `hfr-hosp-6`) remain in the database and are always classified `SIMULATED`; `is_mock_data` takes precedence over their sample verification flags. Do not treat their data as ABDM records. Real HFR search results are stored only from the actual response returned by ABDM.

## Sandbox setup

1. Apply for approved sandbox access through the official [ABDM Sandbox portal](https://sbxai.abdm.gov.in/). After approval, retrieve the issued client ID and secret. SMARTCARE does not provide or generate credentials.
2. From the project root, create `.env` from `.env.example` only if `.env` does not already exist; otherwise edit the existing file without overwriting it. Keep `.env` on the backend host only; it is ignored by Git. Set:

   ```dotenv
   ABDM_HFR_MODE=sandbox
   ABDM_CLIENT_ID=<issued sandbox client ID>
   ABDM_CLIENT_SECRET=<issued sandbox client secret>
   ABDM_GATEWAY_BASE_URL=https://dev.abdm.gov.in
   ABDM_SESSION_PATH=/api/hiecm/gateway/v3/sessions
   ABDM_HFR_BASE_URL=https://apihspsbx.abdm.gov.in/v4/int
   ABDM_HFR_SEARCH_PATH=/FacilityManagement/v1.5/facility/search
   ABDM_CM_ID=sbx
   ```

   PowerShell (preserves an existing `.env`):

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

   Leave `ABDM_HFR_MODE=mock` and the credentials blank if sandbox access is not available. For local SQLite development, set `DATABASE_URL=sqlite:///./storage/smartcare_hfr.db` in `.env`; run the backend from `backend/` so this refers to the existing `backend/storage/smartcare_hfr.db`. Do not delete or replace that database.

3. Optional settings: `ABDM_RATE_LIMIT_PER_MIN` (default `30`) and `ABDM_TIMEOUT_SECONDS` (default `12`) tune requests. `ABDM_BRIDGE_ID` is not used by facility search; bridge linkage is a separate integration. `ABDM_HPR_AUTH_TOKEN` is not needed for facility search and is only relevant to applicable HFR management/write flows. `ABDM_MODE` controls separate ABHA-related features; it does not activate HFR.
4. Install and start the services in separate PowerShell terminals:

   ```powershell
   Set-Location .\backend
   python -m pip install -r requirements.txt
   python run.py
   ```

   ```powershell
   Set-Location .\web
   npm install
   npm run dev
   ```

5. Check `GET http://localhost:5000/api/hfr/status`. Missing credentials produce `DEVELOPMENT_MOCK` with a clear setup explanation; that is not a live connection. With credentials configured, status remains unverified until the authenticated facility search succeeds.
6. As a hospital administrator or super administrator, use **Test Live ABDM** and enter a real 12-character HFR facility ID issued by ABDM. Or call the endpoint with a SMARTCARE JWT:

   ```powershell
   curl.exe -X POST "http://localhost:5000/api/hfr/connection/test" `
     -H "Authorization: Bearer <SMARTCARE_JWT>" `
     -H "Content-Type: application/json" `
     -d '{"sample_facility_id":"<real 12-character ABDM HFR facility ID>"}'
   ```

   The test obtains a Gateway session token and makes an authenticated HFR facility-search request. SMARTCARE reports `LIVE_VERIFIED` only after a successful HTTP response with the documented `facilities` array. The token and client secret are never returned or written to application logs or sync-log details.

## Endpoints used

| Purpose | Method and URL |
|---|---|
| Gateway session | `POST https://dev.abdm.gov.in/api/hiecm/gateway/v3/sessions` |
| HFR facility search | `POST https://apihspsbx.abdm.gov.in/v4/int/FacilityManagement/v1.5/facility/search` |
| SMARTCARE status | `GET /api/hfr/status` |
| SMARTCARE HFR discovery | `GET /api/hfr/hospitals/search` |
| SMARTCARE connection test | `POST /api/hfr/connection/test` (hospital admin or super admin JWT required) |
| SMARTCARE sync | `POST /api/hfr/sync` (hospital admin or super admin JWT required) |

The Gateway session uses `clientId`, `clientSecret`, and `grantType: "client_credentials"`, plus `REQUEST-ID`, `TIMESTAMP`, and `X-CM-ID` headers. HFR search uses a bearer token, those request headers, and `page`/`resultsPerPage`; `facilityId` must be a real facility ID for a direct-ID search. The sandbox HFR base URL and Gateway session path above are the ABDM documented values. Do not reuse sandbox credentials in another environment. Configure any separately approved production URLs only from ABDM's current production onboarding instructions.

## Classification and safety

Discovery returns `classification_counts` for genuine verified, genuine unverified, and simulated records. Simulated records are explicitly labelled `SIMULATED` in the UI and can be filtered with `classification=SIMULATED`; `exclude_simulated=true` removes them from HFR discovery. The separate nearby-map and directory sources retain their own source labels.

Never put ABDM credentials in frontend variables, Android resources, API responses, logs, checked-in files, or screenshots. Do not mark the connection live based only on configured credentials or successful Gateway authentication; the HFR search request itself must succeed. A failed or unavailable request is reported as an error rather than replaced with fabricated ABDM results.

## ABHA linking (practice version)

The page "ABHA & benefits" lets a patient practise three steps: link an ABHA address with a code, choose health records, and unlink. Nothing is sent to ABDM. The server reports each part honestly in `GET /api/abha/status`:

| Part | Status today | What a real connection needs |
|---|---|---|
| Link an ABHA address | DEMO: the code is shown on the screen | Approved ABDM sandbox access and the official ABHA verification flow |
| Choose records for the health ID | DEMO: the choice is kept in SMARTCARE | Registration as a Health Information Provider |
| Exchange records with other hospitals | NOT_CONFIGURED | Consent and data-exchange interfaces of ABDM, encryption as ABDM prescribes, and a successful ABDM certification |

An ABHA address typed during registration is only a suggestion for the form. It is never shown as linked or checked. Do not call any part LIVE before a real ABDM request with official credentials has succeeded.
