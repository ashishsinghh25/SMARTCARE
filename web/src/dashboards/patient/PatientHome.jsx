import React, { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { Ambulance, ArrowRight, BellRing, Building2, CalendarCheck, CheckCircle2, FileHeart, MapPin, Pill } from "lucide-react";
import { countByBucket, RangePicker, Sparkline, timeBuckets, TrendChart } from "../../components/Charts";
import { emergencyLink } from "../../components/EmergencyId";
import { near } from "../../components/EmergencyDirectory";
import { HospitalMap } from "../../components/HospitalMap";
import { timeAgo } from "../../components/NotificationBell";
import { Card, DemoTag, localDay, MetricTile, StatusPill, words } from "../../components/PartnerUI";
import { gpsWords } from "../../components/mapTiles";
import { BetterCare, cardRow, careSuggestions, EmergencyStrip, HospitalCard, outlineButton, PhotoBand, RecordsBanner, SearchBox, SectionHead, ServiceTiles } from "../../components/Sections";
import { useApiResource } from "../../components/StatusViews";
import { usePatientLink } from "../../hooks/usePatientLink";

const chip = "inline-flex h-9 items-center gap-2 rounded-full border border-sc-border bg-sc-surface/80 px-4 text-[13px] font-medium hover:border-sc-primary/60 hover:bg-sc-elevated";
const linkButton = "inline-flex items-center gap-1 text-xs font-semibold text-sc-primary hover:underline";

/** Appointments that are still to come, the next one first. */
export function upcomingAppointments(appointments) {
  const today = localDay();
  return appointments
    .filter((a) => a.appointment_date >= today && !["cancelled", "completed", "rejected", "no_show"].includes(a.status))
    .sort((a, b) => `${a.appointment_date}${a.slot_time}`.localeCompare(`${b.appointment_date}${b.slot_time}`));
}

/** The patient's own activity as chart series. Only real entries from this account are counted. */
export function activitySeries(buckets, { appointments, labBookings, records }) {
  const dates = (rows) => rows.map((r) => r.created_at).filter(Boolean);
  return [
    { label: "Appointments booked", values: countByBucket(buckets, dates(appointments)) },
    { label: "Lab tests booked", values: countByBucket(buckets, dates(labBookings)) },
    { label: "Records added", values: countByBucket(buckets, dates(records)) },
  ];
}

/** HospitalMap reads latitude/longitude; the nearby list uses lat/lng. */
export const asMapHospitals = (hospitals) => hospitals.map((h) => ({ ...h, latitude: h.latitude ?? h.lat, longitude: h.longitude ?? h.lng }));

const STEPS = [
  ["requested", "Requested"],
  ["accepted", "Accepted"],
  ["on_the_way", "On the way"],
  ["arrived", "Arrived"],
  ["reached_hospital", "At hospital"],
];
const STEP_INDEX = { requested: 0, accepted: 1, on_the_way: 2, arrived: 3, patient_picked_up: 3, reached_hospital: 4, completed: 5 };

function AmbulanceCard({ booking, trip, fleet, go }) {
  if (booking) {
    const at = STEP_INDEX[booking.status] ?? 0;
    return (
      <Card title="Ambulance tracking" action={<StatusPill status={booking.status} />}>
        <p className="text-sm font-semibold">{booking.vehicle_number || "Waiting for a driver to accept"}</p>
        <p className="mt-0.5 text-xs text-sc-muted">
          {booking.driver_name ? `${booking.driver_name}, ` : ""}to {booking.destination_hospital_name}
        </p>
        <ol className="mt-5 grid grid-cols-5">
          {STEPS.map(([id, label], i) => (
            <li key={id} className="relative flex flex-col items-center text-center">
              {i > 0 && <span className={`absolute right-1/2 top-3 h-0.5 w-full ${i <= at ? "bg-sc-primary" : "bg-sc-border"}`} />}
              <span className={`relative flex h-6 w-6 items-center justify-center rounded-full ${i <= at ? "bg-sc-primary text-white" : "border-2 border-sc-border bg-sc-surface"}`}>
                {i <= at && <CheckCircle2 className="h-4 w-4" />}
              </span>
              <span className={`mt-1.5 text-[11px] leading-tight ${i === at ? "font-semibold" : "text-sc-muted"}`}>{label}</span>
            </li>
          ))}
        </ol>
        <p className="mt-4 text-xs text-sc-muted">
          {booking.status === "requested" ? "Nothing is dispatched until a verified driver accepts." : `Position: ${gpsWords(booking.gps_label) || "not received yet"}`}
        </p>
        <button type="button" onClick={() => go("ambulance", "real")} className="mt-3 w-full rounded-full bg-sc-primary py-2.5 text-xs font-semibold text-white hover:bg-sc-primary-hover">
          Track this booking
        </button>
      </Card>
    );
  }
  if (trip) {
    return (
      <Card title="Ambulance tracking" action={<DemoTag show />}>
        <p className="text-sm font-semibold">{trip.vehicle_number}</p>
        <p className="mt-0.5 text-xs text-sc-muted">
          {words(trip.status)}, about {trip.eta_minutes ?? "?"} min ({trip.road_distance_km ?? "?"} km), to {trip.hospital_name}
        </p>
        <p className="mt-3 rounded-xl bg-amber-500/10 p-3 text-xs text-sc-warning">This is the SOS demonstration with a simulated position. No real ambulance is on its way.</p>
        <button type="button" onClick={() => go("sos")} className="mt-3 w-full rounded-full bg-sc-primary py-2.5 text-xs font-semibold text-white hover:bg-sc-primary-hover">
          Open the demonstration
        </button>
      </Card>
    );
  }
  return (
    <Card title="Ambulance tracking">
      <div className="flex items-center gap-3 rounded-2xl bg-sc-elevated p-4">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-sc-surface text-sc-muted">
          <Ambulance className="h-5 w-5" />
        </span>
        <div className="text-xs">
          <p className="text-sm font-semibold">No ambulance booked</p>
          <p className="text-sc-muted">
            {fleet.real > 0 ? `${fleet.real} verified ${fleet.real === 1 ? "ambulance is" : "ambulances are"} free now.` : "No verified ambulance is online right now."}
          </p>
        </div>
      </div>
      <button type="button" onClick={() => go("ambulance")} className="mt-3 w-full rounded-full border border-sc-border py-2.5 text-xs font-semibold hover:bg-sc-elevated">
        Book or track an ambulance
      </button>
    </Card>
  );
}

export function PatientHome({ user, data, loaded, gps, activeTrip, activeBooking, go }) {
  const { hospitals: bookable, appointments, records, labBookings, freeAmbulances, notifications, reminders, profile } = data;
  // Real hospitals around this person. Without a location, the hospitals that can be booked here.
  const around = useApiResource(`/maps/hospitals/nearby?${near(gps.coords)}&radius_km=10&facility_category=hospital&include_mock=false&include_overpass=false`, {
    enabled: Boolean(gps.coords),
  });
  const real = gps.coords ? around.data?.hospitals || [] : [];
  const hospitals = real.length > 0 ? real : bookable;
  const navigate = useNavigate();
  const patient = usePatientLink();
  const suggest = (text) => careSuggestions(text, { hospitals, doctors: data.doctors, patient });
  const [range, setRange] = useState("6M");
  const buckets = useMemo(() => timeBuckets(range), [range]);
  const series = useMemo(() => activitySeries(buckets, data), [buckets, data]);
  const halfYear = useMemo(() => timeBuckets("6M"), []);
  const upcoming = upcomingAppointments(appointments);
  const mapHospitals = useMemo(() => asMapHospitals(hospitals.slice(0, 12)), [hospitals]);
  const fleet = { real: freeAmbulances.length };
  const allDemo = hospitals.length > 0 && hospitals.every((h) => h.is_simulated);
  const nearest = hospitals.find((h) => h.distance_km != null);
  const firstName = (user?.full_name || "").split(" ")[0] || "there";
  const unread = notifications.filter((n) => !n.is_read);
  const newest = [...records].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
  const number = (n) => (loaded ? n : "–");

  return (
    <div className="space-y-5">
      <PhotoBand size="hero" className="rounded-2xl border border-sc-border">
        <div className="max-w-[34rem] px-5 py-8 sm:px-8 sm:py-10">
          <p className="text-sm font-medium text-slate-300">Hello, {firstName}</p>
          <h1 className="mt-1 text-4xl font-extrabold leading-[1.08] tracking-tight sm:text-5xl">
            Your Health, <br />
            Our <span className="bg-gradient-to-r from-blue-300 to-blue-500 bg-clip-text text-transparent">Priority</span>
          </h1>
          <SearchBox
            className="mt-5"
            placeholder="Search hospitals, doctors or treatments"
            suggest={suggest}
            onPick={(link) => navigate(link.to)}
            onSearch={(text) => (text ? go("search", text) : go("hospitals"))}
          />
          <div className="mt-3.5 flex flex-wrap gap-2">
            <button type="button" onClick={gps.refresh} title={gps.error || "Use my device location for distances"} className={chip}>
              <MapPin className="h-4 w-4 text-sc-accent" /> {gps.status === "detecting" ? "Finding you..." : gps.coords ? "Near me" : "Use my location"}
            </button>
            {[
              ["hospitals", "Hospitals"],
              ["doctors", "Doctors"],
              ["ambulance", "Ambulance"],
            ].map(([id, label]) => (
              <button key={id} type="button" onClick={() => go(id)} className={chip}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <BetterCare className="absolute right-6 top-6 hidden 2xl:flex" />
      </PhotoBand>

      <EmergencyStrip inDashboard />

      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <MetricTile
          icon={<Building2 className="h-5 w-5" />}
          tone="bg-sc-primary/10 text-sc-primary"
          value={gps.coords && around.loading ? "–" : number(hospitals.length)}
          label="Nearby hospitals"
          note={nearest ? `Nearest ${nearest.distance_km} km away${allDemo ? " (demo)" : ""}` : allDemo ? "Demo hospitals" : "Turn on location for distances"}
          onClick={() => go("hospitals")}
        />
        <MetricTile
          icon={<Ambulance className="h-5 w-5" />}
          tone="bg-sc-danger/10 text-sc-danger"
          value={number(fleet.real)}
          label="Available ambulances"
          note={fleet.real > 0 ? "Verified, with a live position" : "Try it with the demo ambulances"}
          onClick={() => go("ambulance", fleet.real > 0 ? "real" : "demo")}
        />
        <MetricTile
          icon={<CalendarCheck className="h-5 w-5" />}
          tone="bg-sc-success/10 text-sc-success"
          value={number(upcoming.length)}
          label="Upcoming appointments"
          note={upcoming[0] ? `Next: ${upcoming[0].appointment_date}, ${upcoming[0].slot_time}` : "Nothing booked"}
          onClick={() => go("appointments")}
        >
          <Sparkline values={countByBucket(halfYear, appointments.map((a) => a.created_at).filter(Boolean))} color="var(--sc-chart-2)" />
        </MetricTile>
        <MetricTile
          icon={<FileHeart className="h-5 w-5" />}
          tone="bg-amber-500/15 text-sc-warning"
          value={number(records.length)}
          label="Health records"
          note={newest[0] ? `Newest: ${newest[0].title}` : "Stored encrypted"}
          onClick={() => go("vault")}
        />
      </div>

      {hospitals.length > 0 && (
        <section className="pt-2">
          <SectionHead
            eyebrow="Discover Hospitals"
            title={nearest ? "Hospitals" : "Hospitals You"}
            accent={nearest ? "Near You" : "Can Book Here"}
            action={
              <button type="button" onClick={() => go("hospitals")} className={outlineButton}>
                View All Hospitals <ArrowRight className="h-4 w-4" />
              </button>
            }
          />
          <div className={`mt-4 ${cardRow} lg:!grid-cols-2 xl:!grid-cols-4`}>
            {hospitals.slice(0, 4).map((h) => (
              <HospitalCard key={h.id} hospital={h} />
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-7 [&>section]:h-full">
          <Card title="My health activity" action={<RangePicker value={range} onChange={setRange} />}>
            <TrendChart
              name="My health activity"
              buckets={buckets}
              series={series}
              height={310}
              emptyText="Nothing here for this period yet. Appointments, lab tests and records you add will appear as lines."
            />
          </Card>
        </div>
        <div className="xl:col-span-5 [&>section]:h-full">
          <Card
            title="On the map"
            action={
              <button type="button" className={linkButton} onClick={() => go("hospitals")}>
                View all <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            <HospitalMap hospitals={mapHospitals} userCoords={gps.coords} heightClass="h-44" />
            {!gps.coords && (
              <button type="button" onClick={gps.refresh} className={`mt-2 ${linkButton}`}>
                <MapPin className="h-3.5 w-3.5" /> {gps.status === "detecting" ? "Finding your location..." : "Use my location"}
              </button>
            )}
            <ul className="mt-2 divide-y divide-sc-border text-xs">
              {hospitals.slice(0, 3).map((h) => (
                <li key={h.id} className="flex items-center justify-between gap-3 py-2.5">
                  <Link to={`/hospitals/${h.id}`} className="min-w-0 hover:underline">
                    <span className="block truncate text-sm font-semibold">{h.name}</span>
                    <span className="block truncate text-sc-muted">
                      {h.emergency_status === "24x7" ? "24-hour emergency care" : h.address || h.hospital_type || h.city}
                    </span>
                  </Link>
                  <span className="shrink-0 font-semibold tabular-nums">{h.distance_km != null ? `${h.distance_km} km` : h.city}</span>
                </li>
              ))}
              {loaded && hospitals.length === 0 && <li className="py-4 text-sc-muted">No hospitals are listed yet.</li>}
            </ul>
          </Card>
        </div>
      </div>

      <section className="pt-2">
        <SectionHead eyebrow="Our Services" title="What Do You" accent="Need Today?" />
        <ServiceTiles className="mt-4" />
      </section>

      <div className="grid gap-5 md:grid-cols-2">
        <AmbulanceCard booking={activeBooking} trip={activeTrip} fleet={fleet} go={go} />

        <div className="[&>section]:h-full">
          <Card
            title="Appointments"
            action={
              <button type="button" className={linkButton} onClick={() => go("appointments")}>
                View all <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            {upcoming.length === 0 ? (
              <div className="rounded-2xl bg-sc-elevated p-4 text-xs">
                <p className="text-sm font-semibold">{loaded ? "No upcoming appointments" : "Loading..."}</p>
                <button type="button" onClick={() => go("doctors")} className={`mt-2 ${linkButton}`}>
                  Find a doctor <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <ul className="space-y-2.5 text-xs">
                {upcoming.slice(0, 3).map((a) => {
                  const day = new Date(`${a.appointment_date}T00:00:00`);
                  return (
                    <li key={a.id} className="flex items-center gap-3 rounded-2xl bg-sc-elevated p-3">
                      <span className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-xl bg-sc-surface leading-none">
                        <span className="text-[11px] text-sc-muted">{day.toLocaleDateString("en-IN", { month: "short" })}</span>
                        <span className="mt-1 text-base font-bold">{day.getDate()}</span>
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold">{a.doctor_name}</span>
                        <span className="block truncate text-sc-muted">
                          {a.department}, {a.slot_time}
                        </span>
                      </span>
                      <StatusPill status={a.status} />
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        <Card
          title="My medical ID"
          action={
            <button type="button" className={linkButton} onClick={() => go("settings")}>
              Edit
            </button>
          }
        >
          <div className="flex gap-4">
            {profile?.emergency_qr_token && profile.emergency_qr_enabled !== false && (
              <div className="shrink-0 self-start rounded-xl border border-sc-border bg-white p-2">
                <QRCodeSVG value={emergencyLink(profile.emergency_qr_token)} size={96} />
              </div>
            )}
            <dl className="min-w-0 space-y-2 text-xs">
              <div>
                <dt className="text-sc-muted">Blood group</dt>
                <dd className="text-lg font-bold text-sc-danger">{profile?.blood_group || "Not set"}</dd>
              </div>
              <div>
                <dt className="text-sc-muted">Allergies</dt>
                <dd className="font-semibold">{(profile?.allergies || []).join(", ") || "None recorded"}</dd>
              </div>
            </dl>
          </div>
          <button type="button" onClick={() => go("care")} className="mt-4 flex w-full items-center gap-2.5 rounded-xl bg-sc-elevated px-3 py-2.5 text-left text-xs hover:text-sc-primary">
            <Pill className="h-4 w-4 text-sc-secondary" />
            <span>
              <strong>{number(reminders.length)}</strong> medicine {reminders.length === 1 ? "reminder" : "reminders"}
            </span>
          </button>
        </Card>

        <Card
          title={`Health records (${number(records.length)})`}
          action={
            <button type="button" className={linkButton} onClick={() => go("vault")}>
              Open <ArrowRight className="h-3.5 w-3.5" />
            </button>
          }
        >
          <ul className="space-y-2 text-xs">
            {newest.slice(0, 3).map((r) => (
              <li key={r.id} className="flex items-center gap-3 rounded-xl bg-sc-elevated p-3">
                <FileHeart className="h-5 w-5 shrink-0 text-sc-success" />
                <span className="min-w-0">
                  <span className="block truncate font-semibold">{r.title}</span>
                  <span className="text-sc-muted">
                    {words(r.category)}, {r.record_date}
                  </span>
                </span>
              </li>
            ))}
            {newest.length === 0 && <li className="rounded-xl bg-sc-elevated p-4 text-sc-muted">{loaded ? "Keep reports, scans and prescriptions here. Files are stored encrypted." : "Loading..."}</li>}
          </ul>
        </Card>

        <div className="md:col-span-2 xl:col-span-1 [&>section]:h-full">
          <Card
            title="Alerts"
            action={
              <button type="button" className={linkButton} onClick={() => go("notifications")}>
                View all <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            <ul className="space-y-2 text-xs">
              {(unread.length ? unread : notifications).slice(0, 3).map((n) => (
                <li key={n.id} className="flex items-start gap-3 rounded-xl bg-sc-elevated p-3">
                  <BellRing className={`mt-0.5 h-4 w-4 shrink-0 ${n.is_read ? "text-sc-muted" : "text-sc-primary"}`} />
                  <span className="min-w-0">
                    <span className="block font-semibold">{n.title}</span>
                    <span className="line-clamp-2 text-sc-muted">{n.body}</span>
                    <span className="text-[11px] text-sc-muted">{timeAgo(n.created_at)}</span>
                  </span>
                </li>
              ))}
              {notifications.length === 0 && <li className="rounded-xl bg-sc-elevated p-4 text-sc-muted">{loaded ? "No alerts." : "Loading..."}</li>}
            </ul>
          </Card>
        </div>
      </div>

      <RecordsBanner />

      <p className="px-1 pb-2 text-center text-xs text-sc-muted">
        SMARTCARE is a university project prototype, not an emergency service. Entries marked "demo" are fictional. In a real emergency call 112.
      </p>
    </div>
  );
}
