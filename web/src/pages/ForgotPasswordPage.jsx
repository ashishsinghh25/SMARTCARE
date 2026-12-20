import React, { useState } from "react";
import { Link } from "react-router-dom";
import { AuthNotice, AuthShell, authButton, authInput } from "../components/AuthShell";
import { apiFetch } from "../services/api";

/** Ask for a one-time link to choose a new password. The server answers the same for every address. */
export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null); // { type, text }

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      const res = await apiFetch("/auth/password-reset/request", { method: "POST", auth: false, body: JSON.stringify({ email: email.trim() }) });
      setNotice({ type: "success", text: res.message });
    } catch (err) {
      // No e-mail service on this server: say so plainly and name the other way.
      setNotice({ type: err.code === "PASSWORD_RESET_EMAIL_NOT_CONFIGURED" ? "warning" : "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell>
      <h1 className="text-3xl font-extrabold tracking-tight">Forgot your password?</h1>
      <p className="mt-1.5 text-sm text-sc-muted">Enter the e-mail address of your account. We send you a link to choose a new password.</p>

      {notice && <AuthNotice type={notice.type}>{notice.text}</AuthNotice>}

      <form onSubmit={submit} className="mt-6 space-y-5">
        <label className="block text-sm font-semibold">
          <span className="mb-1.5 block">E-mail address</span>
          <input required type="email" autoComplete="email" maxLength={180} value={email} onChange={(e) => setEmail(e.target.value)} className={`${authInput} font-normal`} />
        </label>
        <button type="submit" disabled={busy} className={authButton}>
          {busy ? "Sending..." : "Send link"}
        </button>
      </form>

      <p className="mt-6 text-sm text-sc-muted">
        Signed up with a mobile number only, or no e-mail arrives? Ask the SMARTCARE administrator for a reset link. Demo accounts share one public password and cannot be reset.
      </p>
      <Link to="/login" className="mt-4 text-sm font-semibold text-sc-primary hover:underline">
        Back to sign in
      </Link>
    </AuthShell>
  );
}
