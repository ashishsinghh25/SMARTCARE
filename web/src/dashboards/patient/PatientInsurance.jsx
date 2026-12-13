import React, { useState } from "react";
import { FileText, Phone } from "lucide-react";
import { Card, Field, formatDay, inputClass, plainButton, primaryButton, rupees, StatusPill, useAction, words } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { apiDownload, apiFetch } from "../../services/api";
import { Dialog } from "./PatientDoctors";

const POLICY_TYPES = [
  ["individual", "For one person"],
  ["family", "For the family"],
  ["employer", "From the employer"],
  ["government_scheme", "Government scheme"],
  ["other", "Other"],
];
const CLAIM_STATUS = [
  ["preparing", "Preparing"],
  ["submitted", "Sent"],
  ["more_papers_needed", "More papers needed"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
  ["paid", "Paid"],
];
const CLAIM_LABEL = Object.fromEntries(CLAIM_STATUS);
const EMPTY_POLICY = { insurer_name: "", plan_name: "", policy_type: "individual", policy_number: "", sum_insured_inr: "", start_date: "", expiry_date: "", people_covered: "", coverage_notes: "", helpline_phone: "", record_ids: [] };
const EMPTY_CLAIM = { policy_id: "", claim_type: "cashless", status: "preparing", hospital_name: "", claim_number: "", amount_claimed_inr: "", amount_approved_inr: "", submitted_on: "", notes: "" };

/** Only the fields of the form, with "" instead of null. */
const pick = (empty, values) => Object.fromEntries(Object.keys(empty).map((key) => [key, values[key] ?? empty[key]]));

function endText(policy) {
  if (policy.status === "no_end_date") return ["pending", "No end date entered"];
  if (policy.status === "ended") return ["rejected", `Ended on ${formatDay(policy.expiry_date)}`];
  if (policy.status === "ending_soon") return ["pending", policy.days_left === 0 ? "Ends today" : `Ends in ${policy.days_left} ${policy.days_left === 1 ? "day" : "days"}`];
  return ["active", `Until ${formatDay(policy.expiry_date)}`];
}

/** A dialog with a form. fields: [key, label, input props or options list]. */
function EntryDialog({ title, empty, entry, path, fields, onClose, onSaved, children }) {
  const [form, setForm] = useState(() => pick(empty, entry));
  const { busy, message, setMessage, run } = useAction();
  const save = async (e) => {
    e.preventDefault();
    if (await run(() => apiFetch(entry.id ? `${path}/${entry.id}` : path, { method: entry.id ? "PUT" : "POST", body: JSON.stringify(form) }))) onSaved();
  };
  return (
    <Dialog title={title} onClose={onClose}>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <ActionMessage message={message} onClose={() => setMessage(null)} />
        </div>
        {fields.map(([key, label, kind, wide]) => {
          const props = { value: form[key], onChange: (e) => setForm({ ...form, [key]: e.target.value }), className: inputClass };
          return (
            <div key={key} className={wide ? "sm:col-span-2" : ""}>
              <Field label={label}>
                {Array.isArray(kind) ? (
                  <select {...props}>
                    {kind.map(([id, text]) => (
                      <option key={id} value={id}>
                        {text}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input {...kind} {...props} />
                )}
              </Field>
            </div>
          );
        })}
        {children?.(form, setForm)}
        <div className="flex gap-2 sm:col-span-2">
          <button type="submit" disabled={busy} className={primaryButton}>
            {busy ? "Saving..." : "Save"}
          </button>
          <button type="button" onClick={onClose} className={plainButton}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}

const money = { type: "number", min: 0, max: 1000000000, step: "any" };
const POLICY_FIELDS = [
  ["insurer_name", "Insurance company or scheme", { required: true, maxLength: 120 }],
  ["plan_name", "Plan", { maxLength: 120 }],
  ["policy_type", "Kind", POLICY_TYPES],
  ["policy_number", "Policy number", { maxLength: 60, autoComplete: "off" }],
  ["sum_insured_inr", "Sum insured in rupees", money],
  ["helpline_phone", "Helpline of the insurer", { type: "tel", maxLength: 20 }],
  ["start_date", "Start", { type: "date" }],
  ["expiry_date", "End (we remind you before)", { type: "date" }],
  ["people_covered", "People covered", { maxLength: 300 }, true],
  ["coverage_notes", "Cover and limits, as written in your policy", { maxLength: 1000 }, true],
];

function Policy({ policy, onEdit, onClaim, run, busy }) {
  const [status, label] = endText(policy);
  const details = [
    ["Policy number", policy.policy_number],
    ["Sum insured", policy.sum_insured_inr != null && rupees(policy.sum_insured_inr)],
    ["People covered", policy.people_covered],
    ["Cover and limits", policy.coverage_notes],
  ].filter(([, value]) => value);
  return (
    <li className="space-y-3 rounded-2xl bg-sc-elevated p-4 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-sm font-bold">{policy.insurer_name}</p>
          <p className="text-sc-muted">{[policy.plan_name, POLICY_TYPES.find(([id]) => id === policy.policy_type)?.[1]].filter(Boolean).join(", ")}</p>
        </div>
        <StatusPill status={status} label={label} />
      </div>
      {details.length > 0 && (
        <dl className="grid gap-2 sm:grid-cols-2">
          {details.map(([term, value]) => (
            <div key={term}>
              <dt className="text-sc-muted">{term}</dt>
              <dd className="break-words font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {policy.documents.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {policy.documents.map((d) => (
            <li key={d.id}>
              <button type="button" disabled={busy} onClick={() => run(() => apiDownload(`/records/${d.id}/download`, d.title || "document"))} className={`inline-flex items-center gap-1.5 bg-sc-surface ${plainButton}`}>
                <FileText className="h-4 w-4" /> {d.title || "Document"}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onClaim} className={primaryButton}>
          Note a claim
        </button>
        <button type="button" onClick={onEdit} className={plainButton}>
          Change
        </button>
        {policy.helpline_phone && (
          <a href={`tel:${policy.helpline_phone}`} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
            <Phone className="h-4 w-4" /> Call {policy.helpline_phone}
          </a>
        )}
        <button type="button" disabled={busy} onClick={() => window.confirm(`Delete the policy of ${policy.insurer_name} from your list?`) && run(() => apiFetch(`/insurance/policies/${policy.id}`, { method: "DELETE" }), "Deleted.")} className={`${plainButton} text-sc-danger`}>
          Delete
        </button>
      </div>
    </li>
  );
}

export function PatientInsurance({ records, go }) {
  const list = useApiResource("/insurance");
  const { busy, message, setMessage, run } = useAction(list.reload);
  const [open, setOpen] = useState(null); // {kind: "policy" | "claim", entry}
  const policies = list.data?.policies || [];
  const claims = list.data?.claims || [];
  const saved = () => {
    setOpen(null);
    setMessage({ type: "success", text: "Saved." });
    list.reload();
  };
  const insurer = (id) => policies.find((p) => p.id === id)?.insurer_name || "Deleted policy";

  return (
    <SectionState loading={list.loading && !list.data} error={list.error} onRetry={list.reload}>
      <div className="space-y-5">
        <p className="rounded-2xl border border-sc-border bg-sc-surface px-4 py-3 text-xs text-sc-muted">
          <strong className="text-sc-text">Entered by you, not verified.</strong> {list.data?.notice}
        </p>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <Card
          title={`My policies (${policies.length})`}
          action={
            <button type="button" onClick={() => setOpen({ kind: "policy", entry: EMPTY_POLICY })} className={primaryButton}>
              Add a policy
            </button>
          }
        >
          {policies.length === 0 ? (
            <p className="text-xs text-sc-muted">Keep the number, the end date and the helpline of your health insurance here, so you find them in a hurry.</p>
          ) : (
            <ul className="grid items-start gap-3 lg:grid-cols-2">
              {policies.map((p) => (
                <Policy
                  key={p.id}
                  policy={p}
                  busy={busy}
                  run={run}
                  onEdit={() => setOpen({ kind: "policy", entry: { ...p, record_ids: p.documents.map((d) => d.id) } })}
                  onClaim={() => setOpen({ kind: "claim", entry: { ...EMPTY_CLAIM, policy_id: p.id } })}
                />
              ))}
            </ul>
          )}
        </Card>

        <div className="grid items-start gap-5 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <Card title={`My claims (${claims.length})`}>
              <ul className="space-y-3 text-xs">
                {claims.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-start justify-between gap-3 rounded-2xl bg-sc-elevated p-4">
                    <div className="min-w-[12rem] flex-1">
                      <p className="text-sm font-bold">{c.hospital_name}</p>
                      <p className="text-sc-muted">
                        {[insurer(c.policy_id), words(c.claim_type), c.claim_number && `number ${c.claim_number}`, c.submitted_on && `sent ${formatDay(c.submitted_on)}`].filter(Boolean).join(", ")}
                      </p>
                      {(c.amount_claimed_inr != null || c.amount_approved_inr != null) && (
                        <p className="mt-1">{[c.amount_claimed_inr != null && `Claimed ${rupees(c.amount_claimed_inr)}`, c.amount_approved_inr != null && `approved ${rupees(c.amount_approved_inr)}`].filter(Boolean).join(", ")}</p>
                      )}
                      {c.notes && <p className="mt-1">{c.notes}</p>}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill status={c.status === "paid" ? "completed" : c.status} label={CLAIM_LABEL[c.status]} />
                      <button type="button" onClick={() => setOpen({ kind: "claim", entry: c })} className={plainButton}>
                        Change
                      </button>
                      <button type="button" disabled={busy} onClick={() => window.confirm("Delete this claim from your list?") && run(() => apiFetch(`/insurance/claims/${c.id}`, { method: "DELETE" }), "Deleted.")} className={`${plainButton} text-sc-danger`}>
                        Delete
                      </button>
                    </div>
                  </li>
                ))}
                {claims.length === 0 && <li className="text-sc-muted">A claim is the request to your insurer to pay for a treatment. SMARTCARE does not send claims; write down here how far yours is.</li>}
              </ul>
            </Card>
          </div>
          <Card title="Papers insurers often ask for">
            <ul className="list-disc space-y-1.5 pl-4 text-xs">
              {(list.data?.claim_papers || []).map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-sc-muted">For a planned treatment ask the insurer before you go to the hospital.</p>
          </Card>
        </div>
      </div>

      {open?.kind === "policy" && (
        <EntryDialog title={open.entry.id ? "Change policy" : "Add a policy"} empty={EMPTY_POLICY} entry={open.entry} path="/insurance/policies" fields={POLICY_FIELDS} onClose={() => setOpen(null)} onSaved={saved}>
          {(form, setForm) => (
            <fieldset className="text-xs sm:col-span-2">
              <legend className="font-semibold text-sc-muted">Documents from your health records (at most 10)</legend>
              {records.length === 0 ? (
                <button type="button" onClick={() => go("vault")} className="mt-1 font-semibold text-sc-primary hover:underline">
                  Upload the policy under Health Records first
                </button>
              ) : (
                <div className="mt-1.5 max-h-36 space-y-1.5 overflow-y-auto">
                  {records.map((r) => (
                    <label key={r.id} className="flex items-center gap-2.5">
                      <input
                        type="checkbox"
                        checked={form.record_ids.includes(r.id)}
                        disabled={!form.record_ids.includes(r.id) && form.record_ids.length >= 10}
                        onChange={(e) => setForm({ ...form, record_ids: e.target.checked ? [...form.record_ids, r.id] : form.record_ids.filter((id) => id !== r.id) })}
                        className="h-4 w-4"
                      />
                      {r.title}
                    </label>
                  ))}
                </div>
              )}
            </fieldset>
          )}
        </EntryDialog>
      )}
      {open?.kind === "claim" && (
        <EntryDialog
          title={open.entry.id ? "Change claim" : "Note a claim"}
          empty={EMPTY_CLAIM}
          entry={open.entry}
          path="/insurance/claims"
          fields={[
            ...(open.entry.id ? [] : [["policy_id", "Policy", policies.map((p) => [p.id, [p.insurer_name, p.plan_name].filter(Boolean).join(", ")]), true]]),
            ["hospital_name", "Hospital", { required: true, maxLength: 160 }, true],
            ["claim_type", "Kind of claim", [["cashless", "Cashless: the insurer pays the hospital"], ["reimbursement", "Reimbursement: you paid first"]]],
            ["status", "Status", CLAIM_STATUS],
            ["claim_number", "Claim number", { maxLength: 60 }],
            ["submitted_on", "Sent on", { type: "date" }],
            ["amount_claimed_inr", "Amount claimed in rupees", money],
            ["amount_approved_inr", "Amount approved in rupees", money],
            ["notes", "Notes", { maxLength: 500 }, true],
          ]}
          onClose={() => setOpen(null)}
          onSaved={saved}
        />
      )}
    </SectionState>
  );
}
