import React from "react";
import { Link } from "react-router-dom";
import { Phone } from "lucide-react";
import { Card } from "./PartnerUI";
import { SectionState, useApiResource } from "./StatusViews";

const COLLEGE = { lat: 13.0674701, lng: 77.5043645 };
// About 100 m precise: enough for a list, and small GPS movements do not reload it.
export const near = (coords) => {
  const { lat, lng } = coords || COLLEGE;
  return `lat=${lat.toFixed(3)}&lng=${lng.toFixed(3)}`;
};
const callLink = (phone) => `tel:${phone.replace(/\s/g, "")}`;
const date = (iso) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "");

function CallButton({ phone }) {
  return (
    <a href={callLink(phone)} className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-sc-danger/10 px-3 py-2 font-semibold text-sc-danger hover:bg-sc-danger/15">
      <Phone className="h-3.5 w-3.5" /> {phone}
    </a>
  );
}

/** Real hospitals that state a 24x7 emergency service, nearest first. Never simulated ones. */
export function RealEmergencyHospitals({ coords }) {
  const { data, error, loading, reload } = useApiResource(`/maps/hospitals/nearby?${near(coords)}&radius_km=50&emergency_only=true&include_mock=false&include_overpass=false`);
  const rows = (data?.hospitals || []).filter((h) => h.emergency_status === "24x7").slice(0, 5);
  return (
    <Card title="Nearest 24-hour emergency hospitals">
      <p className="mb-3 text-xs text-sc-muted">{coords ? "Real hospitals near you." : "Your location is not shared, so these are near Sapthagiri College."} Call before you travel.</p>
      <SectionState loading={loading && !data} error={error} onRetry={reload} isEmpty={rows.length === 0} emptyText="No hospital with a stated 24-hour emergency service is listed within 50 km. Call 108 or 112.">
        <ul className="space-y-2 text-xs">
          {rows.map((h) => (
            <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-sc-elevated p-3">
              <Link to={`/hospitals/${h.id}`} className="min-w-0 flex-1 hover:text-sc-primary">
                <span className="block text-sm font-semibold">{h.name}</span>
                <span className="text-sc-muted">
                  {h.distance_km} km, about {h.eta_minutes} min by road
                </span>
              </Link>
              {(h.emergency_phone || h.phone) && <CallButton phone={h.emergency_phone || h.phone} />}
            </li>
          ))}
        </ul>
      </SectionState>
      <Link to="/hospitals" className="mt-3 inline-block text-xs font-semibold text-sc-primary hover:underline">
        Search all places
      </Link>
    </Card>
  );
}

/** Real ambulance operators to call directly. SMARTCARE cannot dispatch them or see their vehicles. */
export function AmbulanceOperators({ coords }) {
  const { data, error, loading, reload } = useApiResource(`/ambulance/operators?${near(coords)}`);
  const rows = data?.operators || [];
  return (
    <Card title="Ambulance services to call">
      <p className="mb-3 text-xs text-sc-muted">{data?.notice || "In an emergency call 108 or 112 first."}</p>
      <SectionState loading={loading && !data} error={error} onRetry={reload} isEmpty={rows.length === 0} emptyText="No ambulance operator is listed yet. Call 108 or 112.">
        <ul className="grid gap-2 text-xs md:grid-cols-2">
          {rows.map((o) => (
            <li key={o.id} className="flex flex-col justify-between gap-2 rounded-xl bg-sc-elevated p-3">
              <div>
                <p className="text-sm font-semibold">{o.name}</p>
                <p className="text-sc-muted">
                  {[o.available_24x7 ? "24 hours" : "Hours not stated", o.service_area, o.distance_km != null ? `hospital ${o.distance_km} km away` : null].filter(Boolean).join(", ")}
                </p>
                {o.phone_note && <p className="mt-1 text-sc-muted">{o.phone_note}</p>}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                {o.phone || o.hospital_phone ? <CallButton phone={o.phone || o.hospital_phone} /> : <span className="text-sc-muted">No number published</span>}
                <a href={o.source_url} target="_blank" rel="noreferrer" title={o.evidence} className="text-sc-primary hover:underline">
                  Source, checked {date(o.checked_at)}
                </a>
              </div>
            </li>
          ))}
        </ul>
      </SectionState>
    </Card>
  );
}
