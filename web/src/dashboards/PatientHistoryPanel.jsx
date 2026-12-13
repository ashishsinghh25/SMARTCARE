import React, { useEffect, useState } from "react";
import { CalendarClock, HeartPulse, Receipt } from "lucide-react";
import { BLOOD_GROUPS } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { apiFetch } from "../services/api";

const MAX_CONTACTS = 5;

const listToText = (list) => (Array.isArray(list) ? list.join(", ") : "");
const textToList = (text) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 50);

function normalizeContacts(contacts) {
  return (contacts || []).map((c) =>
    typeof c === "string" ? { name: c, relation: "", phone: "" } : { name: c.name || "", relation: c.relation || "", phone: c.phone || "" }
  );
}

/** Blood group, allergies, conditions and emergency contacts (also used by the Emergency QR ID). */
function MedicalProfileForm() {
  const profile = useApiResource("/patients/profile", { select: (r) => r.profile || {} });
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    if (!profile.data) return;
    setForm({
      blood_group: profile.data.blood_group || "",
      allergies: listToText(profile.data.allergies),
      existing_conditions: listToText(profile.data.existing_conditions),
      emergency_contacts: normalizeContacts(profile.data.emergency_contacts),
    });
  }, [profile.data]);

  const setContact = (i, key, value) => {
    const next = form.emergency_contacts.map((c, idx) => (idx === i ? { ...c, [key]: value } : c));
    setForm({ ...form, emergency_contacts: next });
  };

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const res = await apiFetch("/patients/profile", {
        method: "PUT",
        body: JSON.stringify({
          blood_group: form.blood_group || null,
          allergies: textToList(form.allergies),
          existing_conditions: textToList(form.existing_conditions),
          emergency_contacts: form.emergency_contacts
            .map((c) => ({ name: c.name.trim(), relation: c.relation.trim(), phone: c.phone.trim() }))
            .filter((c) => c.name || c.phone),
        }),
      });
      profile.setData(res.profile || {});
      setMessage({ type: "success", text: "Medical profile saved. Your Emergency QR ID now shows these details." });
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
      <h2 className="flex items-center gap-2 font-display text-base font-bold">
        <HeartPulse className="h-4 w-4 text-sc-primary" /> Medical profile & emergency contacts
      </h2>
      <p className="mt-1 text-[12px] text-sc-muted">
        Shown to responders who scan your Emergency QR ID (when it is switched on). Keep it short and correct.
      </p>
      <div className="mt-3">
        <SectionState loading={profile.loading} error={profile.error} onRetry={profile.reload}>
          {form && (
            <form onSubmit={save} className="space-y-3 text-xs">
              <ActionMessage message={message} onClose={() => setMessage(null)} />
              <div className="grid gap-3 sm:grid-cols-3">
                <label>
                  <span className="font-semibold">Blood group</span>
                  <select
                    value={form.blood_group}
                    onChange={(e) => setForm({ ...form, blood_group: e.target.value })}
                    className="mt-1 w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                  >
                    <option value="">Not set</option>
                    {BLOOD_GROUPS.map((b) => (
                      <option key={b}>{b}</option>
                    ))}
                  </select>
                </label>
                <label className="sm:col-span-2">
                  <span className="font-semibold">Allergies (comma separated)</span>
                  <input
                    value={form.allergies}
                    onChange={(e) => setForm({ ...form, allergies: e.target.value })}
                    maxLength={1000}
                    className="mt-1 w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                  />
                </label>
              </div>
              <label className="block">
                <span className="font-semibold">Existing conditions (comma separated)</span>
                <input
                  value={form.existing_conditions}
                  onChange={(e) => setForm({ ...form, existing_conditions: e.target.value })}
                  maxLength={1000}
                  className="mt-1 w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                />
              </label>
              <div className="space-y-2">
                <p className="font-semibold">Emergency contacts</p>
                {form.emergency_contacts.map((c, i) => (
                  <div key={i} className="grid gap-2 sm:grid-cols-[1fr_8rem_10rem_auto]">
                    <input
                      value={c.name}
                      onChange={(e) => setContact(i, "name", e.target.value)}
                      maxLength={120}
                      placeholder="Name"
                      className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                    />
                    <input
                      value={c.relation}
                      onChange={(e) => setContact(i, "relation", e.target.value)}
                      maxLength={120}
                      placeholder="Relation"
                      className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                    />
                    <input
                      value={c.phone}
                      onChange={(e) => setContact(i, "phone", e.target.value)}
                      maxLength={20}
                      placeholder="Phone"
                      className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm({ ...form, emergency_contacts: form.emergency_contacts.filter((_, idx) => idx !== i) })
                      }
                      className="rounded-full border border-sc-border px-3 py-2 text-sc-danger"
                    >
                      Remove
                    </button>
                  </div>
                ))}
                {form.emergency_contacts.length < MAX_CONTACTS && (
                  <button
                    type="button"
                    onClick={() =>
                      setForm({ ...form, emergency_contacts: [...form.emergency_contacts, { name: "", relation: "", phone: "" }] })
                    }
                    className="rounded-full border border-sc-border px-3 py-1.5 font-semibold"
                  >
                    + Add contact
                  </button>
                )}
              </div>
              <button type="submit" disabled={saving} className="rounded-full bg-sc-primary px-4 py-2 font-bold text-white disabled:opacity-60">
                {saving ? "Saving..." : "Save medical profile"}
              </button>
            </form>
          )}
        </SectionState>
      </div>
    </div>
  );
}

function AppointmentHistory() {
  const appts = useApiResource("/appointments", { select: (r) => r.appointments || [] });
  return (
    <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
      <h2 className="flex items-center gap-2 font-display text-base font-bold">
        <CalendarClock className="h-4 w-4 text-sc-primary" /> Booking history
      </h2>
      <div className="mt-3">
        <SectionState
          loading={appts.loading}
          error={appts.error}
          onRetry={appts.reload}
          isEmpty={(appts.data || []).length === 0}
          emptyText="You have not booked an appointment yet."
        >
          <div className="max-h-80 space-y-1.5 overflow-y-auto text-xs">
            {(appts.data || []).map((a) => (
              <div key={a.id} className="rounded-xl bg-sc-elevated px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold">{a.doctor_name || a.department || "Appointment"}</span>
                  <span className="text-sc-muted">
                    {a.appointment_date}, {a.slot_time}
                  </span>
                  <span className="font-bold uppercase">
                    {a.status === "confirmed" && a.doctor_response === "accepted" ? "accepted" : a.status}
                  </span>
                </div>
                {a.rejection_reason && <p className="mt-1 text-sc-danger">Reason: {a.rejection_reason}</p>}
              </div>
            ))}
          </div>
        </SectionState>
      </div>
    </div>
  );
}

function PaymentHistory() {
  const payments = useApiResource("/payments/history", { select: (r) => r.payments || [] });
  const rows = [...(payments.data || [])].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
  return (
    <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
      <h2 className="flex items-center gap-2 font-display text-base font-bold">
        <Receipt className="h-4 w-4 text-sc-primary" /> Payment history
      </h2>
      <div className="mt-3">
        <SectionState
          loading={payments.loading}
          error={payments.error}
          onRetry={payments.reload}
          isEmpty={rows.length === 0}
          emptyText="No payments yet."
        >
          <div className="max-h-80 space-y-1.5 overflow-y-auto text-xs">
            {rows.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-sc-elevated px-3 py-2">
                <span className="text-sc-muted">{(p.created_at || "").slice(0, 10)}</span>
                <span className="font-semibold">₹{p.amount_inr}</span>
                <span>{p.purpose || "Consultation"}</span>
                <span className="font-bold uppercase">{p.status}</span>
                {p.payment_mode_label && (
                  <span className="rounded-full border border-sc-border px-2 py-0.5 text-[11px] font-bold">{p.payment_mode_label}</span>
                )}
              </div>
            ))}
          </div>
        </SectionState>
      </div>
    </div>
  );
}

/** Patient "My Profile & History" tab (master prompt §5: personal profile, emergency contacts,
 * booking history, payment history). Each section loads and fails independently. */
export function PatientHistoryPanel() {
  return (
    <div className="space-y-5">
      <MedicalProfileForm />
      <div className="grid gap-5 lg:grid-cols-2">
        <AppointmentHistory />
        <PaymentHistory />
      </div>
    </div>
  );
}
