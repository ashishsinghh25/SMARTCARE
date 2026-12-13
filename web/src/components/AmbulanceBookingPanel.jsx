import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { io } from "socket.io-client";
import { Ambulance, Crosshair, Phone, RefreshCw } from "lucide-react";
import { LiveAmbulanceMap } from "./LiveAmbulanceMap";
import { LiveBookingTracker } from "./LiveBookingTracker";
import { useUserLocation } from "../hooks/useUserLocation";
import { apiFetch, getSocketUrl, getToken } from "../services/api";
import { formatWhen, words } from "./PartnerUI";

const EMERGENCY_TYPES = [
  ["accident", "Accident"],
  ["cardiac_emergency", "Cardiac emergency"],
  ["breathing_difficulty", "Breathing difficulty"],
  ["pregnancy_emergency", "Pregnancy emergency"],
  ["general_medical_emergency", "General medical emergency"],
  ["other", "Other"],
];

const ACTIVE_STATUSES = new Set([
  "requested",
  "accepted",
  "on_the_way",
  "arrived",
  "patient_picked_up",
  "reached_hospital",
]);

const STATUS_TEXT = {
  requested: "Waiting for a driver to accept",
  accepted: "A driver accepted",
  on_the_way: "The ambulance is on the way",
  arrived: "The ambulance has arrived",
  patient_picked_up: "Patient picked up",
  reached_hospital: "Reached the hospital",
  completed: "Finished",
  cancelled: "Cancelled",
};
const statusText = (status) => STATUS_TEXT[status] || words(status);
const inputClass = "w-full rounded-xl border border-sc-border bg-sc-elevated px-3.5 py-2.5 text-sm font-normal outline-none focus:border-sc-primary";

function mapTrip(booking, routes) {
  if (!booking) return null;
  return {
    id: booking.id,
    status: booking.status,
    patient_lat: booking.pickup_lat,
    patient_lng: booking.pickup_lng,
    hospital_lat: booking.hospital_lat,
    hospital_lng: booking.hospital_lng,
    hospital_name: booking.destination_hospital_name,
    ambulance_lat: booking.ambulance_lat,
    ambulance_lng: booking.ambulance_lng,
    vehicle_number: booking.vehicle_number,
    ambulance_type: booking.ambulance_type,
    driver_name: booking.driver_name,
    gps_label: booking.gps_label || "Waiting for the driver's position",
    route_to_patient: routes.toPickup,
    route_to_hospital: routes.toHospital,
  };
}

export function AmbulanceBookingPanel() {
  const [pickup, setPickup] = useState(null);
  const [pickupAddress, setPickupAddress] = useState("");
  const [addressSearch, setAddressSearch] = useState("");
  const [emergencyType, setEmergencyType] = useState("general_medical_emergency");
  const [hospitalId, setHospitalId] = useState("");
  const [options, setOptions] = useState({ hospitals: [], ambulances: [] });
  const [bookings, setBookings] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [routes, setRoutes] = useState({ toPickup: [], toHospital: [] });
  const [routeNotice, setRouteNotice] = useState("");
  const [cancelReason, setCancelReason] = useState("");
  const [trackingOpenId, setTrackingOpenId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loadingOptions, setLoadingOptions] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const { coords: gpsCoords, status: gpsStatus, errorMessage: gpsError, refreshLocation } =
    useUserLocation({ autoDetect: false, watch: false });

  const selectedBooking = bookings.find((booking) => booking.id === selectedId) || bookings[0] || null;
  const hospitals = options.hospitals || [];
  const ambulances = options.ambulances || [];
  const availableCount = ambulances.filter((ambulance) => ambulance.is_available).length;
  const mapValue = useMemo(() => mapTrip(selectedBooking, routes), [selectedBooking, routes]);

  const loadBookings = useCallback(async () => {
    const response = await apiFetch("/ambulance/bookings");
    const nextBookings = response.bookings || [];
    setBookings(nextBookings);
    setSelectedId((current) => current && nextBookings.some((booking) => booking.id === current)
      ? current
      : nextBookings[0]?.id || null);
    return nextBookings;
  }, []);

  const loadOptions = useCallback(async (coords) => {
    setLoadingOptions(true);
    try {
      const query = coords ? `?lat=${coords.lat}&lng=${coords.lng}` : "";
      const response = await apiFetch(`/ambulance/bookings/options${query}`);
      setOptions({ hospitals: response.hospitals || [], ambulances: response.ambulances || [] });
      setHospitalId((current) => current || response.hospitals?.[0]?.id || "");
    } catch (loadError) {
      setError(loadError.message || "Unable to load verified hospitals and ambulances.");
    } finally {
      setLoadingOptions(false);
    }
  }, []);

  useEffect(() => {
    loadBookings().catch((loadError) => setError(loadError.message));
    loadOptions(null);
  }, [loadBookings, loadOptions]);

  useEffect(() => {
    if (!gpsCoords) return;
    setPickup({ lat: gpsCoords.lat, lng: gpsCoords.lng });
    setPickupAddress((current) => current || "Current device GPS location");
    loadOptions(gpsCoords);
  }, [gpsCoords, loadOptions]);

  useEffect(() => {
    if (!selectedBooking?.id) return undefined;
    const socket = io(getSocketUrl());
    socket.emit("join_ambulance_booking", {
      booking_id: selectedBooking.id,
      token: getToken(),
    });
    const updateBooking = ({ booking }) => {
      if (!booking?.id) return;
      setBookings((current) => [
        booking,
        ...current.filter((item) => item.id !== booking.id),
      ]);
    };
    const updateLocation = (location) => {
      if (location.booking_id !== selectedBooking.id) return;
      setBookings((current) => current.map((booking) =>
        booking.id === selectedBooking.id
          ? {
              ...booking,
              ambulance_lat: location.lat,
              ambulance_lng: location.lng,
              gps_label: location.gps_label,
            }
          : booking
      ));
    };
    socket.on("ambulance_booking_update", updateBooking);
    socket.on("ambulance_booking_location", updateLocation);
    const poll = window.setInterval(() => loadBookings().catch(() => {}), 15000);
    return () => {
      window.clearInterval(poll);
      socket.disconnect();
    };
  }, [selectedBooking?.id, loadBookings]);

  useEffect(() => {
    if (
      !selectedBooking?.ambulance_lat ||
      !selectedBooking?.ambulance_lng ||
      !selectedBooking?.hospital_lat ||
      !selectedBooking?.hospital_lng
    ) {
      setRoutes({ toPickup: [], toHospital: [] });
      setRouteNotice("");
      return;
    }
    let active = true;
    const route = (originLat, originLng, destLat, destLng) =>
      apiFetch("/maps/route", {
        method: "POST",
        auth: false,
        body: JSON.stringify({
          origin_lat: originLat,
          origin_lng: originLng,
          dest_lat: destLat,
          dest_lng: destLng,
        }),
      });
    Promise.all([
      route(selectedBooking.ambulance_lat, selectedBooking.ambulance_lng, selectedBooking.pickup_lat, selectedBooking.pickup_lng),
      route(selectedBooking.pickup_lat, selectedBooking.pickup_lng, selectedBooking.hospital_lat, selectedBooking.hospital_lng),
    ])
      .then(([toPickup, toHospital]) => {
        if (!active) return;
        const genuineRoutes = [toPickup.route, toHospital.route].every(
          (item) => item && ["osrm", "openrouteservice", "local_roads"].includes(item.provider)
        );
        if (!genuineRoutes) {
          setRoutes({ toPickup: [], toHospital: [] });
          setRouteNotice("Road routing is unavailable; map shows the recorded locations only.");
          return;
        }
        setRoutes({
          toPickup: toPickup.route.waypoints || [],
          toHospital: toHospital.route.waypoints || [],
        });
        setRouteNotice("");
      })
      .catch(() => {
        if (active) {
          setRoutes({ toPickup: [], toHospital: [] });
          setRouteNotice("Road routing is unavailable; map shows the recorded locations only.");
        }
      });
    return () => {
      active = false;
    };
  }, [
    selectedBooking?.id,
    selectedBooking?.ambulance_lat,
    selectedBooking?.ambulance_lng,
    selectedBooking?.hospital_lat,
    selectedBooking?.hospital_lng,
    selectedBooking?.pickup_lat,
    selectedBooking?.pickup_lng,
  ]);

  const setPickupFromGps = () => {
    setError("");
    setMessage("");
    refreshLocation();
  };

  const geocodeAddress = async () => {
    const address = addressSearch.trim();
    if (!address) {
      setError("Enter a pickup address before searching.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await apiFetch("/maps/geocode", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ address }),
      });
      if (result.lat == null || result.lng == null) {
        throw new Error("Address could not be located. Choose the exact pickup point on the map.");
      }
      setPickup({ lat: Number(result.lat), lng: Number(result.lng) });
      setPickupAddress(address);
      if (["india_city_reference", "smartcare_location_db"].includes(result.geocoding_source)) {
        setMessage("This is an approximate address match. Confirm the exact pickup point by clicking the map.");
      } else {
        setMessage("Address located. Confirm the pickup pin on the map before booking.");
      }
      await loadOptions({ lat: Number(result.lat), lng: Number(result.lng) });
    } catch (geocodeError) {
      setError(geocodeError.message || "Unable to locate that address.");
    } finally {
      setBusy(false);
    }
  };

  const confirmBooking = async () => {
    if (!pickup || !pickupAddress.trim() || !hospitalId) {
      setError("Select a pickup location, enter its address, and choose a destination hospital.");
      return;
    }
    if (!window.confirm("Send this booking request? No ambulance comes until a verified driver accepts it.")) {
      return;
    }
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const response = await apiFetch("/ambulance/bookings", {
        method: "POST",
        body: JSON.stringify({
          emergency_type: emergencyType,
          pickup_lat: pickup.lat,
          pickup_lng: pickup.lng,
          pickup_address: pickupAddress.trim(),
          destination_hospital_id: hospitalId,
        }),
      });
      setBookings((current) => [response.booking, ...current.filter((item) => item.id !== response.booking.id)]);
      setSelectedId(response.booking.id);
      setMessage(`Request ${response.booking.booking_id} sent. No ambulance comes until a verified driver accepts it.`);
    } catch (bookingError) {
      setError(bookingError.message || "Unable to create the booking request.");
    } finally {
      setBusy(false);
    }
  };

  const cancelBooking = async () => {
    if (!selectedBooking || cancelReason.trim().length < 3) {
      setError("Enter a cancellation reason of at least 3 characters.");
      return;
    }
    if (!window.confirm(`Cancel booking ${selectedBooking.booking_id}?`)) return;
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${selectedBooking.id}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason: cancelReason.trim() }),
      });
      setBookings((current) => current.map((item) => item.id === response.booking.id ? response.booking : item));
      setCancelReason("");
      setMessage("Booking cancelled and recorded in its history.");
    } catch (cancelError) {
      setError(cancelError.message || "Unable to cancel the booking.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div role="note" className="flex flex-wrap items-center gap-3 rounded-2xl bg-sc-danger px-5 py-4 text-white">
        <p className="min-w-[14rem] flex-1 text-sm font-semibold">In danger? Call 112 now. SMARTCARE is a student prototype, so a booking here is only a request.</p>
        <a href="tel:112" className="inline-flex items-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-bold text-red-700">
          <Phone className="h-4 w-4" /> Call 112
        </a>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-sm text-sc-danger">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm text-sc-success">
          {message}
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-12">
        <section className="space-y-5 self-start rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical xl:col-span-5">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-lg font-bold">Book an ambulance</h2>
            <button type="button" onClick={() => loadOptions(pickup)} className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-3 py-2 text-xs font-semibold hover:bg-sc-elevated">
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </button>
          </div>

          <label className="block text-sm font-semibold">
            What happened?
            <select value={emergencyType} onChange={(event) => setEmergencyType(event.target.value)} className={`mt-1.5 ${inputClass}`}>
              {EMERGENCY_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          <div className="space-y-2">
            <label className="block text-sm font-semibold" htmlFor="booking-pickup-address">
              Where is the patient?
            </label>
            <div className="flex gap-2">
              <input id="booking-pickup-address" value={addressSearch} onChange={(event) => setAddressSearch(event.target.value)} placeholder="Address, area, city or PIN" className={`min-w-0 flex-1 ${inputClass}`} />
              <button type="button" onClick={geocodeAddress} disabled={busy} className="rounded-full bg-sc-primary px-4 text-sm font-semibold text-white disabled:opacity-50">
                Find
              </button>
            </div>
            <button type="button" onClick={setPickupFromGps} disabled={gpsStatus === "detecting"} className="inline-flex items-center gap-1.5 text-sm font-semibold text-sc-primary">
              <Crosshair className="h-4 w-4" /> {gpsStatus === "detecting" ? "Finding you..." : "Use my location"}
            </button>
            {gpsError && <p className="text-xs text-sc-warning">{gpsError}</p>}
            <p className="text-xs text-sc-muted">{pickup ? `Pickup: ${pickupAddress || "pin on the map"} (${pickup.lat.toFixed(5)}, ${pickup.lng.toFixed(5)})` : "You can also click the map to place the pickup pin."}</p>
          </div>

          <label className="block text-sm font-semibold">
            Take the patient to
            <select value={hospitalId} onChange={(event) => setHospitalId(event.target.value)} className={`mt-1.5 ${inputClass}`} required>
              <option value="">Choose a verified hospital</option>
              {hospitals.map((hospital) => (
                <option key={hospital.id} value={hospital.id}>
                  {hospital.name}
                  {hospital.city ? `, ${hospital.city}` : ""}
                </option>
              ))}
            </select>
          </label>

          {!loadingOptions && hospitals.length === 0 && (
            <div className="rounded-xl bg-amber-500/10 p-4 text-sm text-sc-warning">
              <p className="font-semibold">Booking is closed for now.</p>
              <p className="mt-1">It opens when a hospital has joined SMARTCARE and been verified. You can call a real ambulance service from the{" "}
                <Link to="/dashboard/patient?tab=sos" className="font-semibold underline">
                  Emergency Services
                </Link>{" "}
                page.</p>
            </div>
          )}

          <button type="button" onClick={confirmBooking} disabled={busy || !hospitals.length} className="flex w-full items-center justify-center gap-2 rounded-full bg-sc-danger py-3 text-sm font-semibold text-white disabled:opacity-50">
            <Ambulance className="h-4 w-4" /> {busy ? "Sending..." : "Send booking request"}
          </button>

          <div className="space-y-2 border-t border-sc-border pt-4">
            <h3 className="text-sm font-bold">Ambulances free now{ambulances.length ? ` (${availableCount})` : ""}</h3>
            {loadingOptions && <p className="text-xs text-sc-muted">Checking...</p>}
            {!loadingOptions && ambulances.length === 0 && <p className="text-xs text-sc-muted">No verified ambulance is sharing its position right now. Simulated vehicles are never offered here.</p>}
            {ambulances.map((ambulance) => (
              <div key={ambulance.id} className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl bg-sc-elevated p-3 text-xs">
                <div>
                  <p className="text-sm font-bold">{ambulance.vehicle_number}</p>
                  <p className="text-sc-muted">{[ambulance.ambulance_type, ambulance.service_provider_name].filter(Boolean).join(", ")}</p>
                </div>
                <p className="font-semibold">{ambulance.distance_km == null ? "Set the pickup to see the distance" : `${ambulance.distance_km} km, about ${ambulance.eta_minutes} min`}</p>
              </div>
            ))}
          </div>
        </section>

        <div className="space-y-5 xl:col-span-7">
          <LiveAmbulanceMap
            trip={mapValue}
            ambulances={!mapValue ? ambulances : []}
            hospitals={hospitals}
            pickupCoords={pickup}
            onSelectPickup={(lat, lng) => {
              setPickup({ lat, lng });
              setPickupAddress((current) => current || `Map pin (${lat.toFixed(5)}, ${lng.toFixed(5)})`);
              loadOptions({ lat, lng });
            }}
            heightClass="h-[340px] sm:h-[460px]"
          />
          {routeNotice && <p className="text-xs text-sc-muted">{routeNotice}</p>}

          {selectedBooking && (
            <section className="space-y-4 rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-lg font-bold">{statusText(selectedBooking.status)}</h3>
                  <p className="text-xs text-sc-muted">
                    Booking {selectedBooking.booking_id}
                    {selectedBooking.driver_name ? `. Driver ${selectedBooking.driver_name}, vehicle ${selectedBooking.vehicle_number}` : ""}
                  </p>
                  {selectedBooking.status === "requested" && <p className="mt-2 text-sm font-semibold text-sc-warning">No ambulance is on the way yet.</p>}
                </div>
                {selectedBooking.driver_id && (
                  <button type="button" onClick={() => setTrackingOpenId((current) => (current === selectedBooking.id ? null : selectedBooking.id))} className="inline-flex items-center gap-1.5 rounded-full bg-sc-primary px-4 py-2.5 text-sm font-semibold text-white">
                    <Crosshair className="h-4 w-4" /> {trackingOpenId === selectedBooking.id ? "Hide live tracking" : "Live tracking"}
                  </button>
                )}
              </div>
              {trackingOpenId === selectedBooking.id && <LiveBookingTracker bookingId={selectedBooking.id} canShare />}
              <ol className="space-y-1.5 border-l-2 border-sc-border pl-4 text-xs text-sc-muted">
                {(selectedBooking.history || []).map((event, index) => (
                  <li key={`${event.status}-${event.created_at}-${index}`}>
                    <span className="font-semibold text-sc-text">{statusText(event.status)}</span>
                    {event.created_at ? `, ${formatWhen(event.created_at)}` : ""}
                    {event.note ? `. ${event.note}` : ""}
                  </li>
                ))}
              </ol>
              {ACTIVE_STATUSES.has(selectedBooking.status) && (
                <div className="flex flex-wrap gap-2 border-t border-sc-border pt-4">
                  <input value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} aria-label="Reason for cancelling" placeholder="Reason for cancelling" className={`min-w-[12rem] flex-1 ${inputClass}`} />
                  <button type="button" onClick={cancelBooking} disabled={busy} className="rounded-full border border-red-500/40 px-4 py-2.5 text-sm font-semibold text-sc-danger disabled:opacity-50">
                    Cancel booking
                  </button>
                </div>
              )}
            </section>
          )}

          <section className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
            <h3 className="text-base font-bold">My bookings</h3>
            {bookings.length === 0 && <p className="mt-2 text-sm text-sc-muted">You have not booked an ambulance.</p>}
            <div className="mt-3 space-y-2">
              {bookings.map((booking) => (
                <button key={booking.id} type="button" aria-pressed={selectedBooking?.id === booking.id} onClick={() => setSelectedId(booking.id)} className={`flex w-full flex-wrap items-center justify-between gap-2 rounded-xl border bg-sc-elevated p-3 text-left text-xs ${selectedBooking?.id === booking.id ? "border-sc-primary" : "border-transparent hover:border-sc-border"}`}>
                  <span>
                    <span className="block text-sm font-semibold">{words(booking.emergency_type)}</span>
                    <span className="text-sc-muted">
                      {booking.booking_id}
                      {booking.created_at ? `, ${formatWhen(booking.created_at)}` : ""}
                    </span>
                  </span>
                  <span className="font-semibold">{statusText(booking.status)}</span>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
