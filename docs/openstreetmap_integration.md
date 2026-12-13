# SMARTCARE — OpenStreetMap + Leaflet + osmdroid Integration Guide

## 1. Architecture Overview (Zero API Key Required)
SMARTCARE replaces Google Maps Platform with open geospatial infrastructure:
- **Web Maps**: `react-leaflet` + `leaflet` rendering OpenStreetMap Standard tiles (`tile.openstreetmap.org`) (in dark mode the same tiles are darkened in the browser) ([SmartMap.jsx](file:///D:/DTI%20PROJECT/web/src/components/SmartMap.jsx), [LiveAmbulanceMap.jsx](file:///D:/DTI%20PROJECT/web/src/components/LiveAmbulanceMap.jsx)).
- **Android Maps**: `org.osmdroid:osmdroid-android` inside Jetpack Compose `AndroidView` with `TileSourceFactory.MAPNIK` and `TilesOverlay.INVERT_COLORS` for dark mode ([MapsAndTrackingScreen.kt](file:///D:/DTI%20PROJECT/android/app/src/main/java/com/smartcare/app/ui/screens/MapsAndTrackingScreen.kt)).
- **Backend Geospatial Service** ([osm_service.py](file:///D:/DTI%20PROJECT/backend/app/services/osm_service.py)):
  - **Overpass API** (`OSM_OVERPASS_URL`) for discovering nearby hospitals, clinics, and diagnostic centres with caching.
  - **Nominatim Geocoder** (`OSM_NOMINATIM_URL`) with required `OSM_USER_AGENT` and 1 req/s rate limiting.
  - **Pluggable Routing (`OSM_ROUTING_PROVIDER`)**: Supports `osrm` (with `alternatives=true` primary + alternative routes), `openrouteservice` (using `ORS_API_KEY`), or, when offline, a straight-line estimate (`straight_line_estimate`) that is labelled APPROXIMATE and never drawn as a road.

## 2. Privacy & Real-Time Ambulance Tracking Safeguards
- Unauthenticated live share links (`GET /api/emergency/track/<trip_id>`) strip `patient_lat` and `patient_lng` (`patient_location_protected: true`) so patient coordinates are never exposed publicly.
- Trip details compute `connectivity_status` (`LIVE`, `SIGNAL_DELAYED`, `CONNECTION_LOST`) and `seconds_since_last_update` to warn patients if an ambulance loses GPS connectivity.
- Real Android GPS (`real_android_gps`) is strictly separated from simulated demonstration data (`DEMO / SIMULATED`).

## 3. Running & Activating Live OSM Services
By default `OSM_ENABLE_EXTERNAL_APIS=false` keeps local tests and offline dev fast. To enable live Overpass, Nominatim, and OSRM queries:
```env
OSM_ENABLE_EXTERNAL_APIS=true
OSM_ROUTING_PROVIDER=osrm
OSM_USER_AGENT=SMARTCARE-YourTeamName/1.0 (contact@yourdomain.edu)
```
Road routes ask `OSRM_BASE_URL` first. If it does not answer, they ask the routers in `OSRM_FALLBACK_URLS` (default: the router of FOSSGIS, the German OpenStreetMap association). The one that answered last is asked first next time.

The free routers do not answer the online server on Render. So the roads within 11 km of Sapthagiri NPS University are part of the project (`backend/data/roads/`, made by `scripts/build_local_roads.py` from OpenStreetMap, ODbL). `app/services/local_roads.py` finds the fastest way on them without any service. The demo ambulances use them first; everything else uses them when no router answers. Traffic and forbidden turns are not known. Outside this area, a straight line is shown and marked APPROXIMATE.

Note: Respect OpenStreetMap Tile Usage Policy, Nominatim's 1 req/sec limit, and OSRM demo server fair-use limits (host your own OSRM/Nominatim/Overpass container for production traffic).
