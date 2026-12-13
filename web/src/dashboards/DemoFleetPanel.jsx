import React, { useState } from "react";
import { Ambulance, CheckCircle2, CircleDot, Pause, Play, RotateCcw } from "lucide-react";
import { DemoFleetMap, FLEET_STATUS, useDemoFleet } from "../components/DemoFleetMap";
import { Card, DemoTag, Field, formatWhen, inputClass, MetricTile, plainButton, primaryButton, Segments, StatusPill, useAction } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { apiFetch } from "../services/api";

const STATUS_WORDS = { running: "Running", paused: "Paused", stopped: "Stopped" };

/** Control panel of the SIMULATED fleet around Sapthagiri NPS University. Super administrators only. */
export function DemoFleetPanel() {
  const options = useApiResource("/demo-fleet/options");
  const history = useApiResource("/demo-fleet/bookings", { select: (r) => r.bookings });
  const { fleet, error, setFleet, reload } = useDemoFleet();
  const { busy, message, setMessage, run } = useAction(history.reload);
  const [filter, setFilter] = useState("all");
  const [selectedId, setSelectedId] = useState(null);

  if (!options.data || !fleet) {
    return (
      <Card title="Demo ambulances">
        <SectionState loading={!options.error && !error} error={options.error || error} onRetry={() => (options.error ? options.reload() : reload())} />
      </Card>
    );
  }

  const send = async (method, path, body) => {
    const res = await apiFetch(`/demo-fleet${path}`, { method, body: JSON.stringify(body) });
    setFleet(res.fleet);
    return res;
  };
  const control = (action, text) => run(() => send("POST", "/control", { action }), text);
  const change = (body, text) => run(() => send("PATCH", "/settings", body), text);
  const endsTrips = fleet.active_bookings?.length ? ` ${fleet.active_bookings.length} running demonstration(s) will be ended.` : "";
  const reset = () => window.confirm(`Put all demo ambulances back to their starting places?${endsTrips}`) && control("reset", "The fleet was reset. Press Start to let it drive again.");
  const toggle = () =>
    fleet.enabled
      ? window.confirm(`Switch the demonstration off for everybody?${endsTrips}`) && control("disable", "The demonstration is off.")
      : control("enable", "The demonstration is on and running.");
  const cancel = (b) => run(() => apiFetch(`/demo-fleet/bookings/${b.id}/cancel`, { method: "POST", body: JSON.stringify({ reason: "Ended by the administrator" }) }).then(reload), `${b.booking_id} was ended.`);

  const free = fleet.units.filter((u) => u.is_available);
  const busyUnits = fleet.units.filter((u) => !u.is_available);
  const shown = { all: fleet.units, free, busy: busyUnits }[filter];
  const completed = (history.data || []).filter((b) => b.status === "completed");
  const past = (history.data || []).filter((b) => !b.is_running);
  const { size, radius_km: radius, speeds, reference } = options.data;
  const numbers = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i);
  const selectedTrip = fleet.active_bookings?.find((b) => b.ambulance.id === selectedId) || null;

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      {error && <ActionMessage message={{ type: "error", text: `The positions are not up to date: ${error.message}` }} />}

      <Card
        title="Control"
        action={
          <span className="flex items-center gap-2">
            <DemoTag show />
            <StatusPill status={fleet.enabled && fleet.status === "running" ? "active" : "pending"} label={fleet.enabled ? STATUS_WORDS[fleet.status] : "Switched off"} />
          </span>
        }
      >
        <p className="text-xs text-sc-muted">Simulated ambulances around {reference.name}. They are kept apart from real ambulances and bookings, and no real service is ever contacted. The simulation is only calculated while somebody looks at it.</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={toggle} className={fleet.enabled ? `${plainButton} text-sc-danger` : primaryButton}>
            {fleet.enabled ? "Switch demo mode off" : "Switch demo mode on"}
          </button>
          {fleet.enabled && (
            <>
              {fleet.status === "running" ? (
                <button type="button" disabled={busy} onClick={() => control("pause", "Paused. All ambulances stand still.")} className={`inline-flex items-center gap-1.5 ${primaryButton}`}>
                  <Pause className="h-3.5 w-3.5" /> Pause
                </button>
              ) : (
                <button type="button" disabled={busy} onClick={() => control(fleet.status === "paused" ? "resume" : "start", "The ambulances are driving.")} className={`inline-flex items-center gap-1.5 ${primaryButton}`}>
                  <Play className="h-3.5 w-3.5" /> {fleet.status === "paused" ? "Resume" : "Start"}
                </button>
              )}
              <button type="button" disabled={busy} onClick={reset} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
                <RotateCcw className="h-3.5 w-3.5" /> Reset the fleet
              </button>
            </>
          )}
        </div>
        <div className="mt-5 grid max-w-2xl gap-4 sm:grid-cols-3">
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
      </Card>

      {fleet.enabled && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <MetricTile icon={<Ambulance className="h-5 w-5" />} value={fleet.units.length} label="Demo ambulances" onClick={() => setFilter("all")} />
            <MetricTile icon={<CircleDot className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={free.length} label="Available" onClick={() => setFilter("free")} />
            <MetricTile icon={<Play className="h-5 w-5" />} tone="bg-sc-secondary/10 text-sc-secondary" value={busyUnits.length} label="Assigned" onClick={() => setFilter("busy")} />
            <MetricTile icon={<CheckCircle2 className="h-5 w-5" />} value={history.data ? completed.length : "–"} label="Completed demonstrations" />
          </div>

          <div className="grid items-start gap-5 xl:grid-cols-12">
            <div className="xl:col-span-8">
              <DemoFleetMap fleet={fleet} reference={reference} trip={selectedTrip} selectedId={selectedId} onSelect={setSelectedId} />
            </div>
            <div className="xl:col-span-4">
              <Card title={`Ambulances (${shown.length})`}>
                <Segments
                  label="Which ambulances"
                  value={filter}
                  onChange={setFilter}
                  items={[
                    ["all", "All"],
                    ["free", "Available"],
                    ["busy", "Assigned"],
                  ]}
                />
                <ul className="mt-3 max-h-[25rem] space-y-1.5 overflow-y-auto pr-1 text-xs">
                  {shown.map((u) => (
                    <li key={u.id}>
                      <button type="button" aria-pressed={selectedId === u.id} onClick={() => setSelectedId(selectedId === u.id ? null : u.id)} className={`flex w-full items-center gap-3 rounded-xl border p-2.5 text-left ${selectedId === u.id ? "border-sc-primary bg-sc-primary/5" : "border-transparent bg-sc-elevated hover:border-sc-border"}`}>
                        <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: FLEET_STATUS[u.status].color }} />
                        <span className="min-w-0 flex-1">
                          <span className="block font-semibold">{u.vehicle_number}</span>
                          <span className="block text-sc-muted">{u.driver.name}</span>
                          <span className="text-sc-muted">
                            {FLEET_STATUS[u.status].label}
                            {u.booking_id ? `, ${u.booking_id}` : `, ${u.area}`}
                          </span>
                        </span>
                        {u.eta_minutes > 0 && <span className="shrink-0 font-semibold tabular-nums">{u.eta_minutes} min</span>}
                      </button>
                    </li>
                  ))}
                  {shown.length === 0 && <li className="py-6 text-center text-sc-muted">{filter === "busy" ? "No ambulance is assigned right now." : "No ambulance is free right now."}</li>}
                </ul>
              </Card>
            </div>
          </div>
        </>
      )}

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Card title={`Running demonstrations (${fleet.active_bookings?.length || 0})`}>
          <ul className="space-y-2 text-xs">
            {(fleet.active_bookings || []).map((b) => (
              <li key={b.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-sc-elevated p-3">
                <span className="min-w-0">
                  <span className="block font-semibold">
                    {b.booking_id}, {b.ambulance.vehicle_number}
                  </span>
                  <span className="text-sc-muted">
                    {b.status_label}. To {b.destination.name}
                  </span>
                </span>
                <button type="button" disabled={busy} onClick={() => cancel(b)} className={`text-sc-danger ${plainButton}`}>
                  End
                </button>
              </li>
            ))}
            {!fleet.active_bookings?.length && <li className="text-sc-muted">Nobody is trying the demonstration right now.</li>}
          </ul>
        </Card>
        <Card title={`Finished demonstrations (${past.length})`} action={<button type="button" onClick={history.reload} className={plainButton}>Refresh</button>}>
          <SectionState loading={history.loading && !history.data} error={history.error} onRetry={history.reload} isEmpty={past.length === 0} emptyText="No demonstration was finished yet.">
            <ul className="max-h-80 divide-y divide-sc-border overflow-y-auto text-xs">
              {past.map((b) => (
                <li key={b.id} className="flex items-center justify-between gap-3 py-2.5">
                  <span className="min-w-0">
                    <span className="block font-semibold">
                      {b.booking_id}, {b.ambulance.vehicle_number}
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
    </div>
  );
}
