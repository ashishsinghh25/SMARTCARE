import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MapPin, Search } from "lucide-react";
import { HospitalMap } from "../../components/HospitalMap";
import { DemoTag } from "../../components/PartnerUI";
import { SectionState } from "../../components/StatusViews";
import { HospitalFinder } from "../../pages/HospitalDiscoveryPage";
import { asMapHospitals } from "./PatientHome";

/** Hospitals that work with SMARTCARE: the ones whose doctors can be booked here. */
function SmartcareHospitals({ hospitals, loaded, gps, go }) {
  const [q, setQ] = useState("");
  const [emergencyOnly, setEmergencyOnly] = useState(false);
  const [selected, setSelected] = useState(null);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return hospitals.filter(
      (h) =>
        (!emergencyOnly || h.emergency_services) &&
        (!needle || `${h.name} ${h.address} ${h.city} ${(h.specialties || []).join(" ")} ${(h.treatments_offered || []).join(" ")}`.toLowerCase().includes(needle))
    );
  }, [hospitals, q, emergencyOnly]);
  const onMap = useMemo(() => asMapHospitals(rows), [rows]);
  const bedInfo = (h) => (/UNAVAILABLE/i.test(String(h.capability_breakdown?.live_bed_capacity)) ? null : h.capability_breakdown?.live_bed_capacity);

  return (
    <div className="grid gap-5 xl:grid-cols-12">
      <div className="space-y-4 xl:col-span-7">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex h-11 min-w-[14rem] flex-1 items-center gap-2.5 rounded-full border border-sc-border bg-sc-surface px-3.5 focus-within:border-sc-primary">
            <Search className="h-4 w-4 text-sc-muted" />
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search hospitals" placeholder="Name, treatment or speciality" className="w-full bg-transparent text-sm outline-none" />
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium">
            <input type="checkbox" checked={emergencyOnly} onChange={(e) => setEmergencyOnly(e.target.checked)} /> Emergency care
          </label>
        </div>
        <SectionState loading={!loaded && hospitals.length === 0} isEmpty={rows.length === 0} emptyText="No hospital here matches. Try All hospitals.">
          <ul className="space-y-4">
            {rows.map((h) => (
              <li key={h.id} onMouseEnter={() => setSelected(h.id)} className={`rounded-2xl border bg-sc-surface p-5 shadow-clinical ${selected === h.id ? "border-sc-primary/60" : "border-sc-border"}`}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-bold">{h.name}</h3>
                      {h.is_simulated ? <DemoTag show /> : <span className={`text-xs font-semibold ${h.is_verified ? "text-sc-success" : "text-sc-warning"}`}>{h.is_verified ? "Verified" : "Not verified yet"}</span>}
                    </div>
                    <p className="mt-0.5 text-xs text-sc-muted">{h.address || h.city}</p>
                  </div>
                  {h.distance_km != null && (
                    <p className="shrink-0 text-right">
                      <span className="block text-lg font-bold tabular-nums">{h.distance_km} km</span>
                      <span className="text-xs text-sc-muted">about {h.estimated_travel_minutes} min</span>
                    </p>
                  )}
                </div>
                <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
                  <div>
                    <dt className="text-sc-muted">Treatments</dt>
                    <dd className="font-medium">{(h.capability_breakdown?.treatments_offered || []).join(", ") || "Not given"}</dd>
                  </div>
                  <div>
                    <dt className="text-sc-muted">Facilities</dt>
                    <dd className="font-medium">{(h.capability_breakdown?.facilities_equipment || []).join(", ") || "Not given"}</dd>
                  </div>
                  <div>
                    <dt className="text-sc-muted">Doctors to book</dt>
                    <dd className="font-medium">{h.listed_doctors_count || "None yet"}</dd>
                  </div>
                  <div>
                    <dt className="text-sc-muted">Free beds</dt>
                    <dd className="font-medium">{bedInfo(h) ?? "Not shared by the hospital"}</dd>
                  </div>
                </dl>
                <div className="mt-4 flex flex-wrap gap-2 text-xs font-semibold">
                  <Link to={`/hospitals/${h.id}`} className="rounded-full bg-sc-primary px-4 py-2.5 text-white hover:bg-sc-primary-hover">
                    View hospital
                  </Link>
                  {h.listed_doctors_count > 0 && (
                    <button type="button" onClick={() => go("doctors", h.name)} className="rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated">
                      See doctors
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </SectionState>
      </div>
      <div className="xl:col-span-5">
        <div className="space-y-3 xl:sticky xl:top-24">
          <HospitalMap hospitals={onMap} userCoords={gps.coords} selectedId={selected} heightClass="h-72 xl:h-[32rem]" />
          {!gps.coords && (
            <button type="button" onClick={gps.refresh} className="inline-flex items-center gap-1.5 text-xs font-semibold text-sc-primary hover:underline">
              <MapPin className="h-4 w-4" /> {gps.status === "detecting" ? "Finding your location..." : "Use my location for distances"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function PatientHospitals(props) {
  const [view, setView] = useState("india");
  return (
    <div className="space-y-5">
      <div role="group" aria-label="Which hospitals" className="inline-flex rounded-full bg-sc-surface p-1 text-xs font-semibold shadow-clinical">
        {[
          ["india", "All hospitals"],
          ["smartcare", "Bookable here"],
        ].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)} className={`rounded-full px-4 py-2 ${view === id ? "bg-sc-primary text-white" : "text-sc-muted hover:text-sc-text"}`}>
            {label}
          </button>
        ))}
      </div>
      {view === "smartcare" ? <SmartcareHospitals {...props} /> : <HospitalFinder />}
    </div>
  );
}
