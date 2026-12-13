import L from "leaflet";

export const OPENSTREETMAP_TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";

const OPENSTREETMAP_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

const HTML_CODES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Leaflet pop-ups and icons are raw HTML: every name that a user can type must go through this. */
export const safe = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => HTML_CODES[c]);

/** Server labels are codes in capitals; only their wording changes here, never their meaning. */
export const gpsWords = (label) => String(label || "").replace("REAL DRIVER BROWSER GPS", "Real GPS from the driver's device");

/**
 * OpenStreetMap tiles. The dark theme darkens the same tiles with CSS (.sc-dark-tiles in index.css), so
 * the area a visitor looks at is not sent to a second map provider.
 */
export function addThemedTileLayer(map, theme, { onError } = {}) {
  let reported = false;
  const handleError = () => {
    if (reported) return;
    reported = true;
    onError?.();
  };
  const layer = L.tileLayer(OPENSTREETMAP_TILE_URL, {
    subdomains: ["a", "b", "c"],
    maxZoom: 19,
    attribution: OPENSTREETMAP_ATTRIBUTION,
    className: theme === "dark" ? "sc-dark-tiles" : "",
  })
    .on("tileerror", handleError)
    .addTo(map);

  return () => {
    layer.off("tileerror", handleError);
    if (map.hasLayer(layer)) map.removeLayer(layer);
  };
}

/** Closes a map. A zoom animation that is still running would otherwise touch the removed map and throw. */
export function closeMap(map) {
  map._animatingZoom = false;
  map.remove();
}
