import React from "react";
import { ExternalLink } from "lucide-react";

const point = (lat, lng) => encodeURIComponent(`${lat},${lng}`);

/** Google Maps page for a position (opens the app on a phone). Needs no API key. */
export const googleMapsUrl = (lat, lng) => (lat == null || lng == null ? null : `https://www.google.com/maps/search/?api=1&query=${point(lat, lng)}`);

/** Google Maps directions. Without an origin, Google uses the visitor's own position. */
export const googleDirectionsUrl = (lat, lng, origin) =>
  lat == null || lng == null ? null : `https://www.google.com/maps/dir/?api=1&destination=${point(lat, lng)}${origin?.lat != null ? `&origin=${point(origin.lat, origin.lng)}` : ""}`;

/**
 * One place on Google Maps. The pin is the position stored in SMARTCARE, so it can differ a little
 * from Google's own listing. Showing many pins on one Google map needs a paid Maps JavaScript key;
 * until then the OpenStreetMap view shows all places together.
 */
export function GoogleMap({ latitude, longitude, name, heightClass = "h-[360px]" }) {
  if (latitude == null || longitude == null) {
    return <p className="rounded-2xl border border-dashed border-sc-border p-8 text-center text-sm text-sc-muted">Choose a place in the list to see it on Google Maps.</p>;
  }
  return (
    <figure className="overflow-hidden rounded-2xl border border-sc-border bg-sc-surface shadow-clinical">
      <iframe
        key={`${latitude},${longitude}`}
        title={`Google Maps: ${name}`}
        src={`https://www.google.com/maps?q=${point(latitude, longitude)}&z=17&output=embed`}
        className={`block w-full ${heightClass}`}
        loading="lazy"
        referrerPolicy="no-referrer"
        allowFullScreen
      />
      <figcaption className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs">
        <span className="min-w-0 truncate font-semibold">{name}</span>
        <a href={googleMapsUrl(latitude, longitude)} target="_blank" rel="noreferrer" className="inline-flex shrink-0 items-center gap-1 font-semibold text-sc-primary hover:underline">
          Open in Google Maps <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </figcaption>
    </figure>
  );
}
