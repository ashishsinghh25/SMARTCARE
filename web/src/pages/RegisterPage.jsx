import React, { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Ambulance, Building2, FlaskConical, Pill, Stethoscope, User, Users } from "lucide-react";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { SectionHead } from "../components/Sections";
import { homeRouteFor, useAuth } from "../context/AuthContext";

const ROLES = [
  ["patient", "Patient", "Find care, book visits and keep your records", User],
  ["doctor", "Doctor", "See appointments and write prescriptions", Stethoscope],
  ["hospital_admin", "Hospital administrator", "Manage your hospital's page, beds and staff", Building2],
  ["hospital_staff", "Hospital staff", "Join with the code from your hospital", Users],
  ["ambulance_driver", "Ambulance driver", "Accept bookings and share your position", Ambulance],
  ["diagnostic_admin", "Diagnostic centre", "Offer tests and upload reports", FlaskConical],
  ["pharmacy_admin", "Pharmacy", "Show your medicines and answer orders", Pill],
];

const CHECKED = {
  doctor: "The administrator checks your registration number before patients can book you.",
  hospital_admin: "The administrator checks your hospital before it is shown as verified.",
  ambulance_driver: "Without a code, your account waits until the administrator verifies it. You also need a verified driving licence before you can accept bookings.",
  diagnostic_admin: "Patients see your centre after the administrator has verified it.",
  pharmacy_admin: "Patients see your pharmacy after the administrator has verified it.",
};

const input = "mt-1.5 h-11 w-full rounded-xl border border-sc-border bg-sc-elevated px-3.5 text-sm font-normal outline-none focus:border-sc-primary";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  // "/register?role=doctor" opens the right form.
  const [params, setParams] = useSearchParams();
  const role = ROLES.some(([id]) => id === params.get("role")) ? params.get("role") : "patient";
  const setRole = (id) => setParams({ role: id }, { replace: true });
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    phone: "",
    password: "",
    date_of_birth: "",
    address: "",
    abha_id: "",
    medical_registration_number: "",
    speciality: "",
    qualifications: "",
    consultation_fee: "",
    hospital_name: "",
    hospital_registration_number: "",
    city: "",
    invite_code: "",
    staff_subrole: "nurse",
    organization_name: "",
    organization_registration_number: "",
  });
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const field = (key, label, props = {}) => (
    <label key={key} className="block text-sm font-semibold">
      {label}
      <input value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className={input} {...props} />
    </label>
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const user = await register({ role, ...form, consultation_fee: Number(form.consultation_fee) || 0 });
      navigate(homeRouteFor(user));
    } catch (err) {
      setError(err.message);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="w-full flex-1 mx-auto max-w-5xl px-4 py-8 sm:px-6">
        <SectionHead as="h1" eyebrow="Join SMARTCARE" title="Create" accent="Your Account" />
        <p className="mt-1.5 text-sm text-sc-muted">
          Already have one?{" "}
          <Link to="/login" className="font-semibold text-sc-primary hover:underline">
            Sign in
          </Link>
        </p>

        {error && (
          <div role="alert" className="mt-5 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-sc-danger">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-6 grid gap-5 lg:grid-cols-12">
          <fieldset className="lg:col-span-5">
            <legend className="mb-3 text-base font-bold">I am a</legend>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-1">
              {ROLES.map(([id, title, text, Icon]) => (
                <label key={id} className={`flex cursor-pointer items-center gap-3 rounded-2xl border bg-sc-surface p-3 focus-within:ring-2 focus-within:ring-sc-primary/40 ${role === id ? "border-sc-primary shadow-clinical" : "border-sc-border hover:border-sc-primary/50"}`}>
                  <input type="radio" name="role" value={id} checked={role === id} onChange={() => setRole(id)} className="sr-only" />
                  <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${role === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-primary"}`}>
                    <Icon className="h-5 w-5" />
                  </span>
                  <span>
                    <span className="block text-sm font-bold">{title}</span>
                    <span className="block text-xs text-sc-muted">{text}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <div className="space-y-5 self-start rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical sm:p-7 lg:col-span-7">
            <div className="grid gap-4 sm:grid-cols-2">
              {field("full_name", "Full name", { required: true, autoComplete: "name" })}
              {field("phone", "Mobile number", { type: "tel", autoComplete: "tel", placeholder: "+91" })}
              {field("email", "E-mail", { type: "email", required: true, autoComplete: "email" })}
              {field("password", "Password, at least 8 characters", { type: "password", required: true, minLength: 8, autoComplete: "new-password" })}
            </div>

            {role === "patient" && (
              <div className="grid gap-4 sm:grid-cols-2">
                {field("date_of_birth", "Date of birth", { type: "date" })}
                {field("abha_id", "ABHA address (optional)", { placeholder: "name@sbx" })}
                <div className="sm:col-span-2">{field("address", "Home address", { autoComplete: "street-address" })}</div>
              </div>
            )}

            {role === "doctor" && (
              <div className="grid gap-4 sm:grid-cols-2">
                {field("medical_registration_number", "Medical registration number", { required: true })}
                {field("speciality", "Speciality", { required: true, placeholder: "Example: Cardiology" })}
                {field("qualifications", "Qualifications", { placeholder: "Example: MBBS, MD" })}
                {field("consultation_fee", "Consultation fee in rupees", { type: "number", min: 0, required: true })}
              </div>
            )}

            {role === "hospital_admin" && (
              <div className="grid gap-4 sm:grid-cols-2">
                {field("hospital_name", "Hospital name", { required: true })}
                {field("hospital_registration_number", "Registration number", { required: true })}
                {field("city", "City", { required: true })}
              </div>
            )}

            {role === "hospital_staff" && (
              <div className="grid gap-4 sm:grid-cols-2">
                {field("invite_code", "Code from your hospital", { required: true })}
                <label className="block text-sm font-semibold">
                  Your work
                  <select value={form.staff_subrole} onChange={(e) => setForm({ ...form, staff_subrole: e.target.value })} className={input}>
                    <option value="nurse">Nurse</option>
                    <option value="receptionist">Front desk</option>
                    <option value="lab_technician">Lab technician</option>
                    <option value="pharmacist">Pharmacist</option>
                    <option value="hospital_coordinator">Hospital coordinator</option>
                  </select>
                </label>
              </div>
            )}

            {role === "ambulance_driver" && <div className="grid gap-4 sm:grid-cols-2">{field("invite_code", "Code from a hospital (optional)")}</div>}

            {(role === "diagnostic_admin" || role === "pharmacy_admin") && (
              <div className="grid gap-4 sm:grid-cols-2">
                {field("organization_name", role === "diagnostic_admin" ? "Name of the centre" : "Name of the pharmacy", { required: true })}
                {field("organization_registration_number", "Licence or registration number", { required: true })}
                {field("city", "City", { required: true })}
              </div>
            )}

            {CHECKED[role] && <p className="rounded-xl bg-sc-elevated px-4 py-3 text-sm text-sc-muted">{CHECKED[role]}</p>}

            <button type="submit" disabled={loading} className="h-12 w-full rounded-full bg-sc-primary text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-60">
              {loading ? "Creating your account..." : "Create account"}
            </button>
            {role === "patient" && <GoogleSignInButton text="signup_with" onSignedIn={(user) => navigate(homeRouteFor(user))} />}
          </div>
        </form>
      </main>
      <PublicFooter />
    </div>
  );
}
