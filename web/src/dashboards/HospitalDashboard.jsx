import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Ambulance, ArrowRight, BedDouble, BellRing, Building2, CalendarCheck, Crosshair, LayoutDashboard, Stethoscope, TicketCheck, UserCog, Users } from "lucide-react";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { DoctorPicture } from "../components/Avatar";
import { BarList, countByBucket, RangePicker, timeBuckets, TrendChart } from "../components/Charts";
import { DashboardShell } from "../components/DashboardShell";
import { currentPosition, DriverForm, ServiceForm, UnitList, VehicleForm } from "../components/Fleet";
import { HospitalAmbulanceBookings } from "../components/HospitalAmbulanceBookings";
import { OfferCheck } from "../components/OfferCheck";
import { Card, DemoTag, Field, inputClass, LoadProblems, localDay, MetricTile, NotificationsPanel, plainButton, primaryButton, rupees, StatusPill, useAction, visitTime, words } from "../components/PartnerUI";
import { ActionMessage, useApiResource } from "../components/StatusViews";
import { useTab } from "../hooks/useTab";
import { apiFetch } from "../services/api";

const PAGES = {
  overview: ["Dashboard", <LayoutDashboard />, null, "Dashboard", "Your hospital today"],
  appointments: ["Appointments", <CalendarCheck />, "Daily work", "Appointments", "Every visit booked at your hospital"],
  ambulance: ["Ambulances", <Ambulance />, "Daily work", "Ambulances", "Ambulances on their way to you, and your drivers"],
  team: ["Doctors and staff", <Users />, "Hospital", "Doctors and staff", "Who works at your hospital"],
  facility: ["Hospital profile", <Building2 />, "Hospital", "Hospital profile", "What patients see about your hospital"],
  benefits: ["Offers", <TicketCheck />, "Hospital", "Offers", "Check a patient's code and manage your offers"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);
const CLOSED = new Set(["cancelled", "completed", "rejected", "no_show"]);
const BOOKING_OVER = new Set(["completed", "cancelled", "rejected"]);
const linkButton = "inline-flex items-center gap-1 text-xs font-semibold text-sc-primary hover:underline";

const send = (method, path, body) => apiFetch(path, { method, body: JSON.stringify(body) });
/** "confirmed" only means booked; the doctor still has to accept. */
const visitStatus = (a) => (a.status === "confirmed" ? (a.doctor_response === "accepted" ? "Accepted" : "Waiting for the doctor") : words(a.status));
const visitTone = (a) => (a.status === "confirmed" && a.doctor_response !== "accepted" ? "pending" : a.status);

function VisitRow({ appointment: a }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3 text-xs">
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold">{a.patient_name || "Patient"}</span>
        <span className="block text-sc-muted">
          {a.doctor_name}
          {a.department ? `, ${a.department}` : ""}
        </span>
      </span>
      <span className="flex items-center gap-3">
        <span className="tabular-nums text-sc-muted">{visitTime(a)}</span>
        <StatusPill status={visitTone(a)} label={visitStatus(a)} />
      </span>
    </li>
  );
}

function BedStatus({ hospital, reload }) {
  const [text, setText] = useState("");
  const { busy, message, setMessage, run } = useAction(reload);
  useEffect(() => setText(hospital?.live_bed_capacity || ""), [hospital?.live_bed_capacity]);
  return (
    <Card title="Free beds right now">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          run(() => send("PUT", `/hospitals/${hospital.id}/availability`, { live_bed_capacity: text.trim() }), "Published. Patients see this on your page.");
        }}
      >
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <Field label="Only enter numbers you know are right">
          <input required maxLength={200} value={text} onChange={(e) => setText(e.target.value)} placeholder="For example: 4 ICU and 12 general beds free" className={inputClass} />
        </Field>
        <button type="submit" disabled={busy || !hospital?.id || !text.trim()} className={primaryButton}>
          <BedDouble className="mr-1.5 inline h-4 w-4" /> Publish
        </button>
      </form>
    </Card>
  );
}

function Overview({ data, loaded, bookings, reload, go }) {
  const [range, setRange] = useState("3M");
  const buckets = useMemo(() => timeBuckets(range), [range]);
  const appointments = data?.appointments || [];
  const doctors = data?.doctors || [];
  const today = localDay();
  const open = appointments.filter((a) => a.appointment_date >= today && !CLOSED.has(a.status)).sort((a, b) => `${a.appointment_date}${a.slot_time}`.localeCompare(`${b.appointment_date}${b.slot_time}`));
  const dates = (rows) => rows.map((r) => r.created_at).filter(Boolean);
  const incoming = bookings.filter((b) => !BOOKING_OVER.has(b.status));
  const n = (value) => (loaded ? value : "–");
  const byStatus = Object.entries(appointments.reduce((sum, a) => ({ ...sum, [visitStatus(a)]: (sum[visitStatus(a)] || 0) + 1 }), {}));

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <MetricTile icon={<CalendarCheck className="h-5 w-5" />} value={n(open.filter((a) => a.appointment_date === today).length)} label="Appointments today" note={`${open.length} still to come in total`} onClick={() => go("appointments")} />
        <MetricTile icon={<Stethoscope className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={n(doctors.length)} label={doctors.length === 1 ? "Doctor" : "Doctors"} note={`${doctors.filter((d) => d.is_verified && !d.is_simulated).length} verified`} onClick={() => go("team")} />
        <MetricTile icon={<Ambulance className="h-5 w-5" />} tone="bg-sc-danger/10 text-sc-danger" value={n(incoming.length)} label="Ambulance bookings" note={`${incoming.filter((b) => b.driver_id).length} accepted by a driver`} onClick={() => go("ambulance")} />
        <MetricTile icon={<BedDouble className="h-5 w-5" />} tone="bg-sc-secondary/10 text-sc-secondary" value={data?.hospital?.live_bed_capacity ? "Published" : "Not set"} label="Free beds" note={data?.hospital?.live_bed_capacity || "Patients see nothing yet"} />
      </div>

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-7 [&>section]:h-full">
          <Card title="New bookings" action={<RangePicker value={range} onChange={setRange} />}>
            <TrendChart
              name="New bookings"
              buckets={buckets}
              series={[
                { label: "Appointments", values: countByBucket(buckets, dates(appointments)) },
                { label: "Ambulance bookings", values: countByBucket(buckets, dates(bookings)) },
              ]}
              height={280}
              emptyText={loaded ? "Nothing was booked in this period." : "Loading..."}
            />
          </Card>
        </div>
        <div className="xl:col-span-5 [&>section]:h-full">
          <Card
            title="Next appointments"
            action={
              <button type="button" className={linkButton} onClick={() => go("appointments")}>
                View all <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            <ul className="space-y-2.5">
              {open.slice(0, 4).map((a) => (
                <VisitRow key={a.id} appointment={a} />
              ))}
              {open.length === 0 && <li className="rounded-2xl bg-sc-elevated p-4 text-xs text-sc-muted">{loaded ? "Nothing is booked for the coming days." : "Loading..."}</li>}
            </ul>
          </Card>
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        <BedStatus hospital={data?.hospital} reload={reload} />
        <Card title="Appointments by status">
          <BarList rows={byStatus} emptyText={loaded ? "No appointments yet." : "Loading..."} />
        </Card>
        <InviteCode hospital={data?.hospital} />
      </div>
    </div>
  );
}

function InviteCode({ hospital }) {
  return (
    <Card title="Staff code">
      <p className="text-2xl font-bold tracking-wider text-sc-primary">{hospital?.invite_code || "None"}</p>
      <p className="mt-2 text-xs text-sc-muted">
        {hospital?.invite_code
          ? "Nurses, lab staff and ambulance drivers enter this code when they register. Give it only to people who work for you."
          : "This account has no staff code. The simulated demo hospital does not show one, because its sign-in is public."}
      </p>
    </Card>
  );
}

function Appointments({ data, loaded, reload }) {
  const [filter, setFilter] = useState("open");
  const [text, setText] = useState("");
  const today = localDay();
  const match = {
    open: (a) => !CLOSED.has(a.status) && a.appointment_date >= today,
    today: (a) => a.appointment_date === today,
    past: (a) => a.status === "completed" || (!CLOSED.has(a.status) && a.appointment_date < today),
    cancelled: (a) => ["cancelled", "rejected", "no_show"].includes(a.status),
    all: () => true,
  };
  const rows = (data?.appointments || [])
    .filter(match[filter])
    .filter((a) => `${a.patient_name} ${a.doctor_name} ${a.department}`.toLowerCase().includes(text.trim().toLowerCase()))
    .sort((a, b) => `${b.appointment_date}${b.slot_time}`.localeCompare(`${a.appointment_date}${a.slot_time}`) * (filter === "open" ? -1 : 1));
  return (
    <Card
      title={`Appointments (${rows.length})`}
      action={
        <button type="button" onClick={reload} className={plainButton}>
          Refresh
        </button>
      }
    >
      <div className="flex flex-wrap gap-2 text-xs">
        <input type="search" aria-label="Search appointments" value={text} onChange={(e) => setText(e.target.value)} placeholder="Patient, doctor or department" className="min-w-[200px] flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 outline-none focus:border-sc-primary" />
        <select aria-label="Which appointments" value={filter} onChange={(e) => setFilter(e.target.value)} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2">
          <option value="open">Still to come</option>
          <option value="today">Today</option>
          <option value="past">Past</option>
          <option value="cancelled">Cancelled</option>
          <option value="all">All</option>
        </select>
      </div>
      <ul className="mt-4 space-y-2.5">
        {rows.slice(0, 100).map((a) => (
          <VisitRow key={a.id} appointment={a} />
        ))}
        {rows.length === 0 && <li className="py-6 text-center text-xs text-sc-muted">{loaded ? "No appointments here." : "Loading..."}</li>}
      </ul>
      <p className="mt-4 text-xs text-sc-muted">Doctors accept, move or complete their own appointments. Patients are told about every change.</p>
    </Card>
  );
}

function Drivers({ drivers, reload }) {
  const { busy, message, setMessage, run } = useAction(reload);
  const decide = (driver, decision) =>
    window.confirm(decision === "verified" ? `Did you check the driving licence of ${driver.full_name}?` : `Refuse ${driver.full_name}?`) &&
    run(() => send("PATCH", `/ambulance/drivers/${driver.id}/verify`, { decision }), `${driver.full_name} is ${decision === "verified" ? "verified" : "not verified"}.`);
  return (
    <Card title={`Ambulance drivers (${drivers.length})`}>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <ul className="space-y-2.5 text-xs">
        {drivers.map((d) => (
          <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3">
            <span>
              <span className="block text-sm font-semibold">{d.full_name}</span>
              <span className="text-sc-muted">Licence {d.license_number}</span>
            </span>
            <span className="flex flex-wrap items-center gap-2">
              {d.verification_status === "simulated_demo" ? <DemoTag show /> : <StatusPill status={d.verification_status} />}
              {!d.is_verified && d.verification_status !== "simulated_demo" && (
                <>
                  <button type="button" disabled={busy} onClick={() => decide(d, "verified")} className={primaryButton}>
                    Verify
                  </button>
                  {d.verification_status !== "rejected" && (
                    <button type="button" disabled={busy} onClick={() => decide(d, "rejected")} className={plainButton}>
                      Refuse
                    </button>
                  )}
                </>
              )}
            </span>
          </li>
        ))}
        {drivers.length === 0 && <li className="text-sc-muted">No drivers yet. They appear here after they register with your staff code.</li>}
      </ul>
    </Card>
  );
}

function Demonstrations({ trips }) {
  return (
    <Card title="SOS demonstrations" action={<DemoTag show />}>
      <ul className="space-y-2.5 text-xs">
        {trips.map((t) => (
          <li key={t.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3">
            <span>
              <span className="block text-sm font-semibold">{t.vehicle_number}</span>
              <span className="text-sc-muted">
                {words(t.category)}, {words(t.status).toLowerCase()}
              </span>
            </span>
            <span className="font-semibold">about {t.eta_minutes} min</span>
          </li>
        ))}
        {trips.length === 0 && <li className="text-sc-muted">No demonstration is running.</li>}
      </ul>
      <p className="mt-3 text-xs text-sc-muted">A patient can try out the SOS button. These ambulances are simulated: nobody is on the way.</p>
    </Card>
  );
}

const EMPTY_DOCTOR = { full_name: "", medical_registration_number: "", qualification: "", specialty: "", experience_years: "", consultation_fee_inr: "" };

function Team({ data, facility, facilityId, reload }) {
  const [form, setForm] = useState(EMPTY_DOCTOR);
  const { busy, message, setMessage, run } = useAction(reload);
  const accounts = data?.doctors || [];
  const listed = facility?.doctors || [];
  const staff = data?.staff || [];
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  const add = async (e) => {
    e.preventDefault();
    // Empty boxes are left out: nothing is invented for the doctor.
    const doctor = Object.fromEntries(Object.entries(form).filter(([, value]) => String(value).trim() !== ""));
    if (await run(() => send("PUT", `/hfr/hospitals/${facilityId}`, { add_doctor: doctor }), `${form.full_name} was added to your hospital page as not verified.`)) setForm(EMPTY_DOCTOR);
  };
  const verify = (d) =>
    window.confirm(`Did you check the registration number of ${d.full_name} in the register of the medical council?`) && run(() => send("PATCH", `/doctors/${d.id}/verify`, {}), `${d.full_name} is verified and can be booked.`);

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <div className="grid items-start gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-7">
          <Card title={`Doctors patients can book (${accounts.length})`}>
            <ul className="space-y-2.5 text-xs">
              {accounts.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3">
                  <span className="flex items-center gap-3">
                    <DoctorPicture id={d.id} name={d.full_name} className="h-11 w-11 text-sm" />
                    <span>
                      <span className="block text-sm font-semibold">{d.full_name}</span>
                      <span className="text-sc-muted">
                        {[d.speciality, d.qualifications, `registration ${d.medical_registration_number || "not given"}`].filter(Boolean).join(", ")}
                      </span>
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {d.is_simulated ? <DemoTag show /> : <StatusPill status={d.verification_status} />}
                    {!d.is_simulated && !d.is_verified && (
                      <button type="button" disabled={busy} onClick={() => verify(d)} className={primaryButton}>
                        Verify
                      </button>
                    )}
                  </span>
                </li>
              ))}
              {accounts.length === 0 && <li className="text-sc-muted">No doctor has registered with your hospital yet.</li>}
            </ul>
          </Card>
          {listed.length > 0 && (
            <Card title={`Doctors on your hospital page (${listed.length})`}>
              <ul className="divide-y divide-sc-border text-xs">
                {listed.map((d) => (
                  <li key={d.id} className="flex items-center justify-between gap-3 py-2.5">
                    <span>
                      <span className="block font-semibold">{d.full_name}</span>
                      <span className="text-sc-muted">{[d.specialty, d.qualification].filter(Boolean).join(", ")}</span>
                    </span>
                    <StatusPill status={d.is_verified ? "verified" : "pending"} label={d.is_verified ? "Verified" : "Not verified"} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card title={`Staff (${staff.length})`}>
            <ul className="divide-y divide-sc-border text-xs">
              {staff.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-3 py-2.5">
                  <span className="font-semibold">{s.full_name || "Staff member"}</span>
                  <span className="text-sc-muted">{words(s.staff_subrole || "staff")}</span>
                </li>
              ))}
              {staff.length === 0 && <li className="text-sc-muted">Nobody has used your staff code yet.</li>}
            </ul>
          </Card>
        </div>
        <div className="space-y-5 xl:col-span-5">
          <InviteCode hospital={data?.hospital} />
          <Card title="Add a doctor to your page">
            {facilityId ? (
              <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
                <Field label="Full name">
                  <input required minLength={3} maxLength={120} value={form.full_name} onChange={set("full_name")} className={inputClass} />
                </Field>
                <Field label="Registration number">
                  <input required maxLength={60} value={form.medical_registration_number} onChange={set("medical_registration_number")} className={inputClass} />
                </Field>
                <Field label="Qualification">
                  <input maxLength={120} value={form.qualification} onChange={set("qualification")} placeholder="MBBS, MD" className={inputClass} />
                </Field>
                <Field label="Speciality">
                  <input required maxLength={120} value={form.specialty} onChange={set("specialty")} className={inputClass} />
                </Field>
                <Field label="Years of experience">
                  <input type="number" min={0} max={70} value={form.experience_years} onChange={set("experience_years")} className={inputClass} />
                </Field>
                <Field label="Fee per visit (₹)">
                  <input type="number" min={0} max={100000} value={form.consultation_fee_inr} onChange={set("consultation_fee_inr")} className={inputClass} />
                </Field>
                <p className="text-xs text-sc-muted sm:col-span-2">Patients can book a doctor only after the doctor has registered and was verified.</p>
                <button type="submit" disabled={busy} className={`${primaryButton} justify-self-start`}>
                  {busy ? "Saving..." : "Add doctor"}
                </button>
              </form>
            ) : (
              <p className="text-xs text-sc-muted">Register your hospital first, under "Hospital profile".</p>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

/** Where the hospital is. Without it no ambulance can be sent there, so it is asked for and never guessed. */
function PositionFields({ value, onChange, onError }) {
  const set = (key) => (e) => onChange({ ...value, [key]: e.target.value });
  const here = async () => {
    try {
      const { coords } = await currentPosition();
      onChange({ latitude: coords.latitude.toFixed(6), longitude: coords.longitude.toFixed(6) });
    } catch (err) {
      onError({ type: "error", text: err.message.replace(", or remove the tick", ", or type the numbers") });
    }
  };
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-3">
        <Field label="Latitude">
          <input type="number" step="any" min={-90} max={90} placeholder="13.07" value={value.latitude} onChange={set("latitude")} className={inputClass} />
        </Field>
        <Field label="Longitude">
          <input type="number" step="any" min={-180} max={180} placeholder="77.50" value={value.longitude} onChange={set("longitude")} className={inputClass} />
        </Field>
      </div>
      <button type="button" onClick={here} className={plainButton}>
        <Crosshair className="mr-1 inline h-3.5 w-3.5" /> I am at the hospital now, use my position
      </button>
    </div>
  );
}

const EMPTY_FACILITY = { name: "", hfr_facility_id: "", facility_type: "Multi-Specialty Hospital", ownership_type: "Private", address: "", state: "", district: "", city: "", pincode: "", phone: "", specialties: "" };

const CLAIM_STATE = { pending: "waits for the administrator", approved: "was approved", rejected: "was not approved" };

/** The hospital is already in the public list: ask to manage that entry instead of adding it twice. */
function ClaimListedHospital({ hospitalId, name, onSent, onCancel }) {
  const [form, setForm] = useState({ position: "", proof_url: "", message: "" });
  const { busy, message, setMessage, run } = useAction();
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    if (await run(() => send("POST", `/hfr/hospitals/${hospitalId}/claim`, form))) onSent();
  };
  return (
    <Card title="Your hospital is already in the list">
      <form onSubmit={submit} className="max-w-xl space-y-3">
        <p className="text-xs text-sc-muted">
          {name} was added from a public source. You do not have to add it again: ask to manage the entry. An administrator checks your proof first.{" "}
          <Link to={`/hospitals/${hospitalId}`} target="_blank" className="font-semibold text-sc-primary hover:underline">
            See the entry
          </Link>
        </p>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <Field label="Your position at the hospital">
          <input required maxLength={80} value={form.position} onChange={set("position")} className={inputClass} />
        </Field>
        <Field label="Link that shows you work there (https), for example the hospital's website">
          <input type="url" required pattern="https://.*" value={form.proof_url} onChange={set("proof_url")} placeholder="https://" className={inputClass} />
        </Field>
        <Field label="Message to the administrator (optional)">
          <input maxLength={500} value={form.message} onChange={set("message")} className={inputClass} />
        </Field>
        <div className="flex gap-2">
          <button type="submit" disabled={busy} className={primaryButton}>
            {busy ? "Sending..." : "Ask to manage it"}
          </button>
          <button type="button" onClick={onCancel} className={plainButton}>
            This is another hospital
          </button>
        </div>
      </form>
    </Card>
  );
}

/** account: the details given when the hospital account was created, so nothing has to be typed twice. */
function RegisterFacility({ account, reload }) {
  const given = Object.fromEntries(["name", "address", "city", "phone"].map((key) => [key, account?.[key] || ""]));
  const [form, setForm] = useState({ ...EMPTY_FACILITY, ...given });
  const [position, setPosition] = useState({ latitude: account?.lat ?? "", longitude: account?.lng ?? "" });
  const { busy, message, setMessage, run } = useAction(reload);
  const claims = useApiResource("/hfr/hospital-claims/mine", { select: (r) => r.claims || [] });
  const [listed, setListed] = useState(null); // the entry that already exists
  const field = (key, label, props = {}) => (
    <Field label={label}>
      <input maxLength={160} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className={inputClass} {...props} />
    </Field>
  );
  const submit = (e) => {
    e.preventDefault();
    const specialties = form.specialties.split(",").map((s) => s.trim()).filter(Boolean);
    run(async () => {
      try {
        return await send("POST", "/hfr/hospitals/register", { ...form, ...position, specialties });
      } catch (err) {
        if (err.data?.can_claim) setListed({ id: err.data.existing_hospital_id, name: form.name });
        throw err;
      }
    }, "Sent. An administrator checks the details before patients see your hospital as verified.");
  };
  if (listed) {
    return (
      <ClaimListedHospital
        hospitalId={listed.id}
        name={listed.name}
        onCancel={() => setListed(null)}
        onSent={() => {
          setListed(null);
          setMessage({ type: "success", text: "Sent. You get a message when the administrator has decided." });
          claims.reload();
        }}
      />
    );
  }
  return (
    <Card title="Register your hospital">
      <form onSubmit={submit} className="space-y-4">
        {(claims.data || []).map((c) => (
          <p key={c.id} role="status" className="rounded-xl bg-sc-elevated p-3 text-xs">
            Your request to manage <strong>{c.hospital_name}</strong> {CLAIM_STATE[c.status] || c.status}.{c.decision_reason ? ` Reason: ${c.decision_reason}` : ""}
          </p>
        ))}
        <p className="text-xs text-sc-muted">Your hospital is shown as "waiting for review" until a SMARTCARE administrator has checked it.</p>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {field("name", "Hospital name", { required: true, minLength: 3 })}
          {field("hfr_facility_id", "HFR facility ID, if you have one", { maxLength: 20, placeholder: "IN..." })}
          <Field label="Run by">
            <select value={form.ownership_type} onChange={(e) => setForm({ ...form, ownership_type: e.target.value })} className={inputClass}>
              <option value="Private">Private</option>
              <option value="Government">Government</option>
              <option value="Trust">Trust or charity</option>
            </select>
          </Field>
          {field("state", "State", { required: true })}
          {field("district", "District")}
          {field("city", "City", { required: true })}
          {field("pincode", "PIN code", { required: true, pattern: "[1-9][0-9]{5}", title: "Six digits", inputMode: "numeric" })}
          {field("phone", "Phone", { type: "tel", maxLength: 20 })}
          {field("specialties", "Specialities, separated by commas", { maxLength: 400 })}
          <div className="sm:col-span-2 lg:col-span-3">{field("address", "Full address", { maxLength: 300 })}</div>
        </div>
        <div className="max-w-xl space-y-2">
          <p className="text-xs text-sc-muted">The position on the map is needed before ambulances can bring patients to you.</p>
          <PositionFields value={position} onChange={setPosition} onError={setMessage} />
        </div>
        <button type="submit" disabled={busy} className={primaryButton}>
          {busy ? "Sending..." : "Send for review"}
        </button>
      </form>
    </Card>
  );
}

const EMPTY_TREATMENT = { treatment_name: "", disease_name: "", estimated_min_cost_inr: "", estimated_max_cost_inr: "" };
const CAPACITY = [
  ["icu_beds_total", "ICU beds in total"],
  ["icu_beds_available", "ICU beds free"],
  ["ventilators_available", "Ventilators ready"],
];

function Facility({ detail, facilityId, syncLogs, reload }) {
  const hospital = detail.hospital || {};
  const [department, setDepartment] = useState({ name: "", is_24x7: false });
  const [speciality, setSpeciality] = useState("");
  const [treatment, setTreatment] = useState(EMPTY_TREATMENT);
  const [care, setCare] = useState({});
  const [position, setPosition] = useState({ latitude: "", longitude: "" });
  const { busy, message, setMessage, run } = useAction(reload);
  const update = (body, text) => run(() => send("PUT", `/hfr/hospitals/${facilityId}`, body), text);

  useEffect(() => {
    const em = detail.emergency_services || {};
    setCare({
      emergency_24x7: Boolean(em.emergency_24x7),
      blood_bank_available: Boolean(em.blood_bank_available),
      ...Object.fromEntries(CAPACITY.map(([key]) => [key, em[key] ?? ""])),
    });
  }, [detail.emergency_services]);

  useEffect(() => {
    setPosition({ latitude: hospital.latitude ?? "", longitude: hospital.longitude ?? "" });
  }, [hospital.latitude, hospital.longitude]);

  const sync = async () => {
    const res = await run(() => send("POST", "/hfr/sync", { facility_id: hospital.hfr_facility_id || "" }));
    if (res) setMessage({ type: "success", text: `${res.synced_count} record(s) checked${res.mode === "mock" ? " against simulated sample data. There is no live connection to the registry yet." : "."}` });
  };
  const chips = (rows) => (
    <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
      {rows.map((text) => (
        <span key={text} className="rounded-full bg-sc-elevated px-3 py-1 font-medium">
          {text}
        </span>
      ))}
      {rows.length === 0 && <span className="text-sc-muted">None yet.</span>}
    </div>
  );

  return (
    <div className="space-y-5">
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-bold">{hospital.name}</h2>
            {hospital.is_simulated ? <DemoTag show /> : <StatusPill status={hospital.is_verified ? "verified" : hospital.verification_status} />}
          </div>
          <p className="mt-1 text-xs text-sc-muted">
            {[hospital.city, hospital.state].filter(Boolean).join(", ")}. HFR ID: {hospital.hfr_facility_id || "not linked"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/hospitals/${facilityId}`} className={plainButton}>
            See your public page
          </Link>
          <button type="button" disabled={busy} onClick={sync} className={plainButton}>
            Check the HFR registry
          </button>
        </div>
      </section>
      <ActionMessage message={message} onClose={() => setMessage(null)} />

      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="space-y-5">
          <Card title="Emergency and intensive care">
            <form
              className="space-y-4 text-xs"
              onSubmit={(e) => {
                e.preventDefault();
                // An empty box means "not reported" and is never sent as 0.
                update({ emergency_services: Object.fromEntries(Object.entries(care).filter(([, value]) => value !== "")) }, "Saved.");
              }}
            >
              <div className="flex flex-wrap gap-x-6 gap-y-2 font-medium">
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={Boolean(care.emergency_24x7)} onChange={(e) => setCare({ ...care, emergency_24x7: e.target.checked })} /> Emergency open day and night
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={Boolean(care.blood_bank_available)} onChange={(e) => setCare({ ...care, blood_bank_available: e.target.checked })} /> Blood bank in the building
                </label>
              </div>
              <div className="grid grid-cols-3 gap-3">
                {CAPACITY.map(([key, label]) => (
                  <Field key={key} label={label}>
                    <input type="number" min={0} max={100000} placeholder="?" value={care[key] ?? ""} onChange={(e) => setCare({ ...care, [key]: e.target.value })} className={inputClass} />
                  </Field>
                ))}
              </div>
              <p className="text-sc-muted">Leave a box empty if you do not know the number.</p>
              <button type="submit" disabled={busy} className={primaryButton}>
                Save
              </button>
            </form>
          </Card>
          <Card title="Position on the map">
            <form
              className="space-y-3 text-xs"
              onSubmit={(e) => {
                e.preventDefault();
                update(position, "The position was saved.");
              }}
            >
              {hospital.latitude == null && <p className="font-medium text-sc-warning">No position yet. Until you add it, patients cannot choose your hospital for an ambulance.</p>}
              <PositionFields value={position} onChange={setPosition} onError={setMessage} />
              <button type="submit" disabled={busy || position.latitude === "" || position.longitude === ""} className={primaryButton}>
                Save the position
              </button>
            </form>
          </Card>
        </div>

        <Card title="Departments and specialities">
          <form
            className="flex flex-wrap items-center gap-2 text-xs"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await update({ add_department: { ...department, name: department.name.trim() } }, "Department added.")) setDepartment({ name: "", is_24x7: false });
            }}
          >
            <input required maxLength={120} aria-label="New department" value={department.name} onChange={(e) => setDepartment({ ...department, name: e.target.value })} placeholder="New department" className="min-w-[160px] flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={department.is_24x7} onChange={(e) => setDepartment({ ...department, is_24x7: e.target.checked })} /> 24 hours
            </label>
            <button type="submit" disabled={busy} className={primaryButton}>
              Add
            </button>
          </form>
          {chips((detail.departments || []).map((d) => d.name + (d.is_24x7 ? ", 24 hours" : "")))}
          <form
            className="mt-5 flex gap-2 border-t border-sc-border pt-5 text-xs"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await update({ add_specialty: speciality.trim() }, "Speciality added.")) setSpeciality("");
            }}
          >
            <input required maxLength={120} aria-label="New speciality" value={speciality} onChange={(e) => setSpeciality(e.target.value)} placeholder="New speciality" className="min-w-0 flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
            <button type="submit" disabled={busy} className={primaryButton}>
              Add
            </button>
          </form>
          {chips([...new Set([...(detail.registry_specialties || []), ...(detail.submitted_specialties || [])].map((s) => s.specialty_name))])}
        </Card>
      </div>

      <Card title={`Treatments (${(detail.treatments || []).length})`}>
        <form
          className="grid items-end gap-3 sm:grid-cols-2 xl:grid-cols-[2fr_2fr_1fr_1fr_auto]"
          onSubmit={async (e) => {
            e.preventDefault();
            const filled = Object.fromEntries(Object.entries(treatment).filter(([, value]) => String(value).trim() !== ""));
            if (await update({ add_treatment: filled }, "Treatment added. It is shown as waiting for review.")) setTreatment(EMPTY_TREATMENT);
          }}
        >
          <Field label="Treatment">
            <input required maxLength={160} value={treatment.treatment_name} onChange={(e) => setTreatment({ ...treatment, treatment_name: e.target.value })} className={inputClass} />
          </Field>
          <Field label="For which illness">
            <input maxLength={160} value={treatment.disease_name} onChange={(e) => setTreatment({ ...treatment, disease_name: e.target.value })} className={inputClass} />
          </Field>
          <Field label="Cost from (₹)">
            <input type="number" min={0} value={treatment.estimated_min_cost_inr} onChange={(e) => setTreatment({ ...treatment, estimated_min_cost_inr: e.target.value })} className={inputClass} />
          </Field>
          <Field label="Cost up to (₹)">
            <input type="number" min={treatment.estimated_min_cost_inr || 0} value={treatment.estimated_max_cost_inr} onChange={(e) => setTreatment({ ...treatment, estimated_max_cost_inr: e.target.value })} className={inputClass} />
          </Field>
          <button type="submit" disabled={busy} className={`${primaryButton} py-2.5`}>
            Add
          </button>
        </form>
        <ul className="mt-4 divide-y divide-sc-border text-xs">
          {(detail.treatments || []).map((t) => (
            <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <span>
                <span className="block font-semibold">{t.treatment_name}</span>
                <span className="text-sc-muted">{t.disease_name}</span>
              </span>
              <span className="text-sc-muted">{t.estimated_max_cost_inr > 0 ? `${rupees(t.estimated_min_cost_inr)} to ${rupees(t.estimated_max_cost_inr)}` : "Cost not given"}</span>
            </li>
          ))}
        </ul>
      </Card>

      {syncLogs.length > 0 && (
        <Card title="Last registry checks">
          <ul className="divide-y divide-sc-border text-xs">
            {syncLogs.slice(0, 6).map((l) => (
              <li key={l.id} className="flex items-center justify-between gap-3 py-2.5">
                <span>{l.abdm_mode === "mock" ? "Simulated registry" : `Registry (${l.abdm_mode})`}</span>
                <span className="text-sc-muted">
                  {words(l.status)}, {l.records_fetched} records
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

const EMPTY = { data: null, trips: [], logs: [], drivers: [], bookings: [], units: [], facilityId: null, facility: null };

export function HospitalDashboard() {
  const [tab, go] = useTab(TABS);
  const [state, setState] = useState(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [problems, setProblems] = useState([]);

  // Each part loads on its own: one failing request is listed with Retry and hides nothing else.
  const load = useCallback(async () => {
    const parts = [
      ["data", "hospital overview", "/admin/hospital-dashboard", (r) => r],
      ["trips", "SOS demonstrations", "/emergency/requests", (r) => r.trips || []],
      ["logs", "registry checks", "/hfr/sync-logs", (r) => r.logs || []],
      ["drivers", "ambulance drivers", "/ambulance/drivers", (r) => r.drivers || []],
      ["bookings", "ambulance bookings", "/ambulance/bookings?scope=hospital", (r) => r.bookings || []],
      ["units", "ambulances", "/ambulance/available", (r) => r.ambulances || []],
      ["facilityId", "hospital profile", "/hfr/my-hospital", (r) => r.hospital_id || null],
    ];
    const results = await Promise.allSettled(parts.map(([, , path]) => apiFetch(path)));
    const next = {};
    const failed = [];
    results.forEach((result, i) => {
      const [key, label, , pick] = parts[i];
      if (result.status === "fulfilled") next[key] = pick(result.value);
      else failed.push(`${words(label)}: ${result.reason?.message || "could not be loaded"}`);
    });
    if (next.facilityId) {
      try {
        next.facility = await apiFetch(`/hfr/hospitals/${next.facilityId}`);
      } catch (err) {
        failed.push(`Hospital profile: ${err.message}`);
      }
    }
    setState((old) => ({ ...old, ...next }));
    setProblems(failed);
    setLoaded(true);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const { data, trips, logs, drivers, bookings, units, facilityId, facility } = state;
  const ids = data?.managed_hospital_ids || [];
  const demonstrations = trips.filter((t) => ids.includes(t.hospital_id) && !["completed", "cancelled"].includes(t.status));
  const incoming = bookings.filter((b) => !BOOKING_OVER.has(b.status)).length;
  const name = facility?.hospital?.name || data?.hospital?.name;
  const [, , , title, subtitle] = PAGES[tab];
  const simulated = data?.hospital?.is_simulated || data?.registry_hospital?.is_simulated;

  return (
    <DashboardShell
      title={tab === "overview" && name ? name : title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] || undefined, badge: id === "ambulance" ? incoming || null : null }))}
      activeTab={tab}
      onTabChange={go}
    >
      <div className="space-y-5">
        <LoadProblems problems={problems} onRetry={load} />
        {simulated && tab !== "account" && tab !== "notifications" && (
          <p role="status" className="rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-sc-warning">
            This is a simulated demo hospital. It can never be verified, and names of real accounts are hidden because the demo sign-in is public.
          </p>
        )}
        {loaded && data && !facilityId && ["overview", "ambulance", "team"].includes(tab) && (
          <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-sc-primary/30 bg-sc-primary/5 px-4 py-3 text-xs">
            <p className="max-w-2xl">
              <span className="font-semibold">One step is missing.</span> Complete your hospital profile. Until then patients cannot find you, and you cannot add vehicles or verify drivers.
            </p>
            <button type="button" onClick={() => go("facility")} className={primaryButton}>
              Complete the profile
            </button>
          </div>
        )}
        {tab === "overview" && <Overview data={data} loaded={loaded} bookings={bookings} reload={load} go={go} />}
        {tab === "appointments" && <Appointments data={data} loaded={loaded} reload={load} />}
        {tab === "ambulance" && (
          <>
            <HospitalAmbulanceBookings />
            <div className="grid items-start gap-5 lg:grid-cols-2">
              <UnitList title="Your ambulances" units={units.filter((u) => ids.includes(u.hospital_id))} canManage reload={load} emptyText="Your hospital has no ambulance yet. Add one below." />
              <div className="space-y-5">
                <Drivers drivers={drivers} reload={load} />
                <Demonstrations trips={demonstrations} />
              </div>
            </div>
            {facilityId && (
              <div className="grid items-start gap-5 md:grid-cols-2 xl:grid-cols-3">
                <VehicleForm drivers={drivers} hospitalId={facilityId} onDone={load} />
                <DriverForm hospitalId={facilityId} onDone={load} />
                <ServiceForm onDone={load} />
              </div>
            )}
          </>
        )}
        {tab === "team" && <Team data={data} facility={facility} facilityId={facilityId} reload={load} />}
        {tab === "facility" &&
          (facility ? (
            <Facility detail={facility} facilityId={facilityId} syncLogs={logs} reload={load} />
          ) : loaded && !facilityId ? (
            <RegisterFacility account={data?.hospital} reload={load} />
          ) : (
            <p className="text-xs text-sc-muted">{loaded ? "The profile could not be loaded. Please try again." : "Loading..."}</p>
          ))}
        {tab === "benefits" && <OfferCheck canPropose />}
        {tab === "notifications" && <NotificationsPanel />}
        {tab === "account" && <AccountProfilePanel />}
      </div>
    </DashboardShell>
  );
}
