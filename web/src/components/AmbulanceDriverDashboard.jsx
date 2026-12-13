import React, { useCallback, useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { Ambulance, BellRing, CheckCircle2, Crosshair, Droplet, History, LayoutDashboard, Power, Truck, UserCog } from "lucide-react";
import { AccountProfilePanel } from "./AccountProfilePanel";
import { AmbulanceBookingMap } from "./AmbulanceBookingMap";
import { BloodDonors } from "./BloodDonors";
import { DashboardShell } from "./DashboardShell";
import { DispatchTimeline } from "./DispatchTimeline";
import { ServiceForm, VehicleForm } from "./Fleet";
import { Card, DemoTag, Field, formatWhen, inputClass, MetricTile, NotificationsPanel, plainButton, primaryButton, StatusPill, words } from "./PartnerUI";
import { ActionMessage } from "./StatusViews";
import { useAuth } from "../context/AuthContext";
import { useTab } from "../hooks/useTab";
import { apiFetch, getSocketUrl, getToken } from "../services/api";

const PAGES = {
  duty: ["On duty", <LayoutDashboard />, null, "On duty", "Booking requests and your current trip"],
  trips: ["Past trips", <History />, "Work", "Past trips", "Everything you have driven"],
  vehicle: ["My ambulance", <Truck />, "Work", "My ambulance", "Your vehicle and ambulance service"],
  blood: ["Blood donors", <Droplet />, "You", "Blood donors", "Find donors, or register as one"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);
const OVER = new Set(["completed", "cancelled", "rejected"]);

const NEXT_DRIVER_STATUS = {
  accepted: "on_the_way",
  on_the_way: "arrived",
  arrived: "patient_picked_up",
  patient_picked_up: "reached_hospital",
  reached_hospital: "completed",
};

const STATUS_ACTIONS = {
  on_the_way: "I am on the way",
  arrived: "I have arrived at the patient",
  patient_picked_up: "The patient is in the ambulance",
  reached_hospital: "We reached the hospital",
  completed: "Finish the trip",
};

/** A short reason typed in place, instead of a browser pop-up. */
function ReasonForm({ label, button, required = false, busy, onSubmit, onClose }) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="mt-3 space-y-3 rounded-xl border border-sc-border bg-sc-surface p-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(reason.trim());
      }}
    >
      <Field label={label}>
        <input autoFocus required={required} minLength={required ? 3 : undefined} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
      </Field>
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="rounded-full bg-sc-danger px-4 py-2 text-xs font-semibold text-white disabled:opacity-60">
          {button}
        </button>
        <button type="button" onClick={onClose} className={plainButton}>
          Back
        </button>
      </div>
    </form>
  );
}

export function AmbulanceDriverDashboard() {
  const { user } = useAuth();
  const [tab, go] = useTab(TABS);
  const [loaded, setLoaded] = useState(false);
  const [asking, setAsking] = useState(null); // booking id whose refusal or cancellation needs a reason
  const [driverInfo, setDriverInfo] = useState(null);
  const [ambulances, setAmbulances] = useState([]);
  const [bookings, setBookings] = useState([]);
  const [licenseNumber, setLicenseNumber] = useState("");
  const [busy, setBusy] = useState(false);
  // What this device shares its position for: null, { trip: bookingId } or { unit: ambulanceId } (waiting on duty).
  const [sharing, setSharing] = useState(null);
  const watching = Boolean(sharing?.trip);
  const onDuty = Boolean(sharing?.unit);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const watchRef = useRef(null);
  const pollRef = useRef(null);
  const lastSentRef = useRef(0);
  const lastFixRef = useRef(0);
  const [gpsInfo, setGpsInfo] = useState(null);
  const [gpsWarning, setGpsWarning] = useState("");

  const load = useCallback(async () => {
    const [profile, requests] = await Promise.all([
      apiFetch("/ambulance/driver/me"),
      apiFetch("/ambulance/bookings?scope=driver"),
    ]);
    setDriverInfo(profile.driver);
    setAmbulances(profile.ambulances || []);
    setBookings(requests.bookings || []);
  }, []);

  useEffect(() => {
    load()
      .catch((loadError) => setError(loadError.message || "Your driver screen could not be loaded."))
      .finally(() => setLoaded(true));
  }, [load]);

  useEffect(() => {
    const socket = io(getSocketUrl());
    // Join again after every reconnect, otherwise new requests would be missed.
    socket.on("connect", () => socket.emit("join_ambulance_driver_queue", { token: getToken() }));
    socket.on("new_ambulance_booking", () => {
      load().catch((loadError) => setError(loadError.message));
    });
    socket.on("ambulance_booking_update", ({ booking }) => {
      if (!booking?.id) return;
      setBookings((current) => [booking, ...current.filter((item) => item.id !== booking.id)]);
    });
    return () => socket.disconnect();
  }, [load]);

  const pendingBookings = bookings.filter((booking) => booking.status === "requested");
  const activeBooking = bookings.find((booking) => booking.driver_id === driverInfo?.id && !OVER.has(booking.status)) || null;
  const activeId = activeBooking?.id;
  const nextStatus = activeBooking ? NEXT_DRIVER_STATUS[activeBooking.status] : null;

  useEffect(() => {
    if (!activeId) return undefined;
    const socket = io(getSocketUrl());
    socket.on("connect", () => socket.emit("join_ambulance_booking", { booking_id: activeId, token: getToken() }));
    socket.on("ambulance_booking_update", ({ booking }) => {
      if (booking?.id === activeId) setBookings((current) => current.map((item) => (item.id === activeId ? booking : item)));
    });
    socket.on("ambulance_booking_location", (location) => {
      if (location.booking_id !== activeId) return;
      setBookings((current) => current.map((booking) => booking.id === activeId
        ? { ...booking, ambulance_lat: location.lat, ambulance_lng: location.lng, gps_label: location.gps_label }
        : booking));
    });
    return () => socket.disconnect();
  }, [activeId]);

  useEffect(() => () => {
    if (watchRef.current != null && navigator.geolocation?.clearWatch) {
      navigator.geolocation.clearWatch(watchRef.current);
    }
    if (pollRef.current != null) window.clearInterval(pollRef.current);
  }, []);

  // The patient may cancel while the driver is sharing: stop the GPS as soon as no trip is active.
  useEffect(() => {
    if (watching && !activeId) stopGps(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watching, activeId]);

  const refresh = async () => {
    setError("");
    try {
      await load();
    } catch (loadError) {
      setError(loadError.message);
    }
  };

  const registerDriver = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await apiFetch("/ambulance/drivers/register", {
        method: "POST",
        body: JSON.stringify({ full_name: user?.full_name, license_number: licenseNumber }),
      });
      setLicenseNumber("");
      setMessage("Sent. Your hospital checks your licence. After that you can take bookings.");
      await load();
    } catch (registerError) {
      setError(registerError.message || "Your licence could not be sent.");
    } finally {
      setBusy(false);
    }
  };

  const acceptRequest = async (booking) => {
    if (!window.confirm(`Accept ${booking.booking_id}? The patient is told that you are coming.`)) return;
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${booking.id}/accept`, { method: "POST" });
      setBookings((current) => [response.booking, ...current.filter((item) => item.id !== response.booking.id)]);
      setMessage(`You accepted ${response.booking.booking_id}. The patient now sees your name and vehicle.`);
      // The position was already shared while waiting; from now on it belongs to this trip.
      if (onDuty) startSharing({ trip: response.booking.id });
    } catch (acceptError) {
      setError(acceptError.message || "The booking could not be accepted.");
    } finally {
      setBusy(false);
    }
  };

  const rejectRequest = async (booking, reason) => {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${booking.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      setBookings((current) => current.map((item) => item.id === booking.id ? response.booking : item));
      setAsking(null);
    } catch (rejectError) {
      setError(rejectError.message || "The request could not be refused.");
    } finally {
      setBusy(false);
    }
  };

  const updateStatus = async (status) => {
    if (!activeBooking || !window.confirm(`${STATUS_ACTIONS[status]}?`)) return;
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${activeBooking.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setBookings((current) => current.map((item) => item.id === activeBooking.id ? response.booking : item));
      if (status === "completed") stopGps();
    } catch (statusError) {
      setError(statusError.message || "The trip could not be updated.");
    } finally {
      setBusy(false);
    }
  };

  const reportGpsStatus = (bookingId, status) =>
    apiFetch(`/ambulance/bookings/${bookingId}/gps-status`, { method: "POST", body: JSON.stringify({ status }) }).catch(() => {});

  // Sends one REAL fix from this device. Never re-sends an old fix and never invents a position.
  const sendFix = async (target, position) => {
    lastFixRef.current = Date.now();
    if (Date.now() - lastSentRef.current < 3000) return; // at most one fix every 3 s
    lastSentRef.current = Date.now();
    const c = position.coords;
    const fix = {
      lat: c.latitude,
      lng: c.longitude,
      speed_kmh: c.speed != null && Number.isFinite(c.speed) ? Math.min(160, Math.max(0, c.speed * 3.6)) : null,
      heading_deg: c.heading != null && Number.isFinite(c.heading) ? c.heading : null,
    };
    try {
      if (target.unit) {
        await apiFetch(`/ambulance/${target.unit}/location`, { method: "PUT", body: JSON.stringify({ ...fix, gps_source: "browser_gps" }) });
      } else {
        const response = await apiFetch(`/ambulance/bookings/${target.trip}/location`, {
          method: "PUT",
          body: JSON.stringify({
            ...fix,
            accuracy_m: Number.isFinite(c.accuracy) ? Math.min(c.accuracy, 50000) : null,
            recorded_at: new Date(position.timestamp || Date.now()).toISOString(),
          }),
        });
        setBookings((current) => current.map((booking) => booking.id === target.trip ? response.booking : booking));
      }
      setGpsInfo({ accuracy: c.accuracy, sentAt: Date.now() });
      setGpsWarning(c.accuracy > 100 ? `Weak GPS signal (about ${Math.round(c.accuracy)} m off). Move to open sky if you can.` : "");
    } catch (locationError) {
      if (target.trip && locationError.status === 409) {
        stopGps(null);
        setMessage("This trip has ended, so your position is no longer shared.");
        return;
      }
      setGpsWarning(`${locationError.message || "Position not sent."} The next position is tried again.`);
    }
  };

  const onGpsError = (target, geoError) => {
    const report = (status) => target.trip && reportGpsStatus(target.trip, status);
    if (geoError.code === 1) {
      setError("Location access is blocked. Allow it for this site in your browser, then try again.");
      report("permission_denied");
      stopGps(null);
    } else if (geoError.code === 2) {
      setGpsWarning("No GPS signal. Still trying...");
      report("unavailable");
    } else {
      setGpsWarning("GPS is slow to answer. Still trying...");
    }
  };

  // target: { trip: bookingId } while driving, { unit: ambulanceId } while waiting for a request.
  const startSharing = (target) => {
    if (!navigator.geolocation) {
      setError("This browser or device has no GPS, so your position cannot be shared.");
      if (target.trip) reportGpsStatus(target.trip, "unavailable");
      return;
    }
    stopGps(null);
    setError("");
    setGpsWarning("Waiting for the first GPS position...");
    setSharing(target);
    lastFixRef.current = Date.now();
    lastSentRef.current = 0;
    const options = { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 };
    watchRef.current = navigator.geolocation.watchPosition(
      (position) => sendFix(target, position),
      (geoError) => onGpsError(target, geoError),
      options
    );
    // A parked ambulance may not trigger watchPosition; ask again every 5 s on a trip, every minute while waiting.
    const every = target.trip ? 5000 : 60000;
    pollRef.current = window.setInterval(() => {
      if (Date.now() - lastFixRef.current > Math.max(20000, every * 1.5)) setGpsWarning("No GPS position for a while. Still trying...");
      if (Date.now() - lastSentRef.current >= every) {
        navigator.geolocation.getCurrentPosition(
          (position) => sendFix(target, position),
          (geoError) => onGpsError(target, geoError),
          options
        );
      }
    }, every);
  };

  function stopGps(reportForBookingId) {
    if (watchRef.current != null && navigator.geolocation?.clearWatch) {
      navigator.geolocation.clearWatch(watchRef.current);
    }
    watchRef.current = null;
    if (pollRef.current != null) window.clearInterval(pollRef.current);
    pollRef.current = null;
    if (reportForBookingId) reportGpsStatus(reportForBookingId, "stopped");
    setSharing(null);
    setGpsWarning("");
  }

  const myUnit = ambulances.find((unit) => !unit.is_mock_data && unit.is_verified) || null;

  const changeDuty = async (start) => {
    setBusy(true);
    setError("");
    try {
      await apiFetch(`/ambulance/${myUnit.id}/availability`, { method: "PATCH", body: JSON.stringify({ is_available: start }) });
      setAmbulances((rows) => rows.map((unit) => (unit.id === myUnit.id ? { ...unit, is_available: start } : unit)));
      if (start) startSharing({ unit: myUnit.id });
      else stopGps(null);
    } catch (dutyError) {
      setError(dutyError.message);
    } finally {
      setBusy(false);
    }
  };

  const cancelBooking = async (reason) => {
    if (!activeBooking) return;
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(`/ambulance/bookings/${activeBooking.id}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      setBookings((current) => current.map((item) => item.id === activeBooking.id ? response.booking : item));
      setAsking(null);
      stopGps();
    } catch (cancelError) {
      setError(cancelError.message || "The trip could not be cancelled.");
    } finally {
      setBusy(false);
    }
  };

  const driverReady = driverInfo?.is_verified && driverInfo?.is_active;
  const demoDriver = driverInfo?.verification_status === "simulated_demo";
  const canAccept = driverReady && onDuty && !activeBooking;
  const past = bookings.filter((booking) => booking.driver_id === driverInfo?.id && OVER.has(booking.status));
  const [, , , title, subtitle] = PAGES[tab];

  const gpsState = (
    <div className="rounded-2xl bg-sc-elevated p-3.5 text-xs">
      <p className="font-semibold">{watching ? "Your real position is shared with this patient" : onDuty ? "Your real position is shared while you wait" : "Your position is not shared"}</p>
      {sharing && gpsInfo && (
        <p className="mt-1 text-sc-muted">
          Last sent at {new Date(gpsInfo.sentAt).toLocaleTimeString("en-IN")}
          {Number.isFinite(gpsInfo.accuracy) ? `, exact to about ${Math.round(gpsInfo.accuracy)} m` : ""}
        </p>
      )}
      {gpsWarning && <p role="status" className="mt-1 font-medium text-sc-warning">{gpsWarning}</p>}
      {!sharing && activeBooking && <p className="mt-1 text-sc-muted">The patient sees "waiting for driver GPS" until you start. Sharing stops by itself when the trip ends.</p>}
    </div>
  );

  return (
    <DashboardShell
      title={title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] || undefined, badge: id === "duty" && driverReady ? pendingBookings.length || null : null }))}
      activeTab={tab}
      onTabChange={go}
    >
      <div className="space-y-5">
        <ActionMessage message={message ? { type: "success", text: message } : null} onClose={() => setMessage("")} />
        <ActionMessage message={error ? { type: "error", text: error } : null} onClose={() => setError("")} />

        {tab === "duty" && (
          <>
            {loaded && !driverInfo && (
              <div className="max-w-xl">
                <Card title="Register your driving licence">
                  <form onSubmit={registerDriver} className="space-y-3">
                    <p className="text-xs text-sc-muted">Your hospital checks the licence and links you to an ambulance. Only then can you take bookings.</p>
                    <Field label="Driving licence number">
                      <input required maxLength={40} value={licenseNumber} onChange={(event) => setLicenseNumber(event.target.value)} className={inputClass} />
                    </Field>
                    <button type="submit" disabled={busy} className={primaryButton}>{busy ? "Sending..." : "Send for review"}</button>
                  </form>
                </Card>
              </div>
            )}

            {driverInfo && !driverReady && (
              <div role="status" className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-sc-warning">
                <p className="font-semibold">{demoDriver ? "This is a simulated demo driver" : driverInfo.verification_status === "rejected" ? "Your licence was not verified" : "Your licence is being checked"}</p>
                <p className="mt-1">
                  {demoDriver
                    ? "It can never be verified or take real bookings. To show tracking in a presentation, sign in as the demo patient and start the SOS demonstration under Emergency Services."
                    : "You can take bookings after a hospital administrator has verified your licence."}
                </p>
              </div>
            )}

            {driverReady && !myUnit && (
              <div role="status" className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-sc-warning">
                <p className="font-semibold">You have no verified ambulance yet</p>
                <p className="mt-1">
                  Add your vehicle under "My ambulance", or ask your hospital to link one to you.
                </p>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-3 sm:gap-4">
              <MetricTile icon={<Ambulance className="h-5 w-5" />} tone="bg-sc-danger/10 text-sc-danger" value={driverReady ? pendingBookings.length : "–"} label="Requests waiting" note={driverReady ? "First driver to accept gets the trip" : "Shown after your licence is verified"} />
              <MetricTile icon={<CheckCircle2 className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={past.filter((b) => b.status === "completed").length} label="Trips finished" onClick={() => go("trips")} note="Open the list" />
              <MetricTile icon={<Truck className="h-5 w-5" />} value={myUnit?.vehicle_number || ambulances[0]?.vehicle_number || "None"} label="Your ambulance" note={myUnit ? "Verified" : ambulances[0]?.is_mock_data ? "Demo vehicle" : ambulances[0] ? "Not verified yet" : "Not linked yet"} onClick={() => go("vehicle")} />
            </div>

            {driverReady && myUnit && !activeBooking && (
              <Card title={onDuty ? "You are on duty" : "You are off duty"}>
                <div className="space-y-4">
                  <p className="text-xs text-sc-muted">While you are on duty this device sends its position, so that the nearest ambulance can be found. Keep this page open.</p>
                  {gpsState}
                  <button type="button" disabled={busy} onClick={() => changeDuty(!onDuty)} className={onDuty ? plainButton : primaryButton}>
                    <Power className="mr-1.5 inline h-4 w-4" /> {onDuty ? "Go off duty" : "Go on duty"}
                  </button>
                </div>
              </Card>
            )}

            {activeBooking && (
              <div className="grid gap-5 xl:grid-cols-12">
                <div className="xl:col-span-5">
                  <Card title="Your trip now" action={<StatusPill status={activeBooking.status} />}>
                    <div className="space-y-4">
                      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-xs">
                        {[
                          ["Booking", activeBooking.booking_id],
                          ["Emergency", words(activeBooking.emergency_type)],
                          ["Pick up at", activeBooking.pickup_address],
                          ["Take to", activeBooking.destination_hospital_name],
                          ["Vehicle", activeBooking.vehicle_number],
                        ].map(([label, value]) => (
                          <React.Fragment key={label}>
                            <dt className="text-sc-muted">{label}</dt>
                            <dd className="min-w-0 break-words font-semibold">{value}</dd>
                          </React.Fragment>
                        ))}
                      </dl>
                      {nextStatus && (
                        <button type="button" disabled={busy} onClick={() => updateStatus(nextStatus)} className="w-full rounded-full bg-sc-primary px-4 py-3 text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-50">
                          {STATUS_ACTIONS[nextStatus]}
                        </button>
                      )}
                      {gpsState}
                      <div className="flex flex-wrap gap-2">
                        {watching ? (
                          <button type="button" onClick={() => stopGps(activeBooking.id)} className={plainButton}>Stop sharing my position</button>
                        ) : (
                          <button type="button" disabled={!driverReady} onClick={() => startSharing({ trip: activeBooking.id })} className="inline-flex items-center gap-1.5 rounded-full bg-sc-success px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">
                            <Crosshair className="h-3.5 w-3.5" /> Share my position
                          </button>
                        )}
                        <button type="button" disabled={busy} onClick={() => setAsking(asking === activeBooking.id ? null : activeBooking.id)} className={`${plainButton} text-sc-danger`}>Cancel the trip</button>
                      </div>
                      {asking === activeBooking.id && <ReasonForm label="Why do you cancel? The patient can read this." button="Cancel the trip" required busy={busy} onSubmit={cancelBooking} onClose={() => setAsking(null)} />}
                      <DispatchTimeline status={activeBooking.status} timeline={(activeBooking.history || []).map((event) => ({ status: event.status, label: words(event.status), note: event.note, timestamp: event.created_at }))} />
                    </div>
                  </Card>
                </div>
                <div className="xl:col-span-7">
                  <AmbulanceBookingMap booking={activeBooking} heightClass="h-[420px] sm:h-[520px]" />
                </div>
              </div>
            )}

            <Card title={`Requests (${driverReady ? pendingBookings.length : 0})`} action={<button type="button" onClick={refresh} className={plainButton}>Refresh</button>}>
              {driverReady && pendingBookings.length > 0 && !canAccept && (
                <p className="mb-3 text-xs text-sc-warning">{activeBooking ? "Finish your trip before you accept another one." : "Go on duty to accept a request."}</p>
              )}
              <ul className="grid gap-3 lg:grid-cols-2">
                {(driverReady ? pendingBookings : []).map((booking) => (
                  <li key={booking.id} className="rounded-2xl border border-sc-border bg-sc-elevated p-4 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold">{words(booking.emergency_type)}</p>
                      <span className="text-[11px] text-sc-muted">{formatWhen(booking.created_at)}</span>
                    </div>
                    <p className="mt-2"><span className="text-sc-muted">From</span> {booking.pickup_address}</p>
                    <p className="mt-1"><span className="text-sc-muted">To</span> {booking.destination_hospital_name}</p>
                    <div className="mt-3 flex gap-2">
                      <button type="button" disabled={!canAccept || busy} onClick={() => acceptRequest(booking)} className="flex-1 rounded-full bg-sc-success px-3 py-2 font-semibold text-white disabled:opacity-40">Accept</button>
                      <button type="button" disabled={busy} onClick={() => setAsking(asking === booking.id ? null : booking.id)} className={`flex-1 ${plainButton}`}>Refuse</button>
                    </div>
                    {asking === booking.id && <ReasonForm label="Reason (optional)" button="Refuse this request" busy={busy} onSubmit={(reason) => rejectRequest(booking, reason)} onClose={() => setAsking(null)} />}
                  </li>
                ))}
              </ul>
              {(!driverReady || pendingBookings.length === 0) && <p className="text-xs text-sc-muted">{loaded ? "No requests are waiting." : "Loading..."}</p>}
            </Card>
            <p className="px-1 text-xs text-sc-muted">SMARTCARE is a student prototype, not an official emergency service. In a real emergency call 112.</p>
          </>
        )}

        {tab === "trips" && (
          <Card title={`Past trips (${past.length})`}>
            <ul className="divide-y divide-sc-border text-xs">
              {past.map((booking) => (
                <li key={booking.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{booking.destination_hospital_name}</span>
                    <span className="text-sc-muted">
                      {words(booking.emergency_type)}, {formatWhen(booking.completed_at || booking.updated_at)}, {booking.vehicle_number}
                    </span>
                  </span>
                  <StatusPill status={booking.status} />
                </li>
              ))}
              {past.length === 0 && <li className="py-4 text-sc-muted">{loaded ? "You have not driven a trip yet." : "Loading..."}</li>}
            </ul>
          </Card>
        )}

        {tab === "vehicle" && (
          <div className="grid items-start gap-5 lg:grid-cols-2 xl:grid-cols-3">
            <Card title={`Your ambulances (${ambulances.length})`}>
              <ul className="space-y-2.5 text-xs">
                {ambulances.map((unit) => (
                  <li key={unit.id} className="flex items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3.5">
                    <span className="text-sm font-semibold">{unit.vehicle_number}</span>
                    {unit.is_mock_data ? <DemoTag show /> : <StatusPill status={unit.is_verified ? "verified" : "pending"} label={unit.is_verified ? "Verified" : "Not verified yet"} />}
                  </li>
                ))}
                {ambulances.length === 0 && <li className="text-sc-muted">{loaded ? "No ambulance is linked to you." : "Loading..."}</li>}
              </ul>
            </Card>
            {driverInfo && !demoDriver ? (
              <>
                <VehicleForm onDone={load} />
                <ServiceForm onDone={load} />
              </>
            ) : (
              loaded && <p className="text-xs text-sc-muted">{demoDriver ? "The simulated demo driver cannot add vehicles." : "Register your driving licence first."}</p>
            )}
          </div>
        )}

        {tab === "blood" && <BloodDonors />}
        {tab === "notifications" && <NotificationsPanel />}
        {tab === "account" && <AccountProfilePanel />}
      </div>
    </DashboardShell>
  );
}
