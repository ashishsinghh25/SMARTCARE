import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff } from "lucide-react";
import { AuthNotice, AuthShell, authButton, authInput as input } from "../components/AuthShell";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { homeRouteFor, useAuth } from "../context/AuthContext";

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
    <AuthShell>
      <h1 className="text-3xl font-extrabold tracking-tight">Sign in</h1>
      <p className="mt-1.5 text-sm text-sc-muted">
        New here?{" "}
        <Link to="/register" className="font-semibold text-sc-primary hover:underline">
          Create an account
        </Link>
      </p>

      {sessionNotice && !error && <AuthNotice type="warning">{sessionNotice}</AuthNotice>}
      {error && <AuthNotice>{error}</AuthNotice>}

      <form onSubmit={handleSubmit} className="mt-6 space-y-5">
        <label className="block text-sm font-semibold">
          <span className="mb-1.5 block">E-mail or mobile number</span>
          <input required autoComplete="username" value={identifier} onChange={(e) => setIdentifier(e.target.value)} className={`${input} font-normal`} />
        </label>
        <div>
          <div className="mb-1.5 flex items-baseline justify-between gap-3">
            <label htmlFor="login-password" className="text-sm font-semibold">
              Password
            </label>
            <Link to="/forgot-password" className="text-xs font-semibold text-sc-primary hover:underline">
              Forgot password?
            </Link>
          </div>
          <div className="relative">
            <input id="login-password" required type={showPw ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={`${input} pr-12`} />
            <button type="button" aria-label={showPw ? "Hide password" : "Show password"} onClick={() => setShowPw((v) => !v)} className="absolute right-1 top-1 flex h-10 w-10 items-center justify-center rounded-lg text-sc-muted hover:text-sc-text">
              {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>
        <button type="submit" disabled={loading} className={authButton}>
          {loading ? "Signing in..." : "Sign in"}
        </button>
      </form>
      <div className="mt-6">
        <GoogleSignInButton onSignedIn={(user) => navigate(state?.from || homeRouteFor(user))} />
      </div>
    </AuthShell>
  );
}
