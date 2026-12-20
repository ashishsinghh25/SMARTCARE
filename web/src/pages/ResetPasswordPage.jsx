import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Eye, EyeOff } from "lucide-react";
import { AuthNotice, AuthShell, authButton, authInput } from "../components/AuthShell";
import { apiFetch } from "../services/api";

// The link looks like /reset-password#token=... The part after "#" never reaches any server.
function tokenFromAddress() {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.hash.replace(/^#/, "")).get("token") || "";
}

/** Choose a new password with a one-time link (from the e-mail or from the administrator). */
export function ResetPasswordPage() {
  const [token] = useState(tokenFromAddress);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);

  // Take the link out of the address bar and the browser history once it has been read.
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(window.history.state, "", window.location.pathname);
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8 || password.length > 128) return setError("The new password must be 8 to 128 characters.");
    if (password !== repeat) return setError("The two passwords are not the same.");
    setBusy(true);
    try {
      const res = await apiFetch("/auth/password-reset/confirm", { method: "POST", auth: false, body: JSON.stringify({ token, new_password: password }) });
      setDone(res.message);
      setPassword("");
      setRepeat("");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <AuthShell>
        <h1 className="text-3xl font-extrabold tracking-tight">Choose a new password</h1>
        <AuthNotice type="warning">Open this page with the link from your e-mail or from the SMARTCARE administrator. The link works only once.</AuthNotice>
        <Link to="/forgot-password" className="mt-6 text-sm font-semibold text-sc-primary hover:underline">
          Ask for a new link
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <h1 className="text-3xl font-extrabold tracking-tight">Choose a new password</h1>
      {done ? (
        <>
          <AuthNotice type="success">{done}</AuthNotice>
          <Link to="/login" className={`${authButton} mt-6 flex items-center justify-center`}>
            Sign in
          </Link>
        </>
      ) : (
        <>
          <p className="mt-1.5 text-sm text-sc-muted">8 to 128 characters. After this, you are signed out everywhere and sign in with the new password.</p>
          {error && <AuthNotice>{error}</AuthNotice>}
          <form onSubmit={submit} className="mt-6 space-y-5">
            <div>
              <label htmlFor="new-password" className="mb-1.5 block text-sm font-semibold">
                New password
              </label>
              <div className="relative">
                <input id="new-password" required minLength={8} maxLength={128} type={show ? "text" : "password"} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} className={`${authInput} pr-12`} />
                <button type="button" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow((v) => !v)} className="absolute right-1 top-1 flex h-10 w-10 items-center justify-center rounded-lg text-sc-muted hover:text-sc-text">
                  {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <label className="block text-sm font-semibold">
              <span className="mb-1.5 block">New password again</span>
              <input required minLength={8} maxLength={128} type={show ? "text" : "password"} autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} className={`${authInput} font-normal`} />
            </label>
            <button type="submit" disabled={busy} className={authButton}>
              {busy ? "Saving..." : "Save new password"}
            </button>
          </form>
        </>
      )}
    </AuthShell>
  );
}
