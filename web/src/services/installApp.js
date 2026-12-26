// Chrome and Edge (on a computer and on Android) can install SMARTCARE as an app. They say so with the
// "beforeinstallprompt" event, often before React has drawn anything, so it is caught here at start.
// Safari and Firefox never send it: there the install button simply does not appear.
let offer = null;
const listeners = new Set();
const tell = () => listeners.forEach((listener) => listener());

export function startInstallSupport() {
  if (typeof window === "undefined") return;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault(); // our own button asks instead of the browser's small bar
    offer = event;
    tell();
  });
  window.addEventListener("appinstalled", () => {
    offer = null;
    tell();
  });
  // The service worker (public/sw.js): needed for the offline page with the emergency numbers.
  // Not on your own computer's development server, where it would only get in the way.
  if ("serviceWorker" in navigator && import.meta.env.PROD) {
    const register = () => navigator.serviceWorker.register("/sw.js").catch(() => {});
    if (document.readyState === "complete") register();
    else window.addEventListener("load", register, { once: true });
  }
}

export function subscribeToInstall(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function canInstall() {
  return offer !== null;
}

/** Opens the browser's own "Install SMARTCARE?" question. Returns "accepted", "dismissed" or "unavailable". */
export async function installApp() {
  const event = offer;
  if (!event) return "unavailable";
  offer = null; // the browser's offer can be used only once
  tell();
  await event.prompt();
  const choice = await event.userChoice;
  return choice?.outcome || "dismissed";
}
