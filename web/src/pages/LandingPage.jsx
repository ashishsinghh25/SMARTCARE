import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Ambulance, ArrowRight, Building2, CalendarCheck, FileHeart, FlaskConical, Phone, Pill, Search, Stethoscope } from "lucide-react";
import { BrandMark } from "../components/Brand";
import { LiveAmbulanceMap } from "../components/LiveAmbulanceMap";
import { PublicHeader } from "../components/PublicHeader";
import { SectionState, useApiResource } from "../components/StatusViews";
import { homeRouteFor, useAuth } from "../context/AuthContext";

const FEATURES = [
  [Building2, "Find a hospital", "Search by distance, speciality or emergency care. Every place shows where its details come from."],
  [CalendarCheck, "Book a doctor", "Pick a free time and see the visit in your dashboard. Payments are in test mode."],
  [FileHeart, "Keep your records", "Store reports in an encrypted vault. A doctor sees one only after you share it, and you can stop sharing."],
  [FlaskConical, "Book lab tests", "Choose a test and a time, then open the report in your dashboard."],
  [Pill, "Medicines and family", "Set medicine reminders and keep profiles for the people you care for."],
  [Ambulance, "Follow an ambulance", "When a registered driver accepts your booking, the map shows the position their phone sends."],
];

const ROLES = [
  ["Doctors", "Appointments, prescriptions and records patients share with you"],
  ["Hospitals", "Your public page, bed numbers, staff and bookings"],
  ["Ambulance drivers", "Accept bookings and share your position during a trip"],
  ["Labs and pharmacies", "Your tests or medicines, orders and reports"],
];

function NearestEmergency({ centre }) {
  const { data, loading, error, reload } = useApiResource(
    `/maps/hospitals/nearby?lat=${centre.latitude}&lng=${centre.longitude}&radius_km=10&emergency_only=true&include_mock=false&include_overpass=false`,
    { select: (r) => (r.hospitals || []).filter((h) => h.emergency_status === "24x7").slice(0, 4) }
  );
  return (
    <section className="rounded-3xl border border-sc-border bg-sc-surface p-5 shadow-clinical-lg sm:p-6">
      <h2 className="text-lg font-bold">Open 24 hours for emergencies</h2>
      <p className="mt-1 text-sm text-sc-muted">Nearest to Sapthagiri College, Bengaluru. Call before you travel.</p>
      <div className="mt-4">
        <SectionState loading={loading} error={error} onRetry={reload} isEmpty={!data?.length} emptyText="No hospital listed yet.">
          <ul className="space-y-2">
            {(data || []).map((h) => {
              const phone = h.emergency_phone || h.phone;
              return (
                <li key={h.id} className="flex items-center justify-between gap-3 rounded-2xl bg-sc-elevated px-4 py-3">
                  <div className="min-w-0">
                    <Link to={`/hospitals/${h.id}`} className="text-sm font-semibold hover:underline">
                      {h.name}
                    </Link>
                    <p className="text-xs text-sc-muted">{h.distance_km} km from the college</p>
                  </div>
                  {phone && (
                    <a href={`tel:${phone.replace(/\s/g, "")}`} aria-label={`Call ${h.name}`} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-sc-danger/10 text-sc-danger hover:bg-sc-danger/15">
                      <Phone className="h-4 w-4" />
                    </a>
                  )}
                </li>
              );
            })}
          </ul>
        </SectionState>
      </div>
      <Link to="/hospitals" className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-sc-primary hover:underline">
        See all places <ArrowRight className="h-4 w-4" />
      </Link>
    </section>
  );
}

export function LandingPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState(null);
  const { data: directory } = useApiResource("/maps/directory", { select: (r) => (r.imported ? r : null) });
  const fleet = useApiResource("/emergency/fleet/public");
  const ambulances = useMemo(() => (fleet.data?.ambulances || []).filter((a) => a.is_simulated), [fleet.data]);

  useEffect(() => {
    if (ambulances.length > 0) setSelected((s) => s || ambulances[0]);
  }, [ambulances]);

  const hospitalCount = directory?.categories.find((c) => c.key === "hospital")?.count;

  return (
    <div className="min-h-screen bg-sc-bg text-sc-text">
      <PublicHeader />

      <main>
        <section className="mx-auto grid max-w-7xl gap-10 px-4 py-10 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-16">
          <div className="space-y-6 lg:col-span-7">
            <h1 className="max-w-2xl text-4xl font-extrabold leading-[1.1] tracking-tight sm:text-5xl">Find care near you and keep your health records together</h1>
            <p className="max-w-xl text-base text-sc-muted">
              {directory
                ? `${directory.total} real hospitals, clinics, labs and pharmacies within ${directory.radius_km} km of Sapthagiri College, with phone numbers, maps and sources.`
                : "Search hospitals, book doctors and lab tests, and share reports only with the people you choose."}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                navigate(query.trim() ? `/hospitals?q=${encodeURIComponent(query.trim())}` : "/hospitals");
              }}
              className="flex max-w-xl gap-2 rounded-2xl border border-sc-border bg-sc-surface p-2 shadow-clinical focus-within:border-sc-primary"
            >
              <label className="flex min-w-0 flex-1 items-center gap-2.5 px-3">
                <Search className="h-5 w-5 shrink-0 text-sc-muted" />
                <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Hospital, speciality or treatment" placeholder="Hospital, speciality or treatment" className="h-11 w-full min-w-0 bg-transparent text-sm outline-none" />
              </label>
              <button type="submit" className="rounded-xl bg-sc-primary px-5 text-sm font-semibold text-white hover:bg-sc-primary-hover">
                Search
              </button>
            </form>
            <div className="flex max-w-xl flex-wrap items-center gap-x-5 gap-y-3 rounded-2xl bg-sc-danger px-5 py-4 text-white">
              <p className="flex-1 text-sm font-semibold">In danger? Call now. SMARTCARE cannot send help by itself.</p>
              <div className="flex gap-2">
                {["112", "108"].map((n) => (
                  <a key={n} href={`tel:${n}`} className="inline-flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-bold text-red-700">
                    <Phone className="h-4 w-4" /> {n}
                  </a>
                ))}
              </div>
            </div>
          </div>
          <div className="lg:col-span-5">
            {directory ? (
              <NearestEmergency centre={directory.centre} />
            ) : (
              <section className="rounded-3xl border border-sc-border bg-sc-surface p-6 shadow-clinical-lg">
                <h2 className="text-lg font-bold">Start with a search</h2>
                <p className="mt-1 text-sm text-sc-muted">Allow your location on the next page to see the places closest to you.</p>
                <Link to="/hospitals" className="mt-4 inline-flex rounded-xl bg-sc-primary px-5 py-2.5 text-sm font-semibold text-white hover:bg-sc-primary-hover">
                  Find hospitals
                </Link>
              </section>
            )}
          </div>
        </section>

        {directory && (
          <section aria-label="What the directory holds" className="border-y border-sc-border bg-sc-surface">
            <dl className="mx-auto grid max-w-7xl grid-cols-2 gap-y-6 px-4 py-7 sm:px-6 md:grid-cols-4">
              {[
                [hospitalCount, "hospitals"],
                [directory.emergency_24x7, "state 24-hour emergency care"],
                [directory.within_3_km, "places within 3 km of the college"],
                [directory.ambulance_operators, "ambulance services to call"],
              ].map(([n, label]) => (
                <div key={label}>
                  <dd className="text-3xl font-extrabold tabular-nums">{n}</dd>
                  <dt className="text-sm text-sc-muted">{label}</dt>
                </div>
              ))}
            </dl>
          </section>
        )}

        <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6">
          <h2 className="text-2xl font-extrabold tracking-tight sm:text-3xl">What you can do here</h2>
          <div className="mt-7 grid gap-x-8 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(([Icon, title, text]) => (
              <div key={title} className="flex gap-4">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-sc-primary/10 text-sc-primary">
                  <Icon className="h-5 w-5" />
                </span>
                <div>
                  <h3 className="text-base font-bold">{title}</h3>
                  <p className="mt-1 text-sm text-sc-muted">{text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-7xl px-4 pb-14 sm:px-6">
          <div className="grid gap-5 rounded-3xl border border-sc-border bg-sc-surface p-4 shadow-clinical sm:p-6 lg:grid-cols-12">
            <div className="flex flex-col gap-4 lg:col-span-4">
              <span className="self-start rounded-full bg-amber-500/15 px-3 py-1 text-xs font-bold text-sc-warning">Demonstration</span>
              <h2 className="text-2xl font-extrabold tracking-tight">How ambulance tracking looks</h2>
              <p className="text-sm text-sc-muted">The vehicles on this map are simulated. They are not real ambulances, and none of them can be sent to you.</p>
              <SectionState loading={fleet.loading} error={fleet.error} onRetry={fleet.reload} isEmpty={!ambulances.length} emptyText="No vehicle to show.">
                {selected && (
                  <div className="rounded-2xl bg-sc-elevated p-4 text-sm">
                    <p className="font-bold">{selected.vehicle_number}</p>
                    <p className="text-xs text-sc-muted">{[selected.ambulance_type, selected.station_area].filter(Boolean).join(", ")}</p>
                    <p className="mt-2 text-xs font-semibold">
                      Simulated vehicle{selected.is_available ? ", free" : ", on a trip"}
                    </p>
                  </div>
                )}
              </SectionState>
              <Link to={user ? homeRouteFor(user) : "/login"} className="inline-flex items-center gap-1.5 text-sm font-semibold text-sc-primary hover:underline">
                {user ? "Open my dashboard" : "Sign in to try it"} <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
            <div className="lg:col-span-8">
              <LiveAmbulanceMap ambulances={ambulances} heightClass="h-[320px] sm:h-[400px]" onSelectAmbulance={setSelected} />
            </div>
          </div>
        </section>

        <section className="bg-[#111827] text-white">
          <div className="mx-auto grid max-w-7xl gap-8 px-4 py-14 sm:px-6 lg:grid-cols-12">
            <div className="lg:col-span-4">
              <Stethoscope className="h-8 w-8 text-blue-400" />
              <h2 className="mt-3 text-2xl font-extrabold tracking-tight sm:text-3xl">For people who give care</h2>
              <p className="mt-2 text-sm text-slate-300">Accounts for doctors, hospitals, labs, pharmacies and drivers are checked by the administrator before patients see them.</p>
              <Link to="/register" className="mt-5 inline-flex rounded-xl bg-sc-primary px-5 py-3 text-sm font-semibold text-white hover:bg-sc-primary-hover">
                Create an account
              </Link>
            </div>
            <dl className="grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:col-span-8">
              {ROLES.map(([title, text]) => (
                <div key={title} className="border-t border-white/15 pt-4">
                  <dt className="text-base font-bold">{title}</dt>
                  <dd className="mt-1 text-sm text-slate-300">{text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>
      </main>

      <footer className="bg-sc-surface py-8 text-xs text-sc-muted">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-4 px-4 sm:flex-row sm:items-center sm:px-6">
          <div className="flex items-center gap-2.5">
            <BrandMark className="h-7 w-7" />
            <span className="font-bold text-sc-text">SMARTCARE</span>
          </div>
          <p className="max-w-xl">
            A student prototype, not an emergency service.
            {directory && (
              <>
                {" "}
                Place data:{" "}
                {directory.attribution.map((a, i) => (
                  <React.Fragment key={a.url}>
                    {i > 0 && ", "}
                    <a href={a.url} target="_blank" rel="noreferrer" className="underline hover:text-sc-text">
                      {a.name}
                    </a>
                  </React.Fragment>
                ))}
                .
              </>
            )}
          </p>
        </div>
      </footer>
    </div>
  );
}
