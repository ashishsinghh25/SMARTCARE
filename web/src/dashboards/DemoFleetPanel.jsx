import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, MousePointerClick, Pause, Play, RotateCcw, SkipForward, UserPlus, Wrench } from "lucide-react";
import { DemoFleetMap, FLEET_STATUS } from "../components/DemoFleetMap";
import { DemoModeBar, Facts, LiveBadge, TripTimeline, UnitStatus } from "../components/DemoFleetParts";
import { googleMapsUrl } from "../components/GoogleMap";
import { Card, Field, formatWhen, inputClass, plainButton, primaryButton, Segments, StatusPill, useAction } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { useDemoFleet } from "../hooks/useDemoFleet";
import { apiFetch } from "../services/api";

// Operations dashboard of the SIMULATED fleet: for super administrators and for the demo fleet operator.

export const FLEET_VIEWS = [
  ["live", "Live map"],
  ["vehicles", "Vehicles"],
  ["trips", "Trips"],
  ["settings", "Simulation"],
];
const STATUS_WORDS = { running: "Running", paused: "Paused", stopped: "Stopped" };
const EN_ROUTE = ["to_pickup", "at_pickup", "to_hospital", "at_hospital"];
const FILTERS = [
  ["all", "All", () => true],
  ["available", "Available", (u) => u.is_available],
  ["assigned", "Assigned", (u) => u.status === "assigned"],
  ["en_route", "En route", (u) => EN_ROUTE.includes(u.status)],
  ["out_of_service", "Out of service", (u) => u.status === "out_of_service"],
];
const iconButton = "inline-flex items-center gap-1.5";
const clock = (iso) => new Date(iso).toLocaleTimeString("en-IN");
const whereTo = (u) => u.destination || (u.status === "returning" ? `Back to ${u.area}` : u.status === "out_of_service" ? "Parked" : `Patrol, ${u.area}`);

/** The numbers in one row, divided by lines. With onClick they also filter the list of vehicles. */
function Totals({ rows }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-sc-border bg-sc-border sm:grid-cols-3 xl:grid-cols-6">
      {rows.map(([label, value, color]) => (
        <div key={label} className="bg-sc-surface px-4 py-3.5">
          <dt className="flex items-center gap-2 text-xs text-sc-muted">
            {color && <span className="h-2 w-2 rounded-full" style={{ background: color }} />} {label}
          </dt>
          <dd className="mt-1 text-2xl font-bold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function UnitDetails({ unit, trip, busy, onStatus, onNext, onEnd }) {
  if (!unit) {
    return (
      <Card title="Ambulance">
        <p className="flex items-center gap-3 text-sm text-sc-muted">
          <MousePointerClick className="h-5 w-5 shrink-0" /> Choose an ambulance on the map or in the list to see its details.
        </p>
      </Card>
    );
  }
  return (
    <Card
      title={
        <>
          {unit.id} <span className="font-normal text-sc-muted">{unit.vehicle_number}</span>
        </>
      }
      action={
        <span className="text-xs font-semibold">
          <UnitStatus status={unit.status} />
        </span>
      }
    >
      <Facts
        rows={[
          ["Type", unit.ambulance_type],
          ["Speed", `${unit.speed_kmh} km/h`],
          ["Driver", unit.driver.name],
          ["Phone (fictional)", unit.driver.phone],
          ["Going to", whereTo(unit)],
          ["Arrival", unit.eta_minutes ? `${unit.eta_minutes} min, ${unit.remaining_km} km left` : null],
          ["Position (simulated)", `${unit.lat.toFixed(5)}, ${unit.lng.toFixed(5)}`],
          ["Last update", clock(unit.last_update)],
          ["Booking", trip ? `${trip.booking_id}${trip.is_test ? " (test)" : ""}` : "None"],
          ["Licence", unit.driver.licence],
        ]}
      />
      <div className="mt-5 flex flex-wrap gap-2">
        {trip ? (
          <>
            <button type="button" disabled={busy} onClick={() => onNext(trip)} className={`${iconButton} ${primaryButton}`}>
              <SkipForward className="h-3.5 w-3.5" /> Next step
            </button>
            <button type="button" disabled={busy} onClick={() => onEnd(trip)} className={`text-sc-danger ${plainButton}`}>
              End trip
            </button>
          </>
        ) : unit.status === "out_of_service" ? (
          <button type="button" disabled={busy} onClick={() => onStatus(unit, "available")} className={`${iconButton} ${primaryButton}`}>
            <Play className="h-3.5 w-3.5" /> Make available
          </button>
        ) : (
          <button type="button" disabled={busy} onClick={() => onStatus(unit, "out_of_service")} className={`${iconButton} ${plainButton}`}>
            <Wrench className="h-3.5 w-3.5" /> Take out of service
          </button>
        )}
        <a href={googleMapsUrl(unit.lat, unit.lng)} target="_blank" rel="noreferrer" className={`${iconButton} ${plainButton}`}>
          Google Maps <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
      {trip && (
        <details key={trip.id} open className="mt-5 text-xs">
          <summary className="mb-3 cursor-pointer font-semibold">Progress of {trip.booking_id}</summary>
          <TripTimeline trip={trip} />
        </details>
      )}
    </Card>
  );
}

function UnitTable({ units, selectedId, onSelect }) {
  if (units.length === 0) return <p className="py-8 text-center text-sm text-sc-muted">No ambulance has this status now.</p>;
  const look = (u) => (selectedId === u.id ? "bg-sc-primary/10" : "hover:bg-sc-elevated");
  return (
    <>
      <ul className="divide-y divide-sc-border md:hidden">
        {units.map((u) => (
          <li key={u.id}>
            <button type="button" aria-pressed={selectedId === u.id} onClick={() => onSelect(u.id)} className={`flex w-full items-center justify-between gap-3 px-2 py-3 text-left text-xs ${look(u)}`}>
              <span className="min-w-0">
                <span className="block text-sm font-semibold">{u.id}</span>
                <span className="block truncate text-sc-muted">{whereTo(u)}</span>
              </span>
              <span className="shrink-0 text-right">
                <UnitStatus status={u.status} />
                <span className="block tabular-nums text-sc-muted">
                  {u.speed_kmh} km/h{u.eta_minutes ? `, ${u.eta_minutes} min` : ""}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full min-w-[760px] text-left text-xs">
          <thead className="text-sc-muted">
            <tr className="border-b border-sc-border [&>th]:px-3 [&>th]:py-2.5 [&>th]:font-medium">
              <th>Ambulance</th>
              <th>Status</th>
              <th>Driver</th>
              <th>Type</th>
              <th>Going to</th>
              <th className="text-right">Speed</th>
              <th className="text-right">Arrival</th>
              <th>Booking</th>
            </tr>
          </thead>
          <tbody>
            {units.map((u) => (
              <tr key={u.id} onClick={() => onSelect(u.id)} className={`cursor-pointer border-b border-sc-border last:border-0 [&>td]:px-3 [&>td]:py-2.5 ${look(u)}`}>
                <td>
                  <button type="button" aria-pressed={selectedId === u.id} className="text-left font-semibold">
                    {u.id} <span className="block font-normal text-sc-muted">{u.vehicle_number}</span>
                  </button>
                </td>
                <td className="whitespace-nowrap">
                  <UnitStatus status={u.status} />
                </td>
                <td>{u.driver.name.replace(" (demo driver)", "")}</td>
                <td>{u.ambulance_type}</td>
                <td>{whereTo(u)}</td>
                <td className="whitespace-nowrap text-right tabular-nums">{u.speed_kmh} km/h</td>
                <td className="whitespace-nowrap text-right tabular-nums">{u.eta_minutes ? `${u.eta_minutes} min` : "–"}</td>
                <td className="whitespace-nowrap">{u.booking_id || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** view: one of FLEET_VIEWS. Without onView (the operations page has its own menu) the switch is hidden. */
export function DemoFleetPanel({ view: wanted, onView }) {
  const [ownView, setOwnView] = useState("live");
  const view = wanted || ownView;
  const options = useApiResource("/demo-fleet/options");
  const history = useApiResource("/demo-fleet/bookings");
  const { fleet, error, live, setFleet, reload } = useDemoFleet();
  const { busy, message, setMessage, run } = useAction(history.reload);
  const [filter, setFilter] = useState("all");
  const [selectedId, setSelectedId] = useState(null);
  const [testCount, setTestCount] = useState(3);

  // A trip began or ended by itself: the history has changed too.
  const runningIds = (fleet?.active_bookings || []).map((b) => b.id).join();
  useEffect(() => {
    if (fleet) history.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runningIds]);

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

  const send = async (method, path, body) => {
    const res = await apiFetch(`/demo-fleet${path}`, { method, body: JSON.stringify(body || {}) });
    if (res.fleet) setFleet(res.fleet);
    else await reload();
    return res;
  };
  const trips = fleet.active_bookings || [];
  const isRunning = fleet.enabled && fleet.status === "running";
  const control = (action, text) => run(() => send("POST", "/control", { action }), text);
  const change = (body, text) => run(() => send("PATCH", "/settings", body), text);
  const endsTrips = trips.length ? ` ${trips.length} running trip(s) will be ended.` : "";
  const reset = () => window.confirm(`Put all demo ambulances back to their starting places?${endsTrips}`) && control("reset", "The fleet was reset. Press Start to let it drive again.");
  const toggle = () =>
    fleet.enabled
      ? window.confirm(`Switch the demonstration off for everybody?${endsTrips}`) && control("disable", "The demonstration is off.")
      : control("enable", "The demonstration is on and running.");
  const endTrip = (b) => window.confirm(`End the trip ${b.booking_id}?`) && run(() => send("POST", `/bookings/${b.id}/cancel`, { reason: "Ended by the administrator" }), `${b.booking_id} was ended.`);
  const nextStep = (b) => run(() => send("POST", `/bookings/${b.id}/next-step`), `${b.ambulance.id} moved to its next step.`);
  const unitStatus = (unit, status) => run(() => send("PATCH", `/units/${unit.id}`, { status }), status === "available" ? `${unit.id} is available.` : `${unit.id} is out of service.`);
  const startTests = () => run(() => send("POST", "/test-bookings", { count: testCount }), `${testCount} test booking(s) started with invented patients.`);

  const { size, radius_km: radius, speeds, reference, areas } = options.data;
  const numbers = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i);
  const unit = fleet.units.find((u) => u.id === selectedId) || null;
  const unitTrip = trips.find((b) => b.ambulance.id === selectedId) || null;
  const shown = fleet.units.filter(FILTERS.find(([id]) => id === filter)[2]);
  const count = (test) => fleet.units.filter(test).length;
  const rows = history.data?.bookings || [];
  const past = rows.filter((b) => !b.is_running);
  const select = (id) => setSelectedId(id === selectedId ? null : id);
  const details = <UnitDetails unit={unit} trip={unitTrip} busy={busy} onStatus={unitStatus} onNext={nextStep} onEnd={endTrip} />;

  return (
    <div className="space-y-5">
      <DemoModeBar count={fleet.units.length} />
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      {error && <ActionMessage message={{ type: "error", text: `The positions are not up to date: ${error.message}` }} />}

      <div className="flex flex-wrap items-center gap-2">
        {fleet.enabled && (
          <>
            {isRunning ? (
              <button type="button" disabled={busy} onClick={() => control("pause", "Paused. All ambulances stand still.")} className={`${iconButton} ${primaryButton}`}>
                <Pause className="h-3.5 w-3.5" /> Pause
              </button>
            ) : (
              <button type="button" disabled={busy} onClick={() => control(fleet.status === "paused" ? "resume" : "start", "The ambulances are driving.")} className={`${iconButton} ${primaryButton}`}>
                <Play className="h-3.5 w-3.5" /> {fleet.status === "paused" ? "Resume" : "Start"}
              </button>
            )}
            <button type="button" disabled={busy} onClick={reset} className={`${iconButton} ${plainButton}`}>
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </button>
            <span className="inline-flex items-center gap-1">
              <button type="button" disabled={busy || !isRunning} onClick={startTests} className={`${iconButton} ${plainButton}`}>
                <UserPlus className="h-3.5 w-3.5" /> Start test bookings
              </button>
              <select aria-label="Number of test bookings" value={testCount} onChange={(e) => setTestCount(Number(e.target.value))} className="rounded-xl border border-sc-border bg-sc-surface px-2 py-2 text-xs font-semibold">
                {numbers(1, options.data.max_test_bookings).map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </span>
          </>
        )}
        <span className="ml-auto flex flex-wrap items-center gap-3">
          <LiveBadge live={live} running={isRunning} />
          <StatusPill status={isRunning ? "active" : "pending"} label={fleet.enabled ? STATUS_WORDS[fleet.status] : "Switched off"} />
        </span>
      </div>

      {!wanted && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segments label="Part of the dashboard" value={view} onChange={onView || setOwnView} items={FLEET_VIEWS} />
          <Link to="/dashboard/ambulance-operations" className="text-xs font-semibold text-sc-primary hover:underline">
            Open as a full page
          </Link>
        </div>
      )}

      {!fleet.enabled && view !== "settings" && (
        <Card title="The demonstration is switched off">
          <p className="mb-4 text-sm text-sc-muted">Nobody can see or book the demo ambulances now.</p>
          <button type="button" disabled={busy} onClick={toggle} className={primaryButton}>
            Switch demo mode on
          </button>
        </Card>
      )}

      {fleet.enabled && ["live", "vehicles"].includes(view) && (
        <Totals
          rows={[
            ["Total", fleet.units.length],
            ["Available", count((u) => u.is_available), FLEET_STATUS.available.color],
            ["Assigned", count((u) => u.status === "assigned"), FLEET_STATUS.assigned.color],
            ["En route", count((u) => EN_ROUTE.includes(u.status)), FLEET_STATUS.to_pickup.color],
            ["Out of service", count((u) => u.status === "out_of_service"), FLEET_STATUS.out_of_service.color],
            ["Completed trips", history.data?.totals?.completed ?? "–"],
          ]}
        />
      )}

      {fleet.enabled && view === "live" && (
        <div className="grid items-start gap-5 xl:grid-cols-12">
          <div className="min-w-0 xl:col-span-8">
            <DemoFleetMap fleet={fleet} reference={reference} trip={unitTrip} selectedId={selectedId} onSelect={setSelectedId} card={false} heightClass="h-[58vh] min-h-[380px] xl:h-[640px]" />
          </div>
          <div className="min-w-0 space-y-5 xl:col-span-4">
            {details}
            <Card title={`Running trips (${trips.length})`}>
              {trips.length === 0 ? (
                <p className="text-sm text-sc-muted">Nobody has booked a demo ambulance now. Start test bookings to show several trips at once.</p>
              ) : (
                <ul className="divide-y divide-sc-border text-xs">
                  {trips.map((b) => (
                    <li key={b.id}>
                      <button type="button" aria-pressed={selectedId === b.ambulance.id} onClick={() => select(b.ambulance.id)} className={`flex w-full items-center justify-between gap-3 rounded-lg px-2 py-2.5 text-left ${selectedId === b.ambulance.id ? "bg-sc-primary/10" : "hover:bg-sc-elevated"}`}>
                        <span className="min-w-0">
                          <span className="block text-sm font-semibold">
                            {b.ambulance.id} <span className="font-normal text-sc-muted">{b.booking_id}</span>
                          </span>
                          <span className="block truncate text-sc-muted">{b.status_label}</span>
                        </span>
                        <span className="shrink-0 font-semibold tabular-nums">{b.eta_minutes ? `${b.eta_minutes} min` : ""}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}

      {fleet.enabled && view === "vehicles" && (
        <div className="grid items-start gap-5 2xl:grid-cols-12">
          <div className="min-w-0 2xl:order-2 2xl:col-span-4">{details}</div>
          <div className="min-w-0 2xl:col-span-8">
            <Card title={`Ambulances (${shown.length})`} action={<Segments label="Status" value={filter} onChange={setFilter} items={FILTERS} />}>
              <UnitTable units={shown} selectedId={selectedId} onSelect={select} />
            </Card>
          </div>
        </div>
      )}

      {view === "trips" && (
        <div className="grid items-start gap-5 lg:grid-cols-2">
          <Card title={`Running trips (${trips.length})`}>
            {trips.length === 0 && <p className="text-sm text-sc-muted">No trip is running now.</p>}
            <ul className="divide-y divide-sc-border text-xs">
              {trips.map((b) => (
                <li key={b.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0">
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">
                      {b.booking_id}, {b.ambulance.id}
                    </span>
                    <span className="text-sc-muted">
                      {b.status_label}
                      {b.eta_minutes ? `, ${b.eta_minutes} min left` : ""}. To {b.destination.name}
                    </span>
                  </span>
                  <span className="flex gap-2">
                    <button type="button" disabled={busy} onClick={() => nextStep(b)} className={plainButton}>
                      Next step
                    </button>
                    <button type="button" disabled={busy} onClick={() => endTrip(b)} className={`text-sc-danger ${plainButton}`}>
                      End
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Finished trips" action={<span className="text-xs text-sc-muted">{history.data?.totals ? `${history.data.totals.completed} completed, ${history.data.totals.cancelled} cancelled` : ""}</span>}>
            <SectionState loading={history.loading && !history.data} error={history.error} onRetry={history.reload} isEmpty={past.length === 0} emptyText="No trip was finished yet.">
              <ul className="max-h-[32rem] divide-y divide-sc-border overflow-y-auto text-xs">
                {past.map((b) => (
                  <li key={b.id} className="flex items-center justify-between gap-3 py-2.5">
                    <span className="min-w-0">
                      <span className="block font-semibold">
                        {b.booking_id}, {b.ambulance.id}
                        {b.is_test ? " (test)" : ""}
                      </span>
                      <span className="text-sc-muted">
                        {formatWhen(b.created_at)}, to {b.destination.name}
                      </span>
                    </span>
                    <StatusPill status={b.status} />
                  </li>
                ))}
              </ul>
            </SectionState>
          </Card>
        </div>
      )}

      {view === "settings" && (
        <div className="grid items-start gap-5 lg:grid-cols-2">
          <Card title="Simulation">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Number of ambulances">
                <select value={fleet.size} disabled={busy} onChange={(e) => change({ size: Number(e.target.value) }, `The fleet now has ${e.target.value} ambulances.`)} className={inputClass}>
                  {numbers(size.min, size.max).map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </Field>
              <Field label="Area around the university">
                <select value={fleet.radius_km} disabled={busy} onChange={(e) => change({ radius_km: Number(e.target.value) }, `The fleet now drives within ${e.target.value} km.`)} className={inputClass}>
                  {numbers(radius.min, radius.max).map((n) => (
                    <option key={n} value={n}>
                      {n} km
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Speed of the simulation">
                <select value={fleet.speed} disabled={busy} onChange={(e) => change({ speed: Number(e.target.value) }, `The simulation now runs ${e.target.value} times as fast as real time.`)} className={inputClass}>
                  {speeds.map((s) => (
                    <option key={s} value={s}>
                      {s === 1 ? "Real time" : `${s} times faster`}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="mt-6 border-t border-sc-border pt-4">
              <button type="button" disabled={busy} onClick={toggle} className={fleet.enabled ? `${plainButton} text-sc-danger` : primaryButton}>
                {fleet.enabled ? "Switch demo mode off" : "Switch demo mode on"}
              </button>
              <p className="mt-2 text-xs text-sc-muted">Off means: no patient and no visitor sees the demo ambulances.</p>
            </div>
          </Card>
          <Card title="About this simulation">
            <ul className="space-y-2.5 text-sm text-sc-muted">
              <li>The ambulances, drivers, telephone numbers and bookings are invented. No real service is ever contacted.</li>
              <li>They drive on real roads from {areas.length} areas: {areas.join(", ")}.</li>
              <li>They are kept apart from registered ambulances and real bookings.</li>
              <li>Positions are worked out only while somebody looks at them.</li>
            </ul>
            <p className="mt-4 text-xs text-sc-muted">{options.data.attribution}</p>
          </Card>
        </div>
      )}
    </div>
  );
}
