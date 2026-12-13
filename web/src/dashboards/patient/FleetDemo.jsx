import React, { useEffect, useRef, useState } from "react";
import { Ambulance, ArrowLeft, CheckCircle2, Crosshair, ExternalLink, MapPin, RefreshCw } from "lucide-react";
import { DemoFleetMap, kmBetween } from "../../components/DemoFleetMap";
import { DemoModeBar, Facts, LiveBadge, TripTimeline } from "../../components/DemoFleetParts";
import { googleDirectionsUrl } from "../../components/GoogleMap";
import { Card, DemoTag, Field, formatWhen, inputClass, plainButton, primaryButton, Segments, StatusPill } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { useDemoFleet } from "../../hooks/useDemoFleet";
import { apiFetch } from "../../services/api";

// Booking and following a SIMULATED ambulance. The server chooses, moves and frees the vehicles.

const REFRESH_LIST_MS = 20000;
const SHOWN_AT_FIRST = 5;
const bigButton = "flex w-full items-center justify-center gap-2 rounded-full px-4 py-3.5 text-sm font-semibold text-white disabled:opacity-60";

/** Free ambulances with road distance and arrival time at the pickup point, asked again while the list is open. */
function useNearby(pickup, active) {
  const [state, setState] = useState({ rows: null, error: null });
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (!pickup || !active) return undefined;
    let stopped = false;
    const load = () => {
      if (document.hidden) return;
      apiFetch("/demo-fleet/nearby", { method: "POST", body: JSON.stringify({ lat: pickup.lat, lng: pickup.lng }) })
        .then((r) => !stopped && setState({ rows: r.ambulances, error: null }))
        .catch((error) => !stopped && setState((s) => ({ rows: s.rows, error })));
    };
    setState({ rows: null, error: null });
    load();
    const timer = setInterval(load, REFRESH_LIST_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [pickup?.lat, pickup?.lng, active, round]);
  return { ...state, reload: () => setRound((n) => n + 1) };
}

function PickupStep({ options, finding, pickup, onPick, onLocate }) {
  return (
    <div className="space-y-4">
      <button type="button" onClick={onLocate} disabled={finding} className={`${bigButton} bg-sc-danger hover:bg-red-700`}>
        <Ambulance className="h-5 w-5" /> {finding ? "Finding your location..." : "Book ambulance"}
      </button>
      <p className="text-xs text-sc-muted">Your browser asks for your location. Then you see the demo ambulances near you and choose one.</p>
      <fieldset>
        <legend className="mb-2 text-xs font-semibold">Or choose a pickup point</legend>
        <div className="flex flex-wrap gap-1.5">
          {options.places.map((p) => (
            <button key={p.name} type="button" onClick={() => onPick({ lat: p.lat, lng: p.lng, label: p.name })} className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-2 text-xs font-medium ${pickup?.label === p.name ? "border-sc-primary text-sc-primary" : "border-sc-border hover:border-sc-primary"}`}>
              <MapPin className="h-3.5 w-3.5" /> {p.name}
            </button>
          ))}
        </div>
        <p className="mt-2 text-xs text-sc-muted">You can also click a place on the map.</p>
      </fieldset>
    </div>
  );
}

function ChooseStep({ pickup, nearby, fleet, selectedId, onSelect, onChangePickup, destination, setDestination, destinations, onContinue }) {
  const [all, setAll] = useState(false);
  const free = new Set(fleet.units.filter((u) => u.is_available).map((u) => u.id));
  const rows = (nearby.rows || []).filter((r) => free.has(r.id));
  const at = rows.findIndex((r) => r.id === selectedId);
  const shown = all ? rows : rows.filter((_, i) => i < SHOWN_AT_FIRST || i === at);
  return (
    <div className="space-y-4">
      <p className="flex items-center gap-3 rounded-xl bg-sc-elevated px-3.5 py-3 text-xs">
        <MapPin className="h-4 w-4 shrink-0 text-sc-primary" />
        <span className="min-w-0 flex-1">
          <span className="block text-sc-muted">Pickup point</span>
          <strong className="block truncate text-sm font-semibold">{pickup.label}</strong>
        </span>
        <button type="button" onClick={onChangePickup} className="font-semibold text-sc-primary hover:underline">
          Change
        </button>
      </p>
      <SectionState loading={!nearby.rows && !nearby.error} error={nearby.rows ? null : nearby.error} onRetry={nearby.reload} isEmpty={nearby.rows && rows.length === 0} emptyText="All demo ambulances are busy. Wait until one is free.">
        <fieldset>
          <legend className="mb-2 flex w-full items-center justify-between gap-2 text-xs">
            <span className="font-semibold">{rows.length} ambulances are free. Choose one:</span>
          </legend>
          <ul className={`space-y-1.5 ${all ? "max-h-[26rem] overflow-y-auto pr-1" : ""}`}>
            {shown.map((r) => (
              <li key={r.id}>
                <label className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-3 text-xs ${selectedId === r.id ? "border-sc-primary bg-sc-primary/5" : "border-sc-border hover:border-sc-primary/60"}`}>
                  <input type="radio" name="demo-ambulance" value={r.id} checked={selectedId === r.id} onChange={() => onSelect(r.id)} className="h-4 w-4 shrink-0 accent-blue-600" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold">
                      {r.id} <span className="font-normal text-sc-muted">{r.vehicle_number}</span>
                    </span>
                    <span className="block text-sc-muted">{r.ambulance_type}</span>
                  </span>
                  <span className="shrink-0 text-right tabular-nums">
                    <span className="block text-sm font-semibold">{r.eta_minutes} min</span>
                    <span className="text-sc-muted">
                      {r.is_estimate ? "about " : ""}
                      {r.distance_km} km
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {rows.length > SHOWN_AT_FIRST && (
            <button type="button" onClick={() => setAll(!all)} className="mt-2 text-xs font-semibold text-sc-primary hover:underline">
              {all ? "Show only the nearest" : `Show all ${rows.length}`}
            </button>
          )}
          {rows.some((r) => r.is_estimate) && <p className="mt-2 text-xs text-sc-warning">The road service does not answer, so distance and time are estimates.</p>}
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
        <button type="button" disabled={at < 0} onClick={onContinue} className={`${bigButton} mt-4 bg-sc-primary hover:bg-sc-primary-hover`}>
          {at < 0 ? "Choose an ambulance" : `Continue with ${selectedId}`}
        </button>
      </SectionState>
    </div>
  );
}

function ConfirmStep({ pickup, vehicle, way, hospital, busy, onBack, onConfirm }) {
  return (
    <div className="space-y-5">
      <Facts
        rows={[
          ["Ambulance", vehicle.id],
          ["Arrives in", way ? `${way.eta_minutes} min (${way.distance_km} km)` : null],
          ["Registration", vehicle.vehicle_number],
          ["Type", vehicle.ambulance_type],
          ["Driver", vehicle.driver?.name],
          ["Pickup point", pickup.label],
          ["Hospital", hospital],
        ]}
      />
      <p className="rounded-xl bg-amber-500/10 p-3 text-xs text-sc-warning">This books a simulated vehicle. The driver is invented and the hospital is not contacted.</p>
      <div className="flex gap-2">
        <button type="button" disabled={busy} onClick={onBack} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </button>
        <button type="button" disabled={busy} onClick={onConfirm} className={`${bigButton} bg-sc-danger hover:bg-red-700`}>
          <Ambulance className="h-4 w-4" /> {busy ? "Booking..." : "Confirm demo booking"}
        </button>
      </div>
    </div>
  );
}

const HEADLINE = {
  requested: "Booking confirmed",
  accepted: "Getting ready to leave",
  on_the_way: "On the way to you",
  arrived: "At the pickup point",
  patient_picked_up: "Driving to the hospital",
  reached_hospital: "At the hospital",
};

function TripSummary({ trip, unit, speed }) {
  const toHospital = ["patient_picked_up", "reached_hospital"].includes(trip.status);
  const driving = trip.eta_real_seconds != null;
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <h2 aria-live="polite" className="text-lg font-bold">
          {HEADLINE[trip.status] || trip.status_label}
        </h2>
        <DemoTag show />
      </div>
      {trip.routes ? (
        <>
          <div className="mt-3 grid grid-cols-3 divide-x divide-sc-border [&>div]:px-3 [&>div:first-child]:pl-0">
            {[
              [driving ? trip.eta_minutes : 0, "min", toHospital ? "to the hospital" : "until arrival"],
              [driving ? trip.remaining_km : 0, "km", "left"],
              [unit?.speed_kmh ?? 0, "km/h", "speed"],
            ].map(([value, sign, label]) => (
              <div key={sign}>
                <p className="whitespace-nowrap text-2xl font-bold tabular-nums">
                  {value} <span className="text-xs font-medium text-sc-muted">{sign}</span>
                </p>
                <p className="text-xs text-sc-muted">{label}</p>
              </div>
            ))}
          </div>
          {driving && speed > 1 && (
            <p className="mt-3 text-xs text-sc-muted">
              The demonstration runs {speed} times faster than real life: about {trip.eta_real_seconds} seconds to wait.
            </p>
          )}
        </>
      ) : (
        <p className="mt-2 text-sm text-sc-muted">Looking for the road to you...</p>
      )}
      {trip.route_is_approximate && <p className="mt-3 rounded-xl bg-amber-500/10 p-3 text-xs text-sc-warning">The road service did not answer. Part of this way is simulated geometry: a straight line, not a road.</p>}
    </Card>
  );
}

function TripDetails({ trip, unit, busy, onCancel }) {
  const goal = ["patient_picked_up", "reached_hospital"].includes(trip.status) ? trip.destination : trip.pickup;
  return (
    <div className="space-y-5">
      <Card title="Your ambulance">
        <Facts
          rows={[
            ["Ambulance", trip.ambulance.id],
            ["Registration", trip.ambulance.vehicle_number],
            ["Driver", trip.ambulance.driver.name],
            ["Phone (fictional)", trip.ambulance.driver.phone],
            ["Type", trip.ambulance.ambulance_type],
            ["Hospital", trip.destination.name],
            ["Booking ID", trip.booking_id],
            ["Pickup point", trip.pickup.label || "Point on the map"],
          ]}
        />
        <div className="mt-5 flex flex-wrap gap-2">
          {unit?.lat != null && (
            <a href={googleDirectionsUrl(goal.lat, goal.lng, unit)} target="_blank" rel="noreferrer" className={`inline-flex items-center gap-1.5 ${plainButton}`}>
              Open in Google Maps <ExternalLink className="h-3.5 w-3.5" />
            </a>
          )}
          <button type="button" disabled={busy} onClick={onCancel} className={`text-sc-danger ${plainButton}`}>
            Cancel booking
          </button>
        </div>
      </Card>

      <Card title="Progress">
        <TripTimeline trip={trip} />
      </Card>
    </div>
  );
}

/** Google's own map cannot show a moving marker without a paid key: it shows the way from the last position. */
function GoogleRoute({ trip, unit, heightClass }) {
  const [from, setFrom] = useState(unit);
  const goal = ["patient_picked_up", "reached_hospital"].includes(trip.status) ? trip.destination : trip.pickup;
  const at = ({ lat, lng }) => encodeURIComponent(`${lat},${lng}`);
  if (from?.lat == null) return <p className="p-8 text-center text-sm text-sc-muted">The position of the ambulance is not known yet.</p>;
  return (
    <figure className="overflow-hidden rounded-2xl border border-sc-border bg-sc-surface">
      <iframe key={`${from.lat},${goal.lat}`} title="Google Maps: way of the demo ambulance" src={`https://www.google.com/maps?saddr=${at(from)}&daddr=${at(goal)}&output=embed`} className={`block w-full ${heightClass}`} loading="lazy" referrerPolicy="no-referrer" allowFullScreen />
      <figcaption className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs text-sc-muted">
        <span>Google shows the way from the position at {new Date(from.last_update).toLocaleTimeString("en-IN")}. The live map moves by itself.</span>
        <button type="button" onClick={() => setFrom(unit)} className={`inline-flex items-center gap-1.5 text-sc-text ${plainButton}`}>
          <RefreshCw className="h-3.5 w-3.5" /> New position
        </button>
      </figcaption>
    </figure>
  );
}

function FinishedCard({ booking, onAgain }) {
  const ok = booking.status === "completed";
  const [first, last] = [booking.timeline[0], booking.timeline[booking.timeline.length - 1]];
  const seconds = Math.round((new Date(last.timestamp) - new Date(first.timestamp)) / 1000);
  return (
    <Card title={ok ? "Demonstration completed" : "Booking cancelled"} action={<DemoTag show />}>
      <div className="grid gap-6 md:grid-cols-2">
        <div>
          <p className="mb-4 flex gap-2.5 text-sm">
            <CheckCircle2 className={`h-5 w-5 shrink-0 ${ok ? "text-sc-success" : "text-sc-muted"}`} />
            {ok ? `${booking.ambulance.id} reached ${booking.destination.name} and is available again.` : booking.cancellation_reason || "The ambulance is available again."}
          </p>
          <Facts
            rows={[
              ["Booking ID", booking.booking_id],
              ["Ambulance", booking.ambulance.id],
              ["Pickup point", booking.pickup.label || "Point on the map"],
              ["Lasted", seconds < 90 ? `${seconds} seconds` : `${Math.round(seconds / 60)} minutes`],
            ]}
          />
          <button type="button" onClick={onAgain} className={`mt-5 ${primaryButton}`}>
            Book another demo ambulance
          </button>
        </div>
        <TripTimeline trip={booking} />
      </div>
    </Card>
  );
}

/** gps: the position that the dashboard follows already: { coords, status, refresh }. */
export function FleetDemo({ gps }) {
  const options = useApiResource("/demo-fleet/options");
  const history = useApiResource("/demo-fleet/bookings", { select: (r) => r.bookings });
  const { fleet, error, live, reload } = useDemoFleet();
  const [asked, setAsked] = useState(false); // "Book ambulance" was pressed, the position is not known yet
  const [pickup, setPickup] = useState(null);
  const [step, setStep] = useState("pickup"); // pickup | choose | confirm
  const [destination, setDestination] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [finished, setFinished] = useState(null);
  const [view, setView] = useState("live"); // live | google
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const trip = fleet?.my_booking || null;
  const running = fleet?.status === "running";
  const nearby = useNearby(pickup, !trip && running && step !== "pickup");
  const top = useRef(null);

  // A trip that was there a moment ago and is now gone has ended.
  const lastTrip = useRef(null);
  useEffect(() => {
    if (!fleet) return;
    const before = lastTrip.current;
    lastTrip.current = trip;
    if (before && !trip) {
      setStep("pickup");
      setSelectedId(null);
      setView("live");
      history.reload().then((rows) => setFinished(rows?.find((b) => b.id === before.id) || null));
    }
    if (!before && trip) {
      setFinished(null);
      setSelectedId(null);
    }
    // Only the appearing and disappearing of a trip matters here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fleet]);

  const choosePickup = (place) => {
    const { reference, pickup_limit_km: limit } = options.data;
    const away = kmBetween(place, reference);
    if (away > limit) {
      setMessage({ type: "error", text: `${place.label === "My location" ? "You are" : "This point is"} about ${Math.round(away).toLocaleString("en-IN")} km from ${reference.name}. The demo ambulances drive only within ${limit} km of it, so choose a pickup point from the list or on the map.` });
      return;
    }
    setMessage(null);
    setFinished(null);
    setAsked(false);
    setPickup(place);
    setSelectedId(null);
    setStep("choose");
  };

  const locate = () => {
    setAsked(true);
    if (!gps.coords) gps.refresh();
  };
  useEffect(() => {
    if (!asked || !gps.coords) return;
    setAsked(false);
    choosePickup({ lat: gps.coords.lat, lng: gps.coords.lng, label: "My location" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked, gps.coords]);

  const act = async (work) => {
    setBusy(true);
    setMessage(null);
    try {
      await work();
      await reload();
      return true;
    } catch (e) {
      setMessage({ type: "error", text: e.message });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const confirm = async () => {
    const ok = await act(() =>
      apiFetch("/demo-fleet/bookings", { method: "POST", body: JSON.stringify({ ...pickup, destination_id: destination || undefined, ambulance_id: selectedId }) })
    );
    if (ok) top.current?.scrollIntoView({ block: "start" });
    else {
      setStep("choose");
      nearby.reload();
    }
  };
  const cancel = () => {
    if (!window.confirm("Cancel this demo booking?")) return;
    act(() => apiFetch(`/demo-fleet/bookings/${trip.id}/cancel`, { method: "POST", body: JSON.stringify({ reason: "Cancelled by the patient" }) }));
  };

  if (!options.data || !fleet) {
    return (
      <div className="space-y-5">
        <DemoModeBar />
        <Card title="Demo ambulances">
          <SectionState loading={!options.error && !error} error={options.error || error} onRetry={() => (options.error ? options.reload() : reload())} />
        </Card>
      </div>
    );
  }
  if (!fleet.enabled) {
    return (
      <div className="space-y-5">
        <DemoModeBar />
        <Card title="Demo ambulances">
          <p className="text-sm text-sc-muted">The administrator has switched this demonstration off.</p>
        </Card>
      </div>
    );
  }

  const { reference, destinations } = options.data;
  const vehicle = fleet.units.find((u) => u.id === (trip?.ambulance.id || selectedId));
  const past = (history.data || []).filter((b) => !b.is_running && b.id !== finished?.id);
  const mapHeight = trip ? "h-[58vh] min-h-[360px] xl:h-[calc(100vh-13rem)] xl:min-h-[560px]" : "h-[420px] sm:h-[560px]";

  return (
    <div ref={top} className="scroll-mt-24 space-y-5">
      <DemoModeBar count={fleet.units.length} />
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      {error && <ActionMessage message={{ type: "error", text: `The positions are not up to date: ${error.message}` }} />}
      {!running && (
        <p role="status" className="rounded-2xl bg-amber-500/10 p-4 text-sm text-sc-warning">
          The administrator has {fleet.status === "paused" ? "paused" : "stopped"} the demonstration, so the ambulances stand still and cannot be booked.
        </p>
      )}
      {finished && !trip && step === "pickup" && <FinishedCard booking={finished} onAgain={() => setFinished(null)} />}

      <div className="grid items-start gap-5 xl:grid-cols-12 xl:grid-rows-[auto_1fr]">
        {/* Phone: time and distance, map, details. Large screen: the map on the right of both. */}
        {trip && (
          <div className="min-w-0 xl:col-span-4">
            <TripSummary trip={trip} unit={vehicle} speed={fleet.speed} />
          </div>
        )}
        <div className={`min-w-0 xl:col-span-8 xl:col-start-5 xl:row-span-2 xl:row-start-1 ${trip ? "xl:sticky xl:top-20" : "order-2"}`}>
          <div className="mb-2.5 flex min-h-9 flex-wrap items-center justify-between gap-2">
            {trip ? (
              <Segments
                label="Map"
                value={view}
                onChange={setView}
                items={[
                  ["live", "Live map"],
                  ["google", "Google Maps"],
                ]}
              />
            ) : (
              <p className="text-sm">
                <strong className="font-semibold">{fleet.units.filter((u) => u.is_available).length}</strong> of {fleet.units.length} ambulances are available
              </p>
            )}
            <LiveBadge live={live} running={running} />
          </div>
          {trip && view === "google" ? (
            <GoogleRoute trip={trip} unit={vehicle} heightClass={mapHeight} />
          ) : (
            <DemoFleetMap
              fleet={fleet}
              reference={reference}
              pickup={step === "pickup" ? null : pickup}
              trip={trip}
              selectedId={selectedId}
              card={step === "pickup"}
              onSelect={(id) => (step === "confirm" ? null : setSelectedId(id))}
              onPickup={trip || step === "confirm" ? null : (lat, lng) => choosePickup({ lat, lng, label: "Point on the map" })}
              heightClass={mapHeight}
            />
          )}
        </div>

        <div className={`min-w-0 xl:col-span-4 xl:col-start-1 ${trip ? "xl:row-start-2" : "xl:row-start-1"}`}>
          {trip ? (
            <TripDetails trip={trip} unit={vehicle} busy={busy} onCancel={cancel} />
          ) : (
            <Card title={{ pickup: "Where are you?", choose: "Ambulances near you", confirm: "Check and confirm" }[step]}>
              {step === "pickup" && (
                <>
                  <PickupStep options={options.data} finding={asked && gps.status === "detecting"} pickup={pickup} onPick={choosePickup} onLocate={locate} />
                  {asked && !["detecting", "granted"].includes(gps.status) && (
                    <p role="alert" className="mt-4 flex gap-2 rounded-xl bg-amber-500/10 p-3 text-xs text-sc-warning">
                      <Crosshair className="h-4 w-4 shrink-0" />
                      {gps.status === "denied" ? "Your browser did not allow the location. Choose a pickup point from the list or on the map." : "Your location could not be found. Choose a pickup point from the list or on the map."}
                    </p>
                  )}
                </>
              )}
              {step === "choose" && (
                <ChooseStep
                  pickup={pickup}
                  nearby={nearby}
                  fleet={fleet}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  onChangePickup={() => setStep("pickup")}
                  destination={destination}
                  setDestination={setDestination}
                  destinations={destinations}
                  onContinue={() => setStep("confirm")}
                />
              )}
              {step === "confirm" && vehicle && (
                <ConfirmStep
                  pickup={pickup}
                  vehicle={vehicle}
                  way={nearby.rows?.find((r) => r.id === selectedId)}
                  hospital={destinations.find((d) => d.id === destination)?.name || "The nearest one (automatic)"}
                  busy={busy || !running}
                  onBack={() => setStep("choose")}
                  onConfirm={confirm}
                />
              )}
            </Card>
          )}
        </div>
      </div>

      {past.length > 0 && (
        <Card title={`My earlier demo bookings (${past.length})`}>
          <ul className="divide-y divide-sc-border text-xs">
            {past.slice(0, 6).map((b) => (
              <li key={b.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
                <span className="min-w-0">
                  <span className="block text-sm font-semibold">
                    {b.ambulance.id}, {b.booking_id}
                  </span>
                  <span className="text-sc-muted">
                    {formatWhen(b.created_at)}, {b.pickup.label || "Point on the map"} to {b.destination.name}
                  </span>
                </span>
                <StatusPill status={b.status} />
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
