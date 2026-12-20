import React, { useState } from "react";
import { Copy, KeyRound, Search } from "lucide-react";
import { ConnectedServices } from "../components/ConnectedServices";
import { Card, DemoTag, Field, formatWhen, inputClass, plainButton, primaryButton, StatusPill, words } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { apiFetch } from "../services/api";

export const ROLE_NAMES = {
  patient: "Patients",
  doctor: "Doctors",
  hospital_admin: "Hospital administrators",
  hospital_staff: "Hospital staff",
  ambulance_driver: "Ambulance drivers",
  diagnostic_admin: "Diagnostic centres",
  pharmacy_admin: "Pharmacies",
  super_admin: "Super admins",
};
const headRow = "text-[12px] text-sc-muted [&_th]:font-medium";
const PAGE_SIZE = 25;

/** Super Admin: find accounts and suspend / reactivate them (with a reason that goes to the audit log). */
export function UserManagementPanel() {
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [pending, setPending] = useState(null); // { user, nextActive }
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [resetFor, setResetFor] = useState(null); // the account that gets a password reset link
  const [resetReason, setResetReason] = useState("");
  const [resetLink, setResetLink] = useState(null); // { name, url, expiresAt }
  const [copied, setCopied] = useState(false);

  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
  if (role) params.set("role", role);
  if (status) params.set("status", status);
  if (submittedQuery) params.set("q", submittedQuery);
  const users = useApiResource(`/admin/users?${params.toString()}`);

  const total = users.data?.total || 0;
  const rows = users.data?.users || [];

  const applyStatus = async (e) => {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    setMessage(null);
    try {
      await apiFetch(`/admin/users/${pending.user.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: pending.nextActive, reason: reason.trim() }),
      });
      setMessage({
        type: "success",
        text: `${pending.user.full_name || pending.user.id} ${pending.nextActive ? "reactivated" : "suspended"}. Recorded in the audit log.`,
      });
      setPending(null);
      setReason("");
      users.reload();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  // Forgot password without e-mail: a one-time link that the admin gives to this person only.
  const makeResetLink = async (e) => {
    e.preventDefault();
    if (!resetFor) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await apiFetch(`/admin/users/${resetFor.id}/password-reset-link`, {
        method: "POST",
        body: JSON.stringify({ reason: resetReason.trim() }),
      });
      setResetLink({ name: resetFor.full_name || resetFor.id, url: `${window.location.origin}/reset-password#token=${res.token}`, expiresAt: res.expires_at });
      setCopied(false);
      setResetFor(null);
      setResetReason("");
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(resetLink.url);
      setCopied(true);
    } catch {
      setCopied(false);
      setMessage({ type: "error", text: "The browser did not allow copying. Select the link and copy it by hand." });
    }
  };

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <Card title={`Accounts (${total})`}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
            setSubmittedQuery(query.trim());
          }}
          className="mb-4 flex flex-wrap items-end gap-3"
        >
          <div className="min-w-[220px] flex-1">
            <Field label="Name, e-mail or ID">
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} maxLength={100} className={inputClass} />
            </Field>
          </div>
          <Field label="Role">
            <select
              value={role}
              onChange={(e) => {
                setRole(e.target.value);
                setOffset(0);
              }}
              className={inputClass}
            >
              <option value="">Everyone</option>
              {Object.entries(ROLE_NAMES).map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                  {users.data?.role_counts?.[id] ? ` (${users.data.role_counts[id]})` : ""}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Status">
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setOffset(0);
              }}
              className={inputClass}
            >
              <option value="">Any</option>
              <option value="active">Active</option>
              <option value="inactive">Suspended</option>
              <option value="pending">Waiting for verification</option>
            </select>
          </Field>
          <button type="submit" className={`${primaryButton} inline-flex items-center gap-1.5 py-2.5`}>
            <Search className="h-3.5 w-3.5" /> Search
          </button>
        </form>

        {pending && (
          <form onSubmit={applyStatus} className="mb-4 space-y-3 rounded-2xl border border-amber-500/40 bg-amber-500/5 p-4 text-xs">
            <p className="font-semibold">
              {pending.nextActive ? "Reactivate" : "Suspend"} {pending.user.full_name}? {!pending.nextActive && "They are signed out at once. Nothing is deleted."}
            </p>
            <Field label="Reason (saved in the audit log)">
              <input autoFocus required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            </Field>
            <div className="flex gap-2">
              <button type="submit" disabled={busy} className={primaryButton}>
                {busy ? "Saving..." : pending.nextActive ? "Reactivate" : "Suspend"}
              </button>
              <button type="button" onClick={() => setPending(null)} className={plainButton}>
                Cancel
              </button>
            </div>
          </form>
        )}

        {resetFor && (
          <form onSubmit={makeResetLink} className="mb-4 space-y-3 rounded-2xl border border-amber-500/40 bg-amber-500/5 p-4 text-xs">
            <p className="font-semibold">Make a password reset link for {resetFor.full_name}?</p>
            <p className="text-sc-muted">
              Give the link only to this person yourself, for example in person or to their own phone. It works once, for 30 minutes. The password changes only when they use it, and the account is told about the link.
            </p>
            <Field label="Reason (saved in the audit log)">
              <input autoFocus required maxLength={300} value={resetReason} onChange={(e) => setResetReason(e.target.value)} className={inputClass} />
            </Field>
            <div className="flex gap-2">
              <button type="submit" disabled={busy} className={primaryButton}>
                {busy ? "Making..." : "Make link"}
              </button>
              <button type="button" onClick={() => setResetFor(null)} className={plainButton}>
                Cancel
              </button>
            </div>
          </form>
        )}

        {resetLink && (
          <div role="status" className="mb-4 space-y-3 rounded-2xl border border-emerald-500/40 bg-emerald-500/5 p-4 text-xs">
            <p className="font-semibold">Reset link for {resetLink.name}</p>
            <div className="flex flex-wrap gap-2">
              <input readOnly aria-label="Reset link" value={resetLink.url} onFocus={(e) => e.target.select()} className={`${inputClass} min-w-[240px] flex-1 font-mono`} />
              <button type="button" onClick={copyLink} className={`${primaryButton} inline-flex items-center gap-1.5`}>
                <Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <p className="text-sc-muted">
              Works once, until {formatWhen(resetLink.expiresAt)}. It is shown only now: SMARTCARE keeps no copy of it.
            </p>
            <button type="button" onClick={() => setResetLink(null)} className={plainButton}>
              Close
            </button>
          </div>
        )}

        <SectionState loading={users.loading && !users.data} error={users.error} onRetry={users.reload} isEmpty={rows.length === 0} emptyText="No accounts match.">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className={headRow}>
                <tr>
                  <th className="py-2 pr-3">Name</th>
                  <th className="py-2 pr-3">E-mail and mobile</th>
                  <th className="py-2 pr-3">Role</th>
                  <th className="py-2 pr-3">Verification</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {rows.map((u) => (
                  <tr key={u.id} className="border-t border-sc-border">
                    <td className="py-3 pr-3 text-sm font-semibold">{u.full_name}</td>
                    <td className="py-3 pr-3">
                      <span className="block break-all">{u.email || "No e-mail"}</span>
                      <span className="text-sc-muted">{u.phone_masked || ""}</span>
                    </td>
                    <td className="py-3 pr-3">{words(u.role)}</td>
                    <td className="py-3 pr-3">{u.is_demo ? <DemoTag show /> : <StatusPill status={u.verification_status} />}</td>
                    <td className="py-3 pr-3">
                      <StatusPill status={u.is_active ? "active" : "suspended"} />
                    </td>
                    <td className="space-x-2 whitespace-nowrap py-3 text-right">
                      {u.role !== "super_admin" && !u.is_demo && u.is_active && (
                        <button
                          type="button"
                          title="Make a one-time link to choose a new password"
                          onClick={() => {
                            setResetFor(u);
                            setResetReason("");
                            setResetLink(null);
                            setPending(null);
                          }}
                          className={`${plainButton} inline-flex items-center gap-1`}
                        >
                          <KeyRound className="h-3.5 w-3.5" /> Reset link
                        </button>
                      )}
                      {u.role !== "super_admin" && (
                        <button
                          type="button"
                          onClick={() => {
                            setPending({ user: u, nextActive: !u.is_active });
                            setResetFor(null);
                            setReason("");
                          }}
                          className={`${plainButton} ${u.is_active ? "text-sc-danger" : "text-sc-success"}`}
                        >
                          {u.is_active ? "Suspend" : "Reactivate"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center justify-between gap-3 text-xs text-sc-muted">
            <span>
              {offset + 1} to {Math.min(offset + PAGE_SIZE, total)} of {total}
            </span>
            <div className="flex gap-2">
              <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} className={plainButton}>
                Previous
              </button>
              <button type="button" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)} className={plainButton}>
                Next
              </button>
            </div>
          </div>
        </SectionState>
      </Card>
    </div>
  );
}

/** Super Admin: recent audit entries, filterable by action. */
export function AuditLogPanel() {
  const [action, setAction] = useState("");
  const [submitted, setSubmitted] = useState("");
  const logs = useApiResource(`/admin/audit-logs?limit=100${submitted ? `&action=${encodeURIComponent(submitted)}` : ""}`, {
    select: (r) => r.audit_logs || [],
  });

  return (
    <Card title="Audit log" action={<button type="button" onClick={logs.reload} className={plainButton}>Refresh</button>}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setSubmitted(action.trim().toUpperCase().replace(/ /g, "_"));
        }}
        className="mb-4 flex gap-2 text-xs"
      >
        <input
          type="search"
          aria-label="Only this action"
          value={action}
          onChange={(e) => setAction(e.target.value)}
          placeholder="Only one action, for example: user login"
          maxLength={60}
          className="min-w-0 flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 outline-none focus:border-sc-primary"
        />
        <button type="submit" className={primaryButton}>
          Filter
        </button>
      </form>
      <SectionState loading={logs.loading && !logs.data} error={logs.error} onRetry={logs.reload} isEmpty={(logs.data || []).length === 0} emptyText="No entries match.">
        <div className="max-h-[36rem] overflow-auto">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead className={headRow}>
              <tr>
                <th className="py-2 pr-3">When</th>
                <th className="py-2 pr-3">What</th>
                <th className="py-2 pr-3">Who</th>
                <th className="py-2">Record</th>
              </tr>
            </thead>
            <tbody>
              {(logs.data || []).map((l) => (
                <tr key={l.id} className="border-t border-sc-border align-top">
                  <td className="whitespace-nowrap py-2.5 pr-3 text-sc-muted">{formatWhen(l.timestamp)}</td>
                  <td className="py-2.5 pr-3 font-semibold">{words((l.action || "").toLowerCase())}</td>
                  <td className="py-2.5 pr-3">
                    {words(l.actor_role)}
                    <span className="block text-[11px] text-sc-muted">{l.actor_user_id}</span>
                  </td>
                  <td className="py-2.5 text-sc-muted">
                    {words(l.resource_type)}
                    <span className="block break-all text-[11px]">{l.resource_id}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionState>
    </Card>
  );
}

/** Super Admin: server health and which integrations are real, simulated or not configured. */
export function SystemStatusPanel() {
  const health = useApiResource("/health");

  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card title="Server">
        <SectionState loading={health.loading && !health.data} error={health.error} onRetry={health.reload}>
          <dl className="divide-y divide-sc-border text-xs">
            {[
              ["Status", health.data?.status],
              ["Database", health.data?.database_connected ? "connected" : "not connected"],
              ["Payments", health.data?.payment_mode],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 py-2.5">
                <dt className="text-sc-muted">{k}</dt>
                <dd className="text-right font-semibold">{v ? words(v) : "Not reported"}</dd>
              </div>
            ))}
          </dl>
        </SectionState>
      </Card>
      <ConnectedServices canCheck />
    </div>
  );
}

/** Super Admin: verify or refuse diagnostic centres and pharmacies before patients can see them. */
export function PartnerVerificationPanel() {
  const partners = useApiResource("/admin/partners");
  const [open, setOpen] = useState(null);
  const [evidence, setEvidence] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const rows = partners.data?.partners || [];

  const decide = async (p, decision) => {
    setBusy(true);
    setMessage(null);
    try {
      await apiFetch(`/admin/partners/${p.partner_type}/${p.id}/verify`, {
        method: "PATCH",
        body: JSON.stringify({ decision, evidence_reference: evidence.trim(), reviewer_notes: notes.trim() }),
      });
      setMessage({ type: "success", text: `${p.name}: ${decision === "verify" ? "verified and listed for patients" : "not verified, hidden from patients"}.` });
      setOpen(null);
      partners.reload();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <Card title="Diagnostic centres and pharmacies" action={partners.data && <span className="text-xs text-sc-muted">{partners.data.pending} waiting for review</span>}>
        <p className="mb-4 max-w-3xl text-xs text-sc-muted">
          Look up the registration or licence yourself and paste a link to the proof. Patients only see verified organisations and clearly marked demo ones. Demo organisations can never be verified.
        </p>
        <SectionState loading={partners.loading && !partners.data} error={partners.error} onRetry={partners.reload} isEmpty={rows.length === 0} emptyText="No organisations yet.">
          <ul className="space-y-3">
            {rows.map((p) => (
              <li key={p.id} className="rounded-2xl border border-sc-border bg-sc-elevated p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold">{p.name}</p>
                    <p className="text-sc-muted">{[p.partner_label, p.city, `registration ${p.registration_number || "not given"}`, p.admin_name && `run by ${p.admin_name}`].filter(Boolean).join(", ")}</p>
                    {p.verification_evidence_reference && <p className="break-all text-sc-muted">Proof: {p.verification_evidence_reference}</p>}
                    {p.reviewer_notes && <p className="text-sc-muted">Note: {p.reviewer_notes}</p>}
                  </div>
                  <div className="flex items-center gap-2">
                    {p.is_simulated ? <DemoTag show /> : <StatusPill status={p.verification_status || "unknown"} />}
                    {!p.is_simulated && (
                      <button
                        type="button"
                        onClick={() => {
                          setOpen(open === p.id ? null : p.id);
                          setEvidence("");
                          setNotes("");
                        }}
                        className={plainButton}
                      >
                        {open === p.id ? "Close" : "Review"}
                      </button>
                    )}
                  </div>
                </div>
                {open === p.id && (
                  <div className="mt-4 max-w-xl space-y-3 border-t border-sc-border pt-4">
                    <Field label="Link to the proof (https), needed to verify">
                      <input type="url" value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="https://" className={inputClass} />
                    </Field>
                    <Field label="Reason, needed if you do not verify (the organisation can read it)">
                      <input value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} className={inputClass} />
                    </Field>
                    <div className="flex flex-wrap gap-2">
                      <button type="button" disabled={busy || !evidence.trim()} onClick={() => decide(p, "verify")} className={primaryButton}>
                        Verify
                      </button>
                      <button type="button" disabled={busy || !notes.trim()} onClick={() => decide(p, "reject")} className={`${plainButton} text-sc-danger`}>
                        Do not verify
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </SectionState>
      </Card>
    </div>
  );
}
