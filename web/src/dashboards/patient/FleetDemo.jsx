import React, { useEffect, useRef, useState } from "react";
import { Ambulance, Crosshair, Hospital, MapPin } from "lucide-react";
import { DemoFleetMap, FLEET_STATUS, kmBetween, useDemoFleet } from "../../components/DemoFleetMap";
import { DispatchTimeline } from "../../components/DispatchTimeline";
import { Card, DemoTag, Field, formatWhen, inputClass, plainButton, StatusPill } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { useUserLocation } from "../../hooks/useUserLocation";
import { apiFetch } from "../../services/api";

// The steps of the shared timeline picture that belong to this demonstration.
const TIMELINE_STEP = { patient_picked_up: "en_route_to_hospital", reached_hospital: "completed" };

function RunningTrip({ trip, speed, busy, onCancel }) {
  const driving = ["accepted", "on_the_way", "patient_picked_up"].includes(trip.status);
  return (
    <Card title={trip.status_label} action={<DemoTag show />}>
      <div aria-live="polite">
        {driving && trip.eta_minutes != null ? (
          <>
            <p className="text-3xl font-bold tabular-nums">
              {trip.eta_minutes} <span className="text-sm font-medium text-sc-muted">min to the {trip.status === "patient_picked_up" ? "hospital" : "pickup point"}</span>
            </p>
            <p className="mt-1 text-xs text-sc-muted">
              Simulated time, {trip.remaining_km} km left.{speed > 1 ? ` The demonstration runs ${speed} times faster, so you wait about ${trip.eta_real_seconds} seconds.` : ""}
            </p>
          </>
        ) : (
          <p className="text-sm text-sc-muted">{driving ? "Looking for the road to you..." : "Please wait a moment, it goes on by itself."}</p>
        )}
      </div>
      <dl className="my-4 grid grid-cols-2 gap-3 text-xs">
        {[
          ["Ambulance", trip.ambulance.vehicle_number],
          ["Driver", trip.ambulance.driver_name],
          ["Booking", trip.booking_id],
          ["Why this one", `Nearest of ${trip.compared_with}, ${trip.assigned_from_km} km away`],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl bg-sc-elevated p-3">
            <dt className="text-sc-muted">{label}</dt>
            <dd className="mt-0.5 break-words font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mb-4 flex items-center gap-2.5 rounded-xl border border-sc-border p-3 text-xs">
        <Hospital className="h-5 w-5 shrink-0 text-sc-primary" />
        <span>
          Going to <strong className="block text-sm">{trip.destination.name}</strong> A place on the map only. The hospital is not contacted.
        </span>
      </p>
      {trip.route_is_approximate && <p className="mb-4 rounded-xl bg-amber-500/10 p-3 text-xs text-sc-warning">The road service did not answer, so the way is an approximate straight line (local simulation).</p>}
      <DispatchTimeline status={TIMELINE_STEP[trip.status] || trip.status} timeline={trip.timeline} />
      <button type="button" disabled={busy} onClick={onCancel} className={`mt-4 w-full text-sc-danger ${plainButton}`}>
        Cancel the demonstration
      </button>
    </Card>
  );
}

export function FleetDemo() {
  const options = useApiResource("/demo-fleet/options");
  const history = useApiResource("/demo-fleet/bookings", { select: (r) => r.bookings });
  const { fleet, error, reload } = useDemoFleet();
  const gps = useUserLocation({ autoDetect: false, watch: false });
  const [pickup, setPickup] = useState(null);
  const [destination, setDestination] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const trip = fleet?.my_booking || null;

  // A trip that was there a moment ago and is now gone has ended.
  const lastTrip = useRef(null);
  useEffect(() => {
    if (!fleet) return;
    const before = lastTrip.current;
    lastTrip.current = trip;
    if (before && !trip) {
      history.reload().then((rows) => {
        const done = rows?.find((b) => b.id === before.id);
        if (done?.status === "completed") setMessage({ type: "success", text: `Demonstration completed: ${done.ambulance.vehicle_number} reached ${done.destination.name} and is available again.` });
        else if (done?.cancellation_reason) setMessage({ type: "error", text: done.cancellation_reason });
      });
    }
    if (!before && trip) setSelectedId(null);
    // Only the appearing and disappearing of a trip matters here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fleet]);

  useEffect(() => {
    if (gps.coords) setPickup({ lat: gps.coords.lat, lng: gps.coords.lng, label: "My location" });
  }, [gps.coords]);

  const act = async (work) => {
    setBusy(true);
    setMessage(null);
    try {
      await work();
      await reload();
    } catch (e) {
      setMessage({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };
  const request = () =>
    act(() => {
      if (!pickup) throw new Error("Choose a pickup point first: pick a place, use your location or click the map.");
      return apiFetch("/demo-fleet/bookings", { method: "POST", body: JSON.stringify({ ...pickup, destination_id: destination || undefined }) });
    });
  const cancel = () => act(() => apiFetch(`/demo-fleet/bookings/${trip.id}/cancel`, { method: "POST", body: JSON.stringify({ reason: "Cancelled by the patient" }) }));

  if (!options.data || !fleet) {
    return (
      <Card title="Live fleet demonstration">
        <SectionState loading={!options.error && !error} error={options.error || error} onRetry={() => (options.error ? options.reload() : reload())} />
      </Card>
    );
  }
  if (!fleet.enabled) {
    return (
      <Card title="Live fleet demonstration" action={<DemoTag show />}>
        <p className="text-sm text-sc-muted">The administrator has switched this demonstration off.</p>
      </Card>
    );
  }

  const { reference, places, destinations } = options.data;
  const free = fleet.units.filter((u) => u.is_available);
  const units = pickup || trip ? [...fleet.units].sort((a, b) => (a.lat == null) - (b.lat == null) || (a.lat == null ? 0 : kmBetween(a, trip?.pickup || pickup) - kmBetween(b, trip?.pickup || pickup))) : fleet.units;
  const past = (history.data || []).filter((b) => !b.is_running);

  return (
    <div className="space-y-5">
      <p role="note" className="rounded-2xl bg-sc-danger/10 p-4 text-sm font-medium text-sc-danger">
        This is a simulation: no real ambulance, driver or hospital takes part and nobody is sent. In an emergency call 112.
      </p>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      {error && <ActionMessage message={{ type: "error", text: `The positions are not up to date: ${error.message}` }} />}
      {fleet.status !== "running" && (
        <p role="status" className="rounded-2xl bg-amber-500/10 p-4 text-sm text-sc-warning">
          The administrator has {fleet.status === "paused" ? "paused" : "stopped"} the demonstration, so the ambulances stand still.
        </p>
      )}

      <div className="grid items-start gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-7 xl:order-2">
          <DemoFleetMap
            fleet={fleet}
            reference={reference}
            pickup={pickup}
            trip={trip}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onPickup={trip ? null : (lat, lng) => setPickup({ lat, lng, label: "Point on the map" })}
          />
        </div>

        <div className="space-y-5 xl:col-span-5">
          {trip ? (
            <RunningTrip trip={trip} speed={fleet.speed} busy={busy} onCancel={cancel} />
          ) : (
            <Card title="Request a demo ambulance" action={<DemoTag show />}>
              <div className="space-y-4">
                <fieldset>
                  <legend className="mb-1.5 text-xs font-semibold text-sc-muted">Pickup point</legend>
                  <div className="flex flex-wrap gap-1.5">
                    {places.map((p) => (
                      <button key={p.name} type="button" aria-pressed={pickup?.label === p.name} onClick={() => setPickup({ lat: p.lat, lng: p.lng, label: p.name })} className={`inline-flex items-center gap-1 rounded-full border px-3 py-1.5 text-[12px] font-medium ${pickup?.label === p.name ? "border-sc-primary bg-sc-primary text-white" : "border-sc-border hover:border-sc-primary"}`}>
                        <MapPin className="h-3 w-3" /> {p.name}
                      </button>
                    ))}
                    <button type="button" onClick={gps.refreshLocation} disabled={gps.status === "detecting"} className="inline-flex items-center gap-1 rounded-full border border-sc-border px-3 py-1.5 text-[12px] font-medium text-sc-primary hover:border-sc-primary">
                      <Crosshair className="h-3 w-3" /> {gps.status === "detecting" ? "Finding you..." : "My location"}
                    </button>
                  </div>
                  {gps.errorMessage && <p className="mt-2 text-xs text-sc-warning">{gps.errorMessage}</p>}
                  <p className="mt-2 rounded-xl bg-sc-elevated px-3 py-2.5 text-xs">
                    {pickup ? `${pickup.label} (${pickup.lat.toFixed(5)}, ${pickup.lng.toFixed(5)})` : "Not chosen yet. Pick a place or click the map."}
                  </p>
                </fieldset>
                <Field label="Take the patient to">
                  <select value={destination} onChange={(e) => setDestination(e.target.value)} className={inputClass}>
                    <option value="">The nearest hospital (automatic)</option>
                    {destinations.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <button type="button" disabled={busy || fleet.status !== "running" || !free.length} onClick={request} className="flex w-full items-center justify-center gap-2 rounded-xl bg-sc-danger py-3 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60">
                  <Ambulance className="h-4 w-4" /> {busy ? "Finding the nearest ambulance..." : "Request the nearest demo ambulance"}
                </button>
              </div>
            </Card>
          )}

          <Card title={`Demo ambulances (${fleet.units.length})`} action={<span className="text-xs font-semibold text-sc-success">{free.length} available</span>}>
            <ul className="max-h-72 space-y-1.5 overflow-y-auto pr-1 text-xs">
              {units.map((u) => (
                <li key={u.id}>
                  <button type="button" aria-pressed={selectedId === u.id} onClick={() => setSelectedId(selectedId === u.id ? null : u.id)} className={`flex w-full items-center gap-3 rounded-xl border p-2.5 text-left ${selectedId === u.id || u.is_mine ? "border-sc-primary bg-sc-primary/5" : "border-transparent bg-sc-elevated hover:border-sc-border"}`}>
                    <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: FLEET_STATUS[u.status].color }} />
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold">{u.vehicle_number}</span>
                      <span className="text-sc-muted">{u.position_hidden ? "On another demonstration" : `${FLEET_STATUS[u.status].label}, ${u.area}`}</span>
                    </span>
                    {u.lat != null && (trip || pickup) && <span className="shrink-0 tabular-nums text-sc-muted">{kmBetween(u, trip?.pickup || pickup)} km</span>}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      {past.length > 0 && (
        <Card title={`My earlier demonstrations (${past.length})`}>
          <ul className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
            {past.slice(0, 6).map((b) => (
              <li key={b.id} className="rounded-2xl bg-sc-elevated p-4">
                <span className="flex items-center justify-between gap-2">
                  <span className="text-sm font-bold">{b.ambulance.vehicle_number}</span>
                  <StatusPill status={b.status} />
                </span>
                <span className="mt-1 block text-sc-muted">
                  {b.booking_id}, {formatWhen(b.created_at)}
                </span>
                <span className="block text-sc-muted">
                  {b.pickup.label || "Point on the map"} to {b.destination.name}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
