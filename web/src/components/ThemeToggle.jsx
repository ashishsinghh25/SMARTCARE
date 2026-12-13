import React from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

/** Sun and moon in one small switch; the theme in use is marked. */
export function ThemeSwitch({ className = "" }) {
  const { resolved, setMode } = useTheme();
  const dark = resolved === "dark";
  const half = (on) => `flex h-8 w-8 items-center justify-center rounded-full ${on ? "bg-sc-primary/20 text-sc-primary" : "text-sc-muted"}`;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Dark mode"
      title={dark ? "Switch to the light theme" : "Switch to the dark theme"}
      onClick={() => setMode(dark ? "light" : "dark")}
      className={`inline-flex shrink-0 items-center rounded-full border border-sc-border bg-sc-surface p-1 hover:border-sc-primary/60 ${className}`}
    >
      <span className={half(!dark)}>
        <Sun className="h-4 w-4" />
      </span>
      <span className={half(dark)}>
        <Moon className="h-4 w-4" />
      </span>
    </button>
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
