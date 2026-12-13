# SMARTCARE — Google Maps Platform Integration Guide

## 1. APIs, Billing & Licensing (2025/2026 Model)
- **Maps JavaScript API** (`web/src/components/SmartMap.jsx`): Interactive Web maps with light/dark styles, markers, and route polylines. Falls back cleanly to Leaflet when `VITE_GOOGLE_MAPS_API_KEY` is unconfigured.
- **Maps SDK for Android + `maps-compose`** (`android/app/.../MapsAndTrackingScreen.kt`): Native Jetpack Compose `GoogleMap`, `Marker`, `Polyline`, plus Android Fused Location Provider (`LocationTrackingService.kt`).
- **Places API (New)** (`POST https://places.googleapis.com/v1/places:searchNearby` & `places:searchText`): Enforces explicit `X-Goog-FieldMask` headers to avoid unnecessary Pro/Enterprise SKU charges.
- **Routes API v2** (`POST https://routes.googleapis.com/routes/v2:computeRoutes`): Traffic-aware `DRIVE`, `TWO_WHEELER`, `WALK`, and `TRANSIT` routing with encoded polyline decoding.
- **Geocoding API**: Forward & reverse coordinate conversion stored in `hospital_locations`.
- **Navigation SDK Licensing Note**: Turn-by-turn embedded guidance via Google Maps Navigation SDK is an Enterprise SKU requiring commercial licensing & Google Cloud billing approval. SMARTCARE uses standard Maps SDK + `google.navigation:q=lat,lng` deep-link intents to the official Google Maps app for turn-by-turn navigation.

## 2. Key Restrictions & Security
Never share a single unrestricted key across platforms:
1. `GOOGLE_MAPS_SERVER_KEY` (Backend `.env` only): Restrict by Server IP; enable only Places API (New), Routes API, Geocoding API.
2. `VITE_GOOGLE_MAPS_API_KEY` (Web `.env`): Restrict by HTTP Referrer (`https://yourdomain.com/*`); enable only Maps JavaScript API.
3. `ANDROID_MAPS_API_KEY` (Android build env): Restrict by Package Name (`com.smartcare.app`) + SHA-1 fingerprint; enable only Maps SDK for Android.

## 3. PostgreSQL Migration (`003_google_maps_integration.sql`)
```powershell
psql -U postgres -d smartcare -f backend/migrations/003_google_maps_integration.sql
```
Tables: `hospitals` (`google_place_id`), `hospital_locations`, `hospital_place_ids`, `hospital_services`, `ambulance_locations`, `ambulance_requests`, `ambulance_tracking_sessions`, `location_updates`, `route_information`.
