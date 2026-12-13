import React, { useState } from "react";
import { AlertTriangle, BellRing } from "lucide-react";
import { apiFetch } from "../services/api";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

// Small building blocks shared by all dashboards.

export const inputClass = "mt-1 w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 outline-none focus:border-sc-primary";
export const primaryButton = "rounded-full bg-sc-primary px-4 py-2 text-xs font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-60";
export const plainButton = "rounded-full border border-sc-border px-3 py-2 text-xs font-semibold hover:bg-sc-elevated disabled:opacity-60";

export const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];

export const rupees = (value) => (value === null || value === undefined ? "price not set" : `₹${Number(value).toLocaleString("en-IN")}`);

export function words(code) {
  if (code === "mock_fallback") return "Simulated data";
  const text = String(code || "").replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatWhen(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

/** "12 Dec 2026" for a date without a time (YYYY-MM-DD). */
export function formatDay(isoDay) {
  const date = new Date(`${isoDay}T00:00:00`);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** Today + n days as YYYY-MM-DD in the visitor's own calendar. */
export function localDay(daysAhead = 0) {
  const d = new Date();
  d.setDate(d.getDate() + daysAhead);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** "12 Dec 2026, 10:30" for an appointment. */
export function visitTime(appointment) {
  return [formatDay(appointment.appointment_date), appointment.slot_time].filter(Boolean).join(", ");
}

export function Card({ title, action, children }) {
  return (
    <section className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
      {(title || action) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="font-display text-base font-bold">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

/** A row of round buttons to switch between parts of one page. items: [id, words]. */
export function Segments({ label, value, onChange, items }) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full flex-wrap rounded-[1.6rem] border border-sc-border bg-sc-surface p-1 text-xs font-semibold shadow-clinical">
      {items.map(([id, words]) => (
        <button key={id} type="button" aria-pressed={value === id} onClick={() => onChange(id)} className={`rounded-full px-4 py-2 ${value === id ? "bg-sc-primary text-white" : "text-sc-muted hover:text-sc-text"}`}>
          {words}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, children }) {
  return (
    <label className="block text-xs">
      <span className="font-semibold text-sc-muted">{label}</span>
      {children}
    </label>
  );
}

export function DemoTag({ show }) {
  if (!show) return null;
  return <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-bold text-sc-warning">SIMULATED DEMO</span>;
}

const GOOD = new Set(["active", "confirmed", "accepted", "report_ready", "ready", "completed", "approved", "verified", "available", "in_stock"]);
const BAD = new Set(["suspended", "failed", "error", "rejected", "cancelled", "out_of_stock", "not_available"]);

export function StatusPill({ status, label }) {
  const tone = GOOD.has(status)
    ? "bg-emerald-500/10 text-sc-success"
    : BAD.has(status)
      ? "bg-red-500/10 text-sc-danger"
      : "bg-amber-500/10 text-sc-warning";
  return <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-bold ${tone}`}>{label || words(status)}</span>;
}

/** Whether patients can find this organisation, and why not. */
export function ListingNotice({ org }) {
  if (!org) return null;
  if (org.is_simulated) {
    return (
      <div role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-sc-warning">
        <strong>SIMULATED DEMO ORGANISATION.</strong> It is fictional and can never be verified. Personal details of real accounts are hidden here,
        because the demo sign-in is public.
      </div>
    );
  }
  if (org.is_listed) return null;
  return (
    <div role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-sc-warning">
      {org.verification_status === "rejected"
        ? `The SMARTCARE administrator did not verify your organisation. Reason: ${org.reviewer_notes || "not given"}`
        : "Your organisation is waiting for verification by the SMARTCARE administrator. You can prepare your profile and catalogue now; patients see them after verification."}
    </div>
  );
}

export function Timeline({ entries }) {
  if (!entries?.length) return null;
  return (
    <ol className="mt-2 space-y-1 border-l-2 border-sc-border pl-3 text-[12px] text-sc-muted">
      {entries.map((t, i) => (
        <li key={`${t.status}-${t.at}-${i}`}>
          <span className="font-semibold text-sc-text">{words(t.status)}</span>, {formatWhen(t.at)}
          {t.note ? `, ${t.note}` : ""}
        </li>
      ))}
    </ol>
  );
}

/** One big number with an icon. With onClick the whole tile is a button; children (a Sparkline) sit top right. */
export function MetricTile({ icon, tone = "bg-sc-primary/10 text-sc-primary", value, label, note, onClick, children }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      {...(onClick ? { type: "button", onClick } : {})}
      className={`flex flex-col rounded-2xl border border-sc-border bg-sc-surface p-4 text-left shadow-clinical sm:p-5 ${onClick ? "hover:border-sc-primary/50" : ""}`}
    >
      <span className="flex w-full items-start justify-between gap-2">
        <span className={`flex h-11 w-11 items-center justify-center rounded-full ${tone}`}>{icon}</span>
        <span className="w-20 sm:w-24">{children}</span>
      </span>
      <span className="mt-3 text-2xl font-bold tabular-nums sm:text-3xl">{value}</span>
      <span className="mt-0.5 text-sm font-medium">{label}</span>
      {note && <span className="mt-0.5 text-xs text-sc-muted">{note}</span>}
    </Tag>
  );
}

/** "Some parts could not be loaded" with the reasons and a Retry button. problems: list of texts. */
export function LoadProblems({ problems, onRetry }) {
  if (!problems.length) return null;
  return (
    <div role="alert" className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-sc-warning">
      <div className="flex gap-2.5">
        <AlertTriangle className="h-4 w-4 shrink-0" />
        <div>
          <p className="font-semibold">Some parts could not be loaded. Everything else is up to date.</p>
          <ul className="mt-1 list-disc pl-4">
            {problems.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      </div>
      <button type="button" onClick={onRetry} className="rounded-full border border-amber-500/40 px-3 py-1.5 font-semibold hover:bg-amber-500/10">
        Try again
      </button>
    </div>
  );
}

export function StatTile({ label, value, note }) {
  return (
    <div className="rounded-xl border border-sc-border bg-sc-elevated p-3">
      <p className="text-[12px] text-sc-muted">{label}</p>
      <p className="mt-1 font-display text-xl font-extrabold">{value}</p>
      {note && <p className="mt-0.5 text-[11px] text-sc-muted">{note}</p>}
    </div>
  );
}

/** One bar per day for the last 30 days: hover or focus a bar for its value, or open the table. */
export function DailyBars({ title, data }) {
  const [active, setActive] = useState(null);
  const rows = data || [];
  const max = Math.max(1, ...rows.map((d) => d.count));
  const total = rows.reduce((sum, d) => sum + d.count, 0);
  const dayLabel = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

  return (
    <figure>
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="font-bold">{title}</span>
        <span className="text-sc-muted" aria-live="polite">
          {active !== null ? `${dayLabel(rows[active].date)}: ${rows[active].count}` : `${total} in 30 days`}
        </span>
      </figcaption>
      {total === 0 ? (
        <p className="py-8 text-center text-xs text-sc-muted">Nothing in the last 30 days.</p>
      ) : (
        <>
          <div className="mt-3 flex h-32 items-stretch border-b border-sc-border" onMouseLeave={() => setActive(null)}>
            {rows.map((d, i) => (
              <button
                key={d.date}
                type="button"
                aria-label={`${dayLabel(d.date)}: ${d.count}`}
                onMouseEnter={() => setActive(i)}
                onFocus={() => setActive(i)}
                onBlur={() => setActive(null)}
                className="flex flex-1 items-end justify-center px-px outline-none"
              >
                <span
                  className={`w-full max-w-[14px] rounded-t bg-sc-primary ${active !== null && active !== i ? "opacity-40" : ""}`}
                  style={{ height: d.count ? `${Math.max(4, (d.count / max) * 100)}%` : 0 }}
                />
              </button>
            ))}
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-sc-muted">
            <span>{dayLabel(rows[0].date)}</span>
            <span>highest day: {max}</span>
            <span>{dayLabel(rows[rows.length - 1].date)}</span>
          </div>
          <details className="mt-2 text-[12px] text-sc-muted">
            <summary className="cursor-pointer font-semibold">Show as a table</summary>
            <table className="mt-2 w-full max-w-xs text-left">
              <thead>
                <tr>
                  <th className="py-1">Date</th>
                  <th className="py-1 text-right">Count</th>
                </tr>
              </thead>
              <tbody>
                {rows
                  .filter((d) => d.count)
                  .map((d) => (
                    <tr key={d.date} className="border-t border-sc-border">
                      <td className="py-1">{dayLabel(d.date)}</td>
                      <td className="py-1 text-right tabular-nums">{d.count}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </figure>
  );
}

export function CountTable({ title, rows, emptyText = "Nothing yet." }) {
  return (
    <div>
      <h3 className="text-xs font-bold">{title}</h3>
      {rows.length === 0 ? (
        <p className="mt-2 text-xs text-sc-muted">{emptyText}</p>
      ) : (
        <table className="mt-2 w-full text-left text-xs">
          <tbody>
            {rows.map(([name, count]) => (
              <tr key={name} className="border-t border-sc-border">
                <td className="py-1.5 pr-3">{name}</td>
                <td className="py-1.5 text-right font-bold tabular-nums">{count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function NotificationsPanel() {
  const list = useApiResource("/notifications");
  const { busy, message, setMessage, run } = useAction(list.reload);
  const rows = list.data?.notifications || [];
  return (
    <Card
      title="Notifications"
      action={
        <div className="flex gap-2">
          {list.data?.unread > 0 && (
            <button type="button" disabled={busy} onClick={() => run(() => apiFetch("/notifications/read-all", { method: "POST" }))} className={plainButton}>
              Mark all as read
            </button>
          )}
          <button type="button" onClick={list.reload} className={plainButton}>
            Refresh
          </button>
        </div>
      }
    >
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <SectionState loading={list.loading && !list.data} error={list.error} onRetry={list.reload} isEmpty={rows.length === 0} emptyText="No notifications yet.">
        <ul className="space-y-2 text-xs">
          {rows.slice(0, 50).map((n) => (
            <li key={n.id} className="flex items-start justify-between gap-3 rounded-xl border border-sc-border bg-sc-elevated p-3">
              <div>
                <p className={n.is_read ? "font-semibold text-sc-muted" : "font-bold"}>
                  {!n.is_read && <BellRing className="mr-1.5 inline h-3.5 w-3.5 text-sc-primary" />}
                  {n.title}
                </p>
                <p className="text-sc-muted">{n.body}</p>
                <p className="text-[11px] text-sc-muted">{formatWhen(n.created_at)}</p>
              </div>
              {!n.is_read && (
                <button type="button" disabled={busy} onClick={() => run(() => apiFetch(`/notifications/${n.id}/read`, { method: "PATCH" }))} className="shrink-0 text-[12px] font-semibold text-sc-primary">
                  Mark read
                </button>
              )}
            </li>
          ))}
        </ul>
      </SectionState>
    </Card>
  );
}

/** Runs one action at a time, shows its result, and keeps the buttons disabled meanwhile. */
export function useAction(reload) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const run = async (action, successText) => {
    setBusy(true);
    setMessage(null);
    try {
      const result = await action();
      if (successText) setMessage({ type: "success", text: successText });
      if (reload) await reload();
      return result ?? true;
    } catch (err) {
      setMessage({ type: "error", text: err.message || "Something went wrong. Please try again." });
      return null;
    } finally {
      setBusy(false);
    }
  };
  return { busy, message, setMessage, run };
}
