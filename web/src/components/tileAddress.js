export const OPENSTREETMAP_TILE_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";

/** Address of one map picture, for a small still map. Without Leaflet, so the home page stays light. */
export const tileAddress = (z, x, y) => OPENSTREETMAP_TILE_URL.replace("{s}", "abc"[(x + y) % 3]).replace("{z}", z).replace("{x}", x).replace("{y}", y);
