import React, { useState } from "react";
import { BarChart3, BellRing, Building2, ClipboardList, MessageCircleQuestion, Pill, TicketCheck, UserCog } from "lucide-react";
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
  formatWhen,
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
import { OrganisationProfileForm } from "./DiagnosticDashboard";

const NEXT_LABEL = { accepted: "Accept (takes stock)", preparing: "Start preparing", ready: "Mark ready", completed: "Mark completed" };
const FILTERS = ["all", "placed", "accepted", "preparing", "ready", "completed", "cancelled", "rejected"];

const PAGES = {
  main: ["Orders", <ClipboardList />, "Daily work", "Orders", "Check prescriptions and prepare orders"],
  enquiries: ["Enquiries", <MessageCircleQuestion />, "Daily work", "Enquiries", "Questions from patients"],
  analytics: ["Analytics", <BarChart3 />, "Daily work", "Analytics", "Orders of the last 30 days"],
  medicines: ["Medicines and stock", <Pill />, "Your pharmacy", "Medicines and stock", "What you sell and how much is left"],
  offers: ["Offers", <TicketCheck />, "Your pharmacy", "Offers", "Check a patient's code and manage your offers"],
  profile: ["Pharmacy profile", <Building2 />, "Your pharmacy", "Pharmacy profile", "What patients see about you"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);

export function PharmacyDashboard() {
  const { user } = useAuth();
  const [tab, go] = useTab(TABS);
  const [, , , title, subtitle] = PAGES[tab];
  const mine = useApiResource("/pharmacy-admin/pharmacies");
  const pharmacy = mine.data?.pharmacies?.[0] || null;
  const verified = user?.verification_status === "verified";

  return (
    <DashboardShell
      title={tab === "main" && pharmacy ? pharmacy.name : title}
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
        <SectionState loading={mine.loading && !mine.data} error={mine.error} onRetry={mine.reload} isEmpty={!pharmacy} emptyText="No pharmacy is linked to this account.">
          <div className="space-y-5">
            <ListingNotice org={pharmacy} />
            {tab === "main" && <OrdersPanel verified={verified} />}
            {tab === "medicines" && <MedicinesPanel pharmacy={pharmacy} forms={mine.data?.medicine_forms || []} note={mine.data?.prescription_note} reload={mine.reload} />}
            {tab === "enquiries" && <EnquiriesPanel verified={verified} />}
            {tab === "profile" && (
              <OrganisationProfileForm org={pharmacy} endpoint={`/pharmacy-admin/pharmacies/${pharmacy?.id}`} flag="is_24x7" flagLabel="Open 24 hours, every day" reload={mine.reload} />
            )}
            {tab === "analytics" && <AnalyticsPanel />}
            {tab === "offers" && <OfferCheck canPropose />}
          </div>
        </SectionState>
      )}
    </DashboardShell>
  );
}

function OrdersPanel({ verified }) {
  const orders = useApiResource("/pharmacy-admin/orders");
  const { busy, message, setMessage, run } = useAction(orders.reload);
  const [filter, setFilter] = useState("all");
  const rows = (orders.data?.orders || []).filter((o) => filter === "all" || o.status === filter);

  return (
    <Card
      title={`Orders (${rows.length})`}
      action={
        <div className="flex gap-2 text-xs">
          <select aria-label="Filter by status" value={filter} onChange={(e) => setFilter(e.target.value)} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2">
            {FILTERS.map((f) => (
              <option key={f} value={f}>
                {f === "all" ? "All statuses" : words(f)}
              </option>
            ))}
          </select>
          <button type="button" onClick={orders.reload} className={plainButton}>
            Refresh
          </button>
        </div>
      }
    >
      <div className="space-y-3">
        {orders.data?.notice && <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-sc-warning">{orders.data.notice}</p>}
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {!verified && <p className="text-xs text-sc-warning">Your account must be verified before you can handle orders.</p>}
        <SectionState loading={orders.loading && !orders.data} error={orders.error} onRetry={orders.reload} isEmpty={rows.length === 0} emptyText="No orders here.">
          <div className="space-y-3">
            {rows.map((o) => (
              <OrderCard key={o.id} order={o} busy={busy || !verified} run={run} checks={orders.data?.review_checks || {}} />
            ))}
          </div>
        </SectionState>
      </div>
    </Card>
  );
}

function OrderCard({ order: o, busy, run, checks }) {
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [rx, setRx] = useState(null);
  const base = `/pharmacy-admin/orders/${o.id}`;
  const waitsForCheck = o.prescription_status === "pending_review" && o.status === "placed";

  const move = (status, extra = {}) =>
    run(() => apiFetch(`${base}/status`, { method: "PATCH", body: JSON.stringify({ status, ...extra }) }), `Order ${o.id}: ${words(status).toLowerCase()}. The patient was notified.`);

  return (
    <article className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-sm font-bold">{o.patient_name}</p>
          <p className="text-sc-muted">
            {formatWhen(o.created_at)}, {o.fulfilment === "demo_delivery" ? "demo delivery" : "pick-up"}, {rupees(o.total_inr)}
          </p>
          <p className="font-mono text-[11px] text-sc-muted">{o.id}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DemoTag show={o.is_simulated || o.is_demo_order} />
          {o.prescription_status !== "not_required" && <StatusPill status={o.prescription_status} label={`Prescription: ${words(o.prescription_status).toLowerCase()}`} />}
          <StatusPill status={o.status} />
        </div>
      </div>
      <ul className="mt-3 space-y-1">
        {o.items.map((i) => (
          <li key={i.medicine_id} className="flex justify-between gap-3">
            <span>
              {i.quantity} × <strong>{i.name}</strong> {i.strength} <span className="text-sc-muted">({i.generic_name})</span>
              {i.prescription_required && <span className="ml-1 font-bold text-sc-danger">Rx</span>}
            </span>
            <span className="tabular-nums">{rupees(i.line_total_inr)}</span>
          </li>
        ))}
      </ul>
      {o.delivery_address && <p className="mt-2">Address: {o.delivery_address}</p>}
      {o.patient_note && <p className="mt-2">Patient's note: {o.patient_note}</p>}
      {o.status_reason && <p className="mt-2 text-sc-danger">Reason: {o.status_reason}</p>}

      <div className="mt-3 flex flex-wrap gap-2">
        {o.can_open_prescription && (
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              const res = await run(() => apiFetch(`${base}/prescription`));
              if (res?.type) setRx(res);
            }}
            className={waitsForCheck ? primaryButton : plainButton}
          >
            Open prescription
          </button>
        )}
        {o.next_statuses
          .filter((s) => s !== "rejected")
          .map((s) => (
            <button key={s} type="button" disabled={busy} onClick={() => move(s)} className={primaryButton}>
              {NEXT_LABEL[s] || words(s)}
            </button>
          ))}
        {o.next_statuses.includes("rejected") && !waitsForCheck && !declining && (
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
            Decline order
          </button>
          <button type="button" onClick={() => setDeclining(false)} className={plainButton}>
            Back
          </button>
        </form>
      )}
      {rx && <PrescriptionReview rx={rx} base={base} run={run} busy={busy} checks={checks} reviewing={waitsForCheck} onClose={() => setRx(null)} />}
      <details className="mt-2">
        <summary className="cursor-pointer text-[12px] font-semibold text-sc-muted">History</summary>
        <Timeline entries={o.timeline} />
      </details>
    </article>
  );
}

function PrescriptionReview({ rx, base, run, busy, checks, reviewing, onClose }) {
  const [ticked, setTicked] = useState({});
  const [reviewer, setReviewer] = useState("");
  const [note, setNote] = useState("");
  const allTicked = Object.keys(checks).every((key) => ticked[key]);
  const decide = (decision) =>
    run(
      () => apiFetch(`${base}/prescription-review`, { method: "POST", body: JSON.stringify({ decision, reviewer_name: reviewer, note, checks: ticked }) }),
      decision === "approve" ? "Prescription approved. You can accept the order now." : "Prescription not accepted. The order was closed and the patient was told why."
    );

  return (
    <div className="mt-3 space-y-3 rounded-xl border border-sc-border bg-sc-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="font-bold">Prescription for {rx.patient_name}</p>
        <button type="button" onClick={onClose} className="text-sc-muted" aria-label="Close prescription">
          ×
        </button>
      </div>
      {rx.type === "smartcare_prescription" ? (
        <div>
          <p className="text-sc-muted">
            Written in SMARTCARE by {rx.doctor_name} on {formatWhen(rx.written_at)}
          </p>
          <ul className="mt-2 list-disc pl-5 font-semibold">
            {rx.medications.map((m, i) => (
              <li key={i}>{typeof m === "string" ? m : [m.name, m.dosage, m.frequency, m.duration].filter(Boolean).join(", ")}</li>
            ))}
          </ul>
          {rx.advice && <p className="mt-2">Advice: {rx.advice}</p>}
        </div>
      ) : (
        <div>
          <p className="text-sc-muted">
            Uploaded by the patient: {rx.title} (dated {rx.document_date || "not given"})
          </p>
          <button type="button" disabled={busy} onClick={() => run(() => apiDownload(`${base}/prescription/file`, rx.file_name))} className={`${primaryButton} mt-2`}>
            Download and read the file
          </button>
        </div>
      )}
      {rx.other_orders_with_this_prescription > 0 && (
        <p className="rounded-lg bg-amber-500/10 p-2 font-semibold text-sc-warning">This prescription was already used for {rx.other_orders_with_this_prescription} other order(s).</p>
      )}
      {reviewing && (
        <div className="space-y-2 border-t border-sc-border pt-3">
          <p className="font-bold">A pharmacist confirms:</p>
          {Object.entries(checks).map(([key, label]) => (
            <label key={key} className="flex items-center gap-2">
              <input type="checkbox" checked={Boolean(ticked[key])} onChange={(e) => setTicked({ ...ticked, [key]: e.target.checked })} /> {label}
            </label>
          ))}
          <input maxLength={120} value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Pharmacist name (required)" className={inputClass} />
          <input maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (required when you do not accept)" className={inputClass} />
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy || !allTicked || !reviewer.trim()} onClick={() => decide("approve")} className={primaryButton}>
              Approve prescription
            </button>
            <button type="button" disabled={busy || !reviewer.trim() || !note.trim()} onClick={() => decide("reject")} className={`${plainButton} text-sc-danger`}>
              Do not accept
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const EMPTY_MEDICINE = {
  name: "",
  generic_name: "",
  form: "tablet",
  strength: "",
  pack_size: "",
  manufacturer: "",
  category: "",
  price_inr: "",
  stock_quantity: "0",
  low_stock_threshold: "5",
  prescription_required: true,
};

function MedicinesPanel({ pharmacy, forms, note, reload }) {
  const [form, setForm] = useState(EMPTY_MEDICINE);
  const [editing, setEditing] = useState(null);
  const [query, setQuery] = useState("");
  const { busy, message, setMessage, run } = useAction(reload);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const rows = pharmacy.medicines.filter((m) => `${m.name} ${m.generic_name} ${m.category || ""}`.toLowerCase().includes(query.trim().toLowerCase()));
  const patch = (id, body, text) => run(() => apiFetch(`/pharmacy-admin/medicines/${id}`, { method: "PATCH", body: JSON.stringify(body) }), text);

  const save = async (e) => {
    e.preventDefault();
    const body = { ...form, price_inr: Number(form.price_inr), low_stock_threshold: Number(form.low_stock_threshold), stock_quantity: Number(form.stock_quantity) };
    if (editing) delete body.stock_quantity; // stock is changed with +/- so a sale in between is not lost
    const ok = editing
      ? await patch(editing, body, "Medicine updated.")
      : await run(() => apiFetch(`/pharmacy-admin/pharmacies/${pharmacy.id}/medicines`, { method: "POST", body: JSON.stringify(body) }), "Medicine added.");
    if (ok) {
      setForm(EMPTY_MEDICINE);
      setEditing(null);
    }
  };

  const changeStock = (m) => {
    const raw = window.prompt(`${m.name}: current stock ${m.stock_quantity}. How many packs to add? Use a minus sign to remove.`, "10");
    if (raw === null) return;
    const change = Number(raw);
    if (!Number.isInteger(change) || change === 0) {
      setMessage({ type: "error", text: "Enter a whole number such as 10 or -3." });
      return;
    }
    patch(m.id, { stock_change: change }, `Stock of ${m.name} changed by ${change}.`);
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[330px_1fr]">
      <Card title={editing ? "Change medicine" : "Add a medicine"}>
        <form onSubmit={save} className="space-y-3">
          <Field label="Name on the pack">
            <input required maxLength={160} value={form.name} onChange={set("name")} className={inputClass} />
          </Field>
          <Field label="Ingredients (generic name; use + between them)">
            <input required maxLength={200} value={form.generic_name} onChange={set("generic_name")} className={inputClass} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Form">
              <select value={form.form} onChange={set("form")} className={inputClass}>
                {forms.map((f) => (
                  <option key={f} value={f}>
                    {words(f)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Strength">
              <input maxLength={60} value={form.strength} onChange={set("strength")} placeholder="500 mg" className={inputClass} />
            </Field>
            <Field label="Pack size">
              <input maxLength={60} value={form.pack_size} onChange={set("pack_size")} placeholder="10 tablets" className={inputClass} />
            </Field>
            <Field label="Price per pack (₹)">
              <input required type="number" min="0" max="500000" step="0.01" value={form.price_inr} onChange={set("price_inr")} className={inputClass} />
            </Field>
            {!editing && (
              <Field label="Packs in stock">
                <input required type="number" min="0" value={form.stock_quantity} onChange={set("stock_quantity")} className={inputClass} />
              </Field>
            )}
            <Field label="Warn when stock is">
              <input required type="number" min="0" value={form.low_stock_threshold} onChange={set("low_stock_threshold")} className={inputClass} />
            </Field>
          </div>
          <Field label="Category">
            <input maxLength={60} value={form.category} onChange={set("category")} className={inputClass} />
          </Field>
          <Field label="Manufacturer">
            <input maxLength={120} value={form.manufacturer} onChange={set("manufacturer")} className={inputClass} />
          </Field>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={form.prescription_required} onChange={set("prescription_required")} /> Needs a prescription
          </label>
          {note && <p className="text-[12px] text-sc-muted">{note}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={busy} className={primaryButton}>
              {busy ? "Saving..." : editing ? "Save changes" : "Add medicine"}
            </button>
            {editing && (
              <button
                type="button"
                onClick={() => {
                  setEditing(null);
                  setForm(EMPTY_MEDICINE);
                }}
                className={plainButton}
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </Card>
      <Card
        title={`Medicines (${rows.length})`}
        action={<input aria-label="Search your medicines" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search..." className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 text-xs" />}
      >
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {rows.length === 0 ? (
          <p className="text-xs text-sc-muted">No medicines here.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[12px] text-sc-muted [&_th]:font-medium">
                <tr>
                  <th className="py-2 pr-3">Medicine</th>
                  <th className="py-2 pr-3 text-right">Price</th>
                  <th className="py-2 pr-3 text-right">Stock</th>
                  <th className="py-2 pr-3">Sale</th>
                  <th className="py-2" />
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.id} className={`border-t border-sc-border ${m.is_active === false ? "opacity-60" : ""}`}>
                    <td className="py-2 pr-3">
                      <p className="font-semibold">
                        {m.name} {m.strength}
                      </p>
                      <p className="text-sc-muted">
                        {m.generic_name}, {words(m.form)}{m.pack_size ? `, ${m.pack_size}` : ""}
                      </p>
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">{rupees(m.price_inr)}</td>
                    <td className="py-2 pr-3 text-right">
                      <span className="font-bold tabular-nums">{m.stock_quantity}</span>{" "}
                      {m.availability !== "in_stock" && <StatusPill status={m.availability} />}
                    </td>
                    <td className="py-2 pr-3">{m.prescription_required ? <span className="font-bold text-sc-danger">Prescription</span> : "No prescription"}</td>
                    <td className="space-x-2 whitespace-nowrap py-2 text-right font-semibold">
                      <button type="button" disabled={busy} onClick={() => changeStock(m)} className="text-sc-primary">
                        Stock +/−
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditing(m.id);
                          setForm({
                            ...EMPTY_MEDICINE,
                            ...Object.fromEntries(Object.keys(EMPTY_MEDICINE).map((k) => [k, m[k] ?? EMPTY_MEDICINE[k]])),
                          });
                        }}
                        className="text-sc-primary"
                      >
                        Edit
                      </button>
                      <button type="button" disabled={busy} onClick={() => patch(m.id, { is_active: m.is_active === false }, m.is_active === false ? "On sale again." : "Hidden from patients.")} className="text-sc-muted">
                        {m.is_active === false ? "Show" : "Hide"}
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

function EnquiriesPanel({ verified }) {
  const list = useApiResource("/pharmacy-admin/enquiries", { select: (r) => r.enquiries || [] });
  const { busy, message, setMessage, run } = useAction(list.reload);
  const [replies, setReplies] = useState({});
  const rows = list.data || [];
  const answer = (id, available) =>
    run(() => apiFetch(`/pharmacy-admin/enquiries/${id}`, { method: "PATCH", body: JSON.stringify({ available, reply: replies[id] || "" }) }), "Answer sent.");
  return (
    <Card title={`Medicine enquiries (${rows.length})`}>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <SectionState loading={list.loading && !list.data} error={list.error} onRetry={list.reload} isEmpty={rows.length === 0} emptyText="No enquiries yet.">
        <div className="space-y-3">
          {rows.map((e) => (
            <div key={e.id} className="rounded-xl border border-sc-border bg-sc-elevated p-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <p className="font-semibold">{e.medicine_query}</p>
                <StatusPill status={e.status} label={e.status === "pending_pharmacy_confirmation" ? "Waiting for you" : undefined} />
              </div>
              <p className="text-[11px] text-sc-muted">{formatWhen(e.created_at)}</p>
              {e.reply && <p className="mt-1">Your answer: {e.reply}</p>}
              {e.status === "pending_pharmacy_confirmation" && (
                <div className="mt-2 flex flex-wrap gap-2">
                  <input maxLength={300} value={replies[e.id] || ""} onChange={(ev) => setReplies({ ...replies, [e.id]: ev.target.value })} placeholder="Short answer (optional)" className="min-w-[180px] flex-1 rounded-xl border border-sc-border bg-sc-surface px-3 py-2" />
                  <button type="button" disabled={busy || !verified} onClick={() => answer(e.id, true)} className={primaryButton}>
                    Available
                  </button>
                  <button type="button" disabled={busy || !verified} onClick={() => answer(e.id, false)} className={plainButton}>
                    Not available
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </SectionState>
    </Card>
  );
}

function AnalyticsPanel() {
  const stats = useApiResource("/pharmacy-admin/analytics");
  const s = stats.data;
  return (
    <SectionState loading={stats.loading && !s} error={stats.error} onRetry={stats.reload} isEmpty={!s}>
      {s && (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile label="All demo orders" value={s.total_orders} />
            <StatTile label="Prescriptions waiting for a check" value={s.prescription_reviews.pending_review} />
            <StatTile label="Medicines on sale" value={s.medicines_on_sale} note={`${s.low_stock.length} low or out of stock`} />
            <StatTile label="Value of completed orders" value={rupees(s.completed_value_inr)} note={s.value_note} />
          </div>
          <Card>
            <DailyBars title="New orders per day" data={s.last_30_days} />
          </Card>
          <div className="grid gap-5 lg:grid-cols-3">
            <Card>
              <CountTable title="By status" rows={Object.entries(s.by_status).map(([k, v]) => [words(k), v])} />
            </Card>
            <Card>
              <CountTable title="Most ordered medicines (packs)" rows={s.top_medicines.map((m) => [m.name, m.count])} />
            </Card>
            <Card>
              <CountTable title="Low stock" rows={s.low_stock.map((m) => [m.name, m.stock_quantity])} emptyText="Everything is well stocked." />
            </Card>
          </div>
        </div>
      )}
    </SectionState>
  );
}
