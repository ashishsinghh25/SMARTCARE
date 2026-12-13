import React, { useState } from "react";
import { Pill, Plus, Trash2, Users, X } from "lucide-react";
import { BLOOD_GROUPS, Card, Field, formatDay, formatWhen, inputClass, localDay, plainButton, primaryButton, StatusPill, useAction, words } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { apiFetch } from "../../services/api";

const PART_TONE = { LIVE: "text-sc-success", DEMO: "text-sc-warning", NOT_CONFIGURED: "text-sc-muted", ERROR: "text-sc-danger" };

/** Practice version of linking a health ID. The server says for each part whether it is real. */
function AbhaCard({ records, onChanged }) {
  const abha = useApiResource("/abha/status");
  const [address, setAddress] = useState("");
  const [txn, setTxn] = useState(null);
  const [otp, setOtp] = useState("");
  const { busy, message, setMessage, run } = useAction(async () => {
    await abha.reload();
    onChanged();
  });
  const post = (path, body, method = "POST") => apiFetch(path, { method, body: JSON.stringify(body || {}) });
  const connection = abha.data?.abha_connection;
  const chosen = connection?.linked_record_ids || [];

  return (
    <Card title="ABHA health ID" action={<span className="text-xs font-semibold text-sc-warning">Practice version</span>}>
      <SectionState loading={abha.loading && !abha.data} error={abha.error} onRetry={abha.reload}>
        <div className="space-y-4 text-xs">
          <p className="text-sc-muted">{abha.data?.notice}</p>
          <ActionMessage message={message} onClose={() => setMessage(null)} />
          {connection ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-4">
                <span>
                  <span className="block text-sm font-bold">{connection.abha_id}</span>
                  <span className="text-sc-muted">Linked in SMARTCARE on {formatWhen(connection.linked_at)}</span>
                </span>
                <button type="button" disabled={busy} onClick={() => window.confirm("Unlink this ABHA address? Your consent and the chosen records end too.") && run(() => post("/abha/revoke"), "Unlinked. Your consent has ended.")} className={`${plainButton} text-sc-danger`}>
                  Unlink
                </button>
              </div>
              <fieldset disabled={busy}>
                <legend className="text-sm font-semibold">Records for my health ID</legend>
                <p className="mb-2 mt-0.5 text-sc-muted">Practice only: your choice is kept here and nothing is sent to anyone.</p>
                <div className="max-h-44 space-y-2 overflow-y-auto">
                  {records.map((r) => (
                    <label key={r.id} className="flex items-center gap-2.5">
                      <input type="checkbox" checked={chosen.includes(r.id)} onChange={(e) => run(() => post("/abha/records", { record_ids: e.target.checked ? [...chosen, r.id] : chosen.filter((id) => id !== r.id) }, "PUT"))} className="h-4 w-4" />
                      {r.title}
                    </label>
                  ))}
                  {records.length === 0 && <p className="text-sc-muted">You have no health records yet.</p>}
                </div>
              </fieldset>
            </>
          ) : (
            <>
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  run(async () => {
                    const res = await post("/abha/link", { action: "initiate", abha_id: address.trim() });
                    setTxn(res);
                    setOtp(res.dev_otp_preview || "");
                  });
                }}
              >
                <input required value={address} onChange={(e) => setAddress(e.target.value)} aria-label="ABHA address" placeholder="name@abdm" maxLength={100} className={`${inputClass} mt-0 text-sm`} />
                <button type="submit" disabled={busy} className={`shrink-0 ${primaryButton}`}>
                  Get code
                </button>
              </form>
              {abha.data?.unverified_abha_id && !address && (
                <button type="button" onClick={() => setAddress(abha.data.unverified_abha_id)} className="font-semibold text-sc-primary hover:underline">
                  Use {abha.data.unverified_abha_id}, which you typed when you registered
                </button>
              )}
              {txn && (
                <form
                  className="space-y-2 rounded-2xl bg-sc-elevated p-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    run(async () => {
                      await post("/abha/link", { action: "confirm", txn_id: txn.txn_id, otp_code: otp });
                      setTxn(null);
                      setAddress("");
                    }, "ABHA address linked (practice version).");
                  }}
                >
                  <p className="text-sc-muted">{txn.message}</p>
                  <div className="flex gap-2">
                    <input required value={otp} onChange={(e) => setOtp(e.target.value)} aria-label="One-time code" inputMode="numeric" className={`${inputClass} mt-0 bg-sc-surface text-sm`} />
                    <button type="submit" disabled={busy} className={`shrink-0 ${primaryButton}`}>
                      I agree, link it
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
          <ul className="space-y-2 border-t border-sc-border pt-4">
            {(abha.data?.parts || []).map((p) => (
              <li key={p.part} className="flex items-start justify-between gap-3">
                <span>
                  <span className="block font-semibold">{p.part}</span>
                  <span className="text-sc-muted">{p.details}</span>
                </span>
                <span className={`shrink-0 font-bold ${PART_TONE[p.status] || ""}`}>{p.status}</span>
              </li>
            ))}
          </ul>
        </div>
      </SectionState>
    </Card>
  );
}

const OFFER_STATE = { ready: ["ready", "Ready to use"], used: ["completed", "Used"], expired: ["pending", "Ended"] };

export function Benefits({ benefits, wallet, records, reload }) {
  const claim = useAction(reload);
  return (
    <div className="grid items-start gap-5 xl:grid-cols-5">
      <div className="space-y-5 xl:col-span-2">
        <AbhaCard records={records} onChanged={reload} />
        <Card title={`My offers (${wallet.filter((w) => w.state === "ready").length} ready to use)`}>
          {wallet.length === 0 && <p className="text-xs text-sc-muted">Offers you take are kept here with their code.</p>}
          <ul className="space-y-2.5 text-xs">
            {wallet.map((w) => (
              <li key={w.id} className="rounded-2xl bg-sc-elevated p-4">
                <div className="flex items-start justify-between gap-3">
                  <span>
                    <span className="block text-sm font-semibold">{w.benefit_title}</span>
                    <span className="text-sc-muted">{w.provider_name}</span>
                  </span>
                  <StatusPill status={(OFFER_STATE[w.state] || [w.status])[0]} label={OFFER_STATE[w.state]?.[1]} />
                </div>
                {w.state === "ready" && <p className="mt-2 font-mono text-base font-bold text-sc-primary">{w.claim_code}</p>}
                <p className="mt-1 text-sc-muted">{w.state === "used" ? `Used on ${formatWhen(w.redeemed_at)}` : [w.valid_until && `Until ${formatDay(w.valid_until)}`, w.state === "ready" && "show the code at the counter"].filter(Boolean).join(", ")}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <div className="xl:col-span-3">
        <Card title="Offers you can take">
          <p className="mb-4 text-xs text-sc-muted">The provider decides whether you can use an offer. SMARTCARE does not guarantee a discount or any government benefit.</p>
          <ActionMessage message={claim.message} onClose={() => claim.setMessage(null)} />
          <ul className="mt-1 divide-y divide-sc-border">
            {benefits.map((b) => (
              <li key={b.id} className="flex flex-wrap items-center justify-between gap-4 py-4 text-xs first:pt-0 last:pb-0">
                <div className="min-w-[14rem] flex-1">
                  <p className="text-sm font-bold">{b.title}</p>
                  <p className="mt-0.5 text-sc-muted">{b.description}</p>
                  {b.terms && <p className="mt-0.5 text-sc-muted">Conditions: {b.terms}</p>}
                  <p className="mt-1 text-sc-muted">
                    {b.provider_name}
                    {b.valid_until ? `, until ${formatDay(b.valid_until)}` : ""}, <span className="text-sc-warning">{words(String(b.offer_label || "").toLowerCase())}</span>
                  </p>
                </div>
                <button type="button" disabled={!b.eligible || b.already_claimed || claim.busy} onClick={() => claim.run(() => apiFetch("/benefits/claim", { method: "POST", body: JSON.stringify({ benefit_id: b.id }) }), "Added to your offers.")} className={primaryButton}>
                  {b.already_claimed ? "In your offers" : b.eligible ? "Take the offer" : "Link ABHA first"}
                </button>
              </li>
            ))}
            {benefits.length === 0 && <li className="text-xs text-sc-muted">No offers right now.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}

const loggedToday = (r, status) => (r.taken_log || []).filter((l) => l.status === status && new Date(l.logged_at).toDateString() === new Date().toDateString()).length;
const times = (n) => (n === 1 ? "once" : `${n} times`);
const EMPTY_MEDICINE = { medicine_name: "", dosage: "", schedule_times: ["08:30"], end_date: "" };
const MAX_TIMES = 8;

export function MedicinesFamily({ reminders, family, reload }) {
  const [med, setMed] = useState(EMPTY_MEDICINE);
  const [member, setMember] = useState({ full_name: "", relationship: "", blood_group: "" });
  const meds = useAction(reload);
  const people = useAction(reload);
  const setTime = (i, value) => setMed({ ...med, schedule_times: med.schedule_times.map((t, j) => (j === i ? value : t)) });
  const log = (r, status, text) => meds.run(() => apiFetch(`/medicines/reminders/${r.id}/log`, { method: "POST", body: JSON.stringify({ status }) }), text);
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card title={`Medicine reminders (${reminders.length})`}>
        <div className="space-y-4">
          <ActionMessage message={meds.message} onClose={() => meds.setMessage(null)} />
          <ul className="space-y-2 text-xs">
            {reminders.map((r) => {
              const taken = loggedToday(r, "taken");
              const skipped = loggedToday(r, "skipped");
              const today = [taken && `taken ${times(taken)}`, skipped && `skipped ${times(skipped)}`].filter(Boolean).join(", ");
              return (
                <li key={r.id} className={`flex flex-wrap items-center gap-3 rounded-2xl bg-sc-elevated p-3.5 ${r.is_running ? "" : "opacity-70"}`}>
                  <Pill className="h-5 w-5 shrink-0 text-sc-secondary" />
                  <span className="min-w-[10rem] flex-1">
                    <span className="block text-sm font-semibold">{r.medicine_name}</span>
                    <span className="text-sc-muted">
                      {r.dosage}, {(r.schedule_times || []).join(", ")}
                      {r.end_date ? `, until ${formatDay(r.end_date)}` : ""}
                    </span>
                    {today && <span className="block font-medium">Today {today}</span>}
                  </span>
                  <span className="flex items-center gap-2">
                    {r.is_running ? (
                      <>
                        <button type="button" disabled={meds.busy} onClick={() => log(r, "taken", `${r.medicine_name}: dose recorded.`)} className={plainButton}>
                          Taken
                        </button>
                        <button type="button" disabled={meds.busy} onClick={() => log(r, "skipped", `${r.medicine_name}: marked as skipped.`)} className={plainButton}>
                          Skipped
                        </button>
                      </>
                    ) : (
                      <span className="text-sc-muted">{r.end_date && r.end_date < localDay() ? "Finished" : "Not started yet"}</span>
                    )}
                    <button type="button" disabled={meds.busy} aria-label={`Remove ${r.medicine_name}`} onClick={() => window.confirm(`Remove ${r.medicine_name} and its list of doses?`) && meds.run(() => apiFetch(`/medicines/reminders/${r.id}`, { method: "DELETE" }), "Removed.")} className="rounded-full p-2 text-sc-muted hover:text-sc-danger">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </span>
                </li>
              );
            })}
            {reminders.length === 0 && <li className="rounded-2xl bg-sc-elevated p-4 text-sc-muted">No medicines added yet.</li>}
          </ul>
          <form
            className="grid gap-3 border-t border-sc-border pt-4 sm:grid-cols-2"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await meds.run(
                () => apiFetch("/medicines/reminders", { method: "POST", body: JSON.stringify({ ...med, start_date: localDay() }) }),
                "Medicine added."
              );
              if (ok) setMed(EMPTY_MEDICINE);
            }}
          >
            <Field label="Medicine">
              <input required maxLength={120} value={med.medicine_name} onChange={(e) => setMed({ ...med, medicine_name: e.target.value })} className={inputClass} />
            </Field>
            <Field label="How much and when">
              <input required maxLength={120} value={med.dosage} onChange={(e) => setMed({ ...med, dosage: e.target.value })} placeholder="1 tablet after dinner" className={inputClass} />
            </Field>
            <fieldset className="text-xs">
              <legend className="font-semibold text-sc-muted">Times every day</legend>
              {med.schedule_times.map((t, i) => (
                <div key={i} className="flex items-center gap-1">
                  <input type="time" required aria-label={`Time ${i + 1}`} value={t} onChange={(e) => setTime(i, e.target.value)} className={inputClass} />
                  {med.schedule_times.length > 1 && (
                    <button type="button" aria-label={`Remove time ${i + 1}`} onClick={() => setMed({ ...med, schedule_times: med.schedule_times.filter((_, j) => j !== i) })} className="rounded-full p-2 text-sc-muted hover:text-sc-danger">
                      <X className="h-4 w-4" />
                    </button>
                  )}
                </div>
              ))}
              {med.schedule_times.length < MAX_TIMES && (
                <button type="button" onClick={() => setMed({ ...med, schedule_times: [...med.schedule_times, "20:30"] })} className="mt-1.5 inline-flex items-center gap-1 font-semibold text-sc-primary hover:underline">
                  <Plus className="h-3.5 w-3.5" /> Another time
                </button>
              )}
            </fieldset>
            <Field label="Last day (optional)">
              <input type="date" min={localDay()} value={med.end_date} onChange={(e) => setMed({ ...med, end_date: e.target.value })} className={inputClass} />
            </Field>
            <button type="submit" disabled={meds.busy} className={`justify-self-start ${primaryButton}`}>
              Add medicine
            </button>
          </form>
          <p className="text-xs text-sc-muted">At these times a message appears under Notifications while SMARTCARE is open. It cannot ring your phone when SMARTCARE is closed, so set an alarm for important medicines. Always follow your doctor's instructions.</p>
        </div>
      </Card>

      <Card title={`Family (${family.length})`}>
        <div className="space-y-4">
          <ActionMessage message={people.message} onClose={() => people.setMessage(null)} />
          <ul className="space-y-2 text-xs">
            {family.map((f) => (
              <li key={f.id} className="flex items-center gap-3 rounded-2xl bg-sc-elevated p-3.5">
                <Users className="h-5 w-5 shrink-0 text-sc-primary" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold">{f.full_name}</span>
                  <span className="text-sc-muted">{[f.relationship, f.blood_group].filter(Boolean).join(", ")}</span>
                </span>
                <button type="button" disabled={people.busy} aria-label={`Remove ${f.full_name}`} onClick={() => window.confirm(`Remove ${f.full_name} from your family list?`) && people.run(() => apiFetch(`/patients/family/${f.id}`, { method: "DELETE" }), "Removed.")} className="rounded-full p-2 text-sc-muted hover:text-sc-danger">
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
            {family.length === 0 && <li className="rounded-2xl bg-sc-elevated p-4 text-sc-muted">Add the family members you look after.</li>}
          </ul>
          <form
            className="grid gap-3 border-t border-sc-border pt-4 sm:grid-cols-2"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await people.run(() => apiFetch("/patients/family", { method: "POST", body: JSON.stringify({ ...member, blood_group: member.blood_group || null }) }), "Family member added.");
              if (ok) setMember({ full_name: "", relationship: "", blood_group: "" });
            }}
          >
            <Field label="Name">
              <input required maxLength={120} value={member.full_name} onChange={(e) => setMember({ ...member, full_name: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Relationship">
              <input required maxLength={60} value={member.relationship} onChange={(e) => setMember({ ...member, relationship: e.target.value })} placeholder="Mother" className={inputClass} />
            </Field>
            <Field label="Blood group (optional)">
              <select value={member.blood_group} onChange={(e) => setMember({ ...member, blood_group: e.target.value })} className={inputClass}>
                <option value="">Not known</option>
                {BLOOD_GROUPS.map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </Field>
            <button type="submit" disabled={people.busy} className={`self-end ${primaryButton}`}>
              Add person
            </button>
          </form>
        </div>
      </Card>
    </div>
  );
}
