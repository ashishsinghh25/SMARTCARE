import React, { useEffect, useState } from "react";
import { effectiveRole, useAuth } from "../context/AuthContext";
import { apiFetch } from "../services/api";
import { Card, Field, inputClass, primaryButton, words } from "./PartnerUI";
import { ActionMessage } from "./StatusViews";

// Mirrors SUPPORTED_LANGUAGES in backend/app/models/schemas.py (the backend validates it).
const LANGUAGES = [
  ["en", "English"],
  ["hi", "Hindi"],
  ["kn", "Kannada"],
  ["ta", "Tamil"],
  ["te", "Telugu"],
  ["ml", "Malayalam"],
  ["bn", "Bengali"],
];

const ROLE_LABELS = {
  patient: "Patient",
  doctor: "Doctor",
  hospital_admin: "Hospital administrator",
  hospital_staff: "Hospital staff",
  ambulance_driver: "Ambulance driver",
  diagnostic_admin: "Diagnostic centre administrator",
  pharmacy_admin: "Pharmacy administrator",
  super_admin: "Super administrator",
  fleet_operator: "Demo fleet operator",
};

/** "My account" for every role: shows the signed-in account and edits name + language. */
export function AccountProfilePanel() {
  const { user, updateUser } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [language, setLanguage] = useState(user?.preferred_language || "en");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    setFullName(user?.full_name || "");
    setLanguage(user?.preferred_language || "en");
  }, [user?.full_name, user?.preferred_language]);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const res = await apiFetch("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName.trim(), preferred_language: language }),
      });
      updateUser(res.user);
      setMessage({ type: "success", text: "Account details saved." });
    } catch (err) {
      setMessage({ type: "error", text: err.message || "Could not save your details." });
    } finally {
      setSaving(false);
    }
  };

  if (!user) return null;
  // Demo login accounts are fictional: their internal "verified" flag only unlocks demo features,
  // so they are never shown as verified people.
  const isDemoAccount = user.data_classification === "SIMULATED DEMONSTRATION DATA";
  const verification = isDemoAccount ? "simulated demo account" : user.verification_status || "pending_verification";

  return (
    <div className="grid max-w-5xl items-start gap-5 lg:grid-cols-2">
      <Card title="Your account">
        <dl className="divide-y divide-sc-border text-xs">
          {[
            ["Role", ROLE_LABELS[effectiveRole(user)] || words(user.role)],
            ["Verification", words(verification)],
            ["E-mail", user.email || "Not given"],
            ["Mobile", user.phone || "Not given"],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-3 first:pt-0">
              <dt className="text-sc-muted">{label}</dt>
              <dd className={`min-w-0 break-all text-right font-semibold ${label === "Verification" ? (verification === "verified" ? "text-sc-success" : "text-sc-warning") : ""}`}>{value}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-sc-muted">
          {isDemoAccount ? "This is a fictional account for demonstrations. " : ""}You sign in with your e-mail or mobile number. Changing them is not possible yet.
        </p>
      </Card>

      <Card title="Name and language">
        <form onSubmit={save} className="space-y-3">
          <ActionMessage message={message} onClose={() => setMessage(null)} />
          <Field label="Full name">
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} minLength={2} maxLength={120} required className={inputClass} />
          </Field>
          <Field label="Preferred language">
            <select value={language} onChange={(e) => setLanguage(e.target.value)} className={inputClass}>
              {LANGUAGES.map(([code, label]) => (
                <option key={code} value={code}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <button type="submit" disabled={saving} className={primaryButton}>
            {saving ? "Saving..." : "Save"}
          </button>
        </form>
      </Card>
    </div>
  );
}
