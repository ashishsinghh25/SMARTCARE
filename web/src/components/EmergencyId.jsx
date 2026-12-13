import React, { useEffect, useRef, useState } from "react";
import { Download, ExternalLink, Phone, RefreshCw } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { apiFetch } from "../services/api";
import { Card, Field, formatWhen, inputClass, plainButton, primaryButton, useAction } from "./PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

/** The address in the QR code. The code stands behind "#", so it never reaches a server log. */
export const emergencyLink = (token) => `${window.location.origin}/emergency#${token}`;

const SHARE = [
  ["blood_group", "Blood group"],
  ["allergies", "Allergies"],
  ["conditions", "Illnesses"],
  ["contacts", "Emergency contacts with phone number"],
];

/** The limited details somebody sees after scanning the code. */
export function EmergencyDetails({ card }) {
  const list = (label, values) => (
    <div className="rounded-2xl bg-sc-elevated p-4">
      <dt className="text-xs text-sc-muted">{label}</dt>
      <dd className="mt-1 text-base font-bold">{values.length ? values.join(", ") : "Nothing entered or not shared"}</dd>
    </div>
  );
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-xs text-sc-muted">Name</p>
          <p className="text-2xl font-bold">{card.name}</p>
        </div>
        <div className="rounded-2xl bg-sc-danger px-5 py-3 text-center text-white">
          <p className="text-xs">Blood group</p>
          <p className="text-2xl font-bold">{card.blood_group || "?"}</p>
        </div>
      </div>
      <dl className="grid gap-3 sm:grid-cols-2">
        {list("Allergies", card.allergies)}
        {list("Illnesses", card.conditions)}
      </dl>
      {card.notes && (
        <p className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm">
          <span className="block text-xs text-sc-muted">Note</span>
          {card.notes}
        </p>
      )}
      <div>
        <h3 className="text-sm font-bold">People to call</h3>
        <ul className="mt-2 space-y-2">
          {card.emergency_contacts.map((c) => (
            <li key={`${c.name}${c.phone}`}>
              <a href={`tel:${c.phone}`} className="flex items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-4 hover:text-sc-primary">
                <span>
                  <span className="block text-sm font-semibold">{c.name}</span>
                  <span className="text-xs text-sc-muted">{[c.relation, c.phone].filter(Boolean).join(", ")}</span>
                </span>
                <Phone className="h-5 w-5 text-sc-success" />
              </a>
            </li>
          ))}
          {card.emergency_contacts.length === 0 && <li className="text-sm text-sc-muted">Nobody entered or not shared.</li>}
        </ul>
      </div>
      <p className="text-xs text-sc-muted">{card.privacy_notice}</p>
    </div>
  );
}

/** The patient's own code: what it shows, who can open it, a new code, on and off. */
export function EmergencyIdSettings() {
  const own = useApiResource("/patients/emergency-id", { select: (r) => r.emergency_id });
  const { busy, message, setMessage, run } = useAction();
  const [notes, setNotes] = useState("");
  const qr = useRef(null);
  const id = own.data;
  useEffect(() => {
    if (id) setNotes(id.notes);
  }, [id?.notes]);

  const change = (body, text) =>
    run(async () => own.setData((await apiFetch("/patients/emergency-id", { method: "PUT", body: JSON.stringify(body) })).emergency_id), text);
  const renew = () =>
    window.confirm("Get a new code? The old one stops working at once, also where you printed it.") &&
    run(async () => own.setData((await apiFetch("/patients/emergency-id/regenerate", { method: "POST" })).emergency_id), "Your new code is ready. The old one no longer works.");
  const savePicture = () => {
    const url = URL.createObjectURL(new Blob([qr.current.querySelector("svg").outerHTML], { type: "image/svg+xml" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "emergency-id.svg";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <Card title="Emergency QR ID" action={id && <span className={`text-xs font-semibold ${id.enabled ? "text-sc-success" : "text-sc-muted"}`}>{id.enabled ? "Switched on" : "Switched off"}</span>}>
      <SectionState loading={own.loading && !id} error={own.error} onRetry={own.reload}>
        {id && (
          <div className="grid gap-6 md:grid-cols-[auto_1fr]">
            <div className="flex flex-col items-center gap-3">
              <div ref={qr} className={`rounded-2xl border border-sc-border bg-white p-4 ${id.enabled ? "" : "opacity-25"}`}>
                <QRCodeSVG value={emergencyLink(id.token)} size={168} title="Emergency QR ID" xmlns="http://www.w3.org/2000/svg" />
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                <button type="button" disabled={!id.enabled} onClick={savePicture} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
                  <Download className="h-4 w-4" /> Save picture
                </button>
                <a href={emergencyLink(id.token)} target="_blank" rel="noreferrer" className={`inline-flex items-center gap-1.5 ${plainButton}`}>
                  <ExternalLink className="h-4 w-4" /> See the card
                </a>
              </div>
              <p className="text-[11px] text-sc-muted">Code from {formatWhen(id.created_at)}</p>
            </div>
            <div className="space-y-4 text-xs">
              <p className="text-sc-muted">Keep the picture on your phone's lock screen or print it. Whoever scans it sees only the points you tick here, never your health records. You get a message each time.</p>
              <ActionMessage message={message} onClose={() => setMessage(null)} />
              <fieldset disabled={busy || !id.enabled} className="space-y-2.5 disabled:opacity-60">
                <legend className="mb-2 text-sm font-semibold">The card shows</legend>
                {SHARE.map(([field, label]) => (
                  <label key={field} className="flex items-center gap-2.5">
                    <input type="checkbox" checked={id.share[field]} onChange={(e) => change({ share: { [field]: e.target.checked } })} className="h-4 w-4" /> {label}
                  </label>
                ))}
              </fieldset>
              <fieldset disabled={busy || !id.enabled} className="space-y-2.5 disabled:opacity-60">
                <legend className="mb-2 text-sm font-semibold">Who can open it</legend>
                {[
                  [false, "Only signed-in doctors, hospital staff and ambulance drivers"],
                  [true, "Everybody who scans the code, for example a helper on the street"],
                ].map(([value, label]) => (
                  <label key={label} className="flex items-center gap-2.5">
                    <input type="radio" name="emergency-access" checked={id.public_access === value} onChange={() => change({ public_access: value })} className="h-4 w-4" /> {label}
                  </label>
                ))}
              </fieldset>
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  change({ notes: notes.trim() }, "Note saved.");
                }}
              >
                <div className="min-w-[14rem] flex-1">
                  <Field label="Note for helpers (optional)">
                    <input value={notes} maxLength={300} onChange={(e) => setNotes(e.target.value)} placeholder="Example: I use a hearing aid" className={inputClass} />
                  </Field>
                </div>
                <button type="submit" disabled={busy || notes.trim() === id.notes} className={primaryButton}>
                  Save note
                </button>
              </form>
              <div className="flex flex-wrap gap-2 border-t border-sc-border pt-4">
                <button type="button" disabled={busy} onClick={renew} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
                  <RefreshCw className="h-4 w-4" /> Get a new code
                </button>
                <button type="button" disabled={busy} onClick={() => change({ enabled: !id.enabled }, id.enabled ? "Switched off. Nobody can open the card now." : "Switched on again.")} className={`${plainButton} ${id.enabled ? "text-sc-danger" : ""}`}>
                  {id.enabled ? "Switch off" : "Switch on"}
                </button>
              </div>
            </div>
          </div>
        )}
      </SectionState>
    </Card>
  );
}
