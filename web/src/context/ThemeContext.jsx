import React, { createContext, useContext, useEffect, useState } from "react";
import { apiFetch, getToken } from "../services/api";

const ThemeContext = createContext(null);
const KEY = "smartcare_theme_mode";

export function ThemeProvider({ children }) {
  const [mode, setModeState] = useState(() => localStorage.getItem(KEY) || "system");
  const [resolved, setResolved] = useState("light");

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const target = mode === "system" ? (media.matches ? "dark" : "light") : mode;
      setResolved(target);
      document.documentElement.classList.remove("light", "dark");
      document.documentElement.classList.add(target);
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [mode]);

  /** save: false when the choice comes from the account, so that it is not written straight back. */
  const setMode = (next, { save = true } = {}) => {
    setModeState(next);
    localStorage.setItem(KEY, next);
    if (save && next !== mode && getToken()) {
      apiFetch("/auth/theme", { method: "PATCH", body: JSON.stringify({ theme_preference: next }) }).catch(() => {});
    }
  };

  const cycleMode = () => {
    const order = ["light", "dark", "system"];
    setMode(order[(order.indexOf(mode) + 1) % order.length]);
  };

  return (
    <ThemeContext.Provider value={{ mode, resolved, setMode, cycleMode }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  return useContext(ThemeContext);
}
