import React, { useEffect, useRef, useState } from "react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { apiFetch } from "../services/api";

// Google's own "Continue with Google" button (Google Identity Services). Google checks the person and hands
// this page a signed note (the "credential"); the server checks Google's signature before signing anyone in.
// Shown only when the server has a Google client ID (GOOGLE_CLIENT_ID): otherwise nothing is shown.
const SCRIPT = "https://accounts.google.com/gsi/client";
let scriptLoading = null;
let setUpFor = null;
let onCredential = () => {};

function loadGoogle() {
  if (window.google?.accounts?.id) return Promise.resolve();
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

/** text: "continue_with" (sign-in page) or "signup_with" (new account page). */
export function GoogleSignInButton({ onSignedIn, text = "continue_with" }) {
  const { signInWithGoogle } = useAuth();
  const { resolved } = useTheme();
  const box = useRef(null);
  const [clientId, setClientId] = useState(null);
  const [state, setState] = useState("checking"); // checking | ready | busy | unavailable | off
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    apiFetch("/auth/google/config", { auth: false })
      .then((config) => live && (config.configured ? setClientId(config.client_id) : setState("off")))
      .catch(() => live && setState("off"));
    return () => {
      live = false;
    };
  }, []);

  // The button on screen gets the credential (Google itself is set up once per page load).
  useEffect(() => {
    onCredential = async ({ credential }) => {
      setError(null);
      setState("busy");
      try {
        const { user, newAccount } = await signInWithGoogle(credential);
        onSignedIn(user, newAccount);
      } catch (err) {
        setError(err.message);
        setState("ready");
      }
    };
  });

  useEffect(() => {
    if (!clientId) return undefined;
    let live = true;
    loadGoogle()
      .then(() => {
        if (!live || !box.current) return;
        if (setUpFor !== clientId) {
          window.google.accounts.id.initialize({ client_id: clientId, callback: (answer) => onCredential(answer), ux_mode: "popup", context: "signin" });
          setUpFor = clientId;
        }
        box.current.replaceChildren();
        window.google.accounts.id.renderButton(box.current, {
          type: "standard",
          theme: resolved === "dark" ? "filled_black" : "outline",
          size: "large",
          shape: "pill",
          text,
          logo_alignment: "left",
          width: Math.min(400, Math.max(200, Math.floor(box.current.parentElement.clientWidth))),
        });
        setState("ready");
      })
      .catch(() => live && setState("unavailable"));
    return () => {
      live = false;
    };
  }, [clientId, resolved, text]);

  if (state === "off") return null;
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-xs text-sc-muted" aria-hidden="true">
        <span className="h-px flex-1 bg-sc-border" /> or <span className="h-px flex-1 bg-sc-border" />
      </div>
      {state === "unavailable" ? (
        <p className="text-center text-sm text-sc-muted">Google sign-in could not be loaded. Check the internet connection, or use your e-mail and password.</p>
      ) : (
        <div className={`flex min-h-[44px] justify-center ${state === "busy" ? "pointer-events-none opacity-60" : ""}`}>
          <div ref={box} />
        </div>
      )}
      {state === "busy" && <p className="text-center text-sm text-sc-muted">Signing in with Google...</p>}
      {error && (
        <p role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-sc-danger">
          {error}
        </p>
      )}
      <p className="text-center text-xs text-sc-muted">For patients. Google shares your name and e-mail address with SMARTCARE. Doctors, staff and administrators sign in with their password.</p>
    </div>
  );
}
