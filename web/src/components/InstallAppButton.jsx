import React, { useSyncExternalStore } from "react";
import { Download } from "lucide-react";
import { canInstall, installApp, subscribeToInstall } from "../services/installApp";

/** "Install app": shown only when the browser says SMARTCARE can be installed on this device.
 *  inMenu: in a menu the words are always shown; in the top bar only the icon on a phone. */
export function InstallAppButton({ className = "", inMenu = false }) {
  const available = useSyncExternalStore(subscribeToInstall, canInstall, () => false);
  if (!available) return null;
  return (
    <button
      type="button"
      onClick={installApp}
      aria-label="Install app"
      title="Install SMARTCARE as an app on this device"
      className={`h-10 shrink-0 items-center gap-2 rounded-full border border-sc-border bg-sc-surface px-3 text-sm font-medium text-sc-text hover:bg-sc-elevated ${className || "inline-flex"}`}
    >
      <Download className="h-4 w-4 text-sc-accent" />
      <span className={inMenu ? "" : "hidden sm:inline"}>Install app</span>
    </button>
  );
}
