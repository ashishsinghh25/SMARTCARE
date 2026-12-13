import React, { useMemo, useState } from "react";
import { ArrowRight, BellRing, CalendarCheck, CalendarClock, CheckCircle2, Droplet, FileText, FolderLock, LayoutDashboard, UserCog, Video } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { BloodDonors } from "../components/BloodDonors";
import { BarList, countByBucket, RangePicker, timeBuckets, TrendChart } from "../components/Charts";
import { DashboardShell } from "../components/DashboardShell";
import { Card, Field, formatWhen, inputClass, LoadProblems, localDay, MetricTile, NotificationsPanel, plainButton, primaryButton, StatusPill, visitTime, words } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { VideoVisits } from "../components/VideoVisits";
import { useAuth } from "../context/AuthContext";
import { useTab } from "../hooks/useTab";
import { apiDownload, apiFetch } from "../services/api";

const PAGES = {
  overview: ["Dashboard", <LayoutDashboard />, null, "Dashboard", "Your day at a glance"],
  queue: ["Appointments", <CalendarCheck />, "Patients", "Appointments", "Accept, refuse or complete visits"],
  online: ["Online visits", <Video />, "Patients", "Online visits", "Waiting room and video call"],
  rx: ["Prescriptions", <FileText />, "Patients", "Prescriptions", "Write and look up prescriptions"],
  records: ["Shared records", <FolderLock />, "Patients", "Shared records", "Files that patients chose to show you"],
  blood: ["Blood donors", <Droplet />, "You", "Blood donors", "Register as a donor and answer requests"],
  notifications: ["Notifications", <BellRing />, "You", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "You", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);
const ACTIVE = new Set(["confirmed", "rescheduled"]);
const linkButton = "inline-flex items-center gap-1 text-xs font-semibold text-sc-primary hover:underline";
const isAccepted = (a) => a.doctor_response === "accepted";
const byTime = (a, b) => `${a.appointment_date}${a.slot_time}`.localeCompare(`${b.appointment_date}${b.slot_time}`);

function VisitStatus({ appointment: a }) {
  if (!ACTIVE.has(a.status)) return <StatusPill status={a.status} />;
  return <StatusPill status={isAccepted(a) ? "accepted" : "pending"} label={isAccepted(a) ? "Accepted" : "Waiting for you"} />;
}

function Overview({ appointments, prescriptions, loaded, go, onWriteRx }) {
  const [range, setRange] = useState("3M");
  const buckets = useMemo(() => timeBuckets(range), [range]);
  const today = localDay();
  const active = appointments.filter((a) => ACTIVE.has(a.status));
  const upcoming = active.filter((a) => a.appointment_date >= today).sort(byTime);
  const todays = upcoming.filter((a) => a.appointment_date === today);
  const waiting = active.filter((a) => !isAccepted(a));
  const shown = todays.length ? todays : upcoming.slice(0, 4);
  const n = (value) => (loaded ? value : "–");
  const perStatus = appointments.reduce((sum, a) => {
    const label = ACTIVE.has(a.status) ? (isAccepted(a) ? "Accepted" : "Waiting for you") : words(a.status);
    return { ...sum, [label]: (sum[label] || 0) + 1 };
  }, {});

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <MetricTile icon={<CalendarCheck className="h-5 w-5" />} value={n(todays.length)} label="Visits today" note={todays[0] ? `First at ${todays[0].slot_time}` : "Nothing booked for today"} onClick={() => go("queue")} />
        <MetricTile icon={<CalendarClock className="h-5 w-5" />} tone="bg-amber-500/10 text-sc-warning" value={n(waiting.length)} label="Waiting for your answer" note={waiting.length ? "Accept or refuse them" : "Nothing to answer"} onClick={() => go("queue")} />
        <MetricTile icon={<CheckCircle2 className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={n(appointments.filter((a) => a.status === "completed").length)} label="Visits completed" note="Since you joined" />
        <MetricTile icon={<FileText className="h-5 w-5" />} tone="bg-sc-secondary/10 text-sc-secondary" value={n(prescriptions.length)} label="Prescriptions written" note="Open the list" onClick={() => go("rx")} />
      </div>

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-7 [&>section]:h-full">
          <Card title="Visits per period" action={<RangePicker value={range} onChange={setRange} />}>
            <TrendChart
              name="Visits per period"
              buckets={buckets}
              series={[
                { label: "Booked", values: countByBucket(buckets, appointments.map((a) => a.created_at).filter(Boolean)) },
                { label: "Completed", values: countByBucket(buckets, appointments.filter((a) => a.status === "completed").map((a) => a.appointment_date).filter(Boolean)) },
              ]}
              height={280}
              emptyText={loaded ? "No visits in this period." : "Loading..."}
            />
          </Card>
        </div>
        <div className="xl:col-span-5 [&>section]:h-full">
          <Card
            title={todays.length ? "Today" : "Next visits"}
            action={
              <button type="button" className={linkButton} onClick={() => go("queue")}>
                View all <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            <ul className="space-y-2.5 text-xs">
              {shown.map((a) => (
                <li key={a.id} className="flex items-center gap-3 rounded-2xl bg-sc-elevated p-3">
                  <span className="w-16 shrink-0 text-sm font-bold tabular-nums">{a.slot_time}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold">{a.patient_name || "Patient"}</span>
                    <span className="block truncate text-sc-muted">{todays.length ? a.reason || words(a.visit_type || "visit") : visitTime(a)}</span>
                  </span>
                  {isAccepted(a) ? (
                    <button type="button" onClick={() => onWriteRx(a)} className={plainButton}>
                      Prescribe
                    </button>
                  ) : (
                    <VisitStatus appointment={a} />
                  )}
                </li>
              ))}
              {shown.length === 0 && <li className="rounded-2xl bg-sc-elevated p-4 text-sc-muted">{loaded ? "No visits are booked for the coming days." : "Loading..."}</li>}
            </ul>
          </Card>
        </div>
      </div>

      <Card title="All visits by status">
        <BarList rows={Object.entries(perStatus)} emptyText={loaded ? "No visits yet." : "Loading..."} />
      </Card>
    </div>
  );
}

function AppointmentQueue({ appointments, onChanged, onWriteRx, openVisit }) {
  const [busy, setBusy] = useState(null);
  const [rejecting, setRejecting] = useState(null);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState(null);

  const respond = async (appt, action, extra = {}) => {
    setBusy(appt.id);
    setMessage(null);
    try {
      await apiFetch(`/appointments/${appt.id}/respond`, { method: "PATCH", body: JSON.stringify({ action, ...extra }) });
      const done = { accept: "accepted", reject: "refused", complete: "completed" }[action];
      setMessage({ type: "success", text: `The visit of ${appt.patient_name || "the patient"} is ${done}. The patient was told.` });
      setRejecting(null);
      setReason("");
      onChanged();
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setBusy(null);
    }
  };

  const active = appointments.filter((a) => ACTIVE.has(a.status)).sort(byTime);
  const history = appointments.filter((a) => !ACTIVE.has(a.status)).sort((a, b) => byTime(b, a));

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <Card title={`Open visits (${active.length})`}>
        <ul className="space-y-3 text-xs">
          {active.map((a) => (
            <li key={a.id} className="rounded-2xl bg-sc-elevated p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                    {a.patient_name || "Patient"} <VisitStatus appointment={a} />
                  </p>
                  <p className="mt-0.5 text-sc-muted">
                    {visitTime(a)}, {words(a.visit_type || "visit").toLowerCase()}
                  </p>
                  {a.reason && <p className="mt-0.5">Reason: {a.reason}</p>}
                </div>
                <div className="flex flex-wrap gap-2">
                  {!isAccepted(a) && (
                    <button type="button" disabled={busy === a.id} onClick={() => respond(a, "accept")} className={primaryButton}>
                      Accept
                    </button>
                  )}
                  {a.visit_type === "online" && (
                    <button type="button" onClick={() => openVisit(a.id)} className={plainButton}>
                      Open the room
                    </button>
                  )}
                  <button type="button" onClick={() => onWriteRx(a)} className={plainButton}>
                    Prescribe
                  </button>
                  <button type="button" disabled={busy === a.id} onClick={() => respond(a, "complete")} className={plainButton}>
                    Mark completed
                  </button>
                  <button type="button" disabled={busy === a.id} onClick={() => setRejecting(rejecting === a.id ? null : a.id)} className={`${plainButton} text-sc-danger`}>
                    Refuse
                  </button>
                </div>
              </div>
              {rejecting === a.id && (
                <form
                  className="mt-3 flex flex-wrap items-end gap-2 border-t border-sc-border pt-3"
                  onSubmit={(e) => {
                    e.preventDefault();
                    respond(a, "reject", { reason: reason.trim() });
                  }}
                >
                  <div className="min-w-[220px] flex-1">
                    <Field label="Reason (the patient can read it)">
                      <input autoFocus required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
                    </Field>
                  </div>
                  <button type="submit" disabled={busy === a.id} className="rounded-full bg-sc-danger px-4 py-2.5 text-xs font-semibold text-white disabled:opacity-60">
                    Refuse the visit
                  </button>
                </form>
              )}
            </li>
          ))}
          {active.length === 0 && <li className="py-6 text-center text-sc-muted">No open visits.</li>}
        </ul>
      </Card>

      <Card title={`Earlier visits (${history.length})`}>
        <ul className="divide-y divide-sc-border text-xs">
          {history.slice(0, 100).map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <span>
                <span className="block font-semibold">{a.patient_name || "Patient"}</span>
                <span className="text-sc-muted">{visitTime(a)}</span>
              </span>
              <VisitStatus appointment={a} />
            </li>
          ))}
          {history.length === 0 && <li className="py-4 text-center text-sc-muted">No earlier visits yet.</li>}
        </ul>
      </Card>
    </div>
  );
}

function PrescriptionPad({ appointment, onCancel, onIssued }) {
  const [diagnosis, setDiagnosis] = useState("");
  const [medications, setMedications] = useState("");
  const [advice, setAdvice] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    const meds = medications
      .split("\n")
      .map((m) => m.trim())
      .filter(Boolean)
      .map((name) => ({ name }));
    if (meds.length === 0) {
      setMessage({ type: "error", text: "Write at least one medicine." });
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      await apiFetch("/prescriptions/create", {
        method: "POST",
        body: JSON.stringify({
          patient_user_id: appointment.patient_user_id,
          diagnosis_summary: diagnosis.trim(),
          medications: meds,
          advice: advice.trim(),
        }),
      });
      onIssued(`The prescription for ${appointment.patient_name || "the patient"} was saved. The patient can see it now.`);
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <p className="rounded-2xl bg-sc-elevated px-4 py-3 text-xs">
        <span className="block text-sm font-semibold">{appointment.patient_name || "Patient"}</span>
        <span className="text-sc-muted">Visit on {visitTime(appointment)}</span>
      </p>
      <Field label="Diagnosis">
        <input required maxLength={500} value={diagnosis} onChange={(e) => setDiagnosis(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Medicines, one per line, with dose and time">
        <textarea required rows={4} value={medications} onChange={(e) => setMedications(e.target.value)} placeholder="Paracetamol 500 mg, after meals, twice a day, 3 days" className={inputClass} />
      </Field>
      <Field label="Advice">
        <input maxLength={500} value={advice} onChange={(e) => setAdvice(e.target.value)} className={inputClass} />
      </Field>
      <div className="flex gap-2">
        <button type="submit" disabled={saving} className={primaryButton}>
          {saving ? "Saving..." : "Issue prescription"}
        </button>
        <button type="button" onClick={onCancel} className={plainButton}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Prescriptions({ rxs, rxFor, setRxFor, onIssued, go }) {
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card title="New prescription">
        {rxFor ? (
          <PrescriptionPad key={rxFor.id} appointment={rxFor} onCancel={() => setRxFor(null)} onIssued={onIssued} />
        ) : (
          <div className="text-xs">
            <p className="text-sc-muted">Choose "Prescribe" next to a visit. You can only write prescriptions for patients who have or had a visit with you.</p>
            <button type="button" onClick={() => go("queue")} className={`mt-3 ${primaryButton}`}>
              Open appointments
            </button>
          </div>
        )}
      </Card>
      <Card title={`Issued (${(rxs.data || []).length})`}>
        <SectionState loading={rxs.loading && !rxs.data} error={rxs.error} onRetry={rxs.reload} isEmpty={(rxs.data || []).length === 0} emptyText="You have not written a prescription yet.">
          <ul className="max-h-[32rem] space-y-2.5 overflow-y-auto text-xs">
            {(rxs.data || []).map((r) => (
              <li key={r.id} className="rounded-2xl bg-sc-elevated p-3.5">
                <p className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{r.diagnosis_summary || "Prescription"}</span>
                  <span className="text-[11px] text-sc-muted">{formatWhen(r.created_at)}</span>
                </p>
                <ul className="mt-1 list-disc pl-4 text-sc-muted">
                  {(r.medications || []).map((m, i) => (
                    <li key={i}>{m.name}</li>
                  ))}
                </ul>
                {r.advice && <p className="mt-1">Advice: {r.advice}</p>}
              </li>
            ))}
          </ul>
        </SectionState>
      </Card>
    </div>
  );
}

function SharedRecords() {
  const shared = useApiResource("/records/shared-with-me", { select: (r) => r.records || [] });
  const [message, setMessage] = useState(null);

  const download = async (rec) => {
    setMessage(null);
    try {
      await apiDownload(`/records/${rec.record_id}/download`, rec.file_name || "record");
    } catch (err) {
      setMessage({ type: "error", text: err.message });
    }
  };

  return (
    <Card title="Records shared with you" action={<button type="button" onClick={shared.reload} className={plainButton}>Refresh</button>}>
      <p className="mb-4 text-xs text-sc-muted">Patients choose what you may see and can take it back at any time. The patient gets a message each time you open a file.</p>
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <SectionState loading={shared.loading && !shared.data} error={shared.error} onRetry={shared.reload} isEmpty={(shared.data || []).length === 0} emptyText="No patient has shared a record with you.">
        <ul className="space-y-2.5 text-xs">
          {(shared.data || []).map((r) => (
            <li key={r.consent_id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-sc-elevated p-3.5">
              <span className="min-w-0">
                <span className="block text-sm font-semibold">{r.title}</span>
                <span className="text-sc-muted">{[r.patient_name, words(r.category), r.record_date].filter(Boolean).join(", ")}</span>
                {r.purpose && <span className="block">Shared for: {r.purpose}</span>}
                <span className="block text-sc-muted">{r.expires_at ? `You can open it until ${formatWhen(r.expires_at)}` : "No end date"}</span>
              </span>
              <button type="button" onClick={() => download(r)} className={plainButton}>
                Download
              </button>
            </li>
          ))}
        </ul>
      </SectionState>
    </Card>
  );
}

export function DoctorDashboard() {
  const { user } = useAuth();
  const [tab, go] = useTab(TABS);
  const [params, setParams] = useSearchParams();
  const openVisit = (id) => setParams(id ? { tab: "online", visit: id } : { tab: "online" });
  const [rxFor, setRxFor] = useState(null);
  const [notice, setNotice] = useState(null);
  const appts = useApiResource("/appointments", { select: (r) => r.appointments || [] });
  const rxs = useApiResource("/prescriptions", { select: (r) => r.prescriptions || [] });

  const appointments = appts.data || [];
  const waiting = appointments.filter((a) => ACTIVE.has(a.status) && !isAccepted(a)).length;
  const problems = [appts.error && `Appointments: ${appts.error.message}`, rxs.error && `Prescriptions: ${rxs.error.message}`].filter(Boolean);
  const writeRx = (appt) => {
    setRxFor(appt);
    go("rx");
  };
  const [, , , title, subtitle] = PAGES[tab];
  const name = (user?.full_name || "").replace(/^dr\.?\s+/i, "");

  return (
    <DashboardShell
      title={tab === "overview" && name ? `Welcome, Dr. ${name}` : title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] || undefined, badge: id === "queue" ? waiting || null : null }))}
      activeTab={tab}
      onTabChange={go}
    >
      <div className="space-y-5">
        <ActionMessage message={notice} onClose={() => setNotice(null)} />
        {tab === "overview" && (
          <>
            <LoadProblems
              problems={problems}
              onRetry={() => {
                appts.reload();
                rxs.reload();
              }}
            />
            <Overview appointments={appointments} prescriptions={rxs.data || []} loaded={Boolean(appts.data)} go={go} onWriteRx={writeRx} />
          </>
        )}
        {tab === "queue" && (
          <SectionState loading={appts.loading && !appts.data} error={appts.error} onRetry={appts.reload}>
            <AppointmentQueue appointments={appointments} onChanged={appts.reload} onWriteRx={writeRx} openVisit={openVisit} />
          </SectionState>
        )}
        {tab === "online" && (
          <VideoVisits
            role="doctor"
            visitId={params.get("visit")}
            openVisit={openVisit}
            onPrescribe={(id) => {
              const appt = appointments.find((a) => a.id === id);
              if (appt) writeRx(appt);
            }}
          />
        )}
        {tab === "rx" && (
          <Prescriptions
            rxs={rxs}
            rxFor={rxFor}
            setRxFor={setRxFor}
            go={go}
            onIssued={(text) => {
              setNotice({ type: "success", text });
              setRxFor(null);
              rxs.reload();
            }}
          />
        )}
        {tab === "records" && <SharedRecords />}
        {tab === "blood" && <BloodDonors />}
        {tab === "notifications" && <NotificationsPanel />}
        {tab === "account" && <AccountProfilePanel />}
      </div>
    </DashboardShell>
  );
}
