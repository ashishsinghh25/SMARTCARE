import React from "react";
import { CheckCircle2, Clock, Hospital, Navigation, Siren, UserCheck } from "lucide-react";

const STAGES = [
  { key: "assigned", label: "Assigned", icon: Siren },
  { key: "en_route_to_patient", label: "On the way", icon: Navigation },
  { key: "patient_picked_up", label: "Picked up", icon: UserCheck },
  { key: "en_route_to_hospital", label: "To hospital", icon: Hospital },
  { key: "completed", label: "Arrived", icon: CheckCircle2 },
];

const ORDER = {
  requested: 0,
  searching: 0,
  assigned: 0,
  accepted: 0,
  en_route_to_patient: 1,
  patient_picked_up: 2,
  en_route_to_hospital: 3,
  completed: 4,
  // Steps of a real ambulance booking (the ones above are from the SOS demonstration)
  on_the_way: 1,
  arrived: 1,
  reached_hospital: 4,
};

export function DispatchTimeline({ status = "assigned", timeline = [] }) {
  const currentIdx = ORDER[status] ?? 0;

  return (
    <div className="space-y-4">
      {/* Horizontal step progress */}
      <div className="grid grid-cols-5 gap-1.5">
        {STAGES.map((st, idx) => {
          const Icon = st.icon;
          const done = idx < currentIdx || status === "completed";
          const active = idx === currentIdx && status !== "completed";
          return (
            <div key={st.key} className="flex flex-col items-center text-center">
              <div
                className={`flex h-8 w-8 items-center justify-center rounded-full border text-xs transition ${
                  done
                    ? "border-emerald-600 bg-emerald-600 text-white"
                    : active
                    ? "border-sc-primary bg-sc-primary text-white ring-4 ring-sc-primary/20"
                    : "border-sc-border bg-sc-elevated text-sc-muted"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
              </div>
              <span
                className={`mt-1.5 text-[11px] font-semibold leading-tight ${
                  active ? "text-sc-primary" : done ? "text-sc-text" : "text-sc-muted"
                }`}
              >
                {st.label}
              </span>
            </div>
          );
        })}
      </div>

      {/* Detailed timestamped event feed */}
      {timeline?.length > 0 && (
        <div className="space-y-2 border-t border-sc-border pt-3">
          <h3 className="text-sm font-bold">What happened so far</h3>
          <div className="max-h-36 space-y-1.5 overflow-y-auto pr-1">
            {[...timeline].reverse().map((ev, i) => (
              <div key={`${ev.status}-${i}`} className="flex items-start justify-between gap-3 rounded-xl bg-sc-elevated px-3 py-2 text-xs">
                <div>
                  <p className="font-semibold text-sc-text">{ev.label}</p>
                  {ev.note && <p className="text-[12px] text-sc-muted">{ev.note}</p>}
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 text-[11px] tabular-nums text-sc-muted">
                  <Clock className="h-3 w-3" />
                  {ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : ""}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
