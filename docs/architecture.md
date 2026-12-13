# SMARTCARE: system architecture

## Overview

```text
 Website (React, Vite, Tailwind)          Android app (Kotlin, Compose)
 online: Vercel                           runs against a local server
            \                              /
             \  HTTPS /api/...  +  live connection (Socket.IO)
              \                          /
        Server: Python, Flask, Flask-SocketIO   (online: Render, one process)
              |                |                          |
   SQL database          File storage               Other services
   SQLite locally,       encrypted folder locally,  OpenStreetMap, routing,
   PostgreSQL online     S3-compatible online       optional: Gemini, Razorpay, TURN
   (Neon)                (optional)
```

Video calls go directly from browser to browser (WebRTC). The server only introduces the two sides to each other.

## Parts

| Part | Folder | Task |
|---|---|---|
| Website | `web/` | Pages for all seven roles. Every dashboard is its own file and is loaded only when needed. |
| Server | `backend/app/routes/` | One file per topic: sign-in, hospitals, appointments, ambulance and so on |
| Rules | `backend/app/services/` | The actual work: access control, tracking, consultations, prescriptions |
| Database | `backend/app/db/`, `backend/alembic/` | Tables and their versions (migrations) |
| Tests | `backend/tests/` | Checks of the whole server |
| Android | `android/` | Sign-in, patient page, SOS and location. Not changed since the takeover. |

## Seven roles

Patient, doctor, hospital administrator, ambulance driver, diagnostic centre, pharmacy, and super administrator. Hospital staff can join a hospital with an invitation code. Nobody can register as super administrator.

The website hides what a role may not use, but that is only for comfort. The server checks every request itself: who is asking, which role it is, and whether the record belongs to this person.

## Important decisions

- **One database for everything.** The first version kept data in two places that did not match. Now there is one SQL database. See `database_design.md`.
- **Firebase is optional and switched off.** The code and the rules in `firebase/` still exist, but no data goes there.
- **One server process.** Live tracking, the waiting room and the sign-in limits are kept in its memory. For more processes they would have to move to a shared service such as Redis.
- **Maps without a key.** Leaflet with OpenStreetMap. If no road route is found, a straight line is shown and labelled approximate.
- **Files are encrypted** with their own key before they are stored.

## Honest labels

| Label | Meaning |
|---|---|
| `GENUINE_VERIFIED` | A real place, checked by an administrator with proof |
| `GENUINE_UNVERIFIED` | A real place from a public source, not checked yet |
| `SIMULATED_DEMO` | Invented for showing the app. It can never be verified. |

Connected services show LIVE, DEMO, NOT_CONFIGURED or ERROR. LIVE appears only after a real request has worked.

## Security in short

- Passwords are stored as hashes. Wrong passwords are limited per account and per network address.
- Sign-out makes the session invalid on the server.
- The live connection checks the person before it lets them into a tracking or consultation room.
- The server accepts only websites in `CORS_ORIGINS`, and the website allows only its own scripts.
- In production the server refuses to start with missing or well-known keys.

This is a student project. It has not been checked by an independent security or medical expert and is not certified healthcare software.
