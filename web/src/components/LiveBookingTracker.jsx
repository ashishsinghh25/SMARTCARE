import React, { useCallback, useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { Ambulance, Clock, Copy, Phone, RefreshCw, ShieldAlert, Signal, WifiOff } from "lucide-react";
import { LiveAmbulanceMap } from "./LiveAmbulanceMap";
import { apiFetch, getSocketUrl, getToken } from "../services/api";

// Live tracking of one SQL ambulance booking. Positions come only from the assigned driver's device
// (REAL GPS). Nothing here invents or moves coordinates; stale or lost signal is shown as such.
const STATE_TONE = {
  WAITING_FOR_DRIVER: "amber",
  DRIVER_ASSIGNED: "amber",
  GPS_PERMISSION_REQUIRED: "red",
  LIVE_TRACKING: "green",
  LOCATION_STALE: "amber",
  CONNECTION_LOST: "red",
  ARRIVED_AT_PICKUP: "blue",
  PATIENT_PICKED_UP: "green",
  ARRIVED_AT_HOSPITAL: "blue",
  COMPLETED: "grey",
  CANCELLED: "grey",
};
const TONE_CLASS = {
  green: "border-emerald-500/40 bg-emerald-500/10 text-sc-success",
  amber: "border-amber-500/40 bg-amber-500/10 text-sc-warning",
  red: "border-red-500/40 bg-red-500/10 text-sc-danger",
  blue: "border-sc-primary/40 bg-sc-primary/10 text-sc-primary",
  grey: "border-sc-border bg-sc-elevated text-sc-muted",
};
const MOVING_STATES = new Set(["LIVE_TRACKING", "PATIENT_PICKED_UP", "LOCATION_STALE", "CONNECTION_LOST"]);

function formatAge(seconds) {
  if (seconds == null) return "not received";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  return `${Math.floor(seconds / 3600)} h ago`;
}

function signalQuality(health, accuracy) {
  if (health !== "LIVE") return { label: health === "NONE" ? "No GPS yet" : "No recent signal", tone: health === "STALE" ? "amber" : "red" };
  if (accuracy == null) return { label: "Live (accuracy not reported)", tone: "green" };
  if (accuracy <= 30) return { label: `Strong (±${Math.round(accuracy)} m)`, tone: "green" };
  if (accuracy <= 100) return { label: `Fair (±${Math.round(accuracy)} m)`, tone: "amber" };
  return { label: `Weak (±${Math.round(accuracy)} m)`, tone: "red" };
}

export function LiveBookingTracker({ bookingId = null, shareToken = null, canShare = false, heightClass = "h-[380px] sm:h-[460px]" }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [connection, setConnection] = useState(shareToken ? "polling" : "connecting");
  const [shareMessage, setShareMessage] = useState("");
  const [now, setNow] = useState(Date.now());
  const lastFetch = useRef(0);
  const path = shareToken
    ? `/ambulance/track/shared/${encodeURIComponent(shareToken)}`
    : `/ambulance/bookings/${bookingId}/tracking`;

  const load = useCallback(async () => {
    lastFetch.current = Date.now();
    try {
      const response = await apiFetch(path, { auth: !shareToken });
      if (response.tracking?.position) response.tracking.position.clientStamp = Date.now();
      setData(response);
      setError("");
    } catch (loadError) {
      setError(loadError.message || "Unable to load live tracking.");
    }
  }, [path, shareToken]);

  useEffect(() => {
    if (shareToken || bookingId) load();
  }, [load, shareToken, bookingId]);

  // Safety-net refresh (route/ETA and state); the shared view has no socket, so it polls every 10 s.
  useEffect(() => {
    const timer = window.setInterval(load, shareToken ? 10000 : 20000);
    return () => window.clearInterval(timer);
  }, [load, shareToken]);

  // One-second tick so "last update" ages visibly and staleness shows even when no event arrives.
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (shareToken || !bookingId) return undefined;
    const socket = io(getSocketUrl(), { reconnection: true, reconnectionDelay: 1000, reconnectionDelayMax: 8000 });
    const join = () => socket.emit("join_ambulance_booking", { booking_id: bookingId, token: getToken() });
    socket.on("connect", () => {
      setConnection("connected");
      join(); // re-join the private room after every reconnect
      load();
    });
    socket.on("disconnect", () => setConnection("reconnecting"));
    socket.on("connect_error", () => setConnection("reconnecting"));
    socket.on("booking_tracking_error", (payload) => {
      setConnection("refused");
      setError(payload?.error || "Live updates are not available for this booking.");
    });
    socket.on("ambulance_booking_location", (location) => {
      if (location.booking_id !== bookingId) return;
      setData((previous) => previous && {
        ...previous,
        tracking: {
          ...previous.tracking,
          state: location.tracking_state || previous.tracking.state,
          state_label: location.state_label || previous.tracking.state_label,
          gps_health: "LIVE",
          position: {
            ...(previous.tracking.position || {}),
            lat: location.lat,
            lng: location.lng,
            accuracy_m: location.accuracy_m,
            speed_kmh: location.speed_kmh,
            heading_deg: location.heading_deg,
            recorded_at: location.recorded_at,
            gps_label: location.gps_label,
            gps_source: location.gps_source,
            age_seconds: 0,
            clientStamp: Date.now(),
          },
        },
      });
      if (Date.now() - lastFetch.current > 20000) load(); // refresh route and ETA at most every 20 s
    });
    socket.on("ambulance_booking_update", ({ booking }) => {
      if (booking?.id === bookingId) load();
    });
    socket.on("ambulance_tracking_update", (payload) => {
      if (payload?.booking_id === bookingId) load();
    });
    return () => socket.disconnect();
  }, [bookingId, shareToken, load]);

  const shareLink = async () => {
    setShareMessage("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${bookingId}/share`, { method: "POST" });
      const url = `${window.location.origin}${response.path}`;
      await navigator.clipboard?.writeText(url).catch(() => {});
      setShareMessage(`Tracking link copied. ${response.notice} It expires in ${Math.round(response.expires_in_seconds / 3600)} hours.`);
    } catch (shareError) {
      setShareMessage(shareError.message || "Unable to create a tracking link.");
    }
  };

  if (error && !data) {
    return (
      <div role="alert" className="rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-xs text-sc-danger">
        {error}
        <button type="button" onClick={load} className="ml-3 font-bold underline">Retry</button>
      </div>
    );
  }
  if (!data) {
    return <div className="rounded-2xl border border-sc-border bg-sc-surface p-6 text-center text-xs text-sc-muted">Loading live tracking...</div>;
  }

  const { booking, tracking } = data;
  const position = tracking.position;
  const liveAge = position ? (position.age_seconds || 0) + Math.floor((now - (position.clientStamp || now)) / 1000) : null;
  const health = !position ? "NONE" : liveAge > tracking.lost_after_seconds ? "LOST" : liveAge > tracking.stale_after_seconds ? "STALE" : "LIVE";
  let state = tracking.state;
  if (MOVING_STATES.has(state) && health === "LOST") state = "CONNECTION_LOST";
  else if (MOVING_STATES.has(state) && health === "STALE" && state !== "CONNECTION_LOST") state = "LOCATION_STALE";
  const stateLabel = state === tracking.state ? tracking.state_label : state === "CONNECTION_LOST"
    ? "Connection to the ambulance lost - showing the last known position"
    : "Location is stale - showing the last known position";
  const remaining = tracking.remaining;
  const signal = signalQuality(health, position?.accuracy_m);
  const ended = ["COMPLETED", "CANCELLED"].includes(state);

  const mapTrip = {
    id: booking.id,
    status: booking.status,
    patient_lat: booking.pickup_lat ?? null,
    patient_lng: booking.pickup_lng ?? null,
    hospital_lat: booking.hospital_lat,
    hospital_lng: booking.hospital_lng,
    hospital_name: booking.destination_hospital_name,
    ambulance_lat: position?.lat ?? null,
    ambulance_lng: position?.lng ?? null,
    heading_deg: position?.heading_deg ?? 0,
    speed_kmh: position ? position.speed_kmh : null,
    accuracy_m: position?.accuracy_m ?? null,
    vehicle_number: booking.vehicle_number,
    ambulance_type: booking.ambulance_type,
    driver_name: booking.driver_name,
    gps_label: position ? `${position.gps_label}, ${formatAge(liveAge)}` : "Waiting for the driver's GPS",
    signal: health,
    route_to_patient: remaining?.target === "pickup" ? remaining.waypoints : [],
    route_to_hospital: remaining?.target === "hospital" ? remaining.waypoints : [],
    route_is_approximate: Boolean(remaining?.is_approximate),
  };

  return (
    <section className="space-y-3 rounded-2xl border border-sc-border bg-sc-surface p-4 shadow-clinical" aria-label="Live ambulance tracking">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-bold">Live tracking</h3>
          <p className="text-xs text-sc-muted">Booking {booking.booking_id}. The position comes from the driver's phone.</p>
        </div>
        <span className={`rounded-full border px-3 py-1 text-[12px] font-bold ${TONE_CLASS[STATE_TONE[state] || "grey"]}`}>{stateLabel}</span>
      </div>

      {connection === "reconnecting" && (
        <div role="status" className="flex items-center gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs font-semibold text-sc-warning">
          <WifiOff className="h-4 w-4" /> Reconnecting to live updates. The map shows the last known position.
        </div>
      )}
      {connection === "polling" && (
        <p className="flex items-center gap-1.5 text-[12px] text-sc-muted"><RefreshCw className="h-3 w-3" /> Shared view, updated every 10 seconds</p>
      )}
      {error && data && <p role="alert" className="text-[12px] text-sc-danger">{error}</p>}
      {state === "GPS_PERMISSION_REQUIRED" && (
        <p className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-sc-danger">
          The driver's phone is not sharing location (permission denied or GPS unavailable). Call the driver or 112 if you are worried.
        </p>
      )}

      <LiveAmbulanceMap trip={mapTrip} heightClass={heightClass} />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl bg-sc-elevated p-3 text-xs">
          <p className="flex items-center gap-1 text-[12px] text-sc-muted"><Clock className="h-3 w-3" /> Time and distance{remaining ? ` to ${remaining.target}` : ""}</p>
          {remaining ? (
            <>
              <p className="mt-1 text-lg font-bold tabular-nums">{remaining.is_approximate ? "About " : ""}{remaining.eta_minutes} min, {remaining.distance_km} km</p>
              {remaining.is_approximate && <p className="mt-1 text-[11px] font-semibold text-sc-warning">{remaining.label}</p>}
              {!remaining.is_approximate && <p className="mt-1 text-[11px] text-sc-muted">{remaining.label}</p>}
            </>
          ) : (
            <p className="mt-1 text-sc-muted">{ended ? "Trip ended" : "Shown once the driver shares GPS"}</p>
          )}
        </div>
        <div className="rounded-xl bg-sc-elevated p-3 text-xs">
          <p className="flex items-center gap-1 text-[12px] text-sc-muted"><Ambulance className="h-3 w-3" /> Driver and vehicle</p>
          <p className="mt-1 font-bold">{booking.driver_name || "Not assigned yet"}</p>
          <p className="text-sc-muted">{[booking.vehicle_number, booking.ambulance_type].filter(Boolean).join(", ") || "No vehicle yet"}</p>
          {booking.driver_phone && (
            <a href={`tel:${booking.driver_phone}`} className="mt-2 inline-flex items-center gap-1 rounded-full border border-sc-border px-2.5 py-1 font-bold text-sc-primary">
              <Phone className="h-3 w-3" /> Call driver
            </a>
          )}
        </div>
        <div className="rounded-xl bg-sc-elevated p-3 text-xs">
          <p className="flex items-center gap-1 text-[12px] text-sc-muted"><Signal className="h-3 w-3" /> GPS signal</p>
          <p className={`mt-1 font-bold ${signal.tone === "green" ? "text-sc-success" : signal.tone === "amber" ? "text-sc-warning" : "text-sc-danger"}`}>{signal.label}</p>
          <p className="text-sc-muted">Last update: {position ? formatAge(liveAge) : "none yet"}</p>
          <p className="text-sc-muted">Speed: {position?.speed_kmh == null ? "not reported" : `${Math.round(position.speed_kmh)} km/h`}</p>
        </div>
        <div className="rounded-xl bg-sc-elevated p-3 text-xs">
          <p className="text-[12px] text-sc-muted">Booking status</p>
          <p className="mt-1 font-bold capitalize">{booking.status.replace(/_/g, " ")}</p>
          <p className="text-sc-muted">To: {booking.destination_hospital_name}</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {canShare && !ended && (
          <button type="button" onClick={shareLink} className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-4 py-2.5 text-xs font-semibold hover:bg-sc-elevated">
            <Copy className="h-3.5 w-3.5" /> Share tracking with an emergency contact
          </button>
        )}
        <a href="tel:112" className="inline-flex items-center gap-1.5 rounded-full bg-sc-danger px-4 py-2.5 text-xs font-semibold text-white">
          <Phone className="h-3.5 w-3.5" /> Call 112
        </a>
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-4 py-2.5 text-xs font-semibold hover:bg-sc-elevated">
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>
      {shareMessage && <p role="status" className="text-[12px] text-sc-muted">{shareMessage}</p>}
      {data.privacy_notice && <p className="text-[12px] text-sc-muted">{data.privacy_notice}</p>}
      <p className="flex items-start gap-1.5 text-[12px] text-sc-danger"><ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {data.disclaimer}</p>
    </section>
  );
}
