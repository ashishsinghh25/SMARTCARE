import React, { createContext, useContext, useEffect, useState } from "react";
import { SESSION_ENDED_EVENT, apiFetch, clearToken, getToken, setToken } from "../services/api";
import { useTheme } from "./ThemeContext";

const AuthContext = createContext(null);

// Home dashboard of each role. The backend enforces every permission; these routes only decide
// which screen a signed-in user sees.
export const ROLE_ROUTES = {
  patient: "/dashboard/patient",
  doctor: "/dashboard/doctor",
  hospital_admin: "/dashboard/hospital",
  hospital_staff: "/dashboard/staff",
  ambulance_driver: "/dashboard/driver",
  fleet_operator: "/dashboard/ambulance-operations",
  diagnostic_admin: "/dashboard/diagnostics",
  pharmacy_admin: "/dashboard/pharmacy",
  super_admin: "/dashboard/admin",
};

// Legacy accounts: a hospital_staff member with the ambulance_driver sub-role is a driver.
// The demo fleet operator controls only the simulated ambulances.
export function effectiveRole(user) {
  if (!user) return null;
  if (user.role === "hospital_staff" && user.staff_subrole === "ambulance_driver") return "ambulance_driver";
  if (user.role === "hospital_staff" && user.staff_subrole === "demo_fleet_operator") return "fleet_operator";
  return user.role;
}

export function homeRouteFor(user) {
  return ROLE_ROUTES[effectiveRole(user)] || "/";
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState(null);
  // Why the last session ended (expired, signed out elsewhere, account suspended); shown on /login.
  const [sessionNotice, setSessionNotice] = useState(null);
  const { setMode } = useTheme();

  useEffect(() => {
    const onEnded = (event) => {
      clearToken();
      setUser(null);
      setSessionNotice(event.detail?.message || "Please sign in again.");
    };
    window.addEventListener(SESSION_ENDED_EVENT, onEnded);
    return () => window.removeEventListener(SESSION_ENDED_EVENT, onEnded);
  }, []);

  // "system" is what every account starts with, so only a chosen light or dark theme follows the person.
  const applyAccountTheme = (account) => {
    if (["light", "dark"].includes(account?.theme_preference)) setMode(account.theme_preference, { save: false });
  };

  const refresh = async () => {
    if (!getToken()) {
      setUser(null);
      setConnectionError(null);
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch("/auth/profile");
      setUser(res.user);
      setConnectionError(null);
      applyAccountTheme(res.user);
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        clearToken();
        setUser(null);
      } else {
        setConnectionError(err?.message || "Unable to connect to SMARTCARE server.");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = async (identifier, password) => {
    const cleanId = (identifier || "").trim();
    if (!cleanId || !password) {
      throw new Error("Please enter both your email/mobile number and password.");
    }
    const res = await apiFetch("/auth/login", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ identifier: cleanId, password }),
    });
    setToken(res.access_token);
    setUser(res.user);
    setConnectionError(null);
    setSessionNotice(null);
    applyAccountTheme(res.user);
    return res.user;
  };

  // Continue with Google: the server checks Google's answer ({access_token} from SMARTCARE's Google button) and
  // signs in, or creates, a patient account.
  const signInWithGoogle = async (answer) => {
    const res = await apiFetch("/auth/google", { method: "POST", auth: false, body: JSON.stringify(answer) });
    setToken(res.access_token);
    setUser(res.user);
    setConnectionError(null);
    setSessionNotice(null);
    applyAccountTheme(res.user);
    return { user: res.user, newAccount: Boolean(res.new_account) };
  };

  // After the user edits their own account (PATCH /auth/profile) the server returns the new copy.
  const updateUser = (next) => {
    if (next) setUser(next);
  };

  const register = async (payload) => {
    const res = await apiFetch("/auth/register", {
      method: "POST",
      auth: false,
      body: JSON.stringify(payload),
    });
    setToken(res.access_token);
    setUser(res.user);
    setConnectionError(null);
    return res.user;
  };

  const logout = async () => {
    try {
      if (getToken()) {
        await apiFetch("/auth/logout", { method: "POST" });
      }
    } catch {
      // Clear local session regardless of network availability
    } finally {
      clearToken();
      setUser(null);
      setConnectionError(null);
    }
  };

  return (
    <AuthContext.Provider
      value={{ user, loading, connectionError, sessionNotice, login, register, signInWithGoogle, logout, refresh, updateUser }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
