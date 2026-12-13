# SMARTCARE: new design (report)

Finished on 2026-12-12. The request is saved in `docs/ui_redesign_brief.md`.

## What changed for the people who use it

- One common look for all pages: sidebar, top bar with search, cards, charts, light and dark theme.
- Every dashboard page has its own web address, so Refresh and the Back button work.
- Each part of a page loads on its own. If one part fails, it shows an error with "Try again" and the rest still works.
- The patient home page shows real hospitals near you, upcoming visits, an ambulance overview and a map.
- Simulated data is marked SIMULATED DEMO, and demo vehicles are marked DEMO GPS.
- Texts are short and written in plain language.

No feature was removed. The framework (React, Tailwind, Flask) is the same.

## Problems found and fixed on the way

| Problem | Fix |
|---|---|
| The public ambulance list showed names and positions of real drivers. | Visitors who are not signed in no longer get names, phone numbers, trips or positions of real vehicles. A test covers this. |
| Any text sent as a sign-in token was enough to see driver phone numbers. | The token is really checked now. |
| The public hospital list contained the staff invite codes. | Removed from the list. A real hospital that already used its code should get a new one. |
| The demo hospital's dashboard could show appointment details of a person with a real account. | Closed. Demo accounts never see such details. |
| The patient home page said the nearest hospital is 14.5 km away although a real one is close. | It uses the real directory now. |
| A free visit (fee 0) was not handled correctly. | Fixed. |
| Staff saw forms that the server always refused. | These forms are now on the hospital admin's pages, where they work. |
| Some times were shown 5.5 hours wrong. | Fixed. |
| Live updates were refused on any web address that was not in the settings list. This would have broken live tracking after the deployment. | Fixed. |
| A hospital could not see drivers who joined with its staff code. | Fixed. |
| A hospital without a map position could never receive an ambulance. | The registration form asks for the position now. |
| A hospital name could have run as a script inside a map pop-up. | Pop-up texts are treated as plain text only. |
| Dark maps came from an unknown third-party website. | Dark maps now use the normal OpenStreetMap tiles, darkened in the browser. |
| Long names made some pages wider than a phone screen. | General rule added, all pages checked. |

## Checks

| Check | Result |
|---|---|
| All 73 pages on a computer screen | 73 of 73 passed |
| All 73 pages in dark mode, including readable contrast | 73 of 73 passed |
| All pages on a phone (390 px wide) | 71 of 73 passed first. After the fix, the affected groups (public, patient, pharmacy) passed 30 of 30. |
| One working day through the real screens: hospital, doctor, nurse, driver, patient | 47 of 47 steps passed |
| Backend tests at that time | 180 passed |

The checks ran on a copy of the database with fictional accounts.

## Known limits

- The website is one JavaScript file of about 940 kB. It should be split before the website goes online (Stage 10).
- The Android app was not changed. It needs your approval first.
