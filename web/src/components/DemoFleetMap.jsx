import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { LocateFixed, X } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { apiFetch } from "../services/api";
import { createHospitalIcon, createPatientIcon } from "./LiveAmbulanceMap";
import { addThemedTileLayer, closeMap, safe } from "./mapTiles";
import { DemoTag } from "./PartnerUI";

// The SIMULATED ambulance fleet around Sapthagiri NPS University. The server works out every position
// and sends the next seconds ahead; this map only moves the markers along those positions.

const AVAILABLE = "#0d9488";
const TO_PATIENT = "#c2410c";
const WITH_PATIENT = "#5b21b6";

/** status -> words, marker colour and whether the marker is filled (the shape helps when colours do not). */
export const FLEET_STATUS = {
  available: { label: "Available", color: AVAILABLE, filled: true },
  returning: { label: "Available, driving back", color: AVAILABLE, filled: false },
  assigned: { label: "Assigned, getting ready", color: TO_PATIENT, filled: false },
  to_pickup: { label: "On the way to the patient", color: TO_PATIENT, filled: true },
  at_pickup: { label: "At the pickup point", color: TO_PATIENT, filled: false },
  to_hospital: { label: "On the way to the hospital", color: WITH_PATIENT, filled: true },
  at_hospital: { label: "At the hospital", color: WITH_PATIENT, filled: false },
};
const LEGEND = [
  [AVAILABLE, "Available"],
  [TO_PATIENT, "Going to the patient"],
  [WITH_PATIENT, "With the patient"],
];

export const kmBetween = (a, b) => Math.round(L.latLng(a.lat, a.lng).distanceTo([b.lat, b.lng]) / 10) / 100;

/** Loads the fleet again every two seconds while the page is visible. */
export function useDemoFleet() {
  const [fleet, setFleet] = useState(null);
  const [error, setError] = useState(null);
  const loadRef = useRef(() => {});
  useEffect(() => {
    let stopped = false;
    let timer = null;
    const load = async () => {
      clearTimeout(timer);
      if (!document.hidden) {
        try {
          const next = await apiFetch("/demo-fleet");
          if (stopped) return;
          setFleet(next);
          setError(null);
          timer = setTimeout(load, next.enabled && next.status === "running" ? 2000 : 5000);
          return;
        } catch (e) {
          if (stopped) return;
          setError(e);
        }
      }
      timer = setTimeout(load, 5000);
    };
    loadRef.current = load;
    load();
    document.addEventListener("visibilitychange", load);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, []);
  return { fleet, error, setFleet, reload: () => loadRef.current() };
}

const shortName = (unit) => unit.vehicle_number.slice(-2);

function unitIcon(unit, selected) {
  const { color, filled } = FLEET_STATUS[unit.status];
  const size = selected || unit.is_mine ? 40 : 32;
  const ring = selected || unit.is_mine ? "box-shadow:0 0 0 4px rgb(37 99 235 / .45),0 2px 6px rgb(0 0 0 / .4);" : "box-shadow:0 1px 4px rgb(0 0 0 / .45);";
  return L.divIcon({
    className: "",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    html: `<div style="position:relative;width:${size}px;height:${size}px">
      <div data-turn style="position:absolute;inset:-7px;transform:rotate(${unit.heading_deg || 0}deg)"><span style="position:absolute;left:50%;top:0;margin-left:-5px;border:5px solid transparent;border-bottom:7px solid ${color};border-top:0"></span></div>
      <div style="position:absolute;inset:0;border-radius:9999px;display:flex;align-items:center;justify-content:center;font:700 ${size > 32 ? 13 : 11}px Inter,system-ui,sans-serif;${filled ? `background:${color};color:#fff;border:2px solid #fff` : `background:#fff;color:${color};border:3px solid ${color}`};${ring}">${shortName(unit)}</div>
    </div>`,
  });
}

const clusterIcon = (count) =>
  L.divIcon({
    className: "",
    iconSize: [38, 38],
    iconAnchor: [19, 19],
    html: `<div style="width:38px;height:38px;border-radius:12px;background:#0f172a;color:#fff;border:2px solid #fff;box-shadow:0 2px 6px rgb(0 0 0 / .4);display:flex;align-items:center;justify-content:center;font:700 13px Inter,system-ui,sans-serif">${count}</div>`,
  });

const universityIcon = () =>
  L.divIcon({
    className: "",
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `<div style="width:34px;height:34px;border-radius:10px;background:#1d4ed8;color:#fff;border:2px solid #fff;box-shadow:0 2px 6px rgb(0 0 0 / .4);display:flex;align-items:center;justify-content:center"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10 12 5 2 10l10 5 10-5Z"/><path d="M6 12v5c3 2.5 9 2.5 12 0v-5"/></svg></div>`,
  });

/** Place between two moments: frames are [lat, lng, heading], one every stepSeconds. */
function placeAt(frames, passed) {
  const i = Math.min(Math.floor(passed), frames.length - 1);
  const next = frames[Math.min(i + 1, frames.length - 1)];
  const k = Math.min(1, passed - i);
  return [frames[i][0] + (next[0] - frames[i][0]) * k, frames[i][1] + (next[1] - frames[i][1]) * k, next[2] ?? frames[i][2]];
}

/**
 * trip: a running booking with pickup, destination and routes. reference: the university.
 * onPickup(lat, lng): called when somebody clicks on the free map.
 */
export function DemoFleetMap({ fleet, reference, pickup = null, trip = null, selectedId = null, onSelect, onPickup = null, heightClass = "h-[420px] sm:h-[560px]" }) {
  const { resolved } = useTheme();
  const boxRef = useRef(null);
  const mapRef = useRef(null);
  const fixedRef = useRef(null); // university, pickup, hospital and routes
  const unitsRef = useRef(new Map()); // id -> { marker, unit, frames, since, offset, look }
  const clustersRef = useRef(null);
  const stateRef = useRef({});
  const [tilesMissing, setTilesMissing] = useState(false);
  stateRef.current = { selectedId, onSelect, onPickup, step: fleet?.step_seconds || 0.5 };
  const selected = fleet?.units.find((u) => u.id === selectedId) || null;

  const showAll = () => {
    const map = mapRef.current;
    if (!map) return;
    const points = trip ? [trip.pickup, trip.destination, ...(fleet?.units.filter((u) => u.id === trip.ambulance.id) || [])] : [reference, ...(fleet?.units || [])];
    const known = points.filter((p) => p?.lat != null).map((p) => [p.lat, p.lng]);
    // On a trip the legend must not cover the pickup point.
    if (known.length) map.fitBounds(L.latLngBounds(known), { paddingTopLeft: [40, 95], paddingBottomRight: [40, trip ? 120 : 40], maxZoom: 15 });
  };

  // One map and one animation for its whole life.
  useEffect(() => {
    const map = L.map(boxRef.current, { center: [reference.lat, reference.lng], zoom: 13, zoomControl: false });
    L.control.zoom({ position: "bottomright" }).addTo(map);
    mapRef.current = map;
    // Names of places lie under the ambulances (markers: 600), not on top of them.
    Object.assign(map.createPane("placeNames").style, { zIndex: 550, pointerEvents: "none" });
    fixedRef.current = L.layerGroup().addTo(map);
    clustersRef.current = L.layerGroup().addTo(map);
    map.on("click", (e) => stateRef.current.onPickup?.(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6))));

    const group = () => {
      // Markers that lie on top of each other become one number. A chosen ambulance always stays visible.
      const clusters = [];
      const alone = map.getZoom() >= 17;
      unitsRef.current.forEach((entry, id) => {
        const free = alone || id === stateRef.current.selectedId || entry.unit.is_mine;
        const at = map.latLngToLayerPoint(entry.marker.getLatLng());
        const near = free ? null : clusters.find((c) => !c.free && c.at.distanceTo(at) < 30);
        if (near) near.members.push(entry);
        else clusters.push({ at, free, members: [entry] });
      });
      const key = clusters.filter((c) => c.members.length > 1).map((c) => c.members.map((m) => m.unit.id).join()).join("|");
      const many = clustersRef.current;
      if (key !== many.key) {
        many.clearLayers();
        many.key = key;
        many.parts = [];
      }
      let n = 0;
      clusters.forEach(({ members }) => {
        const together = members.length > 1;
        members.forEach((m) => {
          if (together === map.hasLayer(m.marker)) together ? m.marker.remove() : m.marker.addTo(map);
        });
        if (!together) return;
        const bounds = L.latLngBounds(members.map((m) => m.marker.getLatLng()));
        if (!many.parts[n]) {
          const numbers = members.map((m) => m.unit.vehicle_number).join(", ");
          many.parts[n] = L.marker(bounds.getCenter(), { icon: clusterIcon(members.length), title: `${members.length} ambulances: ${numbers}`, alt: `${members.length} demo ambulances close together` })
            .on("click", (e) => map.fitBounds(L.latLngBounds(e.target.members.map((m) => m.marker.getLatLng())), { padding: [60, 60], maxZoom: 17 }))
            .addTo(many);
          many.parts[n].members = members;
        }
        many.parts[n].setLatLng(bounds.getCenter());
        n += 1;
      });
    };

    let frame = 0;
    let drawn = 0;
    let grouped = 0;
    const draw = (now) => {
      frame = requestAnimationFrame(draw);
      if (now - drawn < 45 || map._animatingZoom) return;
      drawn = now;
      unitsRef.current.forEach((entry) => {
        const passed = Math.max(0, now - entry.since) / 1000;
        const [lat, lng, heading] = placeAt(entry.frames, passed / stateRef.current.step);
        // A small difference to the last drawn place is evened out within a second instead of jumping.
        const rest = Math.max(0, 1 - passed);
        entry.marker.setLatLng([lat + entry.offset[0] * rest, lng + entry.offset[1] * rest]);
        const arrow = entry.marker.getElement()?.querySelector("[data-turn]");
        if (arrow) arrow.style.transform = `rotate(${heading}deg)`;
      });
      if (now - grouped > 500) {
        grouped = now;
        group();
      }
    };
    frame = requestAnimationFrame(draw);
    map.on("zoomend", group);

    return () => {
      cancelAnimationFrame(frame);
      unitsRef.current.clear();
      closeMap(map);
      mapRef.current = null;
    };
    // The university does not move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => addThemedTileLayer(mapRef.current, resolved, { onError: () => setTilesMissing(true) }), [resolved]);

  // New positions from the server.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !fleet) return;
    const now = performance.now();
    const seen = new Set();
    fleet.units.forEach((unit) => {
      if (unit.lat == null) return;
      seen.add(unit.id);
      let entry = unitsRef.current.get(unit.id);
      if (!entry) {
        const marker = L.marker([unit.lat, unit.lng], { title: `${unit.vehicle_number} (simulated)`, alt: `Demo ambulance ${unit.vehicle_number}`, zIndexOffset: 200 });
        marker.on("click", () => stateRef.current.onSelect?.(unit.id));
        entry = { marker };
        unitsRef.current.set(unit.id, entry);
      }
      const look = `${unit.status}|${unit.id === selectedId}|${unit.is_mine}`;
      if (look !== entry.look) entry.marker.setIcon(unitIcon(unit, unit.id === selectedId)).setZIndexOffset(unit.id === selectedId || unit.is_mine ? 900 : 200);
      const shown = entry.look ? entry.marker.getLatLng() : L.latLng(unit.lat, unit.lng);
      const far = shown.distanceTo([unit.lat, unit.lng]) > 1500; // after a reset
      Object.assign(entry, {
        unit,
        look,
        frames: [[unit.lat, unit.lng, unit.heading_deg], ...unit.path],
        since: now,
        offset: far ? [0, 0] : [shown.lat - unit.lat, shown.lng - unit.lng],
      });
    });
    unitsRef.current.forEach((entry, id) => {
      if (!seen.has(id)) {
        entry.marker.remove();
        unitsRef.current.delete(id);
      }
    });
  }, [fleet, selectedId]);

  // The information card lies at the bottom left; move the map when it would hide the chosen ambulance.
  useEffect(() => {
    const map = mapRef.current;
    const marker = unitsRef.current.get(selectedId)?.marker;
    if (!map || !marker) return;
    const underCard = map.latLngToContainerPoint(marker.getLatLng()).x < 350;
    map.panInside(marker.getLatLng(), { paddingTopLeft: [40, 60], paddingBottomRight: [40, underCard ? 270 : 40] });
  }, [selectedId]);

  // University, area of the fleet, pickup, hospital and the two roads of a running trip.
  const radius = fleet?.radius_km;
  const routes = trip?.routes;
  useEffect(() => {
    const layer = fixedRef.current;
    if (!layer) return;
    layer.clearLayers();
    L.marker([reference.lat, reference.lng], { icon: universityIcon(), title: reference.name, alt: reference.name, zIndexOffset: 100 }).bindTooltip(safe(reference.name), { permanent: true, direction: "bottom", offset: [0, 16], pane: "placeNames" }).addTo(layer);
    if (radius) L.circle([reference.lat, reference.lng], { radius: radius * 1000, color: "#1d4ed8", weight: 1.5, opacity: 0.5, dashArray: "4 8", fill: false, interactive: false }).addTo(layer);
    const line = (points, color) =>
      L.polyline(points, trip.route_is_approximate ? { color: "#64748b", weight: 3, dashArray: "4 10", interactive: false } : { color, weight: 5, opacity: 0.75, interactive: false }).addTo(layer);
    if (routes) {
      if (["accepted", "on_the_way"].includes(trip.status)) line(routes.to_pickup, TO_PATIENT);
      line(routes.to_hospital, WITH_PATIENT);
    }
    if (trip) L.marker([trip.destination.lat, trip.destination.lng], { icon: createHospitalIcon(), title: trip.destination.name, alt: "Destination" }).bindPopup(`<strong>${safe(trip.destination.name)}</strong><br/>Destination in the demonstration. The hospital is not contacted.`).addTo(layer);
    const start = trip?.pickup || pickup;
    if (start) L.marker([start.lat, start.lng], { icon: createPatientIcon(), title: "Pickup point", alt: "Pickup point" }).bindPopup(`<strong>Pickup point</strong><br/>${safe(start.label)}`).addTo(layer);
  }, [reference, radius, pickup?.lat, pickup?.lng, trip?.id, trip?.status, Boolean(routes)]);

  // Show the whole fleet first; show the whole trip when one begins.
  const ready = Boolean(fleet?.units.length);
  useEffect(() => {
    if (ready) showAll();
  }, [ready, trip?.id, Boolean(routes)]);

  const from = trip?.pickup || pickup;
  return (
    <div className={`relative isolate w-full overflow-hidden rounded-2xl border border-sc-border bg-sc-elevated ${heightClass}`}>
      <div ref={boxRef} className="z-0 h-full w-full" aria-label="Map of the simulated ambulances" />
      <div className="pointer-events-none absolute inset-x-3 top-3 z-[400] flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1.5">
          <p className="w-fit rounded-full border border-sc-border bg-sc-surface/95 px-3 py-1.5 text-[12px] font-bold text-sc-warning shadow-sm">DEMO GPS: simulated ambulances</p>
          {onPickup && <p className="w-fit rounded-full border border-sc-border bg-sc-surface/95 px-3 py-1.5 text-[12px] text-sc-muted shadow-sm">Click the map to set the pickup point</p>}
          {tilesMissing && <p role="status" className="w-fit rounded-lg border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] text-sc-muted">The map pictures could not be loaded.</p>}
        </div>
        <button type="button" onClick={showAll} className="pointer-events-auto inline-flex items-center gap-1.5 rounded-xl border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] font-semibold shadow-sm hover:bg-sc-surface">
          <LocateFixed className="h-3 w-3" /> Show all
        </button>
      </div>

      {selected ? (
        <section aria-label={`Ambulance ${selected.vehicle_number}`} className="absolute bottom-3 left-3 right-14 z-[400] max-w-xs rounded-2xl border border-sc-border bg-sc-surface p-3.5 text-xs shadow-lg">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-sm font-bold">{selected.vehicle_number}</p>
              <p className="font-semibold" style={{ color: "var(--sc-text-secondary)" }}>{FLEET_STATUS[selected.status].label}</p>
            </div>
            <button type="button" onClick={() => onSelect?.(null)} aria-label="Close" className="rounded-lg p-1 text-sc-muted hover:bg-sc-elevated">
              <X className="h-4 w-4" />
            </button>
          </div>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 [&>dt]:text-sc-muted">
            <dt>Type</dt>
            <dd>{selected.ambulance_type}</dd>
            <dt>Driver</dt>
            <dd>{selected.driver.name}</dd>
            <dt>Area</dt>
            <dd>{selected.area}</dd>
            {selected.lat != null && (
              <>
                {from && (
                  <>
                    <dt>Distance</dt>
                    <dd>{kmBetween(selected, from)} km from the pickup point (straight line)</dd>
                  </>
                )}
                <dt>Speed</dt>
                <dd>{selected.speed_kmh} km/h</dd>
                <dt>Position</dt>
                <dd className="tabular-nums">
                  {selected.lat.toFixed(5)}, {selected.lng.toFixed(5)}
                </dd>
              </>
            )}
            {selected.booking_id && (
              <>
                <dt>Booking</dt>
                <dd>{selected.booking_id}</dd>
                <dt>Going to</dt>
                <dd>{selected.destination}</dd>
                {selected.eta_minutes > 0 && (
                  <>
                    <dt>Arrives in</dt>
                    <dd>{selected.eta_minutes} min (simulated)</dd>
                  </>
                )}
              </>
            )}
            <dt>Updated</dt>
            <dd>{new Date(selected.last_update).toLocaleTimeString("en-IN")}</dd>
          </dl>
          <p className="mt-2">
            <DemoTag show />
          </p>
        </section>
      ) : (
        <ul className="pointer-events-none absolute bottom-3 left-3 z-[400] space-y-1 rounded-xl border border-sc-border bg-sc-surface/95 px-3 py-2 text-[12px] shadow-sm">
          {LEGEND.map(([color, label]) => (
            <li key={label} className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full border border-white" style={{ background: color }} /> {label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
