import React from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

/** Compact button for public pages: light -> dark -> follow the device. */
export function ThemeToggle({ className = "" }) {
  const { mode, cycleMode } = useTheme();
  const Icon = mode === "light" ? Sun : mode === "dark" ? Moon : Monitor;
  return (
    <button
      type="button"
      onClick={cycleMode}
      title={`Theme: ${mode} (click to switch)`}
      aria-label={`Theme: ${mode}. Click to switch.`}
      className={`inline-flex h-10 w-10 items-center justify-center rounded-full border border-sc-border bg-sc-surface text-sc-text hover:bg-sc-elevated ${className}`}
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}

/** Sun - switch - moon, for the navy side panel. */
export function ThemeSwitch() {
  const { resolved, setMode } = useTheme();
  const dark = resolved === "dark";
  return (
    <div className="flex items-center justify-center gap-3 text-slate-400">
      <Sun className={`h-4 w-4 ${dark ? "" : "text-amber-300"}`} aria-hidden="true" />
      <button
        type="button"
        role="switch"
        aria-checked={dark}
        aria-label="Dark mode"
        onClick={() => setMode(dark ? "light" : "dark")}
        className={`relative h-6 w-11 rounded-full ${dark ? "bg-sc-primary" : "bg-white/20"}`}
      >
        <span className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${dark ? "translate-x-5" : ""}`} />
      </button>
      <Moon className={`h-4 w-4 ${dark ? "text-blue-300" : ""}`} aria-hidden="true" />
    </div>
  );
}

/** Light / Dark / Device choice for the settings page. */
export function ThemeChooser() {
  const { mode, setMode } = useTheme();
  return (
    <div role="radiogroup" aria-label="Theme" className="grid max-w-md grid-cols-3 gap-2 text-xs">
      {[
        ["light", "Light", Sun],
        ["dark", "Dark", Moon],
        ["system", "Same as device", Monitor],
      ].map(([value, label, Icon]) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={mode === value}
          onClick={() => setMode(value)}
          className={`flex flex-col items-center gap-2 rounded-xl border p-3 font-semibold ${mode === value ? "border-sc-primary bg-sc-primary/10 text-sc-primary" : "border-sc-border hover:bg-sc-elevated"}`}
        >
          <Icon className="h-5 w-5" /> {label}
        </button>
      ))}
    </div>
  );
}
