import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Maximize2, Navigation2, X } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { apiFetch } from "../services/api";
import { createHospitalIcon, createPatientIcon } from "./LiveAmbulanceMap";
import { addThemedTileLayer, closeMap, safe } from "./mapTiles";
import { DemoTag } from "./PartnerUI";

// The SIMULATED ambulance fleet around Sapthagiri NPS University. The server works out every position
// and sends the next seconds ahead; this map only moves the markers along those positions.

const TEAL = "#0d9488";
const AMBER = "#d97706";
const BLUE = "#2563eb";
const RED = "#dc2626";
const GREY = "#64748b";

/** status -> words, marker colour and whether the marker is filled (the shape helps when colours do not). */
export const FLEET_STATUS = {
  available: { label: "Available", color: TEAL, filled: true },
  returning: { label: "Available, driving back", color: TEAL, filled: false },
  assigned: { label: "Assigned", color: AMBER, filled: true },
  to_pickup: { label: "On the way to the patient", color: BLUE, filled: true },
  at_pickup: { label: "At the pickup point", color: BLUE, filled: false },
  to_hospital: { label: "Driving to the hospital", color: RED, filled: true },
  at_hospital: { label: "At the hospital", color: RED, filled: false },
  out_of_service: { label: "Out of service", color: GREY, filled: false },
};
const LEGEND = [
  [TEAL, "Available"],
  [AMBER, "Assigned"],
  [BLUE, "To the patient"],
  [RED, "With the patient"],
  [GREY, "Out of service"],
];

export const kmBetween = (a, b) => Math.round(L.latLng(a.lat, a.lng).distanceTo([b.lat, b.lng]) / 10) / 100;

const VAN = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 10H6M8 8v4"/><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2M9 18h6M19 18h2a1 1 0 0 0 1-1v-3.6a1 1 0 0 0-.2-.6l-3.5-4.3a1 1 0 0 0-.8-.4H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/></svg>';

function unitIcon(unit, selected) {
  const { color, filled } = FLEET_STATUS[unit.status];
  const marked = selected || unit.is_mine;
  const size = marked ? 42 : 32;
  const ring = marked ? `box-shadow:0 0 0 5px ${color}55,0 4px 12px rgb(0 0 0 / .45);` : "box-shadow:0 1px 5px rgb(0 0 0 / .45);";
  const look = filled ? `background:${color};color:#fff;border:2px solid #fff` : `background:#fff;color:${color};border:2.5px solid ${color}`;
  return L.divIcon({
    className: "",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    html: `<div style="position:relative;width:${size}px;height:${size}px">
      <div data-turn style="position:absolute;inset:-7px;transform:rotate(${unit.heading_deg || 0}deg)"><span style="position:absolute;left:50%;top:0;margin-left:-5px;border:5px solid transparent;border-bottom:7px solid ${color};border-top:0"></span></div>
      <div style="position:absolute;inset:0;border-radius:9999px;display:flex;align-items:center;justify-content:center;${look};${ring}">${VAN}</div>
      <span style="position:absolute;left:50%;top:100%;transform:translate(-50%,${marked ? 5 : 1}px);border-radius:5px;background:#0b1526;color:#fff;font:700 11px/1.3 Inter,system-ui,sans-serif;padding:1px 4px">${marked ? safe(unit.id) : safe(unit.id.slice(-2))}</span>
    </div>`,
  });
}

const clusterIcon = (count) =>
  L.divIcon({
    className: "",
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    html: `<div style="width:36px;height:36px;border-radius:10px;background:#0b1526;color:#fff;border:2px solid #fff;box-shadow:0 2px 6px rgb(0 0 0 / .4);display:flex;align-items:center;justify-content:center;font:700 13px Inter,system-ui,sans-serif">${count}</div>`,
  });

const universityIcon = () =>
  L.divIcon({
    className: "",
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    html: `<div style="width:30px;height:30px;border-radius:9px;background:#0b1526;color:#93c5fd;border:2px solid #fff;box-shadow:0 2px 6px rgb(0 0 0 / .4);display:flex;align-items:center;justify-content:center"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10 12 5 2 10l10 5 10-5Z"/><path d="M6 12v5c3 2.5 9 2.5 12 0v-5"/></svg></div>`,
  });

/** Place between two moments: frames are [lat, lng, heading], one every stepSeconds. */
function placeAt(frames, passed) {
  const i = Math.min(Math.floor(passed), frames.length - 1);
  const next = frames[Math.min(i + 1, frames.length - 1)];
  const k = Math.min(1, passed - i);
  return [frames[i][0] + (next[0] - frames[i][0]) * k, frames[i][1] + (next[1] - frames[i][1]) * k, next[2] ?? frames[i][2]];
}

/** Cuts a route at the place of the ambulance: [the part behind it, the part in front of it]. */
export function splitRoute(points, [lat, lng]) {
  const kx = Math.cos((lat * Math.PI) / 180);
  let best = { distance: Infinity, index: 0, at: points[0] };
  for (let i = 0; i < points.length - 1; i += 1) {
    const [ay, ax] = [points[i][0] - lat, (points[i][1] - lng) * kx];
    const [dy, dx] = [points[i + 1][0] - points[i][0], (points[i + 1][1] - points[i][1]) * kx];
    const long = dx * dx + dy * dy;
    const k = long ? Math.min(1, Math.max(0, -(ax * dx + ay * dy) / long)) : 0;
    const distance = Math.hypot(ax + k * dx, ay + k * dy);
    if (distance < best.distance) best = { distance, index: i, at: [points[i][0] + k * dy, points[i][1] + (k * dx) / kx] };
  }
  return [[...points.slice(0, best.index + 1), best.at], [best.at, ...points.slice(best.index + 1)]];
}

const CHIP = "rounded-lg border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] shadow-sm";

/**
 * trip: a running booking with pickup, destination and routes. reference: the university.
 * onPickup(lat, lng): called when somebody clicks on the free map. card: show details of the chosen vehicle on
 * the map. quiet: for the home page, without zooming by the mouse wheel and without the buttons. label: false only where
 * the page itself writes SIMULATED DEMO on the map.
 */
export function DemoFleetMap({ fleet, reference, pickup = null, trip = null, selectedId = null, onSelect, onPickup = null, card = true, quiet = false, label = true, className = "rounded-2xl border border-sc-border", heightClass = "h-[420px] sm:h-[560px]" }) {
  const { resolved } = useTheme();
  const boxRef = useRef(null);
  const mapRef = useRef(null);
  const fixedRef = useRef(null); // university, pickup and hospital
  const roadRef = useRef(null); // routes
  const driveRef = useRef(null); // the two parts of the road that is driven now
  const unitsRef = useRef(new Map()); // id -> { marker, unit, frames, since, offset, look }
  const clustersRef = useRef(null);
  const stateRef = useRef({});
  const [tilesMissing, setTilesMissing] = useState(false);
  const [follow, setFollow] = useState(true);
  stateRef.current = { selectedId, onSelect, onPickup, step: fleet?.step_seconds || 0.5, followId: follow && trip ? trip.ambulance.id : null };
  const selected = fleet?.units.find((u) => u.id === selectedId) || null;
  const withPatient = trip && ["patient_picked_up", "reached_hospital"].includes(trip.status);
  const road = trip?.routes ? (withPatient ? trip.routes.to_hospital : trip.routes.to_pickup) : null;

  const showAll = () => {
    const map = mapRef.current;
    if (!map) return;
    const unit = trip && fleet?.units.find((u) => u.id === trip.ambulance.id);
    const points = trip ? [withPatient ? trip.destination : trip.pickup, unit] : [reference, pickup, ...(fleet?.units || [])];
    const known = [...points.filter((p) => p?.lat != null).map((p) => [p.lat, p.lng]), ...(road || [])];
    if (known.length) map.fitBounds(L.latLngBounds(known), { paddingTopLeft: [quiet ? 22 : 45, label ? (quiet ? 45 : 70) : 150], paddingBottomRight: [quiet ? 22 : 45, quiet ? 30 : 70], maxZoom: 16 });
  };

  // One map and one animation for its whole life.
  useEffect(() => {
    const map = L.map(boxRef.current, { center: [reference.lat, reference.lng], zoom: 13, zoomControl: false, scrollWheelZoom: !quiet, dragging: !(quiet && L.Browser.mobile) });
    L.control.zoom({ position: "bottomright" }).addTo(map);
    mapRef.current = map;
    // Names of places lie under the ambulances (markers: 600), not on top of them.
    Object.assign(map.createPane("placeNames").style, { zIndex: 550, pointerEvents: "none" });
    roadRef.current = L.layerGroup().addTo(map);
    fixedRef.current = L.layerGroup().addTo(map);
    clustersRef.current = L.layerGroup().addTo(map);
    map.on("click", (e) => stateRef.current.onPickup?.(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6))));
    map.on("dragstart", () => setFollow(false));

    const group = () => {
      // Markers that lie on top of each other become one number. A chosen ambulance always stays visible.
      const clusters = [];
      const alone = map.getZoom() >= 16;
      unitsRef.current.forEach((entry, id) => {
        const free = alone || id === stateRef.current.selectedId || entry.unit.is_mine;
        const at = map.latLngToLayerPoint(entry.marker.getLatLng());
        const near = free ? null : clusters.find((c) => !c.free && c.at.distanceTo(at) < 24);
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
          const numbers = members.map((m) => m.unit.id).join(", ");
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
    let slow = 0;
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
      if (now - slow < 400) return;
      slow = now;
      group();
      const drive = driveRef.current;
      const vehicle = drive && unitsRef.current.get(drive.unitId);
      if (vehicle) {
        const at = vehicle.marker.getLatLng();
        const [behind, ahead] = splitRoute(drive.points, [at.lat, at.lng]);
        drive.behind.setLatLngs(behind);
        drive.ahead.setLatLngs(ahead);
        drive.edge.setLatLngs(ahead);
      }
      const followed = unitsRef.current.get(stateRef.current.followId);
      if (followed) map.panInside(followed.marker.getLatLng(), { padding: [Math.min(110, map.getSize().x / 4), Math.min(110, map.getSize().y / 4)] });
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
        const marker = L.marker([unit.lat, unit.lng], { title: `${unit.id} (simulated)`, alt: `Demo ambulance ${unit.id}`, zIndexOffset: 200 });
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
    const underCard = card && map.latLngToContainerPoint(marker.getLatLng()).x < 350;
    map.panInside(marker.getLatLng(), { paddingTopLeft: [40, 60], paddingBottomRight: [40, underCard ? 290 : 40] });
  }, [selectedId, card]);

  // University, area of the fleet, pickup and hospital.
  const radius = fleet?.radius_km;
  useEffect(() => {
    const layer = fixedRef.current;
    if (!layer) return;
    layer.clearLayers();
    L.marker([reference.lat, reference.lng], { icon: universityIcon(), title: reference.name, alt: reference.name, zIndexOffset: 100 }).bindTooltip(safe(reference.name), { permanent: !trip && !quiet, direction: "bottom", offset: [0, 14], pane: "placeNames" }).addTo(layer);
    if (trip) L.marker([trip.destination.lat, trip.destination.lng], { icon: createHospitalIcon(), title: trip.destination.name, alt: "Destination" }).bindPopup(`<strong>${safe(trip.destination.name)}</strong><br/>Destination in the demonstration. The hospital is not contacted.`).addTo(layer);
    const start = trip?.pickup || pickup;
    if (start) L.marker([start.lat, start.lng], { icon: createPatientIcon(), title: "Pickup point", alt: "Pickup point" }).bindPopup(`<strong>Pickup point</strong><br/>${safe(start.label)}`).addTo(layer);
  }, [reference, pickup?.lat, pickup?.lng, trip?.id]);
  useEffect(() => {
    if (pickup && !trip) mapRef.current?.panInside([pickup.lat, pickup.lng], { padding: [70, 70] });
  }, [pickup?.lat, pickup?.lng]);

  // The roads: of a running trip, or of the free ambulance that somebody chose.
  const patrolId = !trip && selected?.is_available ? selected.id : null;
  useEffect(() => {
    const layer = roadRef.current;
    if (!layer) return undefined;
    layer.clearLayers();
    driveRef.current = null;
    const line = (points, look) => L.polyline(points, { interactive: false, lineCap: "round", lineJoin: "round", ...look }).addTo(layer);
    if (road) {
      const dashes = trip.route_is_approximate ? "2 11" : null;
      if (!withPatient) line(trip.routes.to_hospital, { color: GREY, weight: 4, opacity: 0.7, dashArray: "1 9" });
      const behind = line(road, { color: GREY, weight: 5, opacity: 0.45 });
      const edge = line(road, { color: "#ffffff", weight: 10, opacity: resolved === "dark" ? 0.25 : 0.9 });
      const ahead = line(road, { color: withPatient ? RED : "#2f7bff", weight: 6, opacity: 0.95, dashArray: dashes });
      driveRef.current = { unitId: trip.ambulance.id, points: road, behind, edge, ahead };
      return undefined;
    }
    if (!patrolId) return undefined;
    let current = true;
    apiFetch(`/demo-fleet/units/${patrolId}/route`, { auth: false })
      .then((r) => {
        if (!current || r.points.length < 2) return;
        line(r.points, { color: "#ffffff", weight: 8, opacity: resolved === "dark" ? 0.2 : 0.85 });
        line(r.points, { color: "#2f7bff", weight: 4.5, opacity: 0.9, dashArray: r.is_approximate ? "2 11" : null });
      })
      .catch(() => {}); // the vehicle is still shown, only without its road
    return () => {
      current = false;
    };
  }, [road?.length, trip?.id, withPatient, patrolId, resolved]);

  // Show the whole fleet first; show the whole drive when one begins.
  const ready = Boolean(fleet?.units.length);
  useEffect(() => {
    if (!ready) return;
    setFollow(true);
    showAll();
  }, [ready, trip?.id, Boolean(road), withPatient]);

  const from = trip?.pickup || pickup;
  return (
    <div className={`relative isolate w-full overflow-hidden bg-sc-elevated ${className} ${heightClass}`}>
      <div ref={boxRef} className="z-0 h-full w-full" aria-label="Map of the simulated ambulances" />
      <div className="pointer-events-none absolute inset-x-3 top-3 z-[400] flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1.5">
          {label && <p className={`w-fit font-bold text-sc-warning ${CHIP}`}>DEMO MODE: simulated GPS</p>}
          {onPickup && <p className={`w-fit text-sc-muted ${CHIP}`}>Click the map to set the pickup point</p>}
          {tilesMissing && (
            <p role="status" className={`w-fit text-sc-muted ${CHIP}`}>
              The map pictures could not be loaded.
            </p>
          )}
        </div>
        {!quiet && (
          <div className="pointer-events-auto flex gap-1.5">
            {trip && (
              <button type="button" aria-pressed={follow} onClick={() => setFollow(!follow)} className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[12px] font-semibold shadow-sm ${follow ? "border-sc-primary bg-sc-primary text-white" : "border-sc-border bg-sc-surface/95 hover:bg-sc-surface"}`}>
                <Navigation2 className="h-3 w-3" /> Follow
              </button>
            )}
            <button type="button" onClick={showAll} className={`inline-flex items-center gap-1.5 font-semibold hover:bg-sc-surface ${CHIP}`}>
              <Maximize2 className="h-3 w-3" /> Show all
            </button>
          </div>
        )}
      </div>

      {card && selected && !trip ? (
        <section aria-label={`Ambulance ${selected.id}`} className="absolute bottom-3 left-3 right-14 z-[400] max-w-xs rounded-xl border border-sc-border bg-sc-surface p-3.5 text-xs shadow-lg">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-sm font-bold">
                {selected.id} <span className="font-medium text-sc-muted">{selected.vehicle_number}</span>
              </p>
              <p className="font-semibold">{FLEET_STATUS[selected.status].label}</p>
            </div>
            <button type="button" onClick={() => onSelect?.(null)} aria-label="Close" className="rounded-lg p-1 text-sc-muted hover:bg-sc-elevated">
              <X className="h-4 w-4" />
            </button>
          </div>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 [&>dt]:text-sc-muted">
            <dt>Type</dt>
            <dd>{selected.ambulance_type}</dd>
            {selected.driver && (
              <>
                <dt>Driver</dt>
                <dd>{selected.driver.name}</dd>
              </>
            )}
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
                <dd className="tabular-nums">{selected.speed_kmh} km/h</dd>
                <dt>Position</dt>
                <dd className="tabular-nums">
                  {selected.lat.toFixed(5)}, {selected.lng.toFixed(5)}
                </dd>
              </>
            )}
            <dt>Updated</dt>
            <dd className="tabular-nums">{new Date(selected.last_update).toLocaleTimeString("en-IN")}</dd>
          </dl>
          <p className="mt-2">
            <DemoTag show />
          </p>
        </section>
      ) : (
        <ul className={`pointer-events-none absolute bottom-3 left-3 z-[400] gap-x-3 gap-y-1 ${quiet ? "hidden" : "hidden sm:grid"} ${CHIP}`}>
          {LEGEND.map(([color, label]) => (
            <li key={label} className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: color }} /> {label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
