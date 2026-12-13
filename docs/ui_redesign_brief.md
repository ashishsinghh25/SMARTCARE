# SMARTCARE UI/UX redesign: the owner's brief (received 2026-12-12)

Tagline: **One Platform. Complete Healthcare Connectivity.** The owner attached a reference image in the chat; it is
described at the end of this file. It is the primary design reference: use its visual language, do not copy it blindly.

## 1. Design direction
Premium clinical, modern healthcare dashboard. It must not look like a generic template.

| Use | Colour |
|---|---|
| Primary (navy) | `#111827` |
| Background | `#FFFFFF` |
| Secondary background | `#F3F5F9` |
| Accent (blue) | `#2563EB` |
| Success (green) | `#16A36A` |
| Analytics accent (purple) | `#8B5CF6` |
| Emergency (red) | `#DC2626` |

Clean, minimal, professional typography, subtle rounded corners, balanced spacing, soft shadows, restrained gradients,
high-quality icons, smooth hover effects, strong information hierarchy. No excessive animation or glass effect, no random
colours, no needless decoration.

## 2. Sidebar
Logo and branding, Dashboard, Find Hospitals, Find Doctors, Book Appointment, Emergency Services, Ambulance Tracking,
Health Records, Analytics, Notifications, Settings, Help and Support. Responsive mobile navigation.

## 3. Patient dashboard
Personal welcome, search (hospitals, doctors, diseases), current location, nearby hospitals summary, available ambulances,
upcoming appointments, emergency call shortcut, health analytics, nearby hospitals map, quick actions, live ambulance
tracking, upcoming doctor appointments, health records and notifications.

## 4. Analytics
Keep existing graphs and improve them. Patient activity, appointments, hospital statistics, ambulance activity, monthly and
weekly comparisons, tooltips, date filters, clear legends, responsive layouts. Clearly identify simulated data.

## 5. Hospital discovery
Search, location-based discovery, Google Maps integration, photographs, names, addresses, distance, contact, departments,
diseases treated, doctors, consultation costs, appointment availability, verified / unverified status, polished detail pages.
Do not present mock hospitals as genuinely verified hospitals.

## 6. Ambulance tracking
Request ambulance, live map, ambulance / pickup / destination, ETA, status, driver information, booking history. Preserve the
existing Firebase/backend integration and tracking architecture. Do not display fake live tracking as real GPS tracking.

## 7-9. Other dashboards
- Doctor: overview, appointments, patient information, schedules, availability, patient records, analytics, notifications, profile.
- Hospital admin: overview, doctors, staff, appointments, hospital information, departments, beds/availability where
  supported, analytics and reports, emergency coordination, profile settings.
- Super admin: platform statistics, patients, doctors, hospitals, ambulances, verification, system analytics, user activity, settings.

## 10. AI and languages
Preserve the AI assistant. Text, voice, multilingual, accessible controls, clear loading and error states. No fake AI when the
backend integration is unavailable.

## 11. Light and dark mode
Light: white, soft grey surfaces, dark navy text, blue accents. Dark: deep charcoal, dark navy cards, light text, accessible
accents. Every page, chart, modal, dropdown and map container. Persist the choice.

## 12. Responsive
Desktop, laptop, tablet, Android phones, small screens. Proper mobile navigation, cards, tables and charts.

## 13. Strict rules
Inspect first. Do not delete existing features, replace working APIs with dummy data, remove authentication, break role-based
access, remove Google Maps or Firebase integration, break ambulance tracking, remove graphs or analytics, change the backend
architecture unnecessarily, create duplicate components, or add unnecessary dependencies. Keep React, Tailwind and the backend.

## 14. Order of work
1 audit, 2 design system, 3 patient dashboard, 4 hospital discovery + details + doctor discovery, 5 ambulance and emergency,
6 doctor / hospital admin / super admin, 7 light and dark theme, 8 mobile, 9 test APIs/auth/maps/Firebase, 10 fix and verify.

## 15. Expectation
A premium healthcare product fit for a university exhibition: professional, trustworthy, modern, clean, intuitive, fast,
consistent. Usability before decoration. Implement the working UI, not a mock-up.

## The reference image in words
- Near-black navy sidebar with rounded corners: heart logo with a cross, SMARTCARE, tagline, icon + label items, active item
  as a blue gradient pill, red count badge on Notifications, sun/moon switch, a small "Your Health Our Priority" card,
  copyright line.
- Top bar: wide rounded search field, location pill, bell with red count, avatar with name and role.
- Wide hero banner: "Hello, <name>!", one line of text, white pill button "Explore Services", hospital building on the right.
- Four tiles: Nearby Hospitals (blue), Active Ambulances (green), Your Appointments (purple), Emergency 112 (red); each with a
  tinted icon square, a big number and a small sparkline area.
- Row: Health Analytics line chart with 1M / 3M / 6M / 1Y switch, legend and tooltip; Nearby Hospitals map with a hospital
  card; Quick Actions 2 x 2.
- Row: Ambulance Tracking map with ETA; Your Appointments list with "View Details"; Health Records & Alerts list.
- Footer band with trust statements and "About SMARTCARE".

## Where the image cannot be followed literally (honesty rules of the project)
- It shows a real hospital brand, ratings, "248+" and trends: the app shows only numbers and names it really has.
- "Steps / Heart rate / Sleep": SMARTCARE has no wearable data, so the chart uses the patient's real activity in the app.
- "Government Compliant" and "100% Data Privacy" are claims nobody has certified: not shown.
- "Live" is shown only when real GPS positions arrive; demo tracking says DEMO.
