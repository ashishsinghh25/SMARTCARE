import React, { useCallback, useEffect, useState } from "react";
import { io } from "socket.io-client";
import { Ambulance, BellRing, CircleDot, Droplet, LayoutDashboard, Pause, Play, Siren, SkipForward, TicketCheck, UserCog, WifiOff } from "lucide-react";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { BloodDonors } from "../components/BloodDonors";
import { DashboardShell } from "../components/DashboardShell";
import { DispatchTimeline } from "../components/DispatchTimeline";
import { UnitList } from "../components/Fleet";
import { HospitalAmbulanceBookings } from "../components/HospitalAmbulanceBookings";
import { LiveAmbulanceMap } from "../components/LiveAmbulanceMap";
import { OfferCheck } from "../components/OfferCheck";
import { Card, DemoTag, LoadProblems, MetricTile, NotificationsPanel, plainButton, primaryButton, StatusPill, useAction, words } from "../components/PartnerUI";
import { ActionMessage } from "../components/StatusViews";
import { useTab } from "../hooks/useTab";
import { apiFetch, getSocketUrl, getToken } from "../services/api";

const PAGES = {
  overview: ["Dashboard", <LayoutDashboard />, null, "Ambulance fleet", "Where the ambulances are"],
  bookings: ["Ambulance bookings", <Ambulance />, "Daily work", "Ambulance bookings", "Ambulances on their way to your hospital"],
  demos: ["SOS demonstrations", <Siren />, "Daily work", "SOS demonstrations", "Simulated trips for practice and presentations"],
  benefits: ["Offers", <TicketCheck />, "Daily work", "Offers", "Check a patient's offer code"],
  blood: ["Blood donors", <Droplet />, "You", "Blood donors", "Find donors, or register as one"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);
const OVER = new Set(["completed", "cancelled"]);
const TRIP_STEPS = [
  ["accepted", "Accepted"],
  ["en_route_to_patient", "On the way"],
  ["patient_picked_up", "Picked up"],
  ["en_route_to_hospital", "To the hospital"],
  ["completed", "Arrived"],
];

function DemoTrip({ trip, selected, onSelect, reload }) {
  const { busy, message, setMessage, run } = useAction(reload);
  const simulate = (mode) => run(() => apiFetch(`/emergency/trip/${trip.id}/simulate`, { method: "POST", body: JSON.stringify({ mode }) }));
  const setStatus = (status) => run(() => apiFetch(`/trip/${trip.id}/status`, { method: "PATCH", body: JSON.stringify({ status }) }));
  return (
    <article className={`space-y-4 rounded-2xl border p-4 text-xs ${selected ? "border-sc-primary" : "border-sc-border"}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-sm font-semibold">{trip.vehicle_number}</p>
          <p className="text-sc-muted">
            {words(trip.category || "emergency")}, to {trip.hospital_name}
            {trip.eta_minutes != null && !OVER.has(trip.status) ? `, about ${trip.eta_minutes} min` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <DemoTag show />
          <StatusPill status={trip.status} />
        </div>
      </div>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      {!OVER.has(trip.status) && (
        <>
          <div className="flex flex-wrap gap-2">
            {trip.simulation_running ? (
              <button type="button" disabled={busy} onClick={() => simulate("stop")} className={primaryButton}>
                <Pause className="mr-1 inline h-3.5 w-3.5" /> Pause
              </button>
            ) : (
              <button type="button" disabled={busy} onClick={() => simulate("start")} className={primaryButton}>
                <Play className="mr-1 inline h-3.5 w-3.5" /> Drive (simulated)
              </button>
            )}
            <button type="button" disabled={busy} onClick={() => simulate("step")} className={plainButton}>
              <SkipForward className="mr-1 inline h-3.5 w-3.5" /> One step
            </button>
            {!selected && (
              <button type="button" onClick={onSelect} className={plainButton}>
                Show on the map
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sc-muted">Set the step:</span>
            {TRIP_STEPS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                disabled={busy || trip.status === id}
                onClick={() => setStatus(id)}
                className={`rounded-full border px-3 py-1 font-medium ${trip.status === id ? "border-sc-primary bg-sc-primary text-white" : "border-sc-border hover:bg-sc-elevated"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </>
      )}
      {selected && trip.timeline && <DispatchTimeline status={trip.status} timeline={trip.timeline} />}
    </article>
  );
}

export function StaffFleetDashboard() {
  const [tab, go] = useTab(TABS);
  const [units, setUnits] = useState([]);
  const [hospitals, setHospitals] = useState([]);
  const [trips, setTrips] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [problems, setProblems] = useState([]);
  const [live, setLive] = useState({ connected: false, note: "" });

  const load = useCallback(async () => {
    const parts = [
      ["Ambulances", "/ambulance/available", (r) => setUnits(r.ambulances || [])],
      ["SOS demonstrations", "/emergency/requests", (r) => setTrips(r.trips || [])],
      ["Hospitals on the map", "/emergency/fleet/public", (r) => setHospitals(r.hospitals || [])],
    ];
    const results = await Promise.allSettled(parts.map(([, path]) => apiFetch(path)));
    const failed = [];
    results.forEach((result, i) => {
      if (result.status === "fulfilled") parts[i][2](result.value);
      else failed.push(`${parts[i][0]}: ${result.reason?.message || "could not be loaded"}`);
    });
    setProblems(failed);
  }, []);

  useEffect(() => {
    load();
    const socket = io(getSocketUrl());
    // The feed carries patient details, so the server only lets signed-in hospital staff join.
    socket.on("connect", () => socket.emit("join_fleet_dispatch", { token: getToken() }));
    socket.on("fleet_dispatch_joined", () => setLive({ connected: true, note: "" }));
    socket.on("fleet_dispatch_error", (p) => setLive({ connected: false, note: p?.error || "The live feed is not available." }));
    socket.on("disconnect", () => setLive({ connected: false, note: "Connection lost. Trying again..." }));
    socket.on("new_emergency_dispatch", load);
    socket.on("ambulance_location_update", (p) => {
      setUnits((rows) => rows.map((a) => (a.id === p.ambulance_id ? { ...a, lat: p.lat, lng: p.lng, speed_kmh: p.speed_kmh, heading_deg: p.heading_deg, gps_label: p.gps_label, last_gps_update: p.updated_at || a.last_gps_update } : a)));
      setTrips((rows) =>
        rows.map((t) =>
          t.id === p.trip_id
            ? {
                ...t,
                ambulance_lat: p.lat,
                ambulance_lng: p.lng,
                speed_kmh: p.speed_kmh,
                heading_deg: p.heading_deg,
                eta_minutes: p.eta_minutes ?? t.eta_minutes,
                road_distance_km: p.road_distance_km ?? t.road_distance_km,
                status: p.status ?? t.status,
              }
            : t
        )
      );
    });
    socket.on("trip_status_update", (p) => {
      setTrips((rows) =>
        rows.map((t) => (t.id === p.trip_id ? { ...t, status: p.status, timeline: p.timeline ?? t.timeline, tracking_active: p.tracking_active, simulation_running: OVER.has(p.status) ? false : t.simulation_running } : t))
      );
      if (OVER.has(p.status)) load();
    });
    return () => socket.disconnect();
  }, [load]);

  const running = trips.filter((t) => !OVER.has(t.status));
  const selected = running.find((t) => t.id === selectedId) || running[0] || null;
  const [, , , title, subtitle] = PAGES[tab];
  const map = <LiveAmbulanceMap trip={selected} ambulances={units} hospitals={hospitals} heightClass="h-[380px]" />;

  return (
    <DashboardShell
      title={title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] || undefined, badge: id === "demos" ? running.length || null : null }))}
      activeTab={tab}
      onTabChange={go}
    >
      <div className="space-y-5">
        <LoadProblems problems={problems} onRetry={load} />
        {tab === "overview" && (
          <>
            <div className="grid gap-3 sm:grid-cols-3 sm:gap-4">
              <MetricTile icon={<Ambulance className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={`${units.filter((a) => a.is_available).length} of ${units.length}`} label="Ambulances available" note={`${units.filter((a) => a.is_mock_data).length} of them are demo vehicles`} />
              <MetricTile icon={<Siren className="h-5 w-5" />} tone="bg-amber-500/10 text-sc-warning" value={running.length} label="SOS demonstrations running" note="Simulated, nobody is on the way" onClick={() => go("demos")} />
              <MetricTile
                icon={live.connected ? <CircleDot className="h-5 w-5" /> : <WifiOff className="h-5 w-5" />}
                tone={live.connected ? "bg-sc-primary/10 text-sc-primary" : "bg-sc-danger/10 text-sc-danger"}
                value={live.connected ? "Live" : "Offline"}
                label="Live updates"
                note={live.connected ? "Positions change by themselves" : live.note || "Connecting..."}
              />
            </div>
            {map}
            <UnitList units={units} reload={load} />
            <p className="px-1 text-xs text-sc-muted">The hospital administrator adds vehicles and drivers and changes their availability. Drivers share their position from their own phone.</p>
          </>
        )}
        {tab === "bookings" && <HospitalAmbulanceBookings />}
        {tab === "demos" && (
          <>
            {map}
            <Card title={`SOS demonstrations (${trips.length})`}>
              <div className="space-y-4">
                {trips.map((t) => (
                  <DemoTrip key={t.id} trip={t} selected={selected?.id === t.id} onSelect={() => setSelectedId(t.id)} reload={load} />
                ))}
                {trips.length === 0 && <p className="py-6 text-center text-xs text-sc-muted">Nothing here. A demonstration starts when a patient presses the SOS button.</p>}
              </div>
            </Card>
          </>
        )}
        {tab === "benefits" && <OfferCheck />}
        {tab === "blood" && <BloodDonors />}
        {tab === "notifications" && <NotificationsPanel />}
        {tab === "account" && <AccountProfilePanel />}
      </div>
    </DashboardShell>
  );
}
