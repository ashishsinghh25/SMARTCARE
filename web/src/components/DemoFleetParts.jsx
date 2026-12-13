import React from "react";
import { Check, FlaskConical, Phone, Wifi, WifiOff, X } from "lucide-react";
import { FLEET_STATUS } from "./DemoFleetMap";

// Small parts shared by the booking screen of the patient and the operations dashboard.

/** Always the first thing on every screen of the simulated fleet. */
export function DemoModeBar({ count }) {
  return (
    <div role="note" aria-label="Demo mode" className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3">
      <span className="inline-flex items-center gap-1.5 rounded-lg bg-amber-400 px-2.5 py-1 text-xs font-bold text-slate-950">
        <FlaskConical className="h-3.5 w-3.5" /> DEMO MODE
      </span>
      <p className="min-w-0 flex-1 basis-64 text-sm">
        <strong className="font-semibold">{count ? `${count} simulated ambulances.` : "Simulated ambulances."}</strong> A booking here sends no real vehicle and no medical help.
      </p>
      <a href="tel:112" className="inline-flex items-center gap-2 rounded-full bg-sc-danger px-4 py-2.5 text-xs font-semibold text-white hover:bg-red-700">
        <Phone className="h-3.5 w-3.5" /> Real emergency: call 112
      </a>
    </div>
  );
}

/** How the positions arrive: over the live connection, or asked every few seconds. */
export function LiveBadge({ live, running = true }) {
  const Icon = live ? Wifi : WifiOff;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-sc-muted">
      <Icon className={`h-3.5 w-3.5 ${live ? "text-sc-success" : "text-sc-warning"}`} />
      {!running ? "Standing still" : live ? "Live, new position every 2 s" : "New position every 3 s"}
    </span>
  );
}

export function UnitStatus({ status }) {
  const { label, color, filled } = FLEET_STATUS[status];
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-2.5 w-2.5 shrink-0 rounded-full border-2" style={{ borderColor: color, background: filled ? color : "transparent" }} /> {label}
    </span>
  );
}

const clock = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

// [status, title, whether it is a part of the step before]
const STEPS = [
  ["requested", "Booking confirmed"],
  ["accepted", "Ambulance assigned"],
  ["on_the_way", "On the way"],
  ["arrived", "Arrived"],
  ["patient_picked_up", "Driving to the hospital", true],
  ["reached_hospital", "Reached the hospital", true],
  ["completed", "Completed"],
];

/** The steps of a demo booking with the time of each one. Steps that are still to come are grey. */
export function TripTimeline({ trip }) {
  const done = Object.fromEntries(trip.timeline.map((t) => [t.status, t]));
  const cancelled = done.cancelled;
  const steps = cancelled ? [...STEPS.filter(([id]) => done[id]), ["cancelled", "Cancelled"]] : STEPS;
  return (
    <ol aria-label="Progress of the booking">
      {steps.map(([id, title, small], i) => {
        const entry = done[id];
        const current = trip.status === id && !["completed", "cancelled"].includes(id);
        const last = i === steps.length - 1;
        const tone = id === "cancelled" ? "bg-sc-danger text-white" : entry ? "bg-sc-primary text-white" : "border-2 border-sc-border bg-sc-surface";
        return (
          <li key={id} aria-current={current ? "step" : undefined} className="relative flex gap-3 pb-4 last:pb-0">
            {!last && <span aria-hidden="true" className={`absolute bottom-0 left-[11px] top-6 w-0.5 ${done[steps[i + 1][0]] ? "bg-sc-primary" : "bg-sc-border"}`} />}
            <span className="flex h-6 w-6 shrink-0 items-center justify-center">
              <span className={`flex items-center justify-center rounded-full ${small ? "h-4 w-4" : "h-6 w-6"} ${tone} ${current ? "ring-4 ring-sc-primary/25" : ""}`}>
                {entry && !small && (id === "cancelled" ? <X className="h-3.5 w-3.5" /> : <Check className="h-3.5 w-3.5" />)}
              </span>
            </span>
            <span className="min-w-0 flex-1 pt-0.5 text-xs">
              <span className="flex items-baseline justify-between gap-3">
                <span className={`${small ? "" : "text-sm"} ${entry ? "font-semibold" : "text-sc-muted"}`}>{title}</span>
                {entry && <time className="shrink-0 tabular-nums text-sc-muted">{clock(entry.timestamp)}</time>}
              </span>
              {entry?.note && <span className="mt-0.5 block text-sc-muted">{entry.note}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** Label and value pairs. rows: [label, value]; empty values are left out. */
export function Facts({ rows, className = "grid-cols-2" }) {
  return (
    <dl className={`grid gap-x-5 gap-y-3 text-xs ${className}`}>
      {rows
        .filter(([, value]) => value !== null && value !== undefined && value !== "")
        .map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-sc-muted">{label}</dt>
            <dd className="mt-0.5 break-words text-sm font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
    </dl>
  );
}
