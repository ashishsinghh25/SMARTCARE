import React, { useState } from "react";
import { apiFetch } from "../services/api";
import { Card, DemoTag, Field, inputClass, plainButton, primaryButton, StatusPill, useAction, words } from "./PartnerUI";
import { timeAgo } from "./NotificationBell";
import { ActionMessage, useApiResource } from "./StatusViews";

// Ambulances of a fleet: the list of vehicles, and the forms to add a service, a driver or a vehicle.
// The backend decides who may do what: hospital administrators manage their own fleet, drivers their
// own vehicle, other staff only look.

const VEHICLE_TYPES = [
  ["ALS (Advanced Life Support)", "Advanced life support (ALS)"],
  ["BLS (Basic Life Support)", "Basic life support (BLS)"],
  ["Cardiac ICU Mobile Unit", "Mobile cardiac ICU"],
  ["Trauma & Rescue", "Trauma and rescue"],
  ["Neonatal NICU", "Newborn care (NICU)"],
];

const post = (path, body) => apiFetch(path, { method: "POST", body: JSON.stringify(body) });

/** units: rows of /ambulance/available. canManage: shows the buttons the backend allows for this user. */
export function UnitList({ units, canManage = false, reload, title = "Ambulances", emptyText = "No ambulances yet." }) {
  const { busy, message, setMessage, run } = useAction(reload);
  const toggle = (unit) =>
    run(
      () => apiFetch(`/ambulance/${unit.id}/availability`, { method: "PATCH", body: JSON.stringify({ is_available: !unit.is_available }) }),
      `${unit.vehicle_number} is now ${unit.is_available ? "not available" : "available"}.`
    );
  const moveDemo = (unit) =>
    run(
      () => apiFetch(`/ambulance/${unit.id}/location`, { method: "PUT", body: JSON.stringify({ lat: (unit.lat || 12.97) + 0.0012, lng: (unit.lng || 77.63) + 0.0012, gps_source: "simulated_demo" }) }),
      `The simulated position of ${unit.vehicle_number} was moved a little.`
    );

  return (
    <Card title={`${title} (${units.length})`}>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <ul className="space-y-2.5 text-xs">
        {units.map((unit) => (
          <li key={unit.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3.5">
            <div className="min-w-0">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                {unit.vehicle_number}
                <StatusPill status={unit.is_available ? "available" : "busy"} label={unit.is_available ? "Available" : "Not available"} />
                <DemoTag show={unit.is_mock_data} />
              </p>
              <p className="mt-0.5 text-sc-muted">{[unit.ambulance_type, unit.service_provider_name, unit.station_area].filter((v) => v && v !== "Information not available").join(", ")}</p>
              <p className="text-sc-muted">
                {unit.lat == null
                  ? "No position received yet"
                  : `${unit.is_mock_data ? "Simulated position" : "Position"}${unit.last_gps_update && unit.last_gps_update !== "Information not available" ? `, updated ${timeAgo(unit.last_gps_update)}` : ""}`}
                {!unit.is_mock_data && !unit.is_verified ? ". Not verified yet" : ""}
              </p>
            </div>
            {canManage && (
              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={busy || Boolean(unit.current_trip_id)} onClick={() => toggle(unit)} className={plainButton}>
                  {unit.is_available ? "Set not available" : "Set available"}
                </button>
                {unit.is_mock_data && (
                  <button type="button" disabled={busy} onClick={() => moveDemo(unit)} className={plainButton}>
                    Move (demo)
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
        {units.length === 0 && <li className="text-sc-muted">{emptyText}</li>}
      </ul>
    </Card>
  );
}

const EMPTY_SERVICE = { organization_name: "", registration_number: "", contact_phone: "", city: "" };

export function ServiceForm({ onDone }) {
  const [form, setForm] = useState(EMPTY_SERVICE);
  const { busy, message, setMessage, run } = useAction(onDone);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  return (
    <Card title="Add an ambulance service">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          if (await run(() => post("/ambulance/providers/register", form), "Sent. An administrator checks the service before its vehicles can take bookings.")) setForm(EMPTY_SERVICE);
        }}
      >
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <Field label="Name of the service">
          <input required minLength={3} maxLength={160} value={form.organization_name} onChange={set("organization_name")} className={inputClass} />
        </Field>
        <Field label="Registration number">
          <input maxLength={80} value={form.registration_number} onChange={set("registration_number")} className={inputClass} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Phone">
            <input type="tel" maxLength={20} value={form.contact_phone} onChange={set("contact_phone")} className={inputClass} />
          </Field>
          <Field label="City">
            <input maxLength={80} value={form.city} onChange={set("city")} className={inputClass} />
          </Field>
        </div>
        <button type="submit" disabled={busy} className={primaryButton}>
          {busy ? "Sending..." : "Send for review"}
        </button>
      </form>
    </Card>
  );
}

/** For hospital administrators; a driver registers on the driver screen. */
export function DriverForm({ hospitalId, onDone }) {
  const [form, setForm] = useState({ full_name: "", license_number: "" });
  const { busy, message, setMessage, run } = useAction(onDone);
  return (
    <Card title="Add a driver">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          if (await run(() => post("/ambulance/drivers/register", { ...form, hospital_id: hospitalId }), `${form.full_name} was added. Verify the licence in the list of drivers.`)) setForm({ full_name: "", license_number: "" });
        }}
      >
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <Field label="Driver's full name">
          <input required minLength={2} maxLength={120} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className={inputClass} />
        </Field>
        <Field label="Driving licence number">
          <input required maxLength={40} value={form.license_number} onChange={(e) => setForm({ ...form, license_number: e.target.value })} className={inputClass} />
        </Field>
        <p className="text-xs text-sc-muted">To accept bookings on a phone, the driver must register an own account with your staff code instead.</p>
        <button type="submit" disabled={busy} className={primaryButton}>
          {busy ? "Saving..." : "Add driver"}
        </button>
      </form>
    </Card>
  );
}

export const currentPosition = () =>
  new Promise((resolve, reject) => {
    if (!navigator.geolocation) reject(new Error("This browser cannot find your position."));
    else navigator.geolocation.getCurrentPosition(resolve, () => reject(new Error("Your position could not be read. Allow location access, or remove the tick.")), { timeout: 10000 });
  });

const EMPTY_VEHICLE = { vehicle_number: "", ambulance_type: VEHICLE_TYPES[0][0], provider_id: "", station_area: "", contact_phone: "", driver_id: "" };

/** drivers: pass a list to choose from (administrators); leave it out when a driver adds the own vehicle. */
export function VehicleForm({ drivers = null, hospitalId, onDone }) {
  const [form, setForm] = useState(EMPTY_VEHICLE);
  const [here, setHere] = useState(false);
  const { busy, message, setMessage, run } = useAction(onDone);
  // Demo services and services that are only listed from public sources cannot own a vehicle here.
  const services = useApiResource("/ambulance/providers", { select: (r) => (r.providers || []).filter((p) => !p.is_public_listing && !p.is_mock_data) });
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    const ok = await run(async () => {
      const position = here ? await currentPosition() : null;
      const coords = position ? { lat: position.coords.latitude, lng: position.coords.longitude } : {};
      return post("/ambulance/register", { ...form, ...coords, ...(hospitalId ? { hospital_id: hospitalId } : {}) });
    }, "The vehicle was added.");
    if (ok) setForm(EMPTY_VEHICLE);
  };

  return (
    <Card title="Add a vehicle">
      <form className="space-y-3" onSubmit={submit}>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Number plate">
            <input required maxLength={40} value={form.vehicle_number} onChange={set("vehicle_number")} className={inputClass} />
          </Field>
          <Field label="Type">
            <select value={form.ambulance_type} onChange={set("ambulance_type")} className={inputClass}>
              {VEHICLE_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Ambulance service">
          <select value={form.provider_id} onChange={set("provider_id")} className={inputClass}>
            <option value="">None yet</option>
            {(services.data || []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.organization_name} ({p.is_verified ? "verified" : words(p.verification_status).toLowerCase()})
              </option>
            ))}
          </select>
        </Field>
        {drivers && (
          <Field label="Driver">
            <select value={form.driver_id} onChange={set("driver_id")} className={inputClass}>
              <option value="">Choose later</option>
              {drivers.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.is_verified ? "verified" : "not verified"})
                </option>
              ))}
            </select>
          </Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Where it usually stands">
            <input maxLength={120} value={form.station_area} onChange={set("station_area")} className={inputClass} />
          </Field>
          <Field label="Phone in the vehicle">
            <input type="tel" maxLength={20} value={form.contact_phone} onChange={set("contact_phone")} className={inputClass} />
          </Field>
        </div>
        <label className="flex items-start gap-2 text-xs">
          <input type="checkbox" checked={here} onChange={(e) => setHere(e.target.checked)} className="mt-0.5" /> The ambulance is next to me now: save my position as its position
        </label>
        <p className="text-xs text-sc-muted">A vehicle can take bookings only when its ambulance service and its driver are verified.</p>
        <button type="submit" disabled={busy} className={primaryButton}>
          {busy ? "Saving..." : "Add vehicle"}
        </button>
      </form>
    </Card>
  );
}
