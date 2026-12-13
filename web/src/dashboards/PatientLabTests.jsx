import React, { useState } from "react";
import { Clock, Home, Search } from "lucide-react";
import { Card, DemoTag, Field, StatusPill, Timeline, inputClass, localDay, plainButton, primaryButton, rupees, useAction, words } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { apiDownload, apiFetch } from "../services/api";

/** Patient: find a diagnostic centre, book a test, follow the booking and get the report. */
export function PatientLabTests() {
  const [form, setForm] = useState({ q: "", city: "", category: "", home: false });
  const [search, setSearch] = useState("");
  const [booking, setBooking] = useState(null);
  const found = useApiResource(`/labs${search}`);
  const mine = useApiResource("/labs/bookings", { select: (r) => (r.bookings || []).filter((b) => b.can_cancel !== undefined) });
  const { busy, message, setMessage, run } = useAction(mine.reload);

  const submit = (e) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (form.q.trim()) params.set("q", form.q.trim());
    if (form.city.trim()) params.set("city", form.city.trim());
    if (form.category) params.set("category", form.category);
    if (form.home) params.set("home_collection", "1");
    setBooking(null);
    setSearch(params.toString() ? `?${params}` : "");
  };
  const labs = Object.fromEntries((found.data?.laboratories || []).map((l) => [l.id, l]));
  const tests = found.data?.tests || [];

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <Card title="Find a lab test">
        <form onSubmit={submit} className="grid items-end gap-3 text-xs sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_auto_auto]">
          <Field label="Test or centre">
            <input value={form.q} maxLength={100} onChange={(e) => setForm({ ...form, q: e.target.value })} placeholder="Blood count, ECG, X-ray..." className={inputClass} />
          </Field>
          <Field label="City">
            <input value={form.city} maxLength={80} onChange={(e) => setForm({ ...form, city: e.target.value })} className={inputClass} />
          </Field>
          <Field label="Category">
            <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className={inputClass}>
              <option value="">All</option>
              {(found.data?.categories || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </Field>
          <label className="flex items-center gap-2 py-2">
            <input type="checkbox" checked={form.home} onChange={(e) => setForm({ ...form, home: e.target.checked })} /> Home collection
          </label>
          <button type="submit" className={`${primaryButton} inline-flex items-center justify-center gap-1.5`}>
            <Search className="h-3.5 w-3.5" /> Search
          </button>
        </form>
        {found.data?.payment_note && <p className="mt-3 text-[12px] text-sc-muted">{found.data.payment_note}</p>}
      </Card>

      <Card title={`Tests (${tests.length})`}>
        <SectionState loading={found.loading && !found.data} error={found.error} onRetry={found.reload} isEmpty={tests.length === 0} emptyText="No tests match. Try another word or city.">
          <div className="grid gap-3 md:grid-cols-2">
            {tests.map((t) => {
              const lab = labs[t.lab_id] || {};
              return (
                <article key={t.id} className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-sm font-bold">{t.test_name}</p>
                    <p className="whitespace-nowrap text-sm font-extrabold">{rupees(t.published_price)}</p>
                  </div>
                  <p className="mt-0.5 text-sc-muted">
                    {t.lab_name}
                    {t.lab_city ? `, ${t.lab_city}` : ""}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-sc-muted">
                    <span>{words(t.category)}</span>
                    {t.turnaround_hours && (
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3 w-3" /> report in about {t.turnaround_hours} h
                      </span>
                    )}
                    {lab.home_collection && t.home_collection_available !== false && (
                      <span className="inline-flex items-center gap-1">
                        <Home className="h-3 w-3" /> home collection
                      </span>
                    )}
                    <DemoTag show={t.is_simulated} />
                  </div>
                  {t.preparation && <p className="mt-2">Before the test: {t.preparation}</p>}
                  {booking === t.id ? (
                    <BookingForm
                      test={t}
                      lab={lab}
                      busy={busy}
                      onCancel={() => setBooking(null)}
                      onBook={async (body) => {
                        const ok = await run(() => apiFetch("/labs/bookings", { method: "POST", body: JSON.stringify(body) }), `${t.test_name} requested. The centre will confirm it.`);
                        if (ok) setBooking(null);
                      }}
                    />
                  ) : (
                    <button type="button" onClick={() => setBooking(t.id)} className={`${primaryButton} mt-3`}>
                      Book this test
                    </button>
                  )}
                </article>
              );
            })}
          </div>
        </SectionState>
      </Card>

      <Card title="My test bookings">
        <SectionState loading={mine.loading && !mine.data} error={mine.error} onRetry={mine.reload} isEmpty={(mine.data || []).length === 0} emptyText="You have not booked a test yet.">
          <div className="space-y-3">
            {(mine.data || []).map((b) => (
              <article key={b.id} className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-bold">{b.test_name}</p>
                    <p className="text-sc-muted">
                      {b.lab_name}, {b.booking_date} {b.slot_time || "(the centre will tell you the time)"}, {b.home_collection ? "home collection" : "at the centre"}, {rupees(b.price_inr)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <DemoTag show={b.is_simulated} />
                    <StatusPill status={b.status} />
                  </div>
                </div>
                {b.status_reason && <p className="mt-2 text-sc-danger">Reason: {b.status_reason}</p>}
                <div className="mt-2 flex flex-wrap gap-2">
                  {b.reports.map((r) => (
                    <button key={r.record_id} type="button" disabled={busy} onClick={() => run(() => apiDownload(`/labs/bookings/${b.id}/reports/${r.record_id}/download`, r.file_name))} className={primaryButton}>
                      Download report
                    </button>
                  ))}
                  {b.can_cancel && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => window.confirm("Cancel this test booking?") && run(() => apiFetch(`/labs/bookings/${b.id}/cancel`, { method: "PATCH" }), "Booking cancelled.")}
                      className={`${plainButton} text-sc-danger`}
                    >
                      Cancel booking
                    </button>
                  )}
                </div>
                {b.reports.length > 0 && <p className="mt-2 text-[12px] text-sc-muted">The report is also in your Health Vault, where you can share it with your doctor.</p>}
                <details className="mt-2">
                  <summary className="cursor-pointer text-[12px] font-semibold text-sc-muted">History</summary>
                  <Timeline entries={b.timeline} />
                </details>
              </article>
            ))}
          </div>
        </SectionState>
      </Card>
    </div>
  );
}

function BookingForm({ test, lab, busy, onBook, onCancel }) {
  const [date, setDate] = useState(localDay(1));
  const [slot, setSlot] = useState("");
  const [home, setHome] = useState(false);
  const [address, setAddress] = useState("");
  const [share, setShare] = useState(false);
  const [note, setNote] = useState("");
  const slots = useApiResource(date ? `/labs/${lab.id}/slots?date=${date}` : null);
  const open = (slots.data?.slots || []).filter((s) => s.available > 0);
  const needsSlot = Boolean(slots.data?.publishes_slots);
  const canGoHome = lab.home_collection && test.home_collection_available !== false;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onBook({
          lab_id: lab.id,
          test_id: test.id,
          booking_date: date,
          slot_time: slot || undefined,
          home_collection: home,
          collection_address: home ? address : "",
          share_contact: share || home,
          patient_note: note,
        });
      }}
      className="mt-3 space-y-3 rounded-xl border border-sc-border bg-sc-surface p-3"
    >
      <Field label="Date">
        <input
          required
          type="date"
          min={localDay(0)}
          max={localDay(59)}
          value={date}
          onChange={(e) => {
            setDate(e.target.value);
            setSlot("");
          }}
          className={inputClass}
        />
      </Field>
      <SectionState loading={slots.loading} error={slots.error} onRetry={slots.reload}>
        {!needsSlot ? (
          <p className="text-sc-muted">This centre will tell you the time when it confirms the booking.</p>
        ) : open.length === 0 ? (
          <div className="flex flex-wrap items-center gap-2 text-sc-warning">
            <span>No free time on this day.</span>
            {slots.data?.next_available_date ? (
              <button type="button" onClick={() => setDate(slots.data.next_available_date)} className={plainButton}>
                Next free day: {slots.data.next_available_date}
              </button>
            ) : (
              <span>Please choose another date.</span>
            )}
          </div>
        ) : (
          <fieldset>
            <legend className="font-semibold text-sc-muted">Time</legend>
            <div className="mt-1 flex flex-wrap gap-2">
              {open.map((s) => (
                <button key={s.time} type="button" aria-pressed={slot === s.time} onClick={() => setSlot(s.time)} className={`rounded-full border px-2.5 py-1.5 font-semibold ${slot === s.time ? "border-sc-primary bg-sc-primary text-white" : "border-sc-border"}`}>
                  {s.time}
                </button>
              ))}
            </div>
          </fieldset>
        )}
      </SectionState>
      {canGoHome && (
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={home} onChange={(e) => setHome(e.target.checked)} /> Collect the sample at my home
        </label>
      )}
      {home && (
        <Field label="Address">
          <input required maxLength={300} value={address} onChange={(e) => setAddress(e.target.value)} className={inputClass} />
        </Field>
      )}
      <label className="flex items-start gap-2">
        <input type="checkbox" checked={share || home} disabled={home} onChange={(e) => setShare(e.target.checked)} className="mt-0.5" />
        <span>The centre may see my phone number, date of birth and gender until this booking is closed{home ? " (needed for home collection, with the address)" : ""}.</span>
      </label>
      <Field label="Note for the centre (optional)">
        <input maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />
      </Field>
      <div className="flex gap-2">
        <button type="submit" disabled={busy || slots.loading || Boolean(slots.error) || (needsSlot && !slot)} className={primaryButton}>
          {busy ? "Booking..." : `Book for ${rupees(test.published_price)}`}
        </button>
        <button type="button" onClick={onCancel} className={plainButton}>
          Back
        </button>
      </div>
    </form>
  );
}
