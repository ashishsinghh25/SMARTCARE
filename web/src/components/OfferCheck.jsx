import React, { useState } from "react";
import { apiFetch } from "../services/api";
import { Card, Field, formatDay, formatWhen, inputClass, localDay, plainButton, primaryButton, StatusPill, useAction } from "./PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

const post = (path, body) => apiFetch(path, { method: "POST", body: JSON.stringify(body || {}) });
const EMPTY = { title: "", description: "", terms: "", valid_until: localDay(90) };
const STATE = { pending: ["pending", "Waiting for approval"], approved: ["approved", "Patients can take it"], rejected: ["rejected", "Not approved"], withdrawn: ["cancelled", "Withdrawn"] };

/** Providers mark a patient's offer code as used. canPropose: they may also suggest own offers. */
export function OfferCheck({ canPropose = false }) {
  const offers = useApiResource("/benefits/offers", { select: (r) => r.offers || [] });
  const [code, setCode] = useState("");
  const [form, setForm] = useState(null);
  const check = useAction(offers.reload);
  const own = useAction(offers.reload);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const rows = offers.data || [];

  const redeem = async (e) => {
    e.preventDefault();
    const res = await check.run(() => post("/benefits/redeem", { claim_code: code.trim() }));
    if (!res) return;
    setCode("");
    check.setMessage({ type: "success", text: `Valid: ${res.benefit_title}${res.patient_name ? ` for ${res.patient_name}` : ""}. The code is now marked as used.${res.terms ? ` Conditions: ${res.terms}` : ""}` });
  };
  const propose = async (e) => {
    e.preventDefault();
    if (await own.run(() => post("/benefits/offers", form), "Sent. Patients see the offer after a SMARTCARE administrator has approved it.")) setForm(null);
  };

  return (
    <div className="grid items-start gap-5 lg:grid-cols-5">
      <div className="lg:col-span-2">
        <Card title="Check an offer code">
          <form className="space-y-3" onSubmit={redeem}>
            <ActionMessage message={check.message} onClose={() => check.setMessage(null)} />
            <Field label="The patient finds the code under ABHA & benefits">
              <input required maxLength={40} value={code} onChange={(e) => setCode(e.target.value)} placeholder="SC-BEN-..." className={inputClass} />
            </Field>
            <p className="text-xs text-sc-muted">A code works only for your own offers and only once. Mark it as used when the patient is with you.</p>
            <button type="submit" disabled={check.busy || !code.trim()} className={primaryButton}>
              {check.busy ? "Checking..." : "Mark as used"}
            </button>
          </form>
        </Card>
      </div>
      <div className="lg:col-span-3">
        <Card
          title={`Your offers (${rows.length})`}
          action={
            canPropose &&
            !form && (
              <button type="button" onClick={() => setForm(EMPTY)} className={primaryButton}>
                New offer
              </button>
            )
          }
        >
          <div className="space-y-4">
            <ActionMessage message={own.message} onClose={() => own.setMessage(null)} />
            {form && (
              <form onSubmit={propose} className="space-y-3 rounded-2xl bg-sc-elevated p-4">
                <Field label="Title">
                  <input required maxLength={120} value={form.title} onChange={set("title")} className={`${inputClass} bg-sc-surface`} />
                </Field>
                <Field label="What the patient gets">
                  <textarea required rows={2} maxLength={400} value={form.description} onChange={set("description")} className={`${inputClass} bg-sc-surface`} />
                </Field>
                <Field label="Conditions, for example who can use it and when">
                  <textarea required rows={2} maxLength={400} value={form.terms} onChange={set("terms")} className={`${inputClass} bg-sc-surface`} />
                </Field>
                <Field label="Valid until">
                  <input type="date" required min={localDay()} max={localDay(365)} value={form.valid_until} onChange={set("valid_until")} className={`${inputClass} bg-sc-surface`} />
                </Field>
                <div className="flex gap-2">
                  <button type="submit" disabled={own.busy} className={primaryButton}>
                    Send for approval
                  </button>
                  <button type="button" onClick={() => setForm(null)} className={plainButton}>
                    Cancel
                  </button>
                </div>
              </form>
            )}
            <SectionState loading={offers.loading && !offers.data} error={offers.error} onRetry={offers.reload} isEmpty={rows.length === 0} emptyText="You have no offers yet.">
              <ul className="space-y-3 text-xs">
                {rows.map((o) => {
                  const [tone, label] = STATE[o.status] || [o.status];
                  const live = o.status === "approved" && !o.is_over;
                  return (
                    <li key={o.id} className="rounded-2xl bg-sc-elevated p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <p className="text-sm font-semibold">{o.title}</p>
                        <StatusPill status={o.is_over ? "pending" : tone} label={o.is_over ? "Ended" : label} />
                      </div>
                      <p className="mt-0.5 text-sc-muted">{o.description}</p>
                      <p className="mt-1">
                        Taken by {o.claimed} {o.claimed === 1 ? "patient" : "patients"}, used {o.used} {o.used === 1 ? "time" : "times"}
                        {o.valid_until ? `, until ${formatDay(o.valid_until)}` : ""}
                      </p>
                      {o.uses.length > 0 && (
                        <details className="mt-1 text-sc-muted">
                          <summary className="cursor-pointer font-semibold">Used codes</summary>
                          <ul className="mt-1 space-y-0.5">
                            {o.uses.map((u) => (
                              <li key={`${u.code}${u.used_at}`}>
                                {u.code}, {formatWhen(u.used_at)}
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                      {canPropose && (live || o.status === "pending") && (
                        <button
                          type="button"
                          disabled={own.busy}
                          onClick={() => window.confirm(`Withdraw "${o.title}"? Codes that patients already have stay valid.`) && own.run(() => post(`/benefits/offers/${o.id}/withdraw`), "Withdrawn. No new patient can take it.")}
                          className={`mt-3 ${plainButton} text-sc-danger`}
                        >
                          Withdraw
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </SectionState>
          </div>
        </Card>
      </div>
    </div>
  );
}
