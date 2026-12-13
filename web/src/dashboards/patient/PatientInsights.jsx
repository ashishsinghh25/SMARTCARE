import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Building2, Phone, Search, Stethoscope } from "lucide-react";
import { BarList, CHART_COLORS, countByBucket, RangePicker, timeBuckets, TrendChart } from "../../components/Charts";
import { Card, rupees, StatTile, words } from "../../components/PartnerUI";
import { SectionState, useApiResource } from "../../components/StatusViews";
import { activitySeries } from "./PatientHome";

const tally = (rows, key) => {
  const counts = {};
  rows.forEach((r) => {
    const name = key(r);
    if (name) counts[name] = (counts[name] || 0) + 1;
  });
  return Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
};

/** Charts of the patient's own entries. Nothing is estimated or filled in. */
export function PatientAnalytics({ data }) {
  const { appointments, records, labBookings, reminders } = data;
  const [range, setRange] = useState("6M");
  const payments = useApiResource("/payments/history", { select: (r) => r.payments || [] });
  const buckets = useMemo(() => timeBuckets(range), [range]);
  const series = useMemo(() => activitySeries(buckets, data), [buckets, data]);
  const doses = useMemo(() => reminders.flatMap((r) => (r.taken_log || []).filter((l) => l.status === "taken").map((l) => l.logged_at)), [reminders]);
  const paid = (payments.data || []).filter((p) => p.status === "paid");

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Appointments" value={appointments.length} note={`${appointments.filter((a) => a.status === "cancelled").length} cancelled`} />
        <StatTile label="Lab tests" value={labBookings.length} note={`${labBookings.filter((b) => b.status === "report_ready" || b.status === "completed").length} with a result`} />
        <StatTile label="Health records" value={records.length} note="Stored encrypted" />
        <StatTile label="Consultation fees" value={payments.error ? "–" : rupees(paid.reduce((sum, p) => sum + Number(p.amount_inr || 0), 0))} note="Test payments, no real money" />
      </div>
      <Card title="My health activity" action={<RangePicker value={range} onChange={setRange} />}>
        <TrendChart name="My health activity" buckets={buckets} series={series} height={300} emptyText="Nothing here for this period yet. It fills up as you book appointments and tests or add records." />
      </Card>
      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        <Card title="Doses marked as taken">
          <TrendChart name="Doses marked as taken" buckets={buckets} series={[{ label: "Doses", values: countByBucket(buckets, doses) }]} height={190} emptyText="Mark a dose as taken in Medicines & Family and it shows here." />
        </Card>
        <Card title="Appointments by department">
          <BarList rows={tally(appointments, (a) => a.department)} emptyText="No appointments yet." />
        </Card>
        <Card title="Records by type">
          <BarList rows={tally(records, (r) => words(r.category))} color={CHART_COLORS[1]} emptyText="No records yet." />
        </Card>
      </div>
    </div>
  );
}

const QUESTIONS = [
  ["Can SMARTCARE send an ambulance in a real emergency?", "No. SMARTCARE is a university project. In a real emergency call 112. A booking in SMARTCARE only goes to drivers registered here, and it counts only after a verified driver accepts."],
  ["How do I book a doctor?", "Open Find Doctors, choose a doctor and press Book. Pick a day and a free time, then confirm. You find the booking under Appointments, where you can also move or cancel it."],
  ["Does the payment take real money?", "No. Payments run in test mode, so nothing is charged."],
  ["What does SIMULATED DEMO mean?", "The entry is fictional and is there so that every feature can be tried. Simulated hospitals, doctors and ambulances are never shown as verified."],
  ["Who can see my health records?", "Only you. A doctor or hospital can open a record only after you have given consent. Files are stored encrypted."],
  ["How does an online visit work?", "Book a doctor and choose Online video. From 15 minutes before the visit you can open the waiting room under Online Visits. Your doctor starts the call. Nothing is recorded. On some networks the picture cannot connect; then you can write messages or agree on a phone call."],
  ["What is the Emergency QR ID?", "A code with a few details that help in an emergency: blood group, allergies, illnesses and people to call. Under Emergency Services you choose what it shows and whether only medical staff or everybody can open it. It never shows your health records."],
  ["Who sees my phone number if I become a blood donor?", "Nobody, until you accept a request. Then only the person who asked sees your name and number, and only until the request is closed."],
  ["Will SMARTCARE ring when I must take a medicine?", "Only while it is open: a message appears under Notifications. SMARTCARE cannot ring your phone when it is closed and sends no SMS or e-mail. Set an alarm for important medicines."],
  ["Is my ABHA address really connected?", "No. Linking is a practice version and is not connected to the government ABDM service."],
  ["Why is no distance shown for hospitals?", "The browser needs permission to use your location. Allow it, or search by city or PIN code."],
];

export function PatientHelp({ go }) {
  return (
    <div className="grid gap-5 xl:grid-cols-3">
      <div className="xl:col-span-2">
        <Card title="Common questions">
          <div className="divide-y divide-sc-border">
            {QUESTIONS.map(([question, answer]) => (
              <details key={question} className="group py-3.5 first:pt-0 last:pb-0">
                <summary className="flex list-none items-center justify-between gap-3 text-sm font-semibold hover:text-sc-primary [&::-webkit-details-marker]:hidden">
                  {question} <ArrowRight className="h-4 w-4 shrink-0 transition-transform group-open:rotate-90" />
                </summary>
                <p className="mt-2 max-w-prose text-sm text-sc-muted">{answer}</p>
              </details>
            ))}
          </div>
        </Card>
      </div>
      <div className="space-y-5">
        <a href="tel:112" className="flex items-center gap-4 rounded-2xl bg-sc-danger p-5 text-white hover:bg-red-700">
          <Phone className="h-7 w-7" />
          <span>
            <span className="block text-2xl font-bold leading-none">112</span>
            <span className="text-xs text-white">Real emergencies, any time</span>
          </span>
        </a>
        <Card title="Where to go">
          <ul className="space-y-1 text-sm">
            {[
              ["sos", "Emergency numbers and QR ID"],
              ["online", "Online visits"],
              ["blood", "Find or become a blood donor"],
              ["settings", "Change my details or theme"],
              ["notifications", "See all notifications"],
              ["integrations", "What is real and what is a demo"],
            ].map(([id, label]) => (
              <li key={id}>
                <button type="button" onClick={() => go(id)} className="flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left hover:bg-sc-elevated">
                  {label} <ArrowRight className="h-4 w-4 text-sc-muted" />
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

/** Results of the search field in the top bar. */
export function SearchResults({ query, doctors, hospitals, navItems, go }) {
  const needle = query.toLowerCase();
  const foundDoctors = doctors.filter((d) => `${d.full_name} ${d.speciality} ${d.hospital_name}`.toLowerCase().includes(needle));
  const foundHospitals = hospitals.filter((h) => `${h.name} ${h.city} ${h.address} ${(h.specialties || []).join(" ")} ${(h.treatments_offered || []).join(" ")}`.toLowerCase().includes(needle));
  const pages = navItems.filter((n) => n.label.toLowerCase().includes(needle));
  const row = "flex w-full items-center gap-3 rounded-xl p-3 text-left text-xs hover:bg-sc-elevated";
  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={`Doctors (${foundDoctors.length})`}>
          <SectionState isEmpty={foundDoctors.length === 0} emptyText="No doctor matches.">
            {foundDoctors.slice(0, 6).map((d) => (
              <button key={d.id} type="button" onClick={() => go("doctors", d.full_name)} className={row}>
                <Stethoscope className="h-5 w-5 shrink-0 text-sc-primary" />
                <span className="min-w-0">
                  <span className="block text-sm font-semibold">{d.full_name}</span>
                  <span className="block truncate text-sc-muted">
                    {d.speciality}, {d.hospital_name}
                  </span>
                </span>
              </button>
            ))}
          </SectionState>
        </Card>
        <Card title={`Hospitals in SMARTCARE (${foundHospitals.length})`}>
          <SectionState isEmpty={foundHospitals.length === 0} emptyText="No hospital here matches. Try the India-wide search below.">
            {foundHospitals.slice(0, 6).map((h) => (
              <Link key={h.id} to={`/hospitals/${h.id}`} className={row}>
                <Building2 className="h-5 w-5 shrink-0 text-sc-primary" />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold">{h.name}</span>
                  <span className="block truncate text-sc-muted">
                    {h.city}
                    {h.is_simulated ? ", demo hospital" : ""}
                  </span>
                </span>
              </Link>
            ))}
          </SectionState>
        </Card>
      </div>
      <Link to={`/hospitals?q=${encodeURIComponent(query)}`} className="flex items-center justify-between gap-3 rounded-2xl border border-sc-border bg-sc-surface p-5 text-sm font-semibold shadow-clinical hover:border-sc-primary/50">
        <span className="flex items-center gap-3">
          <Search className="h-5 w-5 text-sc-primary" /> Search "{query}" in the India-wide hospital list
        </span>
        <ArrowRight className="h-4 w-4" />
      </Link>
      {pages.length > 0 && (
        <Card title="Pages">
          <div className="flex flex-wrap gap-2 text-xs font-semibold">
            {pages.map((p) => (
              <button key={p.id} type="button" onClick={() => go(p.id)} className="rounded-full border border-sc-border px-4 py-2 hover:bg-sc-elevated">
                {p.label}
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
