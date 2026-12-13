import React, { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { io } from "socket.io-client";
import { Phone } from "lucide-react";
import { LiveAmbulanceMap } from "../components/LiveAmbulanceMap";
import { DispatchTimeline } from "../components/DispatchTimeline";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { apiFetch, getSocketUrl, getToken } from "../services/api";
import { gpsWords } from "../components/mapTiles";

export function LiveTrackPage() {
  const { tripId } = useParams();
  const [searchParams] = useSearchParams();
  const share = searchParams.get("share") || "";
  const [trip, setTrip] = useState(null);
  const [err, setErr] = useState(null);

  const loadTrip = async () => {
    try {
      // Opens with the patient's signed share link, or for a signed-in viewer allowed to see the trip.
      const query = share ? `?share=${encodeURIComponent(share)}` : "";
      const res = await apiFetch(`/emergency/track/${tripId}${query}`, { auth: Boolean(getToken()) });
      setTrip(res.trip);
      setErr(null);
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadTrip();
    const timer = setInterval(loadTrip, 4000);
    const socketUrl = getSocketUrl();
    const sock = io(socketUrl);
    sock.on("connect", () => sock.emit("join_trip_tracking", { trip_id: tripId, share, token: getToken() }));
    sock.on("ambulance_location_update", (p) => {
      if (p.trip_id !== tripId) return;
      setTrip((prev) =>
        prev
          ? {
              ...prev,
              ambulance_lat: p.lat,
              ambulance_lng: p.lng,
              speed_kmh: p.speed_kmh,
              heading_deg: p.heading_deg,
              eta_minutes: p.eta_minutes ?? prev.eta_minutes,
              road_distance_km: p.road_distance_km ?? prev.road_distance_km,
              status: p.status ?? prev.status,
              gps_label: p.gps_label ?? prev.gps_label,
              last_location_update: p.updated_at,
            }
          : prev
      );
    });
    sock.on("trip_status_update", (p) => {
      if (p.trip_id !== tripId) return;
      setTrip((prev) =>
        prev
          ? {
              ...prev,
              status: p.status,
              eta_minutes: p.eta_minutes ?? prev.eta_minutes,
              road_distance_km: p.road_distance_km ?? prev.road_distance_km,
              timeline: p.timeline ?? prev.timeline,
              tracking_active: p.tracking_active,
            }
          : prev
      );
    });

    return () => {
      clearInterval(timer);
      sock.emit("leave_trip_tracking", { trip_id: tripId });
      sock.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tripId, share]);

  const simulated = trip && (trip.demo_only || !trip.dispatch_confirmed);
  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="w-full flex-1 mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold tracking-tight">Ambulance trip</h1>
            <p className="text-sm text-sc-muted">Shared view. The pickup point, notes and medical details are not shown.</p>
          </div>
          <a href="tel:112" className="inline-flex items-center gap-2 rounded-full bg-sc-danger px-5 py-2.5 text-sm font-semibold text-white">
            <Phone className="h-4 w-4" /> Call 112
          </a>
        </div>

        {err && (
          <div role="alert" className="rounded-2xl border border-red-500/30 bg-red-500/10 p-5 text-sm text-sc-danger">
            {err}
          </div>
        )}
        {!trip && !err && <p role="status" className="rounded-2xl border border-sc-border bg-sc-surface p-10 text-center text-sm text-sc-muted">Loading the trip...</p>}

        {simulated && (
          <div role="alert" className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-sc-warning">
            <strong>DEMO GPS.</strong> This ambulance is simulated{trip.hospital_is_simulated ? ", and so is the hospital" : ""}. No real driver or vehicle is on the way. In an emergency call 112.
          </div>
        )}

        {trip && (
          <div className="grid gap-5 lg:grid-cols-3">
            <div className="space-y-3 lg:col-span-2">
              <LiveAmbulanceMap trip={trip} heightClass="h-[380px] sm:h-[540px]" />
              {trip.connectivity_status && trip.connectivity_status !== "LIVE" && (
                <p role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-sc-warning">
                  No new position for {trip.seconds_since_last_update} seconds. The map shows the last known one.
                </p>
              )}
              <p className="text-xs text-sc-muted">
                Position from {trip.gps_source === "simulated_demo" ? "DEMO GPS (simulated)" : gpsWords(trip.gps_label)}, last update {trip.last_location_update ? new Date(trip.last_location_update).toLocaleTimeString("en-IN") : "not received yet"}. Trip {tripId}.
              </p>
            </div>

            <section className="space-y-5 self-start rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
              <div>
                <p className="text-3xl font-extrabold tabular-nums">{trip.eta_minutes != null ? `About ${trip.eta_minutes} min` : "Time not known"}</p>
                <p className="text-sm text-sc-muted">{trip.road_distance_km != null ? `${trip.road_distance_km} km to go` : "Distance not known"}</p>
              </div>
              <DispatchTimeline status={trip.status} timeline={trip.timeline} />
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-t border-sc-border pt-4 text-sm">
                {[
                  ["Vehicle", trip.vehicle_number],
                  ["Type", trip.ambulance_type],
                  ["Driver", trip.driver_name],
                  ["Paramedic", trip.paramedic_name],
                  ["Going to", trip.hospital_name || "Hospital not chosen yet"],
                ].map(([label, value]) => (
                  <div key={label} className="min-w-0 last:col-span-2">
                    <dt className="text-xs text-sc-muted">{label}</dt>
                    <dd className="break-words font-semibold">{value || "Not given"}</dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
        )}
      </main>
      <PublicFooter />
    </div>
  );
}
