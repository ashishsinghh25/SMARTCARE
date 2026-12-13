# SMARTCARE: testing

## Run the tests

Folder `D:\DTI PROJECT\backend`:

```powershell
cd "D:\DTI PROJECT\backend"
python -m pytest -q
```

It takes about seven minutes and must end with `passed`. The tests use a new, empty database in a temporary folder. They never touch your real data.

Only one topic:

```powershell
python -m pytest -q tests/test_stage9_features.py
```

## What the tests cover

| File in `backend/tests/` | Topic |
|---|---|
| `test_phase1_auth.py`, `test_phase2_to_7_full.py` and the other older files | Sign-in, hospitals, records, benefits, appointments, emergency, maps, imports |
| `test_stage2_foundation.py` | Settings, database versions, moving the old data |
| `test_stage3_security.py` | Roles, ownership of records, limits, uploads, live connections |
| `test_stage4_dashboards.py` | Dashboards of all roles |
| `test_stage5_hospitals.py` | Hospital profiles, doctors, labels, imports |
| `test_stage6_tracking.py` | Ambulance tracking, real and demo positions, shared links |
| `test_stage7_partners.py` | Labs and pharmacies, prescription rules |
| `test_stage8_records_ai.py` | Health records, sharing, report check, AI, system status |
| `test_stage9_features.py` | Online visits, emergency code, blood donors, insurance, offers, reminders |
| `test_stage10_deployment.py` | Behind a hosting service: health checks, allowed websites, limits, nonsense input |
| `test_stage10_full_round.py` | The addresses no other test used, wrong input at every address, and the problems found in the last test round |
| `test_demo_fleet.py` | The simulated ambulances: movement, choosing and booking, every step of a trip, privacy, live messages, operator controls |
| `test_local_roads.py` | Finding the way on the stored roads: one-way streets, barriers, places outside the area |

## Build the website

Folder `D:\DTI PROJECT\web`:

```powershell
cd "D:\DTI PROJECT\web"
npm run build
```

## Check by hand

The website has no automatic tests of its own in the project. Use the list in `deployment_guide.md`, step 7. It works the same way on your own computer.
