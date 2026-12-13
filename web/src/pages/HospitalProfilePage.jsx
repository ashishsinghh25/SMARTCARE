import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  AlertTriangle,
  Ambulance,
  ArrowLeft,
  Building2,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Droplets,
  Globe,
  Mail,
  MapPin,
  MessageSquare,
  Navigation,
  Phone,
  ShieldCheck,
  Stethoscope,
  Users,
} from "lucide-react";
import { GoogleMap } from "../components/GoogleMap";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { SmartMap } from "../components/SmartMap";
import { ActionMessage, SectionState } from "../components/StatusViews";
import { useAuth } from "../context/AuthContext";
import { apiFetch } from "../services/api";

const NA = "Not provided";
const TABS = ["overview", "doctors", "departments", "facilities", "staff", "location", "reviews"];
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "emergency", "notes"];

const longDate = (iso) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : "date not recorded");

function show(val) {
  if (val === null || val === undefined) return NA;
  const s = String(val).trim();
  return s ? s : NA;
}

function cap(s) {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/** OpenStreetMap results are passed in from the discovery page; shape them like a profile. */
function profileFromOsm(osm) {
  const lat = osm.latitude ?? osm.lat ?? null;
  const lng = osm.longitude ?? osm.lng ?? null;
  return {
    hospital: {
      id: osm.id,
      name: osm.name,
      address: osm.address || "",
      city: osm.city || "",
      state: osm.state || "",
      pincode: osm.pincode || "",
      phone: osm.phone || "",
      email: "",
      website: osm.website || "",
      opening_hours: null,
      latitude: lat,
      longitude: lng,
      is_verified: false,
      is_simulated: false,
      verification_badge: "UNVERIFIED",
      data_classification_label: "Public map listing (OpenStreetMap), not verified by SMARTCARE",
      source_label: osm.source_label || "OpenStreetMap",
    },
    data_notice: null,
    overview: {
      specialties: osm.specialties || [],
      treatments: [],
      services: [],
      diagnostic_services: [],
      emergency: osm.emergency_status ? { label: osm.emergency_status_label, emergency_phone: "" } : null,
      capacity: null,
      bed_status: null,
      ambulance: { available: null, label: "Not reported" },
    },
    doctors: [],
    departments: [],
    facilities: [],
    staff: [],
    location: {
      latitude: lat,
      longitude: lng,
      address: [osm.address, osm.city, osm.state].filter(Boolean).join(", "),
      coordinates_label: "From OpenStreetMap",
      osm_map_url: lat != null ? `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=16/${lat}/${lng}` : null,
      google_directions_url: lat != null ? `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}` : null,
    },
    reviews: { available: false, items: [], message: "Patient reviews are not available for map listings." },
    actions: {
      appointment: { available: false, note: "Online booking is not available for map listings." },
      ambulance: { available: false, note: "Ambulance booking is offered only for verified hospitals." },
    },
  };
}

function Badge({ hospital }) {
  const tone = hospital.is_simulated
    ? "bg-amber-500/15 text-sc-warning"
    : hospital.is_verified
    ? "bg-emerald-500/10 text-sc-success"
    : "bg-slate-500/15 text-sc-muted";
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold ${tone}`}>
      {hospital.is_verified ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
      {hospital.verification_badge || (hospital.is_verified ? "VERIFIED" : "UNVERIFIED")}
    </span>
  );
}

function PersonBadge({ person }) {
  if (person.is_simulated) return <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-bold text-sc-warning">SIMULATED DEMO</span>;
  if (person.is_verified) return <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-bold text-sc-success">VERIFIED</span>;
  return <span className="rounded-full bg-slate-500/15 px-2 py-0.5 text-[11px] font-bold text-sc-muted">NOT VERIFIED</span>;
}

function Card({ title, icon: Icon, children, right }) {
  return (
    <section className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-display text-sm font-bold">
          {Icon && <Icon className="h-4 w-4 text-sc-primary" />} {title}
        </h2>
        {right}
      </div>
      {children}
    </section>
  );
}

/** Where a listed place's details come from, with the pages themselves. */
function Sources({ sources, directory }) {
  return (
    <Card title="Where these details come from" icon={ShieldCheck} right={directory && <span className="text-[12px] text-sc-muted">Checked {longDate(directory.checked_at)}</span>}>
      {directory && (
        <p className="text-xs text-sc-muted">
          {directory.separate_sources} separate sources agree that this place exists here.{" "}
          {directory.own_website_checked ? "Its own website was read as well." : "Its own website was not available or not found."} Details that no source gives are left empty.
        </p>
      )}
      <ul className="divide-y divide-sc-border text-xs">
        {sources.map((s) => (
          <li key={`${s.source}${s.url}${s.listed_name}`} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-2">
            <span className="min-w-0">
              <a href={s.url} target="_blank" rel="noreferrer" className="font-semibold text-sc-primary hover:underline">{s.source_name}</a>
              {s.listed_name && <span className="text-sc-muted"> as "{s.listed_name}"</span>}
            </span>
            {s.record_date && <span className="text-sc-muted">entry from {longDate(s.record_date)}</span>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function OpeningHours({ hours, text }) {
  if (!hours && text) return <p className="text-xs"><strong>{text}</strong> <span className="text-sc-muted">(from a map listing)</span></p>;
  if (!hours) return <p className="text-xs text-sc-muted">Opening hours: {NA} by the hospital.</p>;
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
      {DAYS.filter((d) => hours[d]).map((d) => (
        <div key={d} className="flex justify-between gap-2 rounded-lg bg-sc-elevated px-2.5 py-1">
          <dt className="text-sc-muted">{cap(d)}</dt>
          <dd className="font-semibold">{hours[d]}</dd>
        </div>
      ))}
    </dl>
  );
}

function HoursEditor({ hospital, onSaved }) {
  const [form, setForm] = useState(() => ({ ...(hospital.opening_hours || {}) }));
  const [contact, setContact] = useState({ phone: hospital.phone || "", email: hospital.email || "", website: hospital.website || "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const body = { opening_hours: Object.fromEntries(Object.entries(form).filter(([, v]) => String(v || "").trim())) };
      if (!hospital.is_simulated) Object.assign(body, contact);
      await apiFetch(`/hospitals/${hospital.id}/profile`, { method: "PATCH", body: JSON.stringify(body) });
      setMsg({ type: "success", text: "Hospital details saved." });
      onSaved();
    } catch (err) {
      setMsg({ type: "error", text: err.message || "Could not save the hospital details." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-3 rounded-xl border border-sc-primary/30 bg-sc-primary/5 p-4 text-xs">
      <p className="font-bold">Edit your hospital's details</p>
      <div className="grid gap-2 sm:grid-cols-3">
        {DAYS.map((d) => (
          <label key={d} className="flex flex-col gap-1">
            <span className="text-sc-muted">{cap(d)}</span>
            <input
              value={form[d] || ""}
              maxLength={60}
              placeholder={d === "notes" ? "e.g. OPD closed on holidays" : "e.g. 09:00-17:00 or Closed"}
              onChange={(e) => setForm((f) => ({ ...f, [d]: e.target.value }))}
              className="rounded-lg border border-sc-border bg-sc-surface px-2.5 py-1.5"
            />
          </label>
        ))}
      </div>
      {hospital.is_simulated ? (
        <p className="text-sc-muted">This is a simulated demo hospital, so its fictional phone, e-mail and website cannot be changed.</p>
      ) : (
        <div className="grid gap-2 sm:grid-cols-3">
          {["phone", "email", "website"].map((f) => (
            <label key={f} className="flex flex-col gap-1">
              <span className="text-sc-muted">{cap(f)}</span>
              <input
                value={contact[f]}
                placeholder={f === "website" ? "https://..." : ""}
                onChange={(e) => setContact((c) => ({ ...c, [f]: e.target.value }))}
                className="rounded-lg border border-sc-border bg-sc-surface px-2.5 py-1.5"
              />
            </label>
          ))}
        </div>
      )}
      <ActionMessage message={msg} onClose={() => setMsg(null)} />
      <button type="submit" disabled={busy} className="rounded-full bg-sc-primary px-4 py-2 font-bold text-white disabled:opacity-60">
        {busy ? "Saving..." : "Save details"}
      </button>
    </form>
  );
}

export function HospitalProfilePage() {
  const { hospitalId } = useParams();
  const location = useLocation();
  const { user } = useAuth();
  const passedOsm = location.state?.osmFacility || null;
  const isOsm = String(hospitalId).startsWith("osm-");

  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("overview");
  const [travelMode, setTravelMode] = useState("DRIVE");
  const [routeInfo, setRouteInfo] = useState(null);
  const [routeMsg, setRouteMsg] = useState(null);
  const [userCoords, setUserCoords] = useState(null);
  const [managed, setManaged] = useState(false);
  const [editing, setEditing] = useState(false);

  // Appointment booking form state
  const [bookingDoc, setBookingDoc] = useState(null);
  const [apptDate, setApptDate] = useState(() => new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const [apptSlot, setApptSlot] = useState("10:30");
  const [apptVisitType, setApptVisitType] = useState("in_person");
  const [apptFeedback, setApptFeedback] = useState(null);
  const [apptBusy, setApptBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    if (isOsm) {
      if (passedOsm) setData(profileFromOsm({ ...passedOsm, id: hospitalId }));
      else setError(new Error("This map listing is only available from the hospital search page. Please search again."));
      setLoading(false);
      return;
    }
    try {
      setData(await apiFetch(`/hospitals/${encodeURIComponent(hospitalId)}/profile`, { auth: false }));
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [hospitalId, isOsm, passedOsm]);

  useEffect(() => {
    load();
  }, [load]);

  // A hospital admin sees an edit form on the hospital they manage.
  useEffect(() => {
    setManaged(false);
    if (!data?.hospital || user?.role !== "hospital_admin") return;
    const ids = [data.hospital.store_id, data.hospital.registry_id].filter(Boolean);
    apiFetch("/admin/hospital-dashboard")
      .then((res) => setManaged((res.managed_hospital_ids || []).some((id) => ids.includes(id))))
      .catch(() => setManaged(false));
  }, [data, user]);

  const h = data?.hospital;
  const ov = data?.overview || {};
  const loc = data?.location || {};
  const bookableDoctors = useMemo(() => (data?.doctors || []).filter((d) => d.is_bookable), [data]);

  const computeRoute = (mode = travelMode, coords = userCoords) => {
    if (!h || h.latitude == null || h.longitude == null) return;
    if (!coords) {
      if (!navigator.geolocation) {
        setRouteMsg({ type: "error", text: "This browser cannot share your location." });
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const c = { lat: pos.coords.latitude, lng: pos.coords.longitude };
          setUserCoords(c);
          computeRoute(mode, c);
        },
        () => setRouteMsg({ type: "error", text: "Location permission is needed to calculate the route and travel time." })
      );
      return;
    }
    setRouteMsg(null);
    apiFetch("/maps/route", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ origin_lat: coords.lat, origin_lng: coords.lng, dest_lat: h.latitude, dest_lng: h.longitude, travel_mode: mode }),
    })
      .then((res) => setRouteInfo(res.route))
      .catch((err) => setRouteMsg({ type: "error", text: err.message || "Could not calculate the route." }));
  };

  const doctorFee = (doc) => Number(doc?.consultation_fee ?? doc?.consultation_fee_inr ?? 0);

  const bookAppointment = async (e) => {
    e.preventDefault();
    if (!bookingDoc || !h) return;
    setApptBusy(true);
    setApptFeedback(null);
    try {
      const fee = doctorFee(bookingDoc);
      let paymentId = null;
      if (fee > 0) {
        const ord = await apiFetch("/payments/create-order", {
          method: "POST",
          // The server prices the order from this doctor's fee and ties the payment to the booking.
          body: JSON.stringify({ amount_inr: fee, doctor_id: bookingDoc.id, purpose: "doctor_consultation" }),
        });
        const ver = await apiFetch("/payments/verify", {
          method: "POST",
          body: JSON.stringify({
            payment_id: ord.payment.id,
            razorpay_order_id: ord.payment.razorpay_order_id,
            razorpay_payment_id: `pay_sc_${Date.now()}`,
            razorpay_signature: "test_verified_sig",
          }),
        });
        paymentId = ver.payment.id;
      }
      const res = await apiFetch("/appointments/book", {
        method: "POST",
        body: JSON.stringify({
          doctor_id: bookingDoc.id,
          hospital_id: h.store_id || h.registry_id || h.id,
          department: bookingDoc.speciality || "General Medicine",
          appointment_date: apptDate,
          slot_time: apptSlot,
          visit_type: apptVisitType,
          payment_id: paymentId,
        }),
      });
      setApptFeedback({
        type: "success",
        text: `Appointment confirmed for ${res.appointment?.appointment_date} at ${res.appointment?.slot_time}.${h.is_simulated ? " (Demo booking with a simulated doctor.)" : ""}`,
      });
      setBookingDoc(null);
    } catch (err) {
      setApptFeedback({ type: "error", text: err.message || "Unable to book the appointment." });
    } finally {
      setApptBusy(false);
    }
  };

  const startBooking = (doc) => {
    setBookingDoc(doc);
    setApptFeedback(null);
    setTab("doctors");
  };

  const canBook = !user || user.role === "patient";

  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />

      <main className="w-full flex-1 mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
        <Link to="/hospitals" className="inline-flex items-center gap-1.5 text-xs font-semibold text-sc-muted hover:text-sc-text">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to hospital search
        </Link>

        <SectionState loading={loading} error={error} onRetry={isOsm ? undefined : load} isEmpty={!loading && !error && !h} emptyText="Hospital not found.">
          {h && (
            <>
              {data.data_notice && (
                <div role="note" className={`flex items-start gap-2 rounded-2xl border px-4 py-3 text-xs font-semibold ${h.is_simulated ? "border-amber-500/30 bg-amber-500/10 text-sc-warning" : "border-sc-border bg-sc-surface text-sc-muted"}`}>
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{data.data_notice}</span>
                </div>
              )}

              {/* Summary */}
              <section className="rounded-2xl border border-sc-border bg-sc-surface p-6 shadow-clinical space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex items-start gap-4">
                    {h.logo_url ? (
                      <img src={h.logo_url} alt="" className="h-16 w-16 rounded-xl border border-sc-border object-contain bg-white" />
                    ) : (
                      <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-xl bg-sc-elevated text-sc-primary" aria-hidden="true">
                        <Building2 className="h-8 w-8" />
                      </div>
                    )}
                    <div>
                      <p className="text-[12px] font-semibold text-sc-muted">
                        {[h.ownership_type, h.facility_type].filter(Boolean).join(", ") || "Hospital"}
                      </p>
                      <h1 className="font-display text-2xl font-extrabold">{h.name}</h1>
                      {h.former_names?.length > 0 && <p className="text-xs text-sc-muted">Formerly {h.former_names.join(", ")}</p>}
                      <p className="mt-1 flex items-start gap-1.5 text-xs text-sc-muted">
                        <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-sc-primary" /> {show(loc.address)}
                      </p>
                    </div>
                  </div>
                  <Badge hospital={h} />
                </div>

                <div className="grid gap-3 rounded-xl bg-sc-elevated p-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
                  <div className="min-w-0 space-y-1 break-words">
                    <p className="text-[11px] uppercase text-sc-muted">Contact</p>
                    <p className="flex items-center gap-1 font-semibold">
                      <Phone className="h-3 w-3 shrink-0" /> {h.phone && !h.is_simulated ? <a href={`tel:${h.phone.replace(/\s/g, "")}`} className="text-sc-primary hover:underline">{h.phone}</a> : show(h.phone)}
                    </p>
                    <p className="flex items-center gap-1 text-sc-muted"><Mail className="h-3 w-3 shrink-0" /> <span className="truncate">{show(h.email)}</span></p>
                    <p className="flex items-center gap-1 text-sc-muted">
                      <Globe className="h-3 w-3 shrink-0" />{" "}
                      {/^https?:\/\//i.test(h.website || "") && !h.is_simulated ? (
                        <a href={h.website} target="_blank" rel="noreferrer" className="truncate text-sc-primary underline">{h.website.replace(/^https?:\/\/(www\.)?/, "")}</a>
                      ) : (
                        show(h.website)
                      )}
                    </p>
                  </div>
                  <div className="min-w-0 space-y-1 break-words">
                    <p className="text-[11px] uppercase text-sc-muted">Verification</p>
                    <p className="font-semibold">{h.data_classification_label}</p>
                    <p className="text-sc-muted">Source: {show(h.source_label)}</p>
                    <p className="text-sc-muted">
                      Last verified: {h.last_verified_at ? new Date(h.last_verified_at).toLocaleDateString() : "Never"}
                    </p>
                    {h.hfr_facility_id && <p className="text-sc-muted">ABDM HFR ID: {h.hfr_facility_id}</p>}
                  </div>
                  <div className="min-w-0 space-y-1 break-words">
                    <p className="text-[11px] uppercase text-sc-muted">Emergency</p>
                    <p className="font-semibold">
                      {data.directory || isOsm ? ov.emergency?.label || "Not stated in public sources" : ov.emergency ? (ov.emergency.emergency_24x7 ? `24×7 emergency${ov.emergency.trauma_level ? ` (${ov.emergency.trauma_level})` : ""}` : "No 24×7 emergency listed") : NA}
                    </p>
                    <p className="text-sc-muted">
                      Emergency phone: {ov.emergency?.emergency_phone && !h.is_simulated ? <a href={`tel:${ov.emergency.emergency_phone.replace(/\s/g, "")}`} className="font-semibold text-sc-danger hover:underline">{ov.emergency.emergency_phone}</a> : show(ov.emergency?.emergency_phone)}
                    </p>
                  </div>
                  <div className="min-w-0 space-y-1 break-words">
                    <p className="text-[11px] uppercase text-sc-muted">Opening hours</p>
                    {h.opening_hours ? (
                      <p className="font-semibold">{h.opening_hours.monday ? `Mon ${h.opening_hours.monday}` : "See Overview"}</p>
                    ) : (
                      <p className="text-sc-muted">{h.opening_hours_text || NA}</p>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  {bookableDoctors.length > 0 && canBook ? (
                    <button
                      type="button"
                      onClick={() => startBooking(bookableDoctors[0])}
                      className="inline-flex items-center gap-2 rounded-full bg-sc-primary px-4 py-2.5 text-xs font-bold text-white hover:bg-sc-primary-hover"
                    >
                      <CalendarCheck className="h-4 w-4" /> {h.is_simulated ? "Book demo appointment" : "Book appointment"}
                    </button>
                  ) : (
                    <span className="rounded-xl border border-sc-border bg-sc-elevated px-4 py-2.5 text-xs text-sc-muted">
                      {data.actions?.appointment?.note}
                    </span>
                  )}
                  {data.actions?.ambulance?.available ? (
                    <Link to="/dashboard/patient" className="inline-flex items-center gap-2 rounded-full bg-sc-danger px-4 py-2.5 text-xs font-bold text-white">
                      <Ambulance className="h-4 w-4" /> Book ambulance
                    </Link>
                  ) : (
                    <span className="inline-flex items-center gap-2 rounded-xl border border-sc-border bg-sc-elevated px-4 py-2.5 text-xs text-sc-muted" title={data.actions?.ambulance?.note}>
                      <Ambulance className="h-4 w-4" /> Ambulance booking not available here
                    </span>
                  )}
                  {loc.google_directions_url && (
                    <a href={loc.google_directions_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 rounded-full border border-sc-border bg-sc-elevated px-4 py-2.5 text-xs font-bold">
                      <Navigation className="h-4 w-4" /> Directions
                    </a>
                  )}
                  {managed && (
                    <button type="button" onClick={() => setEditing((v) => !v)} className="rounded-full border border-sc-primary px-4 py-2.5 text-xs font-bold text-sc-primary">
                      {editing ? "Close editor" : "Edit hospital details"}
                    </button>
                  )}
                </div>
                {data.actions?.ambulance && !data.actions.ambulance.available && (
                  <p className="text-[12px] text-sc-muted">{data.actions.ambulance.note}</p>
                )}
                {managed && editing && (
                  <HoursEditor
                    hospital={h}
                    onSaved={() => {
                      setEditing(false);
                      load();
                    }}
                  />
                )}
              </section>

              <ActionMessage message={apptFeedback} onClose={() => setApptFeedback(null)} />

              {/* Tabs */}
              <nav className="flex flex-wrap gap-1.5" role="tablist" aria-label="Hospital profile sections">
                {TABS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    role="tab"
                    aria-selected={tab === t}
                    onClick={() => setTab(t)}
                    className={`rounded-full px-3.5 py-2 text-xs font-bold ${tab === t ? "bg-sc-primary text-white" : "border border-sc-border bg-sc-surface text-sc-muted hover:text-sc-text"}`}
                  >
                    {cap(t)}
                    {t === "doctors" && ` (${data.doctors?.length || 0})`}
                    {t === "staff" && ` (${data.staff?.length || 0})`}
                  </button>
                ))}
              </nav>

              {tab === "overview" && (
                <div className="grid gap-5 lg:grid-cols-2">
                  <Card title="Opening hours" icon={Clock}>
                    <OpeningHours hours={h.opening_hours} text={h.opening_hours_text} />
                  </Card>
                  <Card title="Emergency, ICU & blood bank" icon={Ambulance}>
                    {ov.capacity ? (
                      <>
                        <p className={`text-[12px] font-semibold ${ov.capacity.is_simulated ? "text-sc-warning" : "text-sc-muted"}`}>{ov.capacity.label}</p>
                        <div className="grid grid-cols-2 gap-2 text-xs">
                          <div className="rounded-xl bg-sc-elevated p-3">
                            <p className="text-sc-muted">ICU beds free / total</p>
                            <p className="font-bold">{ov.capacity.icu_beds_available ?? "?"} / {ov.capacity.icu_beds_total ?? "?"}</p>
                          </div>
                          <div className="rounded-xl bg-sc-elevated p-3">
                            <p className="text-sc-muted">Ventilators free</p>
                            <p className="font-bold">{ov.capacity.ventilators_available ?? "?"}</p>
                          </div>
                          <div className="rounded-xl bg-sc-elevated p-3">
                            <p className="text-sc-muted">Emergency beds</p>
                            <p className="font-bold">{ov.capacity.emergency_beds_total ?? "?"}</p>
                          </div>
                          <div className="rounded-xl bg-sc-elevated p-3">
                            <p className="flex items-center gap-1 text-sc-muted"><Droplets className="h-3 w-3 text-sc-danger" /> Blood bank</p>
                            <p className="font-bold">{ov.emergency?.blood_bank_available ? "On site" : "Not listed"}</p>
                          </div>
                        </div>
                        {ov.capacity.updated_at && (
                          <p className="text-[12px] text-sc-muted">Last updated {new Date(ov.capacity.updated_at).toLocaleString()}</p>
                        )}
                      </>
                    ) : (
                      <p className="text-xs text-sc-muted">Bed and ICU availability: not reported by this hospital. SMARTCARE shows availability only when the hospital reports it.</p>
                    )}
                    {ov.bed_status && <p className="text-xs">Hospital's latest bed status note: <strong>{String(ov.bed_status)}</strong></p>}
                    <p className="text-xs text-sc-muted">
                      Ambulance: {ov.ambulance?.available == null ? "not reported" : ov.ambulance.available ? "listed as available" : "not available"} ({ov.ambulance?.label}){ov.ambulance?.phone ? `, ${ov.ambulance.phone}` : ""}
                    </p>
                  </Card>
                  <Card title="Specialties" icon={ShieldCheck}>
                    {ov.specialties?.length ? (
                      <div className="flex flex-wrap gap-2">
                        {ov.specialties.map((s) => (
                          <span key={s} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-1 text-xs font-semibold">{s}</span>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-sc-muted">{NA}</p>
                    )}
                    <p className="text-xs text-sc-muted">Diagnostic services: {ov.diagnostic_services?.length ? ov.diagnostic_services.join(", ") : NA}</p>
                  </Card>
                  <Card title="Treatments" icon={Stethoscope} right={<span className="text-[12px] text-sc-muted">Indicative costs only</span>}>
                    {ov.treatments?.length ? (
                      <ul className="space-y-2 text-xs">
                        {ov.treatments.map((t) => (
                          <li key={t.id} className="rounded-xl bg-sc-elevated p-3">
                            <div className="flex items-start justify-between gap-2">
                              <p className="font-bold">{t.name}</p>
                              <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${t.is_simulated ? "bg-amber-500/15 text-sc-warning" : "bg-emerald-500/10 text-sc-success"}`}>
                                {t.is_simulated ? "DEMO" : t.verification_status}
                              </span>
                            </div>
                            {t.condition && <p className="text-sc-primary">Condition: {t.condition}</p>}
                            {t.summary && <p className="text-sc-muted">{t.summary}</p>}
                            {t.estimated_max_cost_inr != null && (
                              <p>Rs. {Number(t.estimated_min_cost_inr || 0).toLocaleString()} – Rs. {Number(t.estimated_max_cost_inr || 0).toLocaleString()}</p>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-xs text-sc-muted">No hospital-confirmed treatments are listed.</p>
                    )}
                  </Card>
                  {data.sources?.length > 0 && (
                    <div className="lg:col-span-2">
                      <Sources sources={data.sources} directory={data.directory} />
                    </div>
                  )}
                </div>
              )}

              {tab === "doctors" && (
                <Card title="Doctors" icon={Stethoscope}>
                  {bookingDoc && (
                    <form onSubmit={bookAppointment} className="space-y-3 rounded-xl border-2 border-sc-primary/40 bg-sc-elevated p-4 text-xs">
                      <div className="flex items-center justify-between">
                        <p className="font-bold">
                          Book with {bookingDoc.full_name}
                          {bookingDoc.is_simulated && <span className="ml-2 text-sc-warning">(simulated demo doctor; TEST MODE payment)</span>}
                        </p>
                        <button type="button" onClick={() => setBookingDoc(null)} className="text-sc-muted underline">Cancel</button>
                      </div>
                      {!user ? (
                        <p className="text-sc-muted">
                          Please <Link to="/login" className="font-bold text-sc-primary underline">sign in as a patient</Link> to book.
                        </p>
                      ) : user.role !== "patient" ? (
                        <p className="text-sc-muted">Only patient accounts can book appointments.</p>
                      ) : (
                        <div className="grid gap-3 sm:grid-cols-4">
                          <label className="flex flex-col gap-1">
                            <span className="text-sc-muted">Date</span>
                            <input type="date" required value={apptDate} onChange={(e) => setApptDate(e.target.value)} className="rounded-xl border border-sc-border bg-sc-surface px-3 py-2" />
                          </label>
                          <label className="flex flex-col gap-1">
                            <span className="text-sc-muted">Time</span>
                            <select value={apptSlot} onChange={(e) => setApptSlot(e.target.value)} className="rounded-xl border border-sc-border bg-sc-surface px-3 py-2">
                              {["09:00", "09:30", "10:00", "10:30", "11:00", "16:00"].map((s) => (
                                <option key={s} value={s}>{s}</option>
                              ))}
                            </select>
                          </label>
                          <label className="flex flex-col gap-1">
                            <span className="text-sc-muted">Visit</span>
                            <select value={apptVisitType} onChange={(e) => setApptVisitType(e.target.value)} className="rounded-xl border border-sc-border bg-sc-surface px-3 py-2">
                              <option value="in_person">In person</option>
                              {bookingDoc.online_enabled && <option value="online">Online video</option>}
                            </select>
                          </label>
                          <button type="submit" disabled={apptBusy} className="self-end rounded-full bg-sc-primary px-4 py-2 font-bold text-white disabled:opacity-60">
                            {apptBusy ? "Booking..." : doctorFee(bookingDoc) > 0 ? `Confirm (Rs. ${doctorFee(bookingDoc)})` : "Confirm"}
                          </button>
                        </div>
                      )}
                    </form>
                  )}
                  {data.doctors?.length ? (
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                      {data.doctors.map((doc) => (
                        <div key={doc.id} className="space-y-1.5 rounded-xl bg-sc-elevated p-4 text-xs">
                          <div className="flex items-start justify-between gap-2">
                            <p className="font-display text-sm font-bold">{doc.full_name}</p>
                            <PersonBadge person={doc} />
                          </div>
                          <p className="font-semibold text-sc-secondary">{show(doc.speciality)}</p>
                          <p className="text-sc-muted">Qualifications: {show(doc.qualifications)}</p>
                          <p className="text-sc-muted">Experience: {doc.experience_years ? `${doc.experience_years} years` : NA}</p>
                          <p className="text-sc-muted">Fee: {doc.consultation_fee != null ? `Rs. ${doc.consultation_fee}` : NA}</p>
                          <p className="text-sc-muted">
                            Availability: {doc.has_active_schedule ? "weekly schedule published" : doc.is_bookable ? "standard demo slots" : "not bookable online"}
                            {doc.online_enabled ? ", online visits possible" : ""}
                          </p>
                          {doc.registration_number && <p className="text-sc-muted">Registration no.: {doc.registration_number}</p>}
                          {doc.source_url && (
                            <a href={doc.source_url} target="_blank" rel="noreferrer" className="block break-all text-sc-primary underline">Source profile</a>
                          )}
                          {doc.is_bookable && canBook && (
                            <button type="button" onClick={() => startBooking(doc)} className="mt-1 rounded-full bg-sc-primary px-2.5 py-1 text-[12px] font-bold text-white">
                              Book
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-sc-muted">No doctors are listed for this hospital yet. Doctors appear here after their hospital affiliation is verified.</p>
                  )}
                </Card>
              )}

              {tab === "departments" && (
                <Card title="Departments" icon={Building2}>
                  {data.departments?.length ? (
                    <ul className="space-y-2 text-xs">
                      {data.departments.map((d) => (
                        <li key={d.id} className="flex flex-wrap justify-between gap-2 rounded-xl bg-sc-elevated px-3 py-2">
                          <span>
                            <strong>{d.name}</strong>
                            {d.head ? `, head: ${d.head}` : ""}
                          </span>
                          <span className="text-sc-muted">{[d.floor_or_wing, d.is_24x7 ? "24×7" : ""].filter(Boolean).join(", ")}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-sc-muted">No departments listed.</p>
                  )}
                </Card>
              )}

              {tab === "facilities" && (
                <Card title="Facilities & services" icon={ShieldCheck}>
                  {data.facilities?.length ? (
                    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {data.facilities.map((f) => (
                        <div key={f.id} className="rounded-xl bg-sc-elevated p-3 text-xs">
                          <p className="font-bold">{f.name}</p>
                          <p className="text-sc-muted">
                            {cap(f.category || "")}
                            {f.count != null ? `: ${f.count}${h.is_simulated ? " (demo value)" : ""}` : ""}
                            {f.is_available === false ? ", not available now" : ""}
                          </p>
                          {f.notes && <p className="text-sc-muted">{f.notes}</p>}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-sc-muted">No facilities listed.</p>
                  )}
                  {ov.services?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 border-t border-sc-border pt-3">
                      {ov.services.map((s) => (
                        <span key={s.name} className="rounded-lg border border-sc-border bg-sc-elevated px-2.5 py-1 text-[12px]">
                          {s.name}
                          {s.is_emergency_capable ? ", emergency" : ""}
                        </span>
                      ))}
                    </div>
                  )}
                </Card>
              )}

              {tab === "staff" && (
                <Card title="Staff directory" icon={Users}>
                  {data.staff?.length ? (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="text-sc-muted">
                          <tr>
                            {["Staff ID", "Name", "Role", "Department", "Designation", "Contact", "Status", "Data"].map((c) => (
                              <th key={c} className="px-2 py-1.5 font-semibold">{c}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {data.staff.map((s) => (
                            <tr key={s.id} className="border-t border-sc-border">
                              <td className="px-2 py-1.5">{s.id}</td>
                              <td className="px-2 py-1.5 font-semibold">{s.full_name}</td>
                              <td className="px-2 py-1.5">{show(s.role)}</td>
                              <td className="px-2 py-1.5">{show(s.department)}</td>
                              <td className="px-2 py-1.5">{show(s.designation)}</td>
                              <td className="px-2 py-1.5">{s.contact || "Not given"}</td>
                              <td className="px-2 py-1.5">{show(s.employment_status)}</td>
                              <td className="px-2 py-1.5"><PersonBadge person={s} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p className="text-xs text-sc-muted">No staff directory is published for this hospital.</p>
                  )}
                </Card>
              )}

              {tab === "location" && (
                <div className="grid gap-5 lg:grid-cols-12">
                  <div className="space-y-3 lg:col-span-5">
                    <Card title="Location" icon={MapPin}>
                      <p className="text-xs">{show(loc.address)}</p>
                      <p className="text-[12px] text-sc-muted">{loc.coordinates_label}</p>
                      {loc.latitude != null && (
                        <p className="text-[12px] text-sc-muted">{Number(loc.latitude).toFixed(5)}, {Number(loc.longitude).toFixed(5)}</p>
                      )}
                      <div className="flex flex-wrap gap-2">
                        {loc.latitude != null && (
                          <button type="button" onClick={() => computeRoute(travelMode)} className="rounded-full bg-sc-secondary px-3.5 py-2 text-xs font-bold text-white">
                            Route & travel time from me
                          </button>
                        )}
                        {loc.google_directions_url && (
                          <a href={loc.google_directions_url} target="_blank" rel="noreferrer" className="rounded-full bg-sc-primary px-3.5 py-2 text-xs font-bold text-white">Google Maps directions</a>
                        )}
                        {loc.osm_map_url && (
                          <a href={routeInfo?.osm_directions_url || loc.osm_map_url} target="_blank" rel="noreferrer" className="rounded-full border border-sc-border bg-sc-elevated px-3.5 py-2 text-xs font-bold">OpenStreetMap</a>
                        )}
                      </div>
                      <ActionMessage message={routeMsg} onClose={() => setRouteMsg(null)} />
                      {routeInfo && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sc-primary/30 bg-sc-primary/5 px-3 py-2 text-xs">
                          <span className="font-bold text-sc-primary">{routeInfo.distance_km} km, about {routeInfo.eta_minutes} min ({routeInfo.travel_mode})</span>
                          <div className="flex gap-1">
                            {["DRIVE", "TWO_WHEELER", "WALK", "BICYCLE"].map((m) => (
                              <button
                                key={m}
                                type="button"
                                onClick={() => {
                                  setTravelMode(m);
                                  computeRoute(m);
                                }}
                                className={`rounded px-2 py-0.5 text-[11px] font-bold ${travelMode === m ? "bg-sc-primary text-white" : "bg-sc-surface text-sc-muted"}`}
                              >
                                {m}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </Card>
                  </div>
                  <div className="space-y-5 lg:col-span-7">
                    {loc.latitude != null && !h.is_simulated && <GoogleMap latitude={loc.latitude} longitude={loc.longitude} name={h.name} />}
                    {loc.latitude != null ? (
                      <SmartMap
                        hospitals={[h]}
                        userCoords={userCoords}
                        routeWaypoints={routeInfo?.waypoints || []}
                        alternativeRoutes={routeInfo?.alternative_routes || []}
                        heightClass="h-[360px]"
                      />
                    ) : (
                      <p className="rounded-2xl border border-sc-border bg-sc-surface p-6 text-xs text-sc-muted">No map location is available for this hospital.</p>
                    )}
                  </div>
                </div>
              )}

              {tab === "reviews" && (
                <Card title="Reviews" icon={MessageSquare}>
                  <p className="text-xs text-sc-muted">{data.reviews?.message}</p>
                </Card>
              )}
            </>
          )}
        </SectionState>
      </main>
      <PublicFooter />
    </div>
  );
}
