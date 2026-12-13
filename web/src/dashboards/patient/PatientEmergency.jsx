import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, Ambulance, Check, Copy, Crosshair, ExternalLink, Hospital, MapPin, Pause, Phone, Play, Share2, SkipForward } from "lucide-react";
import { DispatchTimeline } from "../../components/DispatchTimeline";
import { EmergencyIdSettings } from "../../components/EmergencyId";
import { AmbulanceOperators, RealEmergencyHospitals } from "../../components/EmergencyDirectory";
import { LiveAmbulanceMap } from "../../components/LiveAmbulanceMap";
import { Card, DemoTag, Field, inputClass, plainButton, primaryButton, words } from "../../components/PartnerUI";
import { ActionMessage } from "../../components/StatusViews";
import { apiFetch } from "../../services/api";

const EMERGENCY_CATEGORIES = [
  ["cardiac", "Heart or chest pain"],
  ["trauma", "Accident or injury"],
  ["stroke", "Stroke signs"],
  ["respiratory", "Trouble breathing"],
  ["maternity", "Pregnancy"],
  ["medical_emergency", "Something else"],
];

const BLR_PRESETS = [
  { label: "Indiranagar 100ft Rd", lat: 12.9784, lng: 77.6408 },
  { label: "MG Road Metro", lat: 12.9756, lng: 77.6066 },
  { label: "Koramangala 4th Blk", lat: 12.9352, lng: 77.6245 },
  { label: "HAL Old Airport Rd", lat: 12.9592, lng: 77.648 },
];

/** Real help first: emergency numbers, the person's own contacts, medical ID and nearest hospitals. */
function EmergencyHelp({ profile, gps, go }) {
  const contacts = (profile?.emergency_contacts || []).filter((c) => c?.phone);
  return (
    <div className="space-y-5">
      <section className="rounded-3xl bg-sc-danger p-6 text-white sm:p-8">
        <h2 className="text-xl font-bold sm:text-2xl">In danger? Call now.</h2>
        <p className="mt-1 max-w-xl text-sm text-white">SMARTCARE is a student prototype and cannot send help by itself. These numbers are free and work day and night.</p>
        <div className="mt-5 grid gap-3 sm:max-w-xl sm:grid-cols-2">
          {[
            ["112", "All emergencies"],
            ["108", "Ambulance (most states)"],
          ].map(([number, label]) => (
            <a key={number} href={`tel:${number}`} className="flex items-center gap-4 rounded-2xl bg-white p-4 text-slate-900 hover:bg-red-50">
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-sc-danger text-white">
                <Phone className="h-5 w-5" />
              </span>
              <span>
                <span className="block text-2xl font-bold leading-none">{number}</span>
                <span className="text-xs font-medium text-slate-600">{label}</span>
              </span>
            </a>
          ))}
        </div>
      </section>

      <EmergencyIdSettings />

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Card
          title="My emergency contacts"
          action={
            <button type="button" onClick={() => go("settings")} className="text-xs font-semibold text-sc-primary hover:underline">
              Edit
            </button>
          }
        >
          <ul className="space-y-2 text-xs">
            {contacts.map((c) => (
              <li key={`${c.name}${c.phone}`}>
                <a href={`tel:${c.phone}`} className="flex items-center justify-between gap-3 rounded-xl bg-sc-elevated p-3 hover:text-sc-primary">
                  <span>
                    <span className="block text-sm font-semibold">{c.name}</span>
                    <span className="text-sc-muted">{[c.relation, c.phone].filter(Boolean).join(", ")}</span>
                  </span>
                  <Phone className="h-4 w-4 text-sc-success" />
                </a>
              </li>
            ))}
            {contacts.length === 0 && <li className="rounded-xl bg-sc-elevated p-4 text-sc-muted">Add the people to call first. You can do this in Settings.</li>}
          </ul>
        </Card>

        <RealEmergencyHospitals coords={gps.coords} />
      </div>

      <AmbulanceOperators coords={gps.coords} />

      <section className="flex flex-col items-start justify-between gap-4 rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical sm:flex-row sm:items-center">
        <div>
          <h2 className="text-base font-bold">Book an ambulance in SMARTCARE</h2>
          <p className="mt-0.5 text-xs text-sc-muted">Goes to verified drivers registered here. It counts only after a driver accepts.</p>
        </div>
        <button type="button" onClick={() => go("ambulance")} className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-sc-danger px-5 py-3 text-xs font-semibold text-white hover:bg-red-700">
          <Ambulance className="h-4 w-4" /> Book an ambulance
        </button>
      </section>
    </div>
  );
}

function StartDemo({ gps, pickup, setPickup, hospitals, fleet, lastTrip, onStarted }) {
  const [category, setCategory] = useState("cardiac");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [units, setUnits] = useState([]);
  const [unitsError, setUnitsError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setUnitsError(null);
    const near = pickup ? `lat=${pickup.lat}&lng=${pickup.lng}&radius_km=25&` : "";
    apiFetch(`/ambulances/nearby?${near}available_only=true`)
      .then((r) => current && setUnits((r.ambulances || []).filter((a) => a.is_simulated)))
      .catch((e) => current && setUnitsError(e.message || "Nearby ambulances could not be loaded."))
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [pickup?.lat, pickup?.lng]);

  const locate = () => {
    gps.refresh();
    if (gps.coords) setPickup({ lat: gps.coords.lat, lng: gps.coords.lng, manual: false });
  };

  const start = async (ambulanceId) => {
    setMessage(null);
    if (!pickup) {
      setMessage({ type: "error", text: "Choose a pickup point first: use your location, pick a place below, or click the map." });
      return;
    }
    setBusy(true);
    try {
      const res = await apiFetch("/emergency/request", {
        method: "POST",
        body: JSON.stringify({ lat: pickup.lat, lng: pickup.lng, category, notes, ambulance_id: ambulanceId || undefined }),
      });
      if (!res.trip) throw new Error("No demonstration unit is free. This prototype does not send emergency services; for real emergencies call 112.");
      onStarted(res.trip);
    } catch (e) {
      setMessage({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-5 xl:grid-cols-12">
      <div className="xl:col-span-5">
        <Card title="Try the SOS demonstration" action={<DemoTag show />}>
          <div className="space-y-4">
            <p className="rounded-xl bg-sc-danger/10 p-3 text-xs font-medium text-sc-danger">This only shows how tracking works. Nobody is sent to you. For a real emergency call 112.</p>
            {lastTrip?.status === "completed" && (
              <p className="rounded-xl bg-emerald-500/10 p-3 text-xs text-sc-success">
                Last demonstration finished: {lastTrip.vehicle_number} reached {lastTrip.hospital_name}.
              </p>
            )}
            <ActionMessage message={message} onClose={() => setMessage(null)} />
            <fieldset>
              <legend className="mb-2 text-xs font-semibold text-sc-muted">What happened?</legend>
              <div className="grid grid-cols-2 gap-2">
                {EMERGENCY_CATEGORIES.map(([id, label]) => (
                  <button key={id} type="button" aria-pressed={category === id} onClick={() => setCategory(id)} className={`rounded-xl border px-3 py-2.5 text-left text-xs font-semibold ${category === id ? "border-sc-danger bg-sc-danger/10 text-sc-danger" : "border-sc-border hover:border-sc-primary/50"}`}>
                    {label}
                  </button>
                ))}
              </div>
            </fieldset>
            <div>
              <div className="mb-1.5 flex items-center justify-between text-xs font-semibold">
                <span className="text-sc-muted">Pickup point</span>
                <button type="button" onClick={locate} className="inline-flex items-center gap-1 text-sc-primary hover:underline">
                  <Crosshair className="h-3.5 w-3.5" /> Use my location
                </button>
              </div>
              <p className="rounded-xl bg-sc-elevated px-3 py-2.5 text-xs">
                {pickup
                  ? `${pickup.lat.toFixed(5)}, ${pickup.lng.toFixed(5)} (${pickup.manual ? "chosen by hand" : "from your device"})`
                  : gps.error || (gps.status === "detecting" ? "Finding your location..." : "Not set. Click the map or pick a place.")}
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {BLR_PRESETS.map((p) => (
                  <button key={p.label} type="button" onClick={() => setPickup({ lat: p.lat, lng: p.lng, manual: true })} className="inline-flex items-center gap-1 rounded-full border border-sc-border px-3 py-1.5 text-[12px] hover:border-sc-primary">
                    <MapPin className="h-3 w-3" /> {p.label}
                  </button>
                ))}
              </div>
            </div>
            <Field label="Note for the crew (optional)">
              <input value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={300} placeholder="Example: second floor, patient is awake" className={inputClass} />
            </Field>
            <button type="button" disabled={busy} onClick={() => start(null)} className="flex w-full items-center justify-center gap-2 rounded-xl bg-sc-danger py-3 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60">
              <Activity className="h-4 w-4" /> {busy ? "Starting..." : "Start the demonstration"}
            </button>
          </div>
        </Card>
      </div>
      <div className="space-y-5 xl:col-span-7">
        <LiveAmbulanceMap
          ambulances={units.length > 0 ? units : fleet}
          hospitals={hospitals}
          pickupCoords={pickup}
          userCoords={pickup?.manual ? null : gps.coords}
          onSelectPickup={(lat, lng) => setPickup({ lat, lng, manual: true })}
          onLocateMe={locate}
          heightClass="h-[340px] sm:h-[440px]"
        />
        <Card title={`Ambulances nearby (${units.length})`} action={loading && <span className="text-xs text-sc-muted">Refreshing...</span>}>
          {unitsError && <p className="text-xs text-sc-danger">{unitsError}</p>}
          {!loading && !unitsError && units.length === 0 && <p className="text-xs text-sc-muted">No ambulance is free within 25 km of this point.</p>}
          <ul className="grid gap-3 sm:grid-cols-2">
            {units.slice(0, 6).map((a) => (
              <li key={a.id} className="space-y-2 rounded-2xl bg-sc-elevated p-4 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-bold">{a.vehicle_number}</span>
                  {a.is_mock_data ? <DemoTag show /> : <span className={`text-[11px] font-bold ${a.provider_verified ? "text-sc-success" : "text-sc-warning"}`}>{a.provider_verified ? "Verified provider" : "Not verified yet"}</span>}
                </div>
                <p className="text-sc-muted">
                  {a.ambulance_type}, {a.service_provider_name}
                </p>
                <p>{a.distance_km != null ? `${a.distance_km} km away, about ${a.eta_minutes} min` : a.station_area}</p>
                <button type="button" disabled={busy || !a.is_available} onClick={() => start(a.id)} className={`w-full ${plainButton}`}>
                  Use in the demonstration
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

function RunningDemo({ trip, setTrip }) {
  const [message, setMessage] = useState(null);
  const [copied, setCopied] = useState(false);

  const simulate = async (mode) => {
    setMessage(null);
    try {
      const res = await apiFetch(`/emergency/trip/${trip.id}/simulate`, { method: "POST", body: JSON.stringify({ mode }) });
      if (res.trip) setTrip(res.trip);
    } catch (e) {
      setMessage({ type: "error", text: e.message });
    }
  };
  const copyLink = async () => {
    setMessage(null);
    try {
      // A signed link that expires: the trip ID alone does not open the tracking view.
      const res = await apiFetch(`/emergency/trip/${trip.id}/share`, { method: "POST" });
      await navigator.clipboard.writeText(`${window.location.origin}${res.path}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (e) {
      setMessage({ type: "error", text: e.message || "The tracking link could not be copied." });
    }
  };

  return (
    <div className="grid gap-5 xl:grid-cols-12">
      <div className="space-y-4 xl:col-span-8">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <LiveAmbulanceMap trip={trip} heightClass="h-[360px] sm:h-[500px]" />
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-sc-border bg-sc-surface p-4 shadow-clinical">
          <div className="flex flex-wrap gap-2">
            {trip.simulation_running ? (
              <button type="button" onClick={() => simulate("stop")} className={`inline-flex items-center gap-1.5 ${primaryButton}`}>
                <Pause className="h-4 w-4" /> Pause simulation
              </button>
            ) : (
              <button type="button" onClick={() => simulate("start")} className={`inline-flex items-center gap-1.5 ${primaryButton}`}>
                <Play className="h-4 w-4" /> Start simulated drive
              </button>
            )}
            <button type="button" onClick={() => simulate("step")} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
              <SkipForward className="h-4 w-4" /> One step
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={copyLink} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
              {copied ? <Check className="h-4 w-4 text-sc-success" /> : <Copy className="h-4 w-4" />} {copied ? "Link copied" : "Share with family"}
            </button>
            <Link to={`/track/${trip.id}`} target="_blank" className={`inline-flex items-center gap-1.5 ${plainButton}`}>
              <Share2 className="h-4 w-4" /> Full screen <ExternalLink className="h-3 w-3" />
            </Link>
          </div>
        </div>
      </div>
      <div className="xl:col-span-4">
        <Card title={words(trip.status)} action={<DemoTag show />}>
          <p className="text-3xl font-bold tabular-nums">
            {trip.eta_minutes ?? "–"} <span className="text-sm font-medium text-sc-muted">min away (estimate)</span>
          </p>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
            {[
              ["Vehicle", trip.vehicle_number],
              ["Distance", trip.road_distance_km != null ? `${trip.road_distance_km} km` : "Not known"],
              ["Driver", trip.driver_name],
              ["Paramedic", trip.paramedic_name || "Not given"],
              ["Last position", trip.last_location_update ? new Date(trip.last_location_update).toLocaleTimeString() : "None yet"],
              ["Signal", trip.gps_label || trip.connectivity_status || "Simulated"],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl bg-sc-elevated p-3">
                <dt className="text-sc-muted">{label}</dt>
                <dd className="mt-0.5 font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
          {trip.equipment?.length > 0 && <p className="mt-3 text-xs text-sc-muted">On board: {trip.equipment.join(", ")}</p>}
          <p className="my-4 flex items-center gap-2.5 rounded-xl border border-sc-border p-3 text-xs">
            <Hospital className="h-5 w-5 shrink-0 text-sc-primary" />
            <span>
              Going to <strong className="block text-sm">{trip.hospital_name}</strong>
            </span>
          </p>
          <DispatchTimeline status={trip.status} timeline={trip.timeline} />
        </Card>
      </div>
    </div>
  );
}

export function PatientEmergency({ profile, hospitals, fleet, gps, activeTrip, setActiveTrip, pastTrips, onTripStarted, go }) {
  const running = Boolean(activeTrip) && !["completed", "cancelled"].includes(activeTrip.status);
  const [view, setView] = useState(running ? "demo" : "help");
  const [pickup, setPickup] = useState(null);
  useEffect(() => {
    if (gps.coords) setPickup((p) => (p?.manual ? p : { lat: gps.coords.lat, lng: gps.coords.lng, manual: false }));
  }, [gps.coords?.lat, gps.coords?.lng]);

  return (
    <div className="space-y-5">
      <div role="group" aria-label="Section" className="inline-flex rounded-full bg-sc-surface p-1 text-xs font-semibold shadow-clinical">
        {[
          ["help", "Emergency help"],
          ["demo", running ? "SOS demonstration (running)" : "SOS demonstration"],
        ].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)} className={`rounded-full px-4 py-2 ${view === id ? "bg-sc-primary text-white" : "text-sc-muted hover:text-sc-text"}`}>
            {label}
          </button>
        ))}
      </div>
      {view === "help" ? (
        <EmergencyHelp profile={profile} gps={gps} go={go} />
      ) : (
        <>
          {running ? (
            <RunningDemo trip={activeTrip} setTrip={setActiveTrip} />
          ) : (
            <StartDemo gps={gps} pickup={pickup} setPickup={setPickup} hospitals={hospitals} fleet={fleet} lastTrip={activeTrip} onStarted={onTripStarted} />
          )}
          {pastTrips.length > 0 && (
            <Card title={`Earlier demonstrations (${pastTrips.length})`}>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {pastTrips.slice(0, 6).map((t) => (
                  <button key={t.id} type="button" onClick={() => setActiveTrip(t)} className="rounded-2xl bg-sc-elevated p-4 text-left text-xs hover:text-sc-primary">
                    <span className="flex items-center justify-between gap-2">
                      <span className="text-sm font-bold">{t.vehicle_number}</span>
                      <span className="text-sc-muted">{words(t.status)}</span>
                    </span>
                    <span className="mt-1 block truncate text-sc-muted">{t.hospital_name}</span>
                  </button>
                ))}
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
