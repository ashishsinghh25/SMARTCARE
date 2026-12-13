import React, { useCallback, useEffect, useState } from "react";
import { io } from "socket.io-client";
import { AmbulanceBookingMap } from "./AmbulanceBookingMap";
import { LiveBookingTracker } from "./LiveBookingTracker";
import { Card, formatWhen, plainButton, StatusPill, words } from "./PartnerUI";
import { SectionState } from "./StatusViews";
import { apiFetch, getSocketUrl, getToken } from "../services/api";
import { gpsWords } from "./mapTiles";

const OVER = new Set(["completed", "cancelled", "rejected"]);

/** Ambulance bookings whose destination is this hospital, with the live map of the selected one. */
export function HospitalAmbulanceBookings() {
  const [bookings, setBookings] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const response = await apiFetch("/ambulance/bookings?scope=hospital");
      setBookings(response.bookings || []);
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    load();
    const refresh = window.setInterval(() => document.visibilityState === "visible" && load(), 15000);
    return () => window.clearInterval(refresh);
  }, [load]);

  const rows = bookings || [];
  const openIds = rows.filter((b) => !OVER.has(b.status)).map((b) => b.id).join(",");

  useEffect(() => {
    if (!openIds) return undefined;
    const socket = io(getSocketUrl());
    // Join again after every reconnect, otherwise the position would stop moving.
    socket.on("connect", () => openIds.split(",").forEach((id) => socket.emit("join_ambulance_booking", { booking_id: id, token: getToken() })));
    socket.on("ambulance_booking_update", ({ booking }) => {
      if (booking?.id) setBookings((current) => (current || []).map((item) => (item.id === booking.id ? booking : item)));
    });
    socket.on("ambulance_booking_location", (location) => {
      setBookings((current) =>
        (current || []).map((booking) => (booking.id === location.booking_id ? { ...booking, ambulance_lat: location.lat, ambulance_lng: location.lng, gps_label: location.gps_label } : booking))
      );
    });
    return () => socket.disconnect();
  }, [openIds]);

  const incoming = rows.filter((b) => !OVER.has(b.status));
  const selected = rows.find((b) => b.id === selectedId) || incoming[0] || rows[0] || null;

  return (
    <Card
      title={`Ambulances coming to you (${incoming.length})`}
      action={
        <button type="button" onClick={load} className={plainButton}>
          Refresh
        </button>
      }
    >
      <p className="mb-4 text-xs text-sc-muted">An ambulance is on its way only after a verified driver has accepted the booking.</p>
      <SectionState loading={!bookings && !error} error={bookings ? null : error} onRetry={load} isEmpty={rows.length === 0} emptyText="No ambulance was booked to your hospital yet.">
        <div className="grid gap-5 xl:grid-cols-12">
          <ul className="space-y-2.5 xl:col-span-5">
            {rows.slice(0, 30).map((b) => (
              <li key={b.id}>
                <button
                  type="button"
                  aria-pressed={selected?.id === b.id}
                  onClick={() => setSelectedId(b.id)}
                  className={`w-full rounded-2xl border p-3.5 text-left text-xs ${selected?.id === b.id ? "border-sc-primary bg-sc-primary/5" : "border-sc-border bg-sc-elevated hover:border-sc-primary/50"}`}
                >
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold">{words(b.emergency_type)}</span>
                    <StatusPill status={b.status} label={b.status === "requested" ? "Waiting for a driver" : undefined} />
                  </span>
                  <span className="mt-1 block text-sc-muted">From {b.pickup_address}</span>
                  <span className="mt-1 block text-sc-muted">
                    {b.vehicle_number ? `${b.vehicle_number}, ${b.driver_name}` : formatWhen(b.created_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {selected && (
            <div className="space-y-3 xl:col-span-7">
              {/* Once a verified driver has accepted, staff see the same live view as the patient. */}
              {selected.driver_id ? (
                <LiveBookingTracker bookingId={selected.id} heightClass="h-[300px] sm:h-[380px]" />
              ) : (
                <AmbulanceBookingMap booking={selected} heightClass="h-[300px] sm:h-[380px]" />
              )}
              <dl className="grid gap-x-4 gap-y-2 rounded-2xl bg-sc-elevated p-4 text-xs sm:grid-cols-2">
                {[
                  ["Booking", selected.booking_id],
                  ["Booked", formatWhen(selected.created_at)],
                  ["Ambulance", selected.vehicle_number || "Waiting for a driver"],
                  ["Driver", selected.driver_name || "Waiting for a driver"],
                  ["Position", gpsWords(selected.gps_label) || "No position yet"],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-sc-muted">{label}</dt>
                    <dd className="font-semibold">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </div>
      </SectionState>
    </Card>
  );
}
