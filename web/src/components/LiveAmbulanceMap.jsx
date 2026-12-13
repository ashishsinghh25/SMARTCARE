import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Crosshair, LocateFixed, Navigation, Radio } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { addThemedTileLayer, closeMap, gpsWords, safe } from "./mapTiles";

function createAmbulanceIcon(heading = 0, isDispatched = true, vehicle = "") {
  const ring = isDispatched
    ? `<span class="sc-radar-ring absolute inset-0 rounded-full bg-red-500/45"></span>`
    : "";
  const bg = isDispatched ? "#dc2626" : "#2563eb";
  return L.divIcon({
    className: "sc-amb-marker",
    iconSize: [44, 44],
    iconAnchor: [22, 22],
    html: `
      <div class="relative flex h-11 w-11 items-center justify-center">
        ${ring}
        <div style="transform: rotate(${Number(heading) || 0}deg); transition: transform 0.5s ease;" class="relative flex h-9 w-9 items-center justify-center rounded-full border-2 border-white shadow-lg" title="${safe(vehicle)}">
          <div style="background:${bg}" class="flex h-full w-full items-center justify-center rounded-full text-white">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
              <polygon points="12 2 19 21 12 17 5 21 12 2"></polygon>
            </svg>
          </div>
        </div>
      </div>
    `,
  });
}

export function createPatientIcon() {
  return L.divIcon({
    className: "",
    iconSize: [38, 38],
    iconAnchor: [19, 19],
    html: `
      <div class="relative flex h-9 w-9 items-center justify-center">
        <span class="sc-radar-ring absolute inset-0 rounded-full bg-rose-500/50"></span>
        <span class="relative flex h-5 w-5 items-center justify-center rounded-full border-2 border-white bg-rose-600 shadow-md">
          <span class="h-1.5 w-1.5 rounded-full bg-white"></span>
        </span>
      </div>
    `,
  });
}

export function createHospitalIcon() {
  return L.divIcon({
    className: "",
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `
      <div class="flex h-8 w-8 items-center justify-center rounded-xl border-2 border-white bg-green-700 text-white shadow-md font-bold text-xs">
        H+
      </div>
    `,
  });
}

const isSimulated = (a) => a.is_mock_data || a.gps_source === "simulated_demo" || a.gps_label === "DEMO / SIMULATED";

/** Says how many of the shown ambulances are real, so a demo vehicle is never taken for a real one. */
function fleetLabel(ambulances) {
  const shown = ambulances.filter((a) => a.lat != null && a.lng != null);
  const demo = shown.filter(isSimulated).length;
  const real = shown.length - demo;
  if (!shown.length) return "No ambulance on the map";
  if (!real) return "DEMO GPS: simulated ambulances";
  return `${real} real${demo ? `, ${demo} simulated (DEMO GPS)` : ` ambulance${real === 1 ? "" : "s"}`}`;
}

export function LiveAmbulanceMap({
  trip = null,
  ambulances = [],
  hospitals = [],
  pickupCoords = null,
  userCoords = null,
  onSelectPickup = null,
  onLocateMe = null,
  heightClass = "h-[420px]",
  interactive = true,
  showHud = true,
  onSelectAmbulance = null,
}) {
  const { resolved } = useTheme();
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);
  const [followUnit, setFollowUnit] = useState(true);
  const [hasFitted, setHasFitted] = useState(false);
  const [tileStatus, setTileStatus] = useState(null);
  // The ambulance marker lives outside the layer group so it can glide between two real GPS fixes
  // (a visual transition under one second; no extra coordinates are stored or reported).
  const ambMarkerRef = useRef(null);
  const animFrameRef = useRef(null);

  const animateMarkerTo = (marker, target, duration = 900) => {
    const start = marker.getLatLng();
    cancelAnimationFrame(animFrameRef.current);
    if (!start || start.distanceTo(target) > 2000 || start.equals(target)) {
      marker.setLatLng(target);
      return;
    }
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / duration);
      marker.setLatLng([start.lat + (target.lat - start.lat) * k, start.lng + (target.lng - start.lng) * k]);
      if (k < 1) animFrameRef.current = requestAnimationFrame(step);
    };
    animFrameRef.current = requestAnimationFrame(step);
  };

  const removeAmbulanceMarker = () => {
    cancelAnimationFrame(animFrameRef.current);
    if (ambMarkerRef.current) {
      ambMarkerRef.current.remove();
      ambMarkerRef.current = null;
    }
  };

  // Initialize Leaflet map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const initialCenter = trip?.ambulance_lat
      ? [trip.ambulance_lat, trip.ambulance_lng]
      : userCoords?.lat && userCoords?.lng
      ? [userCoords.lat, userCoords.lng]
      : pickupCoords?.lat && pickupCoords?.lng
      ? [pickupCoords.lat, pickupCoords.lng]
      : [22.9734, 78.6569];
    const initialZoom = trip?.ambulance_lat || userCoords?.lat || pickupCoords?.lat ? 14 : 5;

    const map = L.map(containerRef.current, {
      center: initialCenter,
      zoom: initialZoom,
      zoomControl: false,
      dragging: interactive,
      scrollWheelZoom: interactive,
      doubleClickZoom: interactive,
      attributionControl: true,
    });

    if (interactive) {
      L.control.zoom({ position: "bottomright" }).addTo(map);
    }

    const layerGroup = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = layerGroup;

    return () => {
      cancelAnimationFrame(animFrameRef.current);
      ambMarkerRef.current = null;
      closeMap(map);
      mapRef.current = null;
      layerGroupRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Handle click-to-set pickup coordinate
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !onSelectPickup) return;
    const handler = (e) => {
      onSelectPickup(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6)));
    };
    map.on("click", handler);
    return () => map.off("click", handler);
  }, [onSelectPickup]);

  // Replace only the tile layer when the theme changes; markers and map viewport remain intact.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const cleanup = addThemedTileLayer(map, resolved, {
      onError: () => setTileStatus({ theme: resolved, status: "error" }),
    });
    return cleanup;
  }, [resolved]);

  const fitMapToContent = () => {
    const map = mapRef.current;
    if (!map) return;
    const points = [];
    if (trip) {
      if (trip.ambulance_lat && trip.ambulance_lng) points.push([trip.ambulance_lat, trip.ambulance_lng]);
      if (trip.patient_lat && trip.patient_lng) points.push([trip.patient_lat, trip.patient_lng]);
      if (trip.hospital_lat && trip.hospital_lng) points.push([trip.hospital_lat, trip.hospital_lng]);
    } else {
      if (userCoords?.lat && userCoords?.lng) points.push([userCoords.lat, userCoords.lng]);
      if (pickupCoords?.lat && pickupCoords?.lng) points.push([pickupCoords.lat, pickupCoords.lng]);
      ambulances.forEach((a) => a.lat && a.lng && points.push([a.lat, a.lng]));
      hospitals.forEach((h) => h.lat && h.lng && points.push([h.lat, h.lng]));
    }
    if (points.length >= 2) {
      map.fitBounds(L.latLngBounds(points), { padding: [46, 46], maxZoom: 15 });
    } else if (points.length === 1) {
      map.setView(points[0], 14);
    }
  };

  // Render markers and routes
  useEffect(() => {
    const map = mapRef.current;
    const lg = layerGroupRef.current;
    if (!map || !lg) return;
    lg.clearLayers();
    if (!trip || !(trip.ambulance_lat && trip.ambulance_lng)) removeAmbulanceMarker();

    if (trip) {
      // Draw routes. An APPROXIMATE straight-line estimate is drawn grey and dashed, never like a road.
      const approxStyle = { color: "#64748b", weight: 3, opacity: 0.8, dashArray: "4 10" };
      if (trip.route_to_patient?.length > 1) {
        const pts1 = trip.route_to_patient.map((p) => [p.lat, p.lng]);
        L.polyline(pts1, trip.route_is_approximate ? approxStyle : {
          color: "#dc2626",
          weight: 4,
          opacity: 0.85,
          dashArray: "8 8",
        }).addTo(lg);
      }
      if (trip.route_to_hospital?.length > 1) {
        const pts2 = trip.route_to_hospital.map((p) => [p.lat, p.lng]);
        L.polyline(pts2, trip.route_is_approximate ? approxStyle : {
          color: "#15803d",
          weight: 4,
          opacity: 0.75,
        }).addTo(lg);
      }

      // Patient pickup marker
      if (trip.patient_lat && trip.patient_lng) {
        L.marker([trip.patient_lat, trip.patient_lng], { icon: createPatientIcon() })
          .bindPopup(`<strong>Pick-up point of the patient</strong><br/>${trip.patient_lat.toFixed(4)}, ${trip.patient_lng.toFixed(4)}`)
          .addTo(lg);
      }

      // Destination hospital marker
      if (trip.hospital_lat && trip.hospital_lng) {
        L.marker([trip.hospital_lat, trip.hospital_lng], { icon: createHospitalIcon() })
          .bindPopup(`<strong>${safe(trip.hospital_name || "Hospital")}</strong><br/>The ambulance goes here`)
          .addTo(lg);
      }

      // Live Ambulance marker
      if (trip.ambulance_lat && trip.ambulance_lng) {
        const target = L.latLng(trip.ambulance_lat, trip.ambulance_lng);
        const icon = createAmbulanceIcon(trip.heading_deg || 0, true, trip.vehicle_number);
        const speedText = trip.speed_kmh == null ? "not reported" : `${Math.round(trip.speed_kmh)} km/h`;
        if (!ambMarkerRef.current) {
          ambMarkerRef.current = L.marker(target, { icon, zIndexOffset: 1000 }).addTo(map);
        } else {
          ambMarkerRef.current.setIcon(icon);
          animateMarkerTo(ambMarkerRef.current, target);
        }
        ambMarkerRef.current.bindPopup(
          `<strong>${safe(trip.vehicle_number || "Ambulance")}</strong><br/>${safe(trip.ambulance_type)}<br/>Speed: ${speedText}<br/>${safe(gpsWords(trip.gps_label))}`
        );
        if (trip.accuracy_m > 0) {
          L.circle(target, { radius: Math.min(trip.accuracy_m, 3000), color: "#2563EB", fillColor: "#3B82F6", fillOpacity: 0.08, weight: 1 }).addTo(lg);
        }

        if (followUnit && hasFitted) {
          map.panTo(target, { animate: true, duration: 0.65 });
        }
      }

      if (!hasFitted) {
        fitMapToContent();
        setHasFitted(true);
      }
      return;
    }

    // Fleet / Picker overview mode
    if (userCoords?.lat && userCoords?.lng) {
      if (userCoords.accuracy > 0) {
        L.circle([userCoords.lat, userCoords.lng], {
          radius: Math.min(userCoords.accuracy, 5000),
          color: "#2563EB",
          fillColor: "#3B82F6",
          fillOpacity: 0.14,
          weight: 1.5,
        }).addTo(lg);
      }
      L.circleMarker([userCoords.lat, userCoords.lng], {
        radius: 7,
        color: "#ffffff",
        weight: 2,
        fillColor: "#2563EB",
        fillOpacity: 1,
      })
        .bindPopup("<strong>You are here</strong>")
        .addTo(lg);
    }
    if (pickupCoords?.lat && pickupCoords?.lng) {
      L.marker([pickupCoords.lat, pickupCoords.lng], { icon: createPatientIcon() })
        .bindPopup("<strong>Chosen pick-up point</strong>")
        .addTo(lg);
    }

    hospitals.forEach((h) => {
      if (h.lat == null || h.lng == null) return;
      L.marker([h.lat, h.lng], { icon: createHospitalIcon() })
        .bindPopup(`<strong>${safe(h.name)}</strong><br/>${safe((h.facilities || []).slice(0, 3).join(", "))}`)
        .addTo(lg);
    });

    ambulances.forEach((a) => {
      if (a.lat == null || a.lng == null) return;
      const busy = a.is_available === false;
      const simulated = isSimulated(a);
      const m = L.marker([a.lat, a.lng], {
        icon: createAmbulanceIcon(a.heading_deg || 0, busy, a.vehicle_number),
      })
        .bindPopup(
          `<strong>${safe(a.vehicle_number)}</strong><br/>${safe(a.ambulance_type)}<br/>Status: ${
            busy ? "On a trip" : "Available"
          }${a.station_area ? `<br/>Area: ${safe(a.station_area)}` : ""}${simulated ? "<br/><strong>SIMULATED DEMO, not a real ambulance</strong>" : ""}`
        )
        .addTo(lg);
      if (onSelectAmbulance) {
        m.on("click", () => onSelectAmbulance(a));
      }
    });

    if (userCoords?.lat && userCoords?.lng && !trip && !hasFitted) {
      map.setView([userCoords.lat, userCoords.lng], 14, { animate: true });
      setHasFitted(true);
    } else if (!hasFitted && (ambulances.length || hospitals.length || pickupCoords)) {
      fitMapToContent();
      setHasFitted(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trip, ambulances, hospitals, pickupCoords, userCoords, followUnit]);

  const activeLat = trip?.ambulance_lat ?? pickupCoords?.lat;
  const activeLng = trip?.ambulance_lng ?? pickupCoords?.lng;

  return (
    <div className={`relative w-full overflow-hidden rounded-2xl border border-sc-border bg-sc-elevated ${heightClass}`}>
      <div ref={containerRef} className="h-full w-full z-0" />

      {tileStatus?.theme === resolved && (
        <div role="status" className="absolute left-3 top-12 z-[400] rounded-lg border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] text-sc-muted shadow-sm">
          The map pictures could not be loaded.
        </div>
      )}

      {showHud && (
        <>
          {/* Signal on the left, map buttons on the right; on a narrow map the buttons go below. */}
          <div className="pointer-events-none absolute inset-x-3 top-3 z-[400] flex flex-wrap items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-sc-border bg-sc-surface/90 px-3 py-1.5 text-[12px] font-semibold shadow-sm backdrop-blur-md">
                <span className="relative flex h-2 w-2">
                  {/* Pulse only when the signal is live; amber = stale, red = lost, grey = no GPS yet. */}
                  {trip?.signal === "LIVE" && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-75" />}
                  <span className={`relative inline-flex h-2 w-2 rounded-full ${
                    trip?.signal === "LIVE" ? "bg-emerald-500" : trip?.signal === "STALE" ? "bg-amber-500" : trip?.signal === "LOST" ? "bg-red-500" : "bg-slate-400"
                  }`} />
                </span>
                <Radio className="h-3.5 w-3.5 text-sc-primary" />
                <span>{trip ? gpsWords(trip.gps_label) || "DEMO GPS (simulated)" : fleetLabel(ambulances)}</span>
              </div>
              {onSelectPickup && !trip && (
                <div className="rounded-full border border-sc-border bg-sc-surface/90 px-3 py-1.5 text-[12px] font-medium text-sc-muted shadow-sm backdrop-blur-md">
                  Click the map to set the pickup point
                </div>
              )}
            </div>

            {interactive && (
              <div className="pointer-events-auto ml-auto flex items-center gap-1.5">
                {onLocateMe && (
                  <button
                    type="button"
                    onClick={onLocateMe}
                    className="inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-surface/90 px-2.5 py-1.5 text-[12px] font-bold text-sc-primary shadow-sm backdrop-blur-md hover:bg-sc-surface"
                  >
                    <Crosshair className="h-3 w-3" /> My location
                  </button>
                )}
                {trip && (
                  <button
                    type="button"
                    onClick={() => setFollowUnit((v) => !v)}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[12px] font-semibold shadow-sm backdrop-blur-md transition ${
                      followUnit
                        ? "border-sc-primary bg-sc-primary text-white"
                        : "border-sc-border bg-sc-surface/90 text-sc-text hover:bg-sc-surface"
                    }`}
                  >
                    <Navigation className="h-3 w-3" /> Follow
                  </button>
                )}
                <button
                  type="button"
                  onClick={fitMapToContent}
                  className="inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-surface/90 px-2.5 py-1.5 text-[12px] font-semibold text-sc-text shadow-sm backdrop-blur-md hover:bg-sc-surface"
                >
                  <LocateFixed className="h-3 w-3" /> Show all
                </button>
              </div>
            )}
          </div>

          {/* Bottom-left telemetry readout */}
          {activeLat != null && activeLng != null && (
            <div className="pointer-events-none absolute bottom-3 left-3 z-[400] inline-flex items-center gap-3 rounded-xl border border-sc-border bg-sc-surface/90 px-3 py-1.5 text-[12px] shadow-sm backdrop-blur-md">
              <span className="inline-flex items-center gap-1 text-sc-muted">
                <Crosshair className="h-3 w-3 text-sc-primary" />
                {Number(activeLat).toFixed(4)}°N, {Number(activeLng).toFixed(4)}°E
              </span>
              {trip && (
                <>
                  <span className="text-sc-border">|</span>
                  <span className="font-semibold text-sc-text">{trip.speed_kmh == null ? "Speed not known" : `${Math.round(trip.speed_kmh)} km/h`}</span>
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
