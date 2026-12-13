import React, { useRef, useState } from "react";
import { Download, FileHeart, ListChecks, Share2, Trash2 } from "lucide-react";
import { Card, Field, formatWhen, inputClass, localDay, plainButton, primaryButton, StatusPill, useAction, words } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { apiDownload, apiFetch } from "../../services/api";

const RECORD_TYPES = [
  ["lab_report", "Lab report"],
  ["prescription", "Prescription"],
  ["scan", "Scan or X-ray"],
  ["discharge_summary", "Discharge summary"],
  ["vaccination", "Vaccination"],
  ["insurance", "Insurance"],
  ["other", "Other"],
];
const typeLabel = (id) => RECORD_TYPES.find(([key]) => key === id)?.[1] || words(id);
const DURATIONS = [
  [7, "1 week"],
  [30, "1 month"],
  [90, "3 months"],
  [365, "1 year"],
  ["", "Until I stop it"],
];
const newest = (r) => `${r.record_date || ""} ${r.created_at || ""}`;
const dayOf = (iso) => formatWhen(iso).split(",")[0];

/** Choose a doctor and how long. Nothing is shared before the button is pressed. */
function ShareForm({ record, busy, onShare, onCancel }) {
  const recipients = useApiResource("/records/recipients", { select: (r) => r.recipients || [] });
  const [form, setForm] = useState({ to: "", days: 30, purpose: "" });
  const people = recipients.data || [];
  const option = (d) => (
    <option key={d.user_id} value={d.user_id}>
      {[d.name, d.speciality, d.hospital_name].filter(Boolean).join(", ")}
      {d.is_simulated ? " (simulated)" : ""}
    </option>
  );
  const mine = people.filter((d) => d.my_doctor);
  const others = people.filter((d) => !d.my_doctor);
  return (
    <div className="mt-3 w-full rounded-2xl bg-sc-elevated p-4">
      <SectionState loading={recipients.loading} error={recipients.error} onRetry={recipients.reload} isEmpty={people.length === 0} emptyText="There is no doctor on SMARTCARE you can share with yet. You can download the file and show it at your visit.">
        <form
          className="grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            onShare({ grantee_user_id: form.to, days: form.days ? Number(form.days) : null, purpose: form.purpose.trim() || "Medical consultation" });
          }}
        >
          <Field label="Doctor">
            <select required value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} className={`${inputClass} bg-sc-surface`}>
              <option value="">Choose a doctor</option>
              {mine.length > 0 && <optgroup label="Doctors you have booked">{mine.map(option)}</optgroup>}
              {others.length > 0 && <optgroup label="Other doctors">{others.map(option)}</optgroup>}
            </select>
          </Field>
          <Field label="For how long">
            <select value={form.days} onChange={(e) => setForm({ ...form, days: e.target.value })} className={`${inputClass} bg-sc-surface`}>
              {DURATIONS.map(([value, label]) => (
                <option key={label} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <div className="sm:col-span-2">
            <Field label="Reason (optional, the doctor sees it)">
              <input value={form.purpose} maxLength={200} onChange={(e) => setForm({ ...form, purpose: e.target.value })} placeholder="Example: for my visit on Monday" className={`${inputClass} bg-sc-surface`} />
            </Field>
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <button type="submit" disabled={busy || !form.to} className={primaryButton}>
              Share this record
            </button>
            <button type="button" onClick={onCancel} className={plainButton}>
              Cancel
            </button>
          </div>
          <p className="text-xs text-sc-muted sm:col-span-2">The doctor can open only "{record.title}". You get a message each time it is opened, and you can stop sharing at any time. A copy that was already downloaded cannot be taken back.</p>
        </form>
      </SectionState>
    </div>
  );
}

function Consents({ consents, titleCount, action }) {
  const rows = consents.data || [];
  const active = rows.filter((c) => c.status === "active");
  const ended = rows.filter((c) => c.status !== "active");
  return (
    <Card title={`Who can open my records (${active.length})`}>
      {action.message && (
        <div className="mb-4">
          <ActionMessage message={action.message} onClose={() => action.setMessage(null)} />
        </div>
      )}
      <SectionState loading={consents.loading && !consents.data} error={consents.error} onRetry={consents.reload} isEmpty={rows.length === 0} emptyText={titleCount ? "Only you. Press Share next to a record to show it to a doctor." : "Only you."}>
        {active.length === 0 && <p className="text-xs text-sc-muted">Only you, at the moment.</p>}
        <ul className="divide-y divide-sc-border text-xs">
          {active.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
              <span className="min-w-0">
                <span className="block text-sm font-semibold">{c.grantee_name}</span>
                <span className="text-sc-muted">
                  {c.record_title}, {c.expires_at ? `until ${dayOf(c.expires_at)}` : "no end date"}
                </span>
              </span>
              <button type="button" disabled={action.busy} onClick={() => action.run(() => apiFetch(`/records/consents/${c.id}/revoke`, { method: "PATCH" }), `${c.grantee_name} can no longer open "${c.record_title}".`)} className={`shrink-0 ${plainButton}`}>
                Stop sharing
              </button>
            </li>
          ))}
        </ul>
        {ended.length > 0 && (
          <details className="mt-4 text-xs text-sc-muted">
            <summary className="cursor-pointer font-semibold">Ended ({ended.length})</summary>
            <ul className="mt-2 space-y-1.5">
              {ended.slice(0, 30).map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-3">
                  <span className="min-w-0 truncate">
                    {c.grantee_name}, {c.record_title}
                  </span>
                  <StatusPill status="ended" label={c.status === "expired" ? "Time is over" : "Stopped"} />
                </li>
              ))}
            </ul>
          </details>
        )}
      </SectionState>
    </Card>
  );
}

function AccessHistory({ log }) {
  const [all, setAll] = useState(false);
  const rows = log.data || [];
  return (
    <Card title="Access history">
      <SectionState loading={log.loading && !log.data} error={log.error} onRetry={log.reload} isEmpty={rows.length === 0} emptyText="Nothing has happened yet.">
        <ul className="space-y-3 text-xs">
          {rows.slice(0, all ? 100 : 6).map((e, i) => (
            <li key={`${e.at}-${i}`}>
              <p>
                <strong>{e.by}</strong> {e.action} {e.record_title}
              </p>
              <p className="text-[11px] text-sc-muted">{formatWhen(e.at)}</p>
            </li>
          ))}
        </ul>
        {rows.length > 6 && (
          <button type="button" onClick={() => setAll(!all)} className="mt-3 text-xs font-semibold text-sc-primary hover:underline">
            {all ? "Show less" : `Show all ${rows.length}`}
          </button>
        )}
      </SectionState>
    </Card>
  );
}

/** The encrypted record vault: add, open, share with a doctor, see who opened it, delete. */
export function HealthRecords({ records, loaded, reload, go }) {
  const consents = useApiResource("/records/consents", { select: (r) => r.consents || [] });
  const log = useApiResource("/records/access-log", { select: (r) => r.entries || [] });
  const refresh = () => Promise.all([reload(), consents.reload(), log.reload()]);
  const [file, setFile] = useState(null);
  const [form, setForm] = useState({ title: "", category: "lab_report", provider_name: "", record_date: localDay() });
  const [filter, setFilter] = useState("");
  const [sharing, setSharing] = useState(null);
  const input = useRef(null);
  const add = useAction(refresh);
  const list = useAction(refresh);
  const stop = useAction(refresh);
  const types = [...new Set(records.map((r) => r.category))];
  const rows = records.filter((r) => !filter || r.category === filter).sort((a, b) => newest(b).localeCompare(newest(a)));

  const upload = async (e) => {
    e.preventDefault();
    const body = new FormData();
    body.append("file", file);
    Object.entries({ ...form, title: form.title.trim() || file.name }).forEach(([k, v]) => body.append(k, v));
    const ok = await add.run(() => apiFetch("/records/upload", { method: "POST", body, timeoutMs: 90000 }), "Saved. The file is stored encrypted.");
    if (ok) {
      setFile(null);
      setForm({ ...form, title: "", provider_name: "" });
      if (input.current) input.current.value = "";
    }
  };
  const share = async (record, terms) => {
    const ok = await list.run(() => apiFetch(`/records/${record.id}/share`, { method: "POST", body: JSON.stringify(terms) }), `"${record.title}" is shared. You can stop it below at any time.`);
    if (ok) setSharing(null);
  };
  const remove = (record) => {
    if (window.confirm(`Delete "${record.title}"? The file is removed for good, also for doctors you shared it with.`)) {
      list.run(() => apiFetch(`/records/${record.id}`, { method: "DELETE" }), "The record and its file were deleted.");
    }
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-3">
      <div className="space-y-5 xl:col-span-2">
        <Card title={`My records (${records.length})`}>
          {list.message && (
            <div className="mb-4">
              <ActionMessage message={list.message} onClose={() => list.setMessage(null)} />
            </div>
          )}
          {types.length > 1 && (
            <div role="group" aria-label="Type" className="mb-4 flex flex-wrap gap-2 text-xs font-semibold">
              {["", ...types].map((id) => (
                <button key={id || "all"} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)} className={`rounded-full px-3.5 py-1.5 ${filter === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-muted hover:text-sc-text"}`}>
                  {id ? typeLabel(id) : "All"}
                </button>
              ))}
            </div>
          )}
          <SectionState loading={!loaded && records.length === 0} isEmpty={rows.length === 0} emptyText="No records yet. Add a lab report, scan or discharge summary.">
            <ul className="divide-y divide-sc-border text-xs">
              {rows.map((r) => (
                <li key={r.id} className="py-3.5 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center gap-x-3.5 gap-y-3">
                    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sc-success/10 text-sc-success">
                      <FileHeart className="h-5 w-5" />
                    </span>
                    <div className="min-w-0 flex-1 basis-40">
                      <p className="truncate text-sm font-semibold">{r.title}</p>
                      <p className="truncate text-sc-muted">{[typeLabel(r.category), r.provider_name, r.record_date].filter(Boolean).join(", ")}</p>
                    </div>
                    <div className="flex w-full items-center gap-2 sm:w-auto">
                      {r.category === "lab_report" && (
                        <button type="button" onClick={() => go("ai", r.id)} className={`inline-flex items-center gap-1.5 whitespace-nowrap ${plainButton}`}>
                          <ListChecks className="hidden h-4 w-4 sm:block" /> Check values
                        </button>
                      )}
                      <button type="button" aria-expanded={sharing === r.id} onClick={() => setSharing(sharing === r.id ? null : r.id)} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
                        <Share2 className="h-4 w-4" /> Share
                      </button>
                      <button type="button" disabled={list.busy} aria-label={`Download ${r.title}`} title="Download" onClick={() => list.run(() => apiDownload(`/records/${r.id}/download`, r.file_name || "record"))} className={plainButton}>
                        <Download className="h-4 w-4" />
                      </button>
                      <button type="button" disabled={list.busy} aria-label={`Delete ${r.title}`} title="Delete" onClick={() => remove(r)} className={`${plainButton} text-sc-muted hover:text-sc-danger`}>
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                  {sharing === r.id && <ShareForm record={r} busy={list.busy} onShare={(terms) => share(r, terms)} onCancel={() => setSharing(null)} />}
                </li>
              ))}
            </ul>
          </SectionState>
        </Card>
        <Consents consents={consents} titleCount={records.length} action={stop} />
      </div>
      <div className="space-y-5">
        <Card title="Add a record">
          <form onSubmit={upload} className="space-y-3">
            <ActionMessage message={add.message} onClose={() => add.setMessage(null)} />
            <Field label="File (PDF, photo or text)">
              <input ref={input} type="file" required accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)} className="mt-1 block w-full rounded-xl border border-dashed border-sc-border bg-sc-elevated p-3 text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-sc-primary file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white" />
            </Field>
            <Field label="Type">
              <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className={inputClass}>
                {RECORD_TYPES.map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Name (optional)">
              <input value={form.title} maxLength={200} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Example: Blood test, March" className={inputClass} />
            </Field>
            <Field label="Hospital or lab (optional)">
              <input value={form.provider_name} maxLength={200} onChange={(e) => setForm({ ...form, provider_name: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Date of the record">
              <input type="date" max={localDay()} value={form.record_date} onChange={(e) => setForm({ ...form, record_date: e.target.value })} className={inputClass} />
            </Field>
            <button type="submit" disabled={add.busy || !file} className={`w-full ${primaryButton}`}>
              {add.busy ? "Saving..." : "Save record"}
            </button>
            <p className="text-xs text-sc-muted">Files are encrypted. Others can open one only after you share it, or when you attach it to a pharmacy order.</p>
          </form>
        </Card>
        <AccessHistory log={log} />
      </div>
    </div>
  );
}
