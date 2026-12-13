import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Building2, CalendarClock, Languages, Search, Video, X } from "lucide-react";
import { DoctorPicture } from "../../components/Avatar";
import { Card, Field, formatWhen, inputClass, localDay, plainButton, primaryButton, rupees, StatusPill, useAction } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { apiFetch } from "../../services/api";

const clockNow = () => new Date().toTimeString().slice(0, 5);

export function DoctorBadge({ doctor }) {
  if (doctor.is_simulated) return <span className="shrink-0 rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-bold text-sc-warning">SIMULATED DEMO</span>;
  if (doctor.is_verified) return <span className="shrink-0 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-bold text-sc-success">Verified</span>;
  return <span className="shrink-0 rounded-full bg-sc-elevated px-2 py-0.5 text-[11px] font-bold text-sc-muted">Not verified</span>;
}

/** A day and the free times of one doctor on that day. */
function SlotPicker({ doctorId, date, time, onDate, onTime }) {
  const slots = useApiResource(`/slots/available?doctor_id=${encodeURIComponent(doctorId)}&date=${date}`, { enabled: Boolean(date), select: (r) => r.slots || [] });
  const rows = (slots.data || []).map((s) => ({ ...s, free: s.available && !(date === localDay() && s.slot_time <= clockNow()) }));
  return (
    <div className="space-y-3">
      <Field label="Day">
        <input
          type="date"
          required
          min={localDay()}
          value={date}
          onChange={(e) => {
            onDate(e.target.value);
            onTime("");
          }}
          className={inputClass}
        />
      </Field>
      <div>
        <p className="text-xs font-semibold text-sc-muted">Time</p>
        <SectionState loading={slots.loading} error={slots.error} onRetry={slots.reload} isEmpty={rows.length === 0} emptyText="No times on this day.">
          <div className="mt-1.5 flex flex-wrap gap-2">
            {rows.map((s) => (
              <button
                key={s.slot_time}
                type="button"
                disabled={!s.free}
                aria-pressed={time === s.slot_time}
                onClick={() => onTime(s.slot_time)}
                className={`rounded-full border px-3.5 py-2 text-xs font-semibold tabular-nums ${
                  time === s.slot_time ? "border-sc-primary bg-sc-primary text-white" : s.free ? "border-sc-border hover:border-sc-primary" : "border-transparent bg-sc-elevated text-sc-muted line-through opacity-60"
                }`}
              >
                {s.slot_time}
              </button>
            ))}
          </div>
        </SectionState>
      </div>
    </div>
  );
}

/** A dialog that closes with Escape and gives the focus back (native <dialog>). */
export function Dialog({ title, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
      className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-2xl border border-sc-border bg-sc-surface p-0 text-sc-text shadow-clinical-lg backdrop:bg-black/60"
    >
      <div className="max-h-[85vh] overflow-y-auto p-5 sm:p-6">
        <div className="mb-4 flex items-start justify-between gap-3">
          <h2 className="text-lg font-bold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-full p-2 hover:bg-sc-elevated">
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function BookingDialog({ doctor, onClose, onBooked }) {
  const modes = [doctor.in_person_enabled !== false && ["in_person", "At the hospital"], doctor.online_enabled && ["online", "Online video"]].filter(Boolean);
  const [date, setDate] = useState(() => localDay(1));
  const [time, setTime] = useState("");
  const [mode, setMode] = useState(modes[0]?.[0] || "in_person");
  const [reason, setReason] = useState("");
  const { busy, message, setMessage, run } = useAction();
  const fee = Number(doctor.consultation_fee || 0);

  const book = (e) => {
    e.preventDefault();
    run(async () => {
      const slot = { doctor_id: doctor.id, appointment_date: date, slot_time: time };
      await apiFetch("/appointments/reserve", { method: "POST", body: JSON.stringify(slot) });
      let paymentId = null;
      if (fee > 0) {
        // The server prices the order from this doctor's fee and ties the payment to the booking.
        const order = await apiFetch("/payments/create-order", {
          method: "POST",
          body: JSON.stringify({ amount_inr: fee, doctor_id: doctor.id, purpose: "doctor_consultation" }),
        });
        const paid = await apiFetch("/payments/verify", {
          method: "POST",
          body: JSON.stringify({
            payment_id: order.payment.id,
            razorpay_order_id: order.payment.razorpay_order_id,
            razorpay_payment_id: `pay_test_${Date.now()}`,
            razorpay_signature: "test_verified_sig",
          }),
        });
        paymentId = paid.payment.id;
      }
      await apiFetch("/appointments/book", { method: "POST", body: JSON.stringify({ ...slot, visit_type: mode, payment_id: paymentId, reason: reason.trim() }) });
      onBooked(`Appointment confirmed with ${doctor.full_name} on ${date} at ${time}.`);
    });
  };

  return (
    <Dialog title={`Book ${doctor.full_name}`} onClose={onClose}>
      <form onSubmit={book} className="space-y-4">
        <p className="text-xs text-sc-muted">
          {doctor.speciality}, {doctor.hospital_name}
        </p>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        {modes.length > 1 && (
          <div className="grid grid-cols-2 gap-2 text-xs font-semibold">
            {modes.map(([id, label]) => (
              <button key={id} type="button" aria-pressed={mode === id} onClick={() => setMode(id)} className={`rounded-full border py-2.5 ${mode === id ? "border-sc-primary bg-sc-primary/10 text-sc-primary" : "border-sc-border"}`}>
                {label}
              </button>
            ))}
          </div>
        )}
        <SlotPicker doctorId={doctor.id} date={date} time={time} onDate={setDate} onTime={setTime} />
        <Field label="Reason for the visit (optional)">
          <textarea rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
        </Field>
        <button type="submit" disabled={busy || !time} className="w-full rounded-full bg-sc-primary py-3 text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-50">
          {busy ? "Booking..." : !time ? "Choose a time" : fee > 0 ? `Pay ${rupees(fee)} (test) and book` : "Book appointment"}
        </button>
        {fee > 0 && <p className="text-center text-xs text-sc-muted">Test payment only: no real money is taken.</p>}
      </form>
    </Dialog>
  );
}

export function DoctorSearch({ doctors, loaded, initialQuery = "", onBooked, go }) {
  const [q, setQ] = useState(initialQuery);
  const [speciality, setSpeciality] = useState("");
  const [mode, setMode] = useState("");
  const [sort, setSort] = useState("experience");
  const [booking, setBooking] = useState(null);
  useEffect(() => setQ(initialQuery), [initialQuery]);

  const specialities = useMemo(() => [...new Set(doctors.map((d) => d.speciality).filter(Boolean))].sort(), [doctors]);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return doctors
      .filter((d) => !needle || `${d.full_name} ${d.speciality} ${d.hospital_name} ${d.hospital_city}`.toLowerCase().includes(needle))
      .filter((d) => !speciality || d.speciality === speciality)
      .filter((d) => !mode || (mode === "online" ? d.online_enabled : d.in_person_enabled !== false))
      .sort((a, b) => (sort === "fee" ? (a.consultation_fee ?? 1e9) - (b.consultation_fee ?? 1e9) : (b.experience_years || 0) - (a.experience_years || 0)));
  }, [doctors, q, speciality, mode, sort]);
  const select = "h-11 rounded-full border border-sc-border bg-sc-surface px-3 text-xs font-medium";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2.5">
        <label className="flex h-11 min-w-[14rem] flex-1 items-center gap-2.5 rounded-full border border-sc-border bg-sc-surface px-3.5 focus-within:border-sc-primary">
          <Search className="h-4 w-4 text-sc-muted" />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search doctors" placeholder="Doctor, speciality, hospital or city" className="w-full bg-transparent text-sm outline-none" />
        </label>
        <select aria-label="Speciality" value={speciality} onChange={(e) => setSpeciality(e.target.value)} className={select}>
          <option value="">All specialities</option>
          {specialities.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select aria-label="Visit type" value={mode} onChange={(e) => setMode(e.target.value)} className={select}>
          <option value="">Any visit type</option>
          <option value="in_person">At the hospital</option>
          <option value="online">Online video</option>
        </select>
        <select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)} className={select}>
          <option value="experience">Most experience first</option>
          <option value="fee">Lowest fee first</option>
        </select>
      </div>
      <SectionState
        loading={!loaded && doctors.length === 0}
        isEmpty={rows.length === 0}
        emptyText={doctors.length === 0 ? "No doctors can be booked yet. Doctors appear here after an administrator has verified them." : "No doctor matches. Try another word or clear the filters."}
      >
        <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {rows.map((d) => (
            <article key={d.id} className="flex flex-col rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
              <div className="flex items-start gap-3.5">
                <DoctorPicture id={d.id} name={d.full_name} className="h-16 w-16 text-base" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-bold">{d.full_name}</h3>
                    <DoctorBadge doctor={d} />
                  </div>
                  <p className="text-sm text-sc-primary">{d.speciality}</p>
                  <p className="text-xs text-sc-muted">{[d.qualifications, d.experience_years ? `${d.experience_years} years` : ""].filter(Boolean).join(", ")}</p>
                </div>
              </div>
              <ul className="mt-4 space-y-1.5 text-xs text-sc-muted">
                <li className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 shrink-0" />
                  {d.hospital_id ? (
                    <Link to={`/hospitals/${d.hospital_id}`} className="truncate hover:text-sc-primary hover:underline">
                      {d.hospital_name}
                    </Link>
                  ) : (
                    d.hospital_name || "Hospital not given"
                  )}
                </li>
                {d.languages?.length > 0 && (
                  <li className="flex items-center gap-2">
                    <Languages className="h-4 w-4 shrink-0" /> {d.languages.join(", ")}
                  </li>
                )}
                {d.online_enabled && (
                  <li className="flex items-center gap-2">
                    <Video className="h-4 w-4 shrink-0" /> Online visits offered
                  </li>
                )}
              </ul>
              <div className="mt-auto flex items-end justify-between gap-3 pt-5">
                <p className="text-xs text-sc-muted">
                  Fee <span className="block text-lg font-bold text-sc-text">{Number(d.consultation_fee) > 0 ? rupees(d.consultation_fee) : "Free"}</span>
                </p>
                <button type="button" onClick={() => setBooking(d)} className="rounded-full bg-sc-primary px-5 py-2.5 text-xs font-semibold text-white hover:bg-sc-primary-hover">
                  Book
                </button>
              </div>
            </article>
          ))}
        </div>
      </SectionState>
      {booking && (
        <BookingDialog
          doctor={booking}
          onClose={() => setBooking(null)}
          onBooked={(text) => {
            setBooking(null);
            onBooked(text);
            go("appointments");
          }}
        />
      )}
    </div>
  );
}

function RescheduleDialog({ appointment, onClose, onDone }) {
  const [date, setDate] = useState(() => localDay(2));
  const [time, setTime] = useState("");
  const { busy, message, setMessage, run } = useAction();
  return (
    <Dialog title="Move appointment" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            await apiFetch(`/appointments/${appointment.id}/reschedule`, { method: "PATCH", body: JSON.stringify({ appointment_date: date, slot_time: time }) });
            onDone(`Moved to ${date} at ${time}.`);
          });
        }}
      >
        <p className="text-xs text-sc-muted">
          {appointment.doctor_name}, now {appointment.appointment_date} at {appointment.slot_time}
        </p>
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <SlotPicker doctorId={appointment.doctor_id} date={date} time={time} onDate={setDate} onTime={setTime} />
        <button type="submit" disabled={busy || !time} className={`w-full ${primaryButton}`}>
          {busy ? "Moving..." : "Confirm new time"}
        </button>
      </form>
    </Dialog>
  );
}

const OVER = new Set(["cancelled", "rejected", "completed", "no_show"]);

export function MyAppointments({ appointments, loaded, reload, onMessage, go }) {
  const [view, setView] = useState("upcoming");
  const [moving, setMoving] = useState(null);
  const { busy, message, setMessage, run } = useAction(reload);
  const today = localDay();
  const groups = {
    upcoming: appointments.filter((a) => a.appointment_date >= today && !OVER.has(a.status)).sort((a, b) => `${a.appointment_date}${a.slot_time}`.localeCompare(`${b.appointment_date}${b.slot_time}`)),
    past: appointments.filter((a) => !["cancelled", "rejected"].includes(a.status) && (a.appointment_date < today || OVER.has(a.status))).sort((a, b) => b.appointment_date.localeCompare(a.appointment_date)),
    cancelled: appointments.filter((a) => ["cancelled", "rejected"].includes(a.status)).sort((a, b) => b.appointment_date.localeCompare(a.appointment_date)),
  };
  const rows = groups[view];
  return (
    <Card
      title="My appointments"
      action={
        <button type="button" onClick={() => go("doctors")} className={primaryButton}>
          New appointment
        </button>
      }
    >
      <div role="group" aria-label="Show" className="mb-4 flex flex-wrap gap-2 text-xs font-semibold">
        {Object.entries(groups).map(([id, list]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)} className={`rounded-full px-4 py-2 capitalize ${view === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-muted hover:text-sc-text"}`}>
            {id} ({list.length})
          </button>
        ))}
      </div>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <SectionState loading={!loaded && appointments.length === 0} isEmpty={rows.length === 0} emptyText={view === "upcoming" ? "No upcoming appointments." : `No ${view} appointments.`}>
        <ul className="divide-y divide-sc-border">
          {rows.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4 text-xs first:pt-0 last:pb-0">
              <DoctorPicture id={a.doctor_id} name={a.doctor_name} className="h-12 w-12 text-sm" />
              <div className="min-w-[12rem] flex-1">
                <p className="text-sm font-bold">{a.doctor_name}</p>
                <p className="text-sc-muted">{[a.department, a.hospital_name].filter(Boolean).join(", ")}</p>
                <p className="mt-1 flex items-center gap-1.5 font-medium">
                  <CalendarClock className="h-4 w-4 text-sc-primary" />
                  {formatWhen(`${a.appointment_date}T${a.slot_time}:00`)}, {a.visit_type === "online" ? "Online video" : "At the hospital"}
                </p>
                {a.rejection_reason && <p className="mt-1 text-sc-danger">Reason: {a.rejection_reason}</p>}
              </div>
              <StatusPill status={a.status} label={a.status === "confirmed" && a.doctor_response === "accepted" ? "Accepted by doctor" : undefined} />
              {view === "upcoming" && (
                <div className="flex flex-wrap gap-2">
                  {a.visit_type === "online" && (
                    <button type="button" onClick={() => go("online", a.id)} className={`inline-flex items-center gap-1.5 ${primaryButton}`}>
                      <Video className="h-4 w-4" /> Open online room
                    </button>
                  )}
                  <button type="button" onClick={() => setMoving(a)} className={plainButton}>
                    Reschedule
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => window.confirm(`Cancel the appointment with ${a.doctor_name}?`) && run(() => apiFetch(`/appointments/${a.id}/cancel`, { method: "PATCH" }), "Appointment cancelled.")}
                    className={`${plainButton} text-sc-danger`}
                  >
                    Cancel
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </SectionState>
      {moving && (
        <RescheduleDialog
          appointment={moving}
          onClose={() => setMoving(null)}
          onDone={(text) => {
            setMoving(null);
            onMessage(text);
            reload();
          }}
        />
      )}
    </Card>
  );
}
