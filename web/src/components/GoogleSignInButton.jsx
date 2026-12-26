import React, { useEffect, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { apiFetch } from "../services/api";

// "Continue with Google", drawn like SMARTCARE's own buttons (same width, height and shape as "Sign in") and
// following Google's rules for custom buttons: the standard coloured "G", white with a grey edge in light
// mode, near-black with a grey edge in dark mode. A click opens Google's own sign-in window
// (google.accounts.oauth2); the server then asks Google whether the answer was made for SMARTCARE.
// Shown only when the server has a Google client ID (GOOGLE_CLIENT_ID).
const SCRIPT = "https://accounts.google.com/gsi/client";
let scriptLoading = null;

function loadGoogle() {
  if (window.google?.accounts?.oauth2) return Promise.resolve();
  scriptLoading =
    scriptLoading ||
    new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = SCRIPT;
      script.async = true;
      script.onload = resolve;
      script.onerror = () => {
        scriptLoading = null;
        reject(new Error("not loaded"));
      };
      document.head.appendChild(script);
    });
  return scriptLoading;
}

/** Google's "G" in its standard colours (it may not be changed). */
function GoogleG({ className }) {
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

const LOOK =
  "flex h-12 w-full items-center justify-center gap-3 rounded-full border text-sm font-semibold transition-colors disabled:cursor-wait disabled:opacity-70 " +
  "border-[#747775] bg-white text-[#1F1F1F] hover:bg-[#F2F2F2] dark:border-[#8E918F] dark:bg-[#131314] dark:text-[#E3E3E3] dark:hover:bg-[#1E1F20]";

/** signUp: the new account page ("Sign up with Google") instead of the sign-in page ("Continue with Google"). */
export function GoogleSignInButton({ onSignedIn, signUp = false }) {
  const { signInWithGoogle } = useAuth();
  const [clientId, setClientId] = useState(null);
  const [state, setState] = useState("checking"); // checking | loading | ready | busy | unavailable | off
  const [error, setError] = useState(null);
  const tokenClient = useRef(null);
  const handlers = useRef({});

  useEffect(() => {
    let live = true;
    apiFetch("/auth/google/config", { auth: false })
      .then((config) => live && (config.configured ? setClientId(config.client_id) : setState("off")))
      .catch(() => live && setState("off"));
    return () => {
      live = false;
    };
  }, []);

  // What happens when Google's window answers (kept fresh: Google is told about these functions only once).
  useEffect(() => {
    handlers.current = {
      answered: async (answer) => {
        if (answer?.error || !answer?.access_token) {
          setError("Google sign-in did not finish. Please try again.");
          setState("ready");
          return;
        }
        try {
          const { user, newAccount } = await signInWithGoogle({ access_token: answer.access_token });
          onSignedIn(user, newAccount);
        } catch (err) {
          setError(err.message);
          setState("ready");
        }
      },
      failed: (problem) => {
        setState("ready");
        if (problem?.type === "popup_failed_to_open") setError("Google's window could not open. Allow pop-ups for this site, or use your e-mail and password.");
        else if (problem?.type !== "popup_closed") setError("Google sign-in did not finish. Please try again.");
      },
    };
  });

  useEffect(() => {
    if (!clientId) return undefined;
    let live = true;
    setState("loading");
    loadGoogle()
      .then(() => {
        if (!live) return;
        tokenClient.current = window.google.accounts.oauth2.initTokenClient({
          client_id: clientId,
          scope: "openid email profile",
          prompt: "select_account", // always let the person choose the account (shared computers)
          callback: (answer) => handlers.current.answered(answer),
          error_callback: (problem) => handlers.current.failed(problem),
        });
        setState("ready");
      })
      .catch(() => live && setState("unavailable"));
    return () => {
      live = false;
    };
  }, [clientId]);

  if (state === "off" || state === "checking") return null;
  const open = () => {
    setError(null);
    setState("busy");
    tokenClient.current.requestAccessToken(); // must happen right in the click, or browsers block the window
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-xs text-sc-muted" aria-hidden="true">
        <span className="h-px flex-1 bg-sc-border" /> or <span className="h-px flex-1 bg-sc-border" />
      </div>
      {state === "unavailable" ? (
        <p className="text-center text-sm text-sc-muted">Google sign-in could not be loaded. Check the internet connection, or use your e-mail and password.</p>
      ) : (
        <button type="button" onClick={open} disabled={state !== "ready"} className={LOOK}>
          <GoogleG className="h-5 w-5 shrink-0" />
          {state === "busy" ? "Waiting for Google..." : signUp ? "Sign up with Google" : "Continue with Google"}
        </button>
      )}
      {error && (
        <p role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-sc-danger">
          {error}
        </p>
      )}
      <p className="text-center text-xs text-sc-muted">For patients. Google shares your name and e-mail address with SMARTCARE. Doctors, staff and administrators sign in with their password.</p>
    </div>
  );
}
