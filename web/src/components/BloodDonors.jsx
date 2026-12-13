import React, { useEffect, useState } from "react";
import { Droplet, ExternalLink, Phone, Search } from "lucide-react";
import { apiFetch } from "../services/api";
import { BLOOD_GROUPS, Card, DemoTag, Field, formatDay, formatWhen, inputClass, localDay, plainButton, primaryButton, StatusPill, useAction } from "./PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

const E_RAKTKOSH = "https://eraktkosh.mohfw.gov.in/";
const send = (method, path, body) => apiFetch(path, { method, body: body && JSON.stringify(body) });

function GroupSelect({ value, onChange, ...props }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className={inputClass} {...props}>
      <option value="">Choose</option>
      {BLOOD_GROUPS.map((b) => (
        <option key={b}>{b}</option>
      ))}
    </select>
  );
}

const pinProps = { inputMode: "numeric", pattern: "[1-9][0-9]{5}", title: "Six digits", maxLength: 6 };
const phoneProps = { type: "tel", pattern: "\\+?[0-9 \\(\\)\\-]{6,20}", title: "Digits, spaces, + and -", maxLength: 20 };

function MyDonorEntry({ entry }) {
  const donor = entry.data?.donor;
  const [form, setForm] = useState(null);
  const { busy, message, setMessage, run } = useAction(entry.reload);
  const start = () =>
    setForm({
      blood_group: donor?.blood_group || "",
      city: donor?.city || "",
      area: donor?.area || "",
      pincode: donor?.pincode || "",
      contact_phone: donor?.contact_phone || "",
      last_donation_date: donor?.last_donation_date || "",
      is_available: donor?.is_available ?? true,
      contact_consent: Boolean(donor),
      is_adult: Boolean(donor),
    });
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    if (await run(() => send("PUT", "/blood/donor-profile", form), donor ? "Saved." : "Thank you. You are now listed as a blood donor.")) setForm(null);
  };
  const toggle = () => run(() => send("PUT", "/blood/donor-profile", { ...donor, is_available: !donor.is_available }), donor.is_available ? "You are not shown in the search now." : "You are shown in the search again.");

  return (
    <Card title="I want to donate" action={donor && <StatusPill status={donor.is_available && !donor.rests_until ? "available" : "pending"} label={donor.rests_until ? "Resting" : donor.is_available ? "Available" : "Not available"} />}>
      <div className="space-y-4 text-xs">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {form ? (
          <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
            <Field label="Blood group">
              <GroupSelect required value={form.blood_group} onChange={(v) => setForm({ ...form, blood_group: v })} />
            </Field>
            <Field label="Phone number (hidden until you accept a request)">
              <input required {...phoneProps} value={form.contact_phone} onChange={set("contact_phone")} className={inputClass} />
            </Field>
            <Field label="City">
              <input required maxLength={80} value={form.city} onChange={set("city")} className={inputClass} />
            </Field>
            <Field label="PIN code">
              <input required {...pinProps} value={form.pincode} onChange={set("pincode")} className={inputClass} />
            </Field>
            <Field label="Last donation, if you know it">
              <input type="date" max={localDay()} value={form.last_donation_date} onChange={set("last_donation_date")} className={inputClass} />
            </Field>
            <div className="space-y-2.5 sm:col-span-2">
              {!donor && (
                <label className="flex items-start gap-2.5">
                  <input type="checkbox" required checked={form.is_adult} onChange={(e) => setForm({ ...form, is_adult: e.target.checked })} className="mt-0.5 h-4 w-4" />
                  I am between 18 and 65 years old and feel healthy. The blood bank checks this again before a donation.
                </label>
              )}
              <label className="flex items-start gap-2.5">
                <input type="checkbox" required checked={form.contact_consent} onChange={(e) => setForm({ ...form, contact_consent: e.target.checked })} className="mt-0.5 h-4 w-4" />
                Other users may find my blood group, city and PIN code and send me requests. My name and number are shown only to a person whose request I accept.
              </label>
            </div>
            <div className="flex gap-2 sm:col-span-2">
              <button type="submit" disabled={busy} className={primaryButton}>
                {donor ? "Save" : "Register as a donor"}
              </button>
              <button type="button" onClick={() => setForm(null)} className={plainButton}>
                Cancel
              </button>
            </div>
          </form>
        ) : donor ? (
          <>
            <div className="flex items-center gap-4 rounded-2xl bg-sc-elevated p-4">
              <span className="text-3xl font-bold text-sc-danger">{donor.blood_group}</span>
              <span>
                <span className="block text-sm font-semibold">
                  {donor.city}, {donor.pincode}
                </span>
                <span className="text-sc-muted">{donor.last_donation_date ? `Last donation ${formatDay(donor.last_donation_date)}` : "No donation date entered"}</span>
              </span>
            </div>
            {donor.rests_until && <p className="text-sc-warning">After a donation the body needs time. You are shown again from {formatDay(donor.rests_until)}.</p>}
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy} onClick={start} className={plainButton}>
                Change
              </button>
              <button type="button" disabled={busy} onClick={toggle} className={plainButton}>
                {donor.is_available ? "I am not available now" : "I am available again"}
              </button>
              <button type="button" disabled={busy} onClick={() => window.confirm("Delete your donor entry? Accepted requests are taken back too.") && run(() => send("DELETE", "/blood/donor-profile"), "Your donor entry is deleted.")} className={`${plainButton} text-sc-danger`}>
                Delete entry
              </button>
            </div>
          </>
        ) : (
          <>
            <p className="text-sc-muted">Register with your blood group and city. Nobody sees your name or number until you accept a request.</p>
            <button type="button" onClick={start} className={primaryButton}>
              Become a donor
            </button>
          </>
        )}
      </div>
    </Card>
  );
}

const EMPTY_REQUEST = { hospital_name: "", needed_by: localDay(1), units_needed: 1, contact_phone: "", note: "" };

function FindDonors({ onAsked }) {
  const [search, setSearch] = useState({ blood_group: "", compatible: true, city: "", pincode: "" });
  const [found, setFound] = useState(null);
  const [ask, setAsk] = useState(null);
  const { busy, message, setMessage, run } = useAction();
  const change = (values) => {
    setSearch({ ...search, ...values });
    setFound(null);
    setAsk(null);
  };
  const find = (e) => {
    e.preventDefault();
    run(async () => {
      const query = new URLSearchParams({ blood_group: search.blood_group, compatible: String(search.compatible), city: search.city.trim(), pincode: search.pincode });
      setFound(await apiFetch(`/blood/donors?${query}`));
    });
  };
  const request = (e) => {
    e.preventDefault();
    run(async () => {
      const res = await send("POST", "/blood/requests", { ...ask, units_needed: Number(ask.units_needed), blood_group: search.blood_group, include_compatible: search.compatible, city: search.city.trim(), pincode: search.pincode });
      setAsk(null);
      setFound(null);
      const asked = res.blood_request.counts.asked;
      onAsked(`${asked} ${asked === 1 ? "donor was" : "donors were"} asked. You get a message when somebody accepts.`);
    });
  };
  const others = (found?.donors || []).filter((d) => !d.is_me);

  return (
    <Card title="I need blood">
      <div className="space-y-4 text-xs">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <form onSubmit={find} className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Blood group of the patient">
            <GroupSelect required value={search.blood_group} onChange={(v) => change({ blood_group: v })} />
          </Field>
          <Field label="City">
            <input required maxLength={80} value={search.city} onChange={(e) => change({ city: e.target.value })} className={inputClass} />
          </Field>
          <Field label="PIN code (optional)">
            <input {...pinProps} value={search.pincode} onChange={(e) => change({ pincode: e.target.value })} className={inputClass} />
          </Field>
          <button type="submit" disabled={busy} className={`inline-flex items-center justify-center gap-2 ${primaryButton}`}>
            <Search className="h-4 w-4" /> Find donors
          </button>
          <label className="flex items-center gap-2.5 sm:col-span-2 lg:col-span-4">
            <input type="checkbox" checked={search.compatible} onChange={(e) => change({ compatible: e.target.checked })} className="h-4 w-4" />
            Also groups that usually match. The blood bank always tests before giving blood.
          </label>
        </form>

        {found && (
          <div className="space-y-3 border-t border-sc-border pt-4">
            <p className="text-sm font-semibold">
              {others.length === 0 ? "No available donor found." : others.length === 1 ? "1 available donor" : `${others.length} available donors`}
              {search.compatible && found.compatible_groups.length > 1 && <span className="font-normal text-sc-muted"> (searched {found.compatible_groups.join(", ")})</span>}
            </p>
            {others.length === 0 && <p className="text-sc-muted">Leave out the PIN code, try another city, or ask a blood bank through e-RaktKosh.</p>}
            <ul className="flex flex-wrap gap-2">
              {others.slice(0, 30).map((d) => (
                <li key={d.donor_id} className="flex items-center gap-2 rounded-xl bg-sc-elevated px-3 py-2">
                  <strong className="text-sm text-sc-danger">{d.blood_group}</strong> {d.city}, {d.pincode} <DemoTag show={d.is_simulated} />
                </li>
              ))}
            </ul>
            {others.length > 0 && !ask && (
              <button type="button" onClick={() => setAsk(EMPTY_REQUEST)} className={primaryButton}>
                Ask these donors
              </button>
            )}
          </div>
        )}

        {ask && (
          <form onSubmit={request} className="grid gap-3 rounded-2xl bg-sc-elevated p-4 sm:grid-cols-2">
            <Field label="Hospital or blood bank where blood is needed">
              <input required maxLength={160} value={ask.hospital_name} onChange={(e) => setAsk({ ...ask, hospital_name: e.target.value })} className={`${inputClass} bg-sc-surface`} />
            </Field>
            <Field label="Your phone number (shown to donors who accept)">
              <input required {...phoneProps} value={ask.contact_phone} onChange={(e) => setAsk({ ...ask, contact_phone: e.target.value })} className={`${inputClass} bg-sc-surface`} />
            </Field>
            <Field label="Needed by">
              <input type="date" required min={localDay()} max={localDay(30)} value={ask.needed_by} onChange={(e) => setAsk({ ...ask, needed_by: e.target.value })} className={`${inputClass} bg-sc-surface`} />
            </Field>
            <Field label="Units">
              <input type="number" required min={1} max={10} value={ask.units_needed} onChange={(e) => setAsk({ ...ask, units_needed: e.target.value })} className={`${inputClass} bg-sc-surface`} />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Note for donors (optional, no names or illnesses)">
                <input maxLength={300} value={ask.note} onChange={(e) => setAsk({ ...ask, note: e.target.value })} className={`${inputClass} bg-sc-surface`} />
              </Field>
            </div>
            <div className="flex gap-2 sm:col-span-2">
              <button type="submit" disabled={busy} className={primaryButton}>
                Send the request
              </button>
              <button type="button" onClick={() => setAsk(null)} className={plainButton}>
                Cancel
              </button>
            </div>
          </form>
        )}

        <a href={E_RAKTKOSH} target="_blank" rel="noreferrer" className="flex items-center justify-between gap-3 rounded-2xl border border-sc-border p-4 hover:border-sc-primary">
          <span>
            <span className="block text-sm font-semibold">Blood bank stock all over India: e-RaktKosh</span>
            <span className="text-sc-muted">Official website of the Ministry of Health. In an emergency ask the hospital or a blood bank first.</span>
          </span>
          <ExternalLink className="h-4 w-4 shrink-0 text-sc-primary" />
        </a>
      </div>
    </Card>
  );
}

const ANSWER_LABEL = { asked: "Waiting for your answer", accepted: "You accepted", declined: "You declined", withdrawn: "You took it back" };
const isOpen = (r) => r.status === "open";

function RequestLine({ request: r }) {
  return (
    <p className="text-sm font-semibold">
      <span className="text-sc-danger">{r.blood_group}</span>, {r.units_needed} {r.units_needed === 1 ? "unit" : "units"}, {r.hospital_name}
      <span className="block text-xs font-normal text-sc-muted">
        {[r.city, r.pincode].filter(Boolean).join(", ")}, needed by {formatDay(r.needed_by)}
      </span>
    </p>
  );
}

function PhoneLine({ name, phone, extra }) {
  return (
    <a href={`tel:${phone}`} className="flex items-center justify-between gap-3 rounded-xl border border-sc-border bg-sc-surface p-3 hover:text-sc-primary">
      <span>
        <span className="block text-sm font-semibold">{name}</span>
        <span className="text-sc-muted">{[extra, phone].filter(Boolean).join(", ")}</span>
      </span>
      <Phone className="h-4 w-4 text-sc-success" />
    </a>
  );
}

function ForMe({ rows, reload }) {
  const { busy, message, setMessage, run } = useAction(reload);
  const answer = (r, action, text) => run(() => send("POST", `/blood/requests/${r.id}/answer`, { action, share_contact: action === "accept" }), text);
  return (
    <Card title={`Requests to me (${rows.filter((r) => isOpen(r) && r.my_answer === "asked").length} open)`}>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <ul className="space-y-3 text-xs">
        {rows.map((r) => (
          <li key={r.id} className="space-y-3 rounded-2xl bg-sc-elevated p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <RequestLine request={r} />
              <StatusPill status={isOpen(r) ? r.my_answer : r.status} label={isOpen(r) ? ANSWER_LABEL[r.my_answer] : undefined} />
            </div>
            {r.note && <p>{r.note}</p>}
            {r.requester_phone && <PhoneLine name={r.requester_name} phone={r.requester_phone} extra="asked for blood" />}
            {isOpen(r) && r.my_answer === "accepted" && (
              <button type="button" disabled={busy} onClick={() => answer(r, "withdraw", "Taken back. Your number is hidden again.")} className={plainButton}>
                I cannot come after all
              </button>
            )}
            {isOpen(r) && r.my_answer !== "accepted" && (
              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={busy} onClick={() => window.confirm("Accept? The person who asked will see your name and phone number.") && answer(r, "accept", "Thank you. Call the person to agree on a time.")} className={primaryButton}>
                  Accept and share my number
                </button>
                {r.my_answer === "asked" && (
                  <button type="button" disabled={busy} onClick={() => answer(r, "decline", "Declined. Nothing was shared.")} className={plainButton}>
                    Not this time
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
        {rows.length === 0 && <li className="text-sc-muted">Nobody has asked you yet.</li>}
      </ul>
    </Card>
  );
}

function MyRequests({ rows, reload }) {
  const { busy, message, setMessage, run } = useAction(reload);
  const close = (r, outcome, text) => run(() => send("POST", `/blood/requests/${r.id}/close`, { outcome }), text);
  return (
    <Card title={`My requests (${rows.length})`}>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <ul className="space-y-3 text-xs">
        {rows.map((r) => (
          <li key={r.id} className="space-y-3 rounded-2xl bg-sc-elevated p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <RequestLine request={r} />
              <StatusPill status={r.status === "fulfilled" ? "completed" : r.status} label={isOpen(r) ? "Open" : undefined} />
            </div>
            {isOpen(r) && (
              <>
                <p className="text-sc-muted">
                  Sent {formatWhen(r.created_at)}. {r.counts.accepted} accepted, {r.counts.asked} not answered yet, {r.counts.declined + r.counts.withdrawn} cannot come.
                </p>
                {r.donors.map((d) => (
                  <PhoneLine key={d.phone} name={d.name} phone={d.phone} extra={`${d.blood_group}, ${d.city}`} />
                ))}
                <div className="flex flex-wrap gap-2">
                  <button type="button" disabled={busy} onClick={() => close(r, "fulfilled", "Closed. We are glad it worked out.")} className={primaryButton}>
                    Blood was found
                  </button>
                  <button type="button" disabled={busy} onClick={() => close(r, "cancelled", "The request is cancelled.")} className={plainButton}>
                    Cancel request
                  </button>
                </div>
              </>
            )}
          </li>
        ))}
        {rows.length === 0 && <li className="text-sc-muted">You have not asked for blood.</li>}
      </ul>
    </Card>
  );
}

/** Donor registration, search and requests; the same for every role. */
export function BloodDonors() {
  const entry = useApiResource("/blood/donor-profile");
  const requests = useApiResource("/blood/requests");
  const [notice, setNotice] = useState(null);
  const { reload } = requests;
  useEffect(() => {
    const timer = setInterval(() => document.visibilityState === "visible" && reload(), 60000);
    return () => clearInterval(timer);
  }, [reload]);
  return (
    <div className="space-y-5">
      {entry.data?.is_demo_account && (
        <p className="flex items-center gap-2.5 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-sc-warning">
          <Droplet className="h-4 w-4 shrink-0" /> You use a demo account, so you see only demo donors. They are fictional.
        </p>
      )}
      <ActionMessage message={notice} onClose={() => setNotice(null)} />
      <FindDonors
        onAsked={(text) => {
          setNotice({ type: "success", text });
          reload();
        }}
      />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <SectionState loading={entry.loading && !entry.data} error={entry.error} onRetry={entry.reload}>
          <MyDonorEntry entry={entry} />
        </SectionState>
        <SectionState loading={requests.loading && !requests.data} error={requests.data ? null : requests.error} onRetry={reload}>
          <div className="space-y-5">
            <ForMe rows={requests.data?.for_me || []} reload={reload} />
            <MyRequests rows={requests.data?.mine || []} reload={reload} />
          </div>
        </SectionState>
      </div>
    </div>
  );
}
