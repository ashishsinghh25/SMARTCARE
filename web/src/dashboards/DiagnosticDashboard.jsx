import React, { useEffect, useState } from "react";
import { BarChart3, BellRing, Building2, CalendarClock, ClipboardList, FlaskConical, TicketCheck, UserCog } from "lucide-react";
import { useTab } from "../hooks/useTab";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { DashboardShell } from "../components/DashboardShell";
import { OfferCheck } from "../components/OfferCheck";
import {
  Card,
  CountTable,
  DailyBars,
  DemoTag,
  Field,
  ListingNotice,
  NotificationsPanel,
  StatTile,
  StatusPill,
  Timeline,
  inputClass,
  plainButton,
  primaryButton,
  rupees,
  useAction,
  words,
} from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { useAuth } from "../context/AuthContext";
import { apiDownload, apiFetch } from "../services/api";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const NEXT_LABEL = { confirmed: "Confirm", sample_collected: "Sample collected / test done", processing: "Processing", completed: "Mark completed", rejected: "Decline" };
const FILTERS = ["all", "booked", "confirmed", "sample_collected", "processing", "report_ready", "completed", "cancelled", "rejected"];

const PAGES = {
  main: ["Bookings", <ClipboardList />, "Daily work", "Bookings and reports", "Confirm bookings and upload reports"],
  analytics: ["Analytics", <BarChart3 />, "Daily work", "Analytics", "Bookings of the last 30 days"],
  tests: ["Tests and prices", <FlaskConical />, "Your centre", "Tests and prices", "What patients can book"],
  slots: ["Opening slots", <CalendarClock />, "Your centre", "Opening slots", "When patients can come"],
  offers: ["Offers", <TicketCheck />, "Your centre", "Offers", "Check a patient's code and manage your offers"],
  profile: ["Centre profile", <Building2 />, "Your centre", "Centre profile", "What patients see about you"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);

export function DiagnosticDashboard() {
  const { user } = useAuth();
  const [tab, go] = useTab(TABS);
  const centres = useApiResource("/lab-admin/centres");
  const centre = centres.data?.centres?.[0] || null;
  const [, , , title, subtitle] = PAGES[tab];

  return (
    <DashboardShell
      title={tab === "main" && centre ? centre.name : title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] }))}
      activeTab={tab}
      onTabChange={go}
    >
      {tab === "account" ? (
        <AccountProfilePanel />
      ) : tab === "notifications" ? (
        <NotificationsPanel />
      ) : (
        <SectionState
          loading={centres.loading && !centres.data}
          error={centres.error}
          onRetry={centres.reload}
          isEmpty={!centre}
          emptyText="No diagnostic centre is linked to this account."
        >
          <div className="space-y-5">
            <ListingNotice org={centre} />
            {tab === "main" && <BookingsPanel verified={user?.verification_status === "verified"} />}
            {tab === "tests" && <TestsPanel centre={centre} suggested={centres.data?.suggested_categories || []} reload={centres.reload} />}
            {tab === "slots" && <SlotsPanel centre={centre} reload={centres.reload} />}
            {tab === "profile" && <ProfilePanel centre={centre} reload={centres.reload} />}
            {tab === "analytics" && <AnalyticsPanel />}
            {tab === "offers" && <OfferCheck canPropose />}
          </div>
        </SectionState>
      )}
    </DashboardShell>
  );
}

function BookingsPanel({ verified }) {
  const bookings = useApiResource("/labs/bookings", { select: (r) => r.bookings || [] });
  const { busy, message, setMessage, run } = useAction(bookings.reload);
  const [filter, setFilter] = useState("all");
  const rows = (bookings.data || []).filter((b) => filter === "all" || b.status === filter);

  return (
    <Card
      title={`Bookings (${rows.length})`}
      action={
        <div className="flex gap-2 text-xs">
          <select aria-label="Filter by status" value={filter} onChange={(e) => setFilter(e.target.value)} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2">
            {FILTERS.map((f) => (
              <option key={f} value={f}>
                {f === "all" ? "All statuses" : words(f)}
              </option>
            ))}
          </select>
          <button type="button" onClick={bookings.reload} className={plainButton}>
            Refresh
          </button>
        </div>
      }
    >
      <div className="space-y-3">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {!verified && <p className="text-xs text-sc-warning">Your account must be verified before you can handle bookings.</p>}
        <SectionState loading={bookings.loading && !bookings.data} error={bookings.error} onRetry={bookings.reload} isEmpty={rows.length === 0} emptyText="No bookings here.">
          <div className="space-y-3">
            {rows.map((b) => (
              <BookingCard key={b.id} booking={b} busy={busy || !verified} run={run} />
            ))}
          </div>
        </SectionState>
      </div>
    </Card>
  );
}

function BookingCard({ booking: b, busy, run }) {
  const [slotTime, setSlotTime] = useState("");
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [patient, setPatient] = useState(null);

  const move = (status, extra = {}) =>
    run(
      () => apiFetch(`/lab-admin/bookings/${b.id}/status`, { method: "PATCH", body: JSON.stringify({ status, ...extra }) }),
      `Booking ${b.id}: ${words(status).toLowerCase()}. The patient was notified.`
    );

  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    await run(
      () => apiFetch(`/lab-admin/bookings/${b.id}/report`, { method: "POST", body: fd, timeoutMs: 60000 }),
      `Report added to the patient's Health Vault (booking ${b.id}).`
    );
  };

  return (
    <article className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-sm font-bold">{b.test_name}</p>
          <p className="text-sc-muted">
            {b.patient_name}, {b.booking_date} {b.slot_time || "(time not set)"}, {b.home_collection ? "home collection" : "at the centre"}, {rupees(b.price_inr)}
          </p>
          <p className="font-mono text-[11px] text-sc-muted">{b.id}</p>
        </div>
        <div className="flex items-center gap-2">
          <DemoTag show={b.is_simulated} />
          <StatusPill status={b.status} />
        </div>
      </div>
      {b.patient_note && <p className="mt-2">Patient's note: {b.patient_note}</p>}
      {b.status_reason && <p className="mt-2 text-sc-danger">Reason: {b.status_reason}</p>}

      {patient && (
        <dl className="mt-3 grid gap-x-4 gap-y-1 rounded-lg border border-sc-border bg-sc-surface p-3 sm:grid-cols-2">
          {[
            ["Name", patient.full_name],
            ["Phone", patient.phone],
            ["Gender", patient.gender],
            ["Date of birth", patient.date_of_birth],
            ["Collection address", patient.collection_address],
          ].map(([label, value]) => (
            <div key={label}>
              <dt className="inline text-sc-muted">{label}: </dt>
              <dd className="inline font-semibold">{value || "not given"}</dd>
            </div>
          ))}
        </dl>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {b.next_statuses.includes("confirmed") && !b.slot_time && (
          <input type="time" aria-label="Time for this booking" value={slotTime} onChange={(e) => setSlotTime(e.target.value)} className="rounded-xl border border-sc-border bg-sc-surface px-3 py-2" />
        )}
        {b.next_statuses
          .filter((s) => s !== "rejected")
          .map((s) => (
            <button key={s} type="button" disabled={busy} onClick={() => move(s, s === "confirmed" && slotTime ? { slot_time: slotTime } : {})} className={primaryButton}>
              {NEXT_LABEL[s] || words(s)}
            </button>
          ))}
        {b.can_upload_report && (
          <label className={`${plainButton} cursor-pointer ${busy ? "pointer-events-none opacity-60" : ""}`}>
            {b.reports.length ? "Add another report" : "Upload report"}
            <input type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={upload} disabled={busy} className="sr-only" />
          </label>
        )}
        {b.details_available && !patient && (
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              const res = await run(() => apiFetch(`/lab-admin/bookings/${b.id}/patient`));
              if (res?.patient) setPatient(res.patient);
            }}
            className={plainButton}
          >
            Show contact details
          </button>
        )}
        {b.next_statuses.includes("rejected") && !declining && (
          <button type="button" disabled={busy} onClick={() => setDeclining(true)} className={`${plainButton} text-sc-danger`}>
            Decline
          </button>
        )}
      </div>
      {declining && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            move("rejected", { reason });
          }}
          className="mt-3 flex flex-wrap gap-2"
        >
          <input required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (shown to the patient)" className="min-w-[200px] flex-1 rounded-xl border border-sc-border bg-sc-surface px-3 py-2" />
          <button type="submit" disabled={busy} className="rounded-full bg-sc-danger px-4 py-2 font-bold text-white disabled:opacity-60">
            Decline booking
          </button>
          <button type="button" onClick={() => setDeclining(false)} className={plainButton}>
            Back
          </button>
        </form>
      )}
      {b.reports.length > 0 && (
        <ul className="mt-3 space-y-1">
          {b.reports.map((r) => (
            <li key={r.record_id}>
              <button type="button" onClick={() => run(() => apiDownload(`/labs/bookings/${b.id}/reports/${r.record_id}/download`, r.file_name))} className="font-semibold text-sc-primary underline">
                Download {r.file_name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <details className="mt-2">
        <summary className="cursor-pointer text-[12px] font-semibold text-sc-muted">History</summary>
        <Timeline entries={b.timeline} />
      </details>
    </article>
  );
}

const EMPTY_TEST = { test_name: "", category: "blood", published_price: "", turnaround_hours: "24", sample_type: "", preparation: "", home_collection_available: true };

function TestsPanel({ centre, suggested, reload }) {
  const [form, setForm] = useState(EMPTY_TEST);
  const [editing, setEditing] = useState(null);
  const { busy, message, setMessage, run } = useAction(reload);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const save = async (e) => {
    e.preventDefault();
    const body = JSON.stringify({ ...form, published_price: Number(form.published_price), turnaround_hours: Number(form.turnaround_hours) });
    const ok = await run(
      () => (editing ? apiFetch(`/lab-admin/tests/${editing}`, { method: "PATCH", body }) : apiFetch(`/lab-admin/centres/${centre.id}/tests`, { method: "POST", body })),
      editing ? "Test updated." : "Test added to your catalogue."
    );
    if (ok) {
      setForm(EMPTY_TEST);
      setEditing(null);
    }
  };

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[320px_1fr]">
      <Card title={editing ? "Change test" : "Add a test"}>
        <form onSubmit={save} className="space-y-3">
          <Field label="Test name">
            <input required maxLength={160} value={form.test_name} onChange={set("test_name")} className={inputClass} />
          </Field>
          <Field label="Category (choose or type your own)">
            <input required maxLength={40} list="lab-categories" value={form.category} onChange={set("category")} className={inputClass} />
          </Field>
          <datalist id="lab-categories">
            {suggested.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </datalist>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Price (₹)">
              <input required type="number" min="0" max="500000" step="0.01" value={form.published_price} onChange={set("published_price")} className={inputClass} />
            </Field>
            <Field label="Report in (hours)">
              <input required type="number" min="1" max="2160" value={form.turnaround_hours} onChange={set("turnaround_hours")} className={inputClass} />
            </Field>
          </div>
          <Field label="Sample type">
            <input maxLength={80} value={form.sample_type} onChange={set("sample_type")} placeholder="Blood, urine, none..." className={inputClass} />
          </Field>
          <Field label="How to prepare">
            <textarea rows={2} maxLength={400} value={form.preparation} onChange={set("preparation")} className={inputClass} />
          </Field>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={form.home_collection_available} onChange={set("home_collection_available")} /> Can be done at home
          </label>
          <div className="flex gap-2">
            <button type="submit" disabled={busy} className={primaryButton}>
              {busy ? "Saving..." : editing ? "Save changes" : "Add test"}
            </button>
            {editing && (
              <button
                type="button"
                onClick={() => {
                  setEditing(null);
                  setForm(EMPTY_TEST);
                }}
                className={plainButton}
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </Card>
      <Card title={`Catalogue (${centre.tests.length})`}>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {centre.tests.length === 0 ? (
          <p className="text-xs text-sc-muted">No tests yet. Add your first one.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[12px] text-sc-muted [&_th]:font-medium">
                <tr>
                  <th className="py-2 pr-3">Test</th>
                  <th className="py-2 pr-3">Category</th>
                  <th className="py-2 pr-3 text-right">Price</th>
                  <th className="py-2 pr-3 text-right">Report</th>
                  <th className="py-2" />
                </tr>
              </thead>
              <tbody>
                {centre.tests.map((t) => (
                  <tr key={t.id} className={`border-t border-sc-border ${t.is_active ? "" : "opacity-60"}`}>
                    <td className="py-2 pr-3 font-semibold">
                      {t.test_name} {!t.is_active && <span className="text-[11px] text-sc-danger">(hidden)</span>}
                    </td>
                    <td className="py-2 pr-3">{words(t.category)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{rupees(t.published_price)}</td>
                    <td className="py-2 pr-3 text-right">{t.turnaround_hours ? `${t.turnaround_hours} h` : ""}</td>
                    <td className="space-x-2 whitespace-nowrap py-2 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setEditing(t.id);
                          setForm({
                            test_name: t.test_name || "",
                            category: t.category,
                            published_price: t.published_price ?? "",
                            turnaround_hours: t.turnaround_hours ?? "24",
                            sample_type: t.sample_type || "",
                            preparation: t.preparation || "",
                            home_collection_available: t.home_collection_available !== false,
                          });
                        }}
                        className="font-semibold text-sc-primary"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          run(
                            () => apiFetch(`/lab-admin/tests/${t.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !t.is_active }) }),
                            t.is_active ? "Test hidden from patients." : "Test is bookable again."
                          )
                        }
                        className="font-semibold text-sc-muted"
                      >
                        {t.is_active ? "Hide" : "Show"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function SlotsPanel({ centre, reload }) {
  const saved = centre.slot_config || { days: [0, 1, 2, 3, 4, 5], times: ["09:00", "10:00", "11:00"], capacity: 2, closed_dates: [] };
  const [days, setDays] = useState(saved.days);
  const [times, setTimes] = useState(saved.times.join(", "));
  const [capacity, setCapacity] = useState(String(saved.capacity));
  const [closed, setClosed] = useState((saved.closed_dates || []).join(", "));
  const { busy, message, setMessage, run } = useAction(reload);
  const list = (text) => text.split(/[\s,]+/).filter(Boolean);

  const save = (e) => {
    e.preventDefault();
    run(
      () =>
        apiFetch(`/lab-admin/centres/${centre.id}/slots`, {
          method: "PUT",
          body: JSON.stringify({ days, times: list(times), capacity: Number(capacity), closed_dates: list(closed) }),
        }),
      "Opening slots saved. Bookings already made keep their time."
    );
  };

  return (
    <Card title="Opening slots">
      <form onSubmit={save} className="max-w-xl space-y-4">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {!centre.slot_config && <p className="text-xs text-sc-muted">No slots are published yet. Until you save them, you give each booking its time when you confirm it.</p>}
        <fieldset className="text-xs">
          <legend className="font-semibold text-sc-muted">Open on</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {WEEKDAYS.map((name, d) => (
              <label key={name} className={`cursor-pointer rounded-xl border px-3 py-2 font-semibold ${days.includes(d) ? "border-sc-primary bg-sc-primary/10 text-sc-primary" : "border-sc-border"}`}>
                <input type="checkbox" className="sr-only" checked={days.includes(d)} onChange={() => setDays(days.includes(d) ? days.filter((x) => x !== d) : [...days, d])} />
                {name}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Start times, 24-hour clock, separated by commas">
          <input required value={times} onChange={(e) => setTimes(e.target.value)} placeholder="08:00, 09:00, 10:30" className={inputClass} />
        </Field>
        <Field label="Patients per start time">
          <input required type="number" min="1" max="50" value={capacity} onChange={(e) => setCapacity(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Closed dates (optional), like 2026-12-25, separated by commas">
          <input value={closed} onChange={(e) => setClosed(e.target.value)} className={inputClass} />
        </Field>
        <button type="submit" disabled={busy || days.length === 0} className={primaryButton}>
          {busy ? "Saving..." : "Save slots"}
        </button>
      </form>
    </Card>
  );
}

/** Shared by the centre and the pharmacy: only the last option differs. */
export function OrganisationProfileForm({ org, endpoint, flag, flagLabel, reload }) {
  const initial = () => ({
    name: org.name || "",
    registration_number: org.registration_number || "",
    address: org.address || "",
    city: org.city || "",
    phone: org.phone || "",
    opening_hours: org.opening_hours || "",
    description: org.description || "",
    [flag]: Boolean(org[flag]),
  });
  const [form, setForm] = useState(initial);
  const { busy, message, setMessage, run } = useAction(reload);
  useEffect(() => setForm(initial()), [org.id, org.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const locked = (key) => (org.is_simulated ? ["name", "registration_number", "address", "city", "phone"].includes(key) : org.is_verified && ["name", "registration_number"].includes(key));
  const fields = [
    ["name", "Name", 160],
    ["registration_number", "Registration / licence number", 80],
    ["address", "Address", 300],
    ["city", "City", 80],
    ["phone", "Phone", 20],
    ["opening_hours", "Opening hours", 200],
  ];
  return (
    <Card title="Profile">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const body = Object.fromEntries(Object.entries(form).filter(([key]) => !locked(key)));
          run(() => apiFetch(endpoint, { method: "PATCH", body: JSON.stringify(body) }), "Profile saved.");
        }}
        className="max-w-xl space-y-3"
      >
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {fields.map(([key, label, max]) => (
          <Field key={key} label={locked(key) ? `${label} (locked)` : label}>
            <input maxLength={max} required={key === "name"} disabled={locked(key)} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className={`${inputClass} disabled:opacity-60`} />
          </Field>
        ))}
        <Field label="About">
          <textarea rows={3} maxLength={600} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className={inputClass} />
        </Field>
        <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={form[flag]} onChange={(e) => setForm({ ...form, [flag]: e.target.checked })} /> {flagLabel}
        </label>
        <button type="submit" disabled={busy} className={primaryButton}>
          {busy ? "Saving..." : "Save profile"}
        </button>
      </form>
    </Card>
  );
}

function ProfilePanel({ centre, reload }) {
  return <OrganisationProfileForm org={centre} endpoint={`/lab-admin/centres/${centre.id}`} flag="home_collection" flagLabel="We offer home collection" reload={reload} />;
}

function AnalyticsPanel() {
  const stats = useApiResource("/lab-admin/analytics");
  const s = stats.data;
  return (
    <SectionState loading={stats.loading && !s} error={stats.error} onRetry={stats.reload} isEmpty={!s}>
      {s && (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile label="All bookings" value={s.total_bookings} />
            <StatTile label="Waiting for confirmation" value={s.by_status.booked || 0} />
            <StatTile label="Average time to report" value={s.average_report_hours === null ? "no data yet" : `${s.average_report_hours} h`} note="from sample collected to first report" />
            <StatTile label="Value of completed bookings" value={rupees(s.completed_value_inr)} note={s.value_note} />
          </div>
          <Card>
            <DailyBars title="New bookings per day" data={s.last_30_days} />
          </Card>
          <div className="grid gap-5 lg:grid-cols-3">
            <Card>
              <CountTable title="By status" rows={Object.entries(s.by_status).map(([k, v]) => [words(k), v])} />
            </Card>
            <Card>
              <CountTable title="By category" rows={Object.entries(s.by_category).map(([k, v]) => [words(k), v])} />
            </Card>
            <Card>
              <CountTable title="Most booked tests" rows={s.top_tests.map((t) => [t.name, t.count])} />
            </Card>
          </div>
        </div>
      )}
    </SectionState>
  );
}
