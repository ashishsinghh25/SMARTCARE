import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Phone } from "lucide-react";
import { BrandMark, HospitalScene } from "../components/Brand";
import { ThemeToggle } from "../components/ThemeToggle";
import { homeRouteFor, useAuth } from "../context/AuthContext";

const input = "h-12 w-full rounded-xl border border-sc-border bg-sc-elevated px-4 text-sm outline-none focus:border-sc-primary";

export function LoginPage() {
  const { login, sessionNotice } = useAuth();
  const navigate = useNavigate();
  const { state } = useLocation(); // from: the SMARTCARE page that asked for the sign-in
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const user = await login(identifier, password);
      navigate(state?.from || homeRouteFor(user));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-sc-bg p-3 text-sc-text lg:grid lg:grid-cols-12">
      <div className="relative hidden overflow-hidden rounded-3xl bg-[#111827] text-white lg:col-span-5 lg:block">
        <HospitalScene className="absolute inset-x-0 bottom-0 h-1/2 w-full opacity-80" />
        <div className="relative space-y-12 p-10">
          <Link to="/" className="flex items-center gap-3" aria-label="SMARTCARE home page">
            <BrandMark className="h-11 w-11" />
            <span className="text-xl font-extrabold tracking-wide">SMARTCARE</span>
          </Link>
          <div>
            <h2 className="max-w-sm text-3xl font-extrabold leading-tight">Your doctors, reports and visits are waiting inside</h2>
            <p className="mt-3 max-w-sm text-sm text-slate-300">Only you decide which doctor can open a report, and you can stop sharing at any time.</p>
          </div>
        </div>
      </div>

      <div className="flex min-h-[calc(100vh-1.5rem)] flex-col px-3 py-4 sm:px-8 lg:col-span-7">
        <div className="flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2.5 lg:invisible" aria-label="SMARTCARE home page">
            <BrandMark className="h-9 w-9" />
            <span className="font-extrabold tracking-wide">SMARTCARE</span>
          </Link>
          <ThemeToggle />
        </div>

        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-8">
          <h1 className="text-3xl font-extrabold tracking-tight">Sign in</h1>
          <p className="mt-1.5 text-sm text-sc-muted">
            New here?{" "}
            <Link to="/register" className="font-semibold text-sc-primary hover:underline">
              Create an account
            </Link>
          </p>

          {sessionNotice && !error && (
            <div role="status" className="mt-5 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-sc-warning">
              {sessionNotice}
            </div>
          )}
          {error && (
            <div role="alert" className="mt-5 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-sc-danger">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-5">
            <label className="block text-sm font-semibold">
              <span className="mb-1.5 block">E-mail or mobile number</span>
              <input required autoComplete="username" value={identifier} onChange={(e) => setIdentifier(e.target.value)} className={`${input} font-normal`} />
            </label>
            <div>
              <label htmlFor="login-password" className="mb-1.5 block text-sm font-semibold">
                Password
              </label>
              <div className="relative">
                <input id="login-password" required type={showPw ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={`${input} pr-12`} />
                <button type="button" aria-label={showPw ? "Hide password" : "Show password"} onClick={() => setShowPw((v) => !v)} className="absolute right-1 top-1 flex h-10 w-10 items-center justify-center rounded-lg text-sc-muted hover:text-sc-text">
                  {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <button type="submit" disabled={loading} className="h-12 w-full rounded-xl bg-sc-primary text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-60">
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>
        </div>

        <p className="flex items-center justify-center gap-2 text-center text-xs text-sc-muted">
          <Phone className="h-3.5 w-3.5 text-sc-danger" /> In an emergency call{" "}
          <a href="tel:112" className="font-bold text-sc-danger">
            112
          </a>
        </p>
      </div>
    </div>
  );
}
