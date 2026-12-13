# SMARTCARE Stage 10: final testing and preparation for going online (report)

State on 2026-12-13: **everything that can be prepared on this computer is done. SMARTCARE is not online yet.** Going online needs your accounts. The steps are in `docs/deployment_guide.md`.

## What was prepared

- **Server on Render:** `render.yaml` contains all settings. Render invents the secret keys itself.
- **Website on Vercel:** `web/vercel.json` contains the page rules and security rules. You enter only one value, the address of the server.
- **Database on Neon:** the tables and the demo data are created at the first start.
- **Exact versions:** `backend/constraints.txt` lists the 85 packages that were tested. An update of a package cannot break the website by surprise.
- **Guide:** `docs/deployment_guide.md` explains every click, the free limits, a checklist, and what to do if something does not work.

## Problems found and fixed

| Problem | Fix |
|---|---|
| A free server sleeps and needs about a minute to wake up. The website would have shown an error. | It waits and shows "The server is waking up". |
| Starting the server on your computer with the online database would have copied your old local data file into it. | This never happens by itself any more. |
| 10 sign-ins in 10 minutes locked a demo account, also with the correct password. In a class, the 11th person could not sign in. | Only wrong passwords count. Nobody can lock a demo account for the others. |
| Behind a hosting service, all visitors could have shared one sign-in limit. | The server uses the real address of each visitor. |
| A hospital could save a department name that is not text. Its public page then stopped working. | Such input is refused. |
| Nonsense input caused an internal error at 77 server addresses. | It gets a clear answer. 16,408 test requests, 0 errors. |
| Downloaded files would have lost their names online. | The name is passed on. |
| The first website file had 1,013 kB. | 398 kB (124 kB compressed). Each dashboard is loaded when it is opened. |
| Your DTI report, the presentation script and other documents described Firebase as the database. | They describe the real system now. |

## Checks

| Check | Result |
|---|---|
| All backend tests (25 of them are new) | 294 of 294 passed |
| All tests with PostgreSQL's strict rules, and with rows in another order | 294 of 294 passed |
| Start on a copy of your real database | Works, 0 of 12 accounts changed |
| Files that would go to GitHub | 248 files, 3.7 MB, no keys, nothing from your private accounts |

The following checks ran like online: website and server on different addresses, server in production mode, with Vercel's rules.

| Check | Result |
|---|---|
| Full day: sign-up until the finished ambulance trip | 47 of 47 passed |
| Video call between two browsers | 38 of 38 passed |
| Health records and AI | 38 of 38 passed |
| Emergency code, blood donors, insurance, offers, medicines | 56 of 56 passed |
| Hospital asks to manage its entry | 13 of 13 passed |
| Phone, light and dark | 33 of 33 passed |
| Server starts 15 seconds late | The website waits and continues by itself |
| Memory of the server | 126 MB at the start. Render allows 512 MB. |

## Not tested yet

I can check these only when your accounts exist:

- **A real PostgreSQL database.** The app has run only on SQLite so far. This is the first thing to check on Neon, before you share the address.
- The production program Gunicorn. It does not run on Windows.
- The real services Render and Vercel.
- A video call between two different networks.
- Online file storage, Gemini, Tesseract, and real payments.

## Still open

- **Uploading files online** stays off until you set up storage (last part of the guide). Everything else works without it.
- **"Forgot password"** needs an e-mail or SMS service.
- **Android:** the sign-in page shows an old demo e-mail that no longer works. I change the Android app only if you allow it.
- The server runs as one process. That is enough for a class, but not for many thousands of visitors.

SMARTCARE is a student prototype. It is not certified healthcare software and not an emergency service.

## Main files

New:
- `render.yaml`, `web/vercel.json`, `backend/constraints.txt`, `docs/deployment_guide.md`
- `backend/tests/test_stage10_deployment.py`, `web/src/dashboards/StaffDashboard.jsx`

Changed:
- `backend/app/`: `__init__.py`, `config/settings.py`, `db/session.py`, `utils/rate_limit.py`, `utils/validation.py`, `utils/security.py`, `services/legacy_store_migration.py`, `services/document_store.py`
- `backend/app/routes/`: `system_routes.py`, `auth_routes.py`, `hospital_routes.py`, `admin_routes.py`, `nationwide_routes.py`, `aggregation_routes.py`
- `web/`: `index.html`, `src/main.jsx`, `src/App.jsx`, `src/services/api.js`, `src/dashboards/RoleDashboards.jsx`
- `.env.example`, `README.md`
- `docs/`: `architecture.md`, `database_design.md`, `testing.md`, `user_manual.md`, `version_control_setup.md`, `dti_project_report.md`, `dti_ppt_and_demo_script.md`, `master_deployment_and_testing.md`
