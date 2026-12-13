import React, { useCallback, useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Circle, MapContainer, Marker, Polyline, Popup, useMap } from "react-leaflet";
import { Crosshair, Map as MapIcon, Minus, Plus, RotateCcw, Search } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { ThemedTileLayer } from "./ThemedTileLayer";

const NEUTRAL_INDIA_CENTER = [22.9734, 78.6569];
const NEUTRAL_INDIA_ZOOM = 5;
const GPS_FOCUS_ZOOM = 14;

function hospitalLeafletIcon(verified, selected, category = "hospital") {
  const label = { diagnostic: "LAB", pharmacy: "Rx", dental: "D+", clinic: "C+", nursing_home: "N+" }[category] || "H+";
  const isClinic = label !== "H+";
  const bg = selected ? "#dc2626" : verified ? "#15803d" : isClinic ? "#6d28d9" : "#2563eb";
  const ring = selected ? "ring-4 ring-red-500/30 scale-110" : "";
  return L.divIcon({
    className: "",
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `<div style="background:${bg}" class="flex h-8 w-8 items-center justify-center rounded-xl border-2 border-white text-white shadow-md font-bold text-[11px] ${ring}">${label}</div>`,
  });
}

function userGpsLeafletIcon() {
  return L.divIcon({
    className: "",
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    html: `<div class="relative flex h-6 w-6 items-center justify-center"><span class="sc-radar-ring absolute inset-0 rounded-full bg-blue-500/45"></span><span class="relative h-4 w-4 rounded-full border-2 border-white bg-blue-600 shadow"></span></div>`,
  });
}

function manualAreaIcon() {
  return L.divIcon({
    className: "",
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    html: `<div class="flex h-7 w-7 items-center justify-center rounded-full border-2 border-white bg-amber-600 text-white shadow-md text-[11px] font-bold">⌖</div>`,
  });
}

function MapViewportController({
  hospitals,
  userCoords,
  manualAreaCoords,
  selectedId,
  routeWaypoints,
  focusTrigger,
  mapInstanceRef,
}) {
  const map = useMap();
  const lastFocusTriggerRef = useRef(0);
  const lastGpsLockRef = useRef(null);

  useEffect(() => {
    mapInstanceRef.current = map;
    // A zoom animation that is still running must not touch the map after it is closed.
    return () => {
      map._animatingZoom = false;
    };
  }, [map, mapInstanceRef]);

  // Center strictly when GPS coordinates first arrive or user explicitly clicks My Current Location / Reset
  useEffect(() => {
    if (!userCoords?.lat || !userCoords?.lng) return;
    const prevKey = lastGpsLockRef.current;
    const currKey = `${userCoords.lat.toFixed(4)},${userCoords.lng.toFixed(4)}`;
    const triggered = focusTrigger !== lastFocusTriggerRef.current;

    if (!manualAreaCoords && (prevKey == null || triggered)) {
      lastGpsLockRef.current = currKey;
      lastFocusTriggerRef.current = focusTrigger;
      map.setView([userCoords.lat, userCoords.lng], GPS_FOCUS_ZOOM, { animate: true });
    }
  }, [map, userCoords, manualAreaCoords, focusTrigger]);

  // Center on manual searched area if user explicitly chose a city/PIN or "Search This Area"
  useEffect(() => {
    if (manualAreaCoords?.lat != null && manualAreaCoords?.lng != null) {
      map.setView([manualAreaCoords.lat, manualAreaCoords.lng], 13, { animate: true });
    }
  }, [map, manualAreaCoords]);

  // Adjust viewport for selected hospital or route, without ever zooming out to all of India when user GPS is locked
  useEffect(() => {
    if (routeWaypoints?.length > 1) {
      const pts = routeWaypoints.map((p) => [p.lat, p.lng]);
      map.fitBounds(L.latLngBounds(pts), { padding: [42, 42], maxZoom: 15 });
      return;
    }

    if (selectedId) {
      const sel = hospitals.find((h) => h.id === selectedId);
      if (sel?.latitude != null && sel?.longitude != null) {
        map.panTo([sel.latitude, sel.longitude], { animate: true });
        return;
      }
    }

    // Only fit all hospital markers automatically when we do NOT have live GPS or manual area focus
    if (!userCoords && !manualAreaCoords) {
      const pts = hospitals
        .filter((h) => h.latitude != null && h.longitude != null)
        .map((h) => [h.latitude, h.longitude]);
      if (pts.length >= 2) {
        map.fitBounds(L.latLngBounds(pts), { padding: [42, 42], maxZoom: 13 });
      } else if (pts.length === 1) {
        map.setView(pts[0], 13);
      }
    }
  }, [map, hospitals, userCoords, manualAreaCoords, selectedId, routeWaypoints]);

  return null;
}

export function SmartMap({
  hospitals = [],
  userCoords = null,
  manualAreaCoords = null,
  locationStatus = "idle",
  selectedId = null,
  routeWaypoints = [],
  alternativeRoutes = [],
  focusTrigger = 0,
  onSelectHospital = null,
  onLocateMe = null,
  onSearchThisArea = null,
  onFindNearby = null,
  onResetToCurrentLocation = null,
  heightClass = "h-[480px]",
}) {
  const { resolved } = useTheme();
  const mapInstanceRef = useRef(null);
  const [tileStatus, setTileStatus] = useState(null);
  const reportTileStatus = useCallback((theme, status) => setTileStatus({ theme, status }), []);
  const reportTileError = useCallback(
    () => reportTileStatus(resolved, "error"),
    [reportTileStatus, resolved]
  );

  const initialCenter =
    userCoords?.lat && userCoords?.lng
      ? [userCoords.lat, userCoords.lng]
      : manualAreaCoords?.lat && manualAreaCoords?.lng
      ? [manualAreaCoords.lat, manualAreaCoords.lng]
      : NEUTRAL_INDIA_CENTER;

  const initialZoom = userCoords?.lat ? GPS_FOCUS_ZOOM : manualAreaCoords?.lat ? 13 : NEUTRAL_INDIA_ZOOM;

  const handleSearchAreaClick = () => {
    const map = mapInstanceRef.current;
    if (!map || !onSearchThisArea) return;
    const c = map.getCenter();
    onSearchThisArea({ lat: Number(c.lat.toFixed(6)), lng: Number(c.lng.toFixed(6)) });
  };

  const handleZoomIn = () => mapInstanceRef.current?.zoomIn();
  const handleZoomOut = () => mapInstanceRef.current?.zoomOut();

  const statusPill = userCoords && !manualAreaCoords
    ? `Your location (within ${userCoords.accuracy || "?"} m)`
    : manualAreaCoords
    ? `Around ${manualAreaCoords.label || "a chosen place"}`
    : locationStatus === "detecting"
    ? "Finding your location..."
    : "Location off";

  return (
    <div className={`relative w-full overflow-hidden rounded-2xl border border-sc-border bg-sc-elevated ${heightClass}`} style={{ minHeight: "340px" }}>
      <MapContainer
        center={initialCenter}
        zoom={initialZoom}
        zoomControl={false}
        attributionControl={true}
        className="h-full w-full z-0"
      >
        <ThemedTileLayer
          theme={resolved}
          onError={reportTileError}
        />
        <MapViewportController
          hospitals={hospitals}
          userCoords={userCoords}
          manualAreaCoords={manualAreaCoords}
          selectedId={selectedId}
          routeWaypoints={routeWaypoints}
          focusTrigger={focusTrigger}
          mapInstanceRef={mapInstanceRef}
        />

        {/* Accuracy radius circle for real GPS */}
        {userCoords?.lat && userCoords?.lng && userCoords?.accuracy > 0 && (
          <Circle
            center={[userCoords.lat, userCoords.lng]}
            radius={Math.min(userCoords.accuracy, 5000)}
            pathOptions={{
              color: "#2563EB",
              fillColor: "#3B82F6",
              fillOpacity: 0.14,
              weight: 1.5,
            }}
          />
        )}

        {/* Blue marker for real GPS coordinates */}
        {userCoords?.lat && userCoords?.lng && (
          <Marker position={[userCoords.lat, userCoords.lng]} icon={userGpsLeafletIcon()} zIndexOffset={950}>
            <Popup>
              <div className="text-xs space-y-0.5">
                <p className="font-bold text-sc-primary">Your location</p>
                <p className="text-[12px]">
                  {userCoords.lat.toFixed(5)}, {userCoords.lng.toFixed(5)}
                </p>
                {userCoords.accuracy && <p className="text-[12px] text-sc-muted">Accuracy: ~{userCoords.accuracy} m</p>}
              </div>
            </Popup>
          </Marker>
        )}

        {/* Distinct marker for manual searched area — never labeled as Live GPS */}
        {manualAreaCoords?.lat && manualAreaCoords?.lng && (
          <Marker position={[manualAreaCoords.lat, manualAreaCoords.lng]} icon={manualAreaIcon()} zIndexOffset={850}>
            <Popup>
              <div className="text-xs space-y-0.5">
                <p className="font-bold text-amber-600">Chosen place</p>
                <p className="text-[12px]">{manualAreaCoords.label || "Middle of the map"}</p>
              </div>
            </Popup>
          </Marker>
        )}

        {hospitals.map((h) => {
          if (h.latitude == null || h.longitude == null) return null;
          const isVer = h.smartcare_verified_data ? h.smartcare_verified_data.is_verified : h.is_verified;
          const isSel = h.id === selectedId;
          const originLat = manualAreaCoords?.lat || userCoords?.lat;
          const originLng = manualAreaCoords?.lng || userCoords?.lng;
          const osmNav =
            originLat != null && originLng != null
              ? `https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=${originLat}%2C${originLng}%3B${h.latitude}%2C${h.longitude}`
              : `https://www.openstreetmap.org/?mlat=${h.latitude}&mlon=${h.longitude}#map=15/${h.latitude}/${h.longitude}`;

          return (
            <Marker
              key={h.id}
              position={[h.latitude, h.longitude]}
              icon={hospitalLeafletIcon(isVer, isSel, h.category || h.facility_category)}
              zIndexOffset={isSel ? 900 : 100}
              eventHandlers={{
                click: () => onSelectHospital?.(h),
              }}
            >
              <Popup>
                <div className="space-y-1 text-xs">
                  <p className="font-bold">{h.name}</p>
                  <p className="text-sc-muted">
                    {h.city || ""} {h.pincode || ""}
                  </p>
                  {h.distance_km != null && <p className="font-semibold">{h.distance_km} km away</p>}
                  <a href={osmNav} target="_blank" rel="noreferrer" className="inline-block font-bold text-sc-primary underline">
                    Directions
                  </a>
                </div>
              </Popup>
            </Marker>
          );
        })}

        {alternativeRoutes?.map((alt, idx) =>
          alt.waypoints?.length > 1 ? (
            <Polyline
              key={`alt-${idx}`}
              positions={alt.waypoints.map((p) => [p.lat, p.lng])}
              pathOptions={{ color: "#64748b", weight: 4, opacity: 0.6, dashArray: "6 8" }}
            />
          ) : null
        )}

        {routeWaypoints?.length > 1 && (
          <Polyline
            positions={routeWaypoints.map((p) => [p.lat, p.lng])}
            pathOptions={{ color: "#2563EB", weight: 5, opacity: 0.92 }}
          />
        )}
      </MapContainer>

      {tileStatus?.theme === resolved && (
        <div role="status" className="absolute left-3 top-12 z-[400] rounded-lg border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] text-sc-muted shadow-sm">
          The map pictures could not be loaded.
        </div>
      )}

      {/* Top Left HUD Pill */}
      <div className="pointer-events-none absolute left-3 top-3 z-[400] flex flex-wrap items-center gap-1.5">
        <span className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-surface/95 px-3 py-1 text-[12px] font-semibold shadow-sm backdrop-blur-md">
          <MapIcon className="h-3.5 w-3.5 text-sc-primary" />
          {statusPill}
        </span>
      </div>

      {/* Top Right Map Actions */}
      <div className="absolute right-3 top-3 z-[400] flex flex-col items-end gap-1.5">
        {onLocateMe && (
          <button
            type="button"
            onClick={onLocateMe}
            className="inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-surface/95 px-3 py-1.5 text-[12px] font-bold text-sc-primary shadow-sm backdrop-blur-md hover:bg-sc-surface"
          >
            <Crosshair className="h-3.5 w-3.5" /> My location
          </button>
        )}
        {onSearchThisArea && (
          <button
            type="button"
            onClick={handleSearchAreaClick}
            className="inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-surface/95 px-3 py-1.5 text-[12px] font-semibold text-sc-text shadow-sm backdrop-blur-md hover:border-sc-primary"
          >
            <Search className="h-3 w-3 text-sc-primary" /> Search this area
          </button>
        )}
      </div>

      {/* Bottom Left Quick Actions (Nearby Hospitals & Reset) */}
      <div className="absolute bottom-3 left-3 z-[400] flex flex-wrap gap-1.5">
        {onFindNearby && (
          <button
            type="button"
            onClick={onFindNearby}
            className="inline-flex items-center gap-1 rounded-full border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] font-bold text-sc-text shadow-sm backdrop-blur-md hover:border-sc-primary"
          >
            Nearby Hospitals
          </button>
        )}
        {onResetToCurrentLocation && (
          <button
            type="button"
            onClick={onResetToCurrentLocation}
            className="inline-flex items-center gap-1 rounded-full border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] font-semibold text-sc-muted shadow-sm backdrop-blur-md hover:text-sc-text"
          >
            <RotateCcw className="h-3 w-3" /> Reset to Current Location
          </button>
        )}
      </div>

      {/* Bottom Right Explicit Zoom Controls */}
      <div className="absolute bottom-8 right-3 z-[400] flex flex-col overflow-hidden rounded-xl border border-sc-border bg-sc-surface/95 shadow-sm backdrop-blur-md">
        <button
          type="button"
          onClick={handleZoomIn}
          aria-label="Zoom in"
          className="flex h-8 w-8 items-center justify-center border-b border-sc-border text-sc-text hover:bg-sc-elevated"
        >
          <Plus className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={handleZoomOut}
          aria-label="Zoom out"
          className="flex h-8 w-8 items-center justify-center text-sc-text hover:bg-sc-elevated"
        >
          <Minus className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
