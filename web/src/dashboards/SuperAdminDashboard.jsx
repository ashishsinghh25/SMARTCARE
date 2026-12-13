import React, { useMemo, useState } from "react";
import { Ambulance, ArrowRight, BellRing, Building2, CalendarCheck, ClipboardCheck, Database, FlaskConical, LayoutDashboard, Link2, ScrollText, Server, Upload, UserCog, Users } from "lucide-react";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { BarList, CHART_COLORS, RangePicker, sumByBucket, timeBuckets, TrendChart } from "../components/Charts";
import { DashboardShell } from "../components/DashboardShell";
import { HospitalAggregationConsole } from "../components/HospitalAggregationConsole";
import { NationwideImportDashboard } from "../components/NationwideImportDashboard";
import { timeAgo } from "../components/NotificationBell";
import { Card, Field, formatWhen, inputClass, LoadProblems, MetricTile, NotificationsPanel, plainButton, primaryButton, StatusPill, useAction, words } from "../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../components/StatusViews";
import { useTab } from "../hooks/useTab";
import { apiFetch } from "../services/api";
import { DemoFleetPanel } from "./DemoFleetPanel";
import { AuditLogPanel, PartnerVerificationPanel, ROLE_NAMES, SystemStatusPanel, UserManagementPanel } from "./AdminPanels";

// id -> [menu label, icon, group, page title, subtitle]
const PAGES = {
  overview: ["Dashboard", <LayoutDashboard />, null, "Dashboard", "What is happening on SMARTCARE"],
  review: ["Waiting for review", <ClipboardCheck />, "People and partners", "Waiting for review", "Check the papers before you verify anyone"],
  users: ["Users and roles", <Users />, "People and partners", "Users and roles", "Find accounts, suspend or reactivate them"],
  partners: ["Labs and pharmacies", <FlaskConical />, "People and partners", "Labs and pharmacies", "Verify diagnostic centres and pharmacies"],
  nationwide: ["Import hospitals", <Upload />, "Hospital data", "Import hospitals", "Load official lists of hospitals and staff"],
  importer: ["Data sources", <Database />, "Hospital data", "Data sources", "Compare records from several sources before adding them"],
  registry: ["ABDM registry", <Link2 />, "Hospital data", "ABDM registry", "Connection to the national Health Facility Registry"],
  fleet: ["Demo ambulances", <Ambulance />, "System", "Demo ambulances", "Control the simulated fleet around Sapthagiri NPS University"],
  audit: ["Audit log", <ScrollText />, "System", "Audit log", "Who did what, and when"],
  system: ["System status", <Server />, "System", "System status", "Server health and connected services"],
  notifications: ["Notifications", <BellRing />, "System", "Notifications", "Messages for you"],
  account: ["My account", <UserCog />, "System", "My account", "Your name and language"],
};
const TABS = Object.keys(PAGES);

const post = (path, body) => apiFetch(path, { method: "POST", body: JSON.stringify(body) });
const patch = (path, body) => apiFetch(path, { method: "PATCH", body: JSON.stringify(body) });
const place = (...parts) => parts.filter(Boolean).join(", ");

/** Everything that waits for a decision, as one list. Simulated and publicly listed records never wait. */
function reviewItems(overview) {
  if (!overview) return [];
  const facilities = overview.pending_facilities || [];
  const accounts = overview.pending_hospitals || [];
  const facilityOf = (account) => facilities.find((f) => f.id === account.id || f.legacy_hospital_id === account.id);
  const withAccount = new Set(accounts.map((a) => facilityOf(a)?.id).filter(Boolean));
  const verifyFacility = (id, evidence) => post(`/hfr/hospitals/${id}/verify`, { decision: "verified", evidence_reference: evidence });
  return [
    ...accounts.map((h) => {
      const facility = facilityOf(h);
      return {
        id: `account-${h.id}`,
        kind: "Hospital",
        name: h.name,
        detail: place(h.city, `registration ${h.registration_number || "not given"}`),
        evidence: true,
        // A hospital account and its entry in the hospital list are two records of one hospital.
        verify: async (evidence) => {
          await patch(`/admin/hospitals/${h.id}/verify`, { evidence_reference: evidence });
          if (facility && facility.id !== h.id) await verifyFacility(facility.id, evidence);
        },
      };
    }),
    ...facilities
      .filter((f) => !withAccount.has(f.id))
      .map((f) => ({
        id: `facility-${f.id}`,
        kind: "Hospital",
        name: f.name,
        detail: place(f.city, f.state, f.submitted_at && `submitted ${formatWhen(f.submitted_at)}`),
        evidence: true,
        needsReason: true,
        verify: (evidence) => verifyFacility(f.id, evidence),
        reject: (reason) => post(`/hfr/hospitals/${f.id}/verify`, { decision: "rejected", review_notes: reason }),
      })),
    ...(overview.pending_doctors || []).map((d) => ({
      id: `doctor-${d.id}`,
      kind: "Doctor",
      name: d.full_name,
      detail: place(d.speciality, `registration ${d.medical_registration_number || "not given"}`),
      verify: () => patch(`/doctors/${d.id}/verify`, {}),
    })),
    ...(overview.pending_providers || []).map((p) => ({
      id: `provider-${p.id}`,
      kind: "Ambulance service",
      name: p.organization_name,
      detail: place(p.city, `registration ${p.registration_number || "not given"}`),
      verify: () => patch(`/ambulance/providers/${p.id}/verify`, { decision: "verified" }),
      reject: () => patch(`/ambulance/providers/${p.id}/verify`, { decision: "rejected" }),
    })),
    ...(overview.pending_drivers || []).map((d) => ({
      id: `driver-${d.id}`,
      kind: "Ambulance driver",
      name: d.full_name,
      detail: `licence ${d.license_number || "not given"}`,
      verify: () => patch(`/ambulance/drivers/${d.id}/verify`, { decision: "verified" }),
      reject: () => patch(`/ambulance/drivers/${d.id}/verify`, { decision: "rejected" }),
    })),
    ...(overview.pending_hospital_claims || []).map((c) => ({
      id: `claim-${c.id}`,
      kind: "Request to manage a hospital",
      name: c.hospital_name,
      detail: place(c.city, c.claimant_name && `asked by ${c.claimant_name}`, c.position),
      proof: c.proof_url,
      note: c.message,
      needsReason: true,
      check: "I opened the link and it shows that this person works for this hospital.",
      yes: "Let them manage it",
      no: "Do not allow",
      verify: () => post(`/hfr/hospital-claims/${c.id}/decision`, { decision: "approve" }),
      reject: (reason) => post(`/hfr/hospital-claims/${c.id}/decision`, { decision: "reject", reason }),
      done: "now managed by this account. The entry itself still has to be verified",
      refused: "not handed over",
    })),
    ...(overview.pending_benefits || []).map((b) => ({
      id: `benefit-${b.id}`,
      kind: "Offer",
      name: b.title || "Offer without a title",
      detail: b.provider || "",
      check: "I read the offer and it is correct.",
      yes: "Approve",
      no: "Do not approve",
      done: "now visible to patients",
      refused: "not approved",
      verify: () => post(`/admin/benefits/moderate/${b.id}`, { status: "approved" }),
      reject: () => post(`/admin/benefits/moderate/${b.id}`, { status: "rejected" }),
    })),
  ];
}

function ReviewItem({ item, busy, run }) {
  const [open, setOpen] = useState(false);
  const [checked, setChecked] = useState(false);
  const [evidence, setEvidence] = useState("");
  const [reason, setReason] = useState("");
  return (
    <li className="rounded-2xl border border-sc-border bg-sc-elevated p-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold">{item.name}</p>
          <p className="text-sc-muted">
            {item.kind}
            {item.detail ? `, ${item.detail}` : ""}
          </p>
        </div>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={plainButton}>
          {open ? "Close" : "Review"}
        </button>
      </div>
      {open && (
        <form
          className="mt-4 max-w-xl space-y-3 border-t border-sc-border pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            run(() => item.verify(evidence.trim()), `${item.name} is ${item.done || "now verified"}.`);
          }}
        >
          {item.proof && (
            <a href={item.proof} target="_blank" rel="noreferrer" className="block break-all font-semibold text-sc-primary hover:underline">
              {item.proof}
            </a>
          )}
          {item.note && <p>Message: {item.note}</p>}
          {item.evidence && (
            <Field label="Link to the proof (https), for example the hospital's page in an official register">
              <input type="url" required pattern="https://.*" value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="https://" className={inputClass} />
            </Field>
          )}
          <label className="flex items-start gap-2">
            <input type="checkbox" required checked={checked} onChange={(e) => setChecked(e.target.checked)} className="mt-0.5" />
            {item.check || "I compared the name and the registration number with an official source."}
          </label>
          {item.needsReason && (
            <Field label="Reason, if you refuse">
              <input maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            </Field>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={busy || !checked} className={primaryButton}>
              {item.yes || "Verify"}
            </button>
            {item.reject && (
              <button
                type="button"
                disabled={busy || (item.needsReason && !reason.trim())}
                onClick={() => run(() => item.reject(reason.trim()), `${item.name} was ${item.refused || "not verified"}.`)}
                className={`${plainButton} text-sc-danger`}
              >
                {item.no || "Do not verify"}
              </button>
            )}
          </div>
        </form>
      )}
    </li>
  );
}

function ReviewPanel({ overview, items }) {
  const { busy, message, setMessage, run } = useAction(overview.reload);
  const listed = overview.data?.analytics || {};
  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <Card title={`Waiting for review (${items.length})`} action={<button type="button" onClick={overview.reload} className={plainButton}>Refresh</button>}>
        <SectionState loading={overview.loading && !overview.data} error={overview.error} onRetry={overview.reload} isEmpty={items.length === 0} emptyText="Nothing is waiting. New doctors, hospitals, drivers, offers and requests to manage a hospital appear here.">
          <ul className="space-y-3">
            {items.map((item) => (
              <ReviewItem key={item.id} item={item} busy={busy} run={run} />
            ))}
          </ul>
        </SectionState>
      </Card>
      <p className="px-1 text-xs text-sc-muted">
        {listed.listed_places || 0} places and {listed.listed_ambulance_services || 0} ambulance services come from public sources. They are shown as "listed", not as verified, and need no decision. Demo records can never be verified.
      </p>
    </div>
  );
}

function Overview({ overview, items, go }) {
  const stats = useApiResource("/admin/analytics");
  const [range, setRange] = useState("3M");
  const buckets = useMemo(() => timeBuckets(range), [range]);
  const days = stats.data?.per_day || {};
  const series = [
    { label: "New accounts", values: sumByBucket(buckets, days.users) },
    { label: "Appointments", values: sumByBucket(buckets, days.appointments) },
    { label: "Ambulance bookings", values: sumByBucket(buckets, days.ambulance_bookings) },
  ];
  const a = overview.data?.analytics;
  const n = (value) => (value === undefined ? "–" : value.toLocaleString("en-IN"));
  const named = (counts, names = {}) => Object.entries(counts || {}).map(([key, count]) => [names[key] || words(key), count]).sort((x, y) => y[1] - x[1]);
  const problems = [overview.error && `Overview: ${overview.error.message}`, stats.error && `Charts: ${stats.error.message}`].filter(Boolean);
  const reload = () => {
    overview.reload();
    stats.reload();
  };

  return (
    <div className="space-y-5">
      <LoadProblems problems={problems} onRetry={reload} />
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <MetricTile icon={<Users className="h-5 w-5" />} value={n(a?.total_users)} label="Accounts" note={stats.data ? `${stats.data.demo_accounts} of them are demo accounts` : ""} onClick={() => go("users")} />
        <MetricTile icon={<Building2 className="h-5 w-5" />} tone="bg-sc-success/10 text-sc-success" value={n(a?.listed_places)} label="Real places listed" note={`and ${n(a?.listed_ambulance_services)} ambulance services`} onClick={() => go("nationwide")} />
        <MetricTile icon={<CalendarCheck className="h-5 w-5" />} tone="bg-sc-secondary/10 text-sc-secondary" value={n(a?.appointments)} label="Appointments" note={`${n(a?.emergency_requests)} SOS demonstrations`} />
        <MetricTile
          icon={<ClipboardCheck className="h-5 w-5" />}
          tone={items.length ? "bg-sc-danger/10 text-sc-danger" : "bg-sc-success/10 text-sc-success"}
          value={overview.data ? items.length : "–"}
          label="Waiting for review"
          note={items.length ? "Open the list" : "Nothing to do"}
          onClick={() => go("review")}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-8 [&>section]:h-full">
          <Card title="Activity on the platform" action={<RangePicker value={range} onChange={setRange} />}>
            <TrendChart name="Activity on the platform" buckets={buckets} series={series} height={300} emptyText={stats.loading ? "Loading..." : "Nothing happened in this period."} />
          </Card>
        </div>
        <div className="xl:col-span-4 [&>section]:h-full">
          <Card
            title="Latest activity"
            action={
              <button type="button" onClick={() => go("audit")} className="inline-flex items-center gap-1 text-xs font-semibold text-sc-primary hover:underline">
                Audit log <ArrowRight className="h-3.5 w-3.5" />
              </button>
            }
          >
            <ul className="divide-y divide-sc-border text-xs">
              {(overview.data?.audit_logs || []).slice(0, 7).map((l) => (
                <li key={l.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{words((l.action || "").toLowerCase())}</span>
                    <span className="text-sc-muted">{words(l.actor_role)}</span>
                  </span>
                  <span className="shrink-0 text-[11px] text-sc-muted">{timeAgo(l.timestamp)}</span>
                </li>
              ))}
              {overview.data && !overview.data.audit_logs?.length && <li className="py-4 text-sc-muted">Nothing recorded yet.</li>}
            </ul>
          </Card>
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        <Card title="Accounts by role">
          <BarList rows={named(stats.data?.users_by_role, ROLE_NAMES)} emptyText={stats.loading ? "Loading..." : "No accounts yet."} />
        </Card>
        <Card title="Hospitals by state">
          <BarList rows={(stats.data?.hospitals_by_state || []).map((r) => [r.state, r.count])} color={CHART_COLORS[1]} emptyText={stats.loading ? "Loading..." : "No hospitals yet."} />
        </Card>
        <div className="space-y-5 md:col-span-2 xl:col-span-1">
          <Card title="Appointments by status">
            <BarList rows={named(stats.data?.appointments_by_status)} color={CHART_COLORS[2]} emptyText={stats.loading ? "Loading..." : "No appointments yet."} />
          </Card>
          <Card title="Ambulance bookings by status">
            <BarList rows={named(stats.data?.ambulance_bookings_by_status)} color={CHART_COLORS[2]} emptyText={stats.loading ? "Loading..." : "No ambulance was booked yet."} />
          </Card>
        </div>
      </div>
    </div>
  );
}

const SYNC_MODES = { production: "Live registry", sandbox: "ABDM test registry (sandbox)", mock: "Simulated registry" };

function RegistryPanel() {
  const logs = useApiResource("/hfr/sync-logs");
  const [facilityId, setFacilityId] = useState("");
  const { busy, message, setMessage, run } = useAction(logs.reload);
  const mode = logs.data?.abdm_hfr_mode;

  const test = async (e) => {
    e.preventDefault();
    const res = await run(() => post("/hfr/connection/test", { sample_facility_id: facilityId.trim() }));
    // Only a real answer from the registry counts as success.
    if (res) setMessage({ type: res.connection_state === "LIVE_VERIFIED" ? "success" : "error", text: res.message || words(String(res.connection_state).toLowerCase()) });
  };
  const sync = async () => {
    const res = await run(() => post("/hfr/sync", {}));
    if (res) setMessage({ type: "success", text: `${res.synced_count} facilities were checked (${(SYNC_MODES[res.mode] || words(res.mode)).toLowerCase()}).` });
  };

  return (
    <div className="space-y-5">
      <ActionMessage message={message} onClose={() => setMessage(null)} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Connection" action={mode && <StatusPill status={mode === "mock" ? "pending" : "available"} label={SYNC_MODES[mode] || words(mode)} />}>
          <p className="text-xs text-sc-muted">
            The Health Facility Registry (HFR) is India's official list of hospitals and clinics. A live connection needs credentials from ABDM; without them SMARTCARE only uses clearly marked sample data.
          </p>
          <form onSubmit={test} className="mt-4 space-y-3">
            <Field label="HFR facility ID to look up (12 characters)">
              <input required maxLength={20} value={facilityId} onChange={(e) => setFacilityId(e.target.value)} placeholder="IN..." className={inputClass} />
            </Field>
            <div className="flex flex-wrap gap-2">
              <button type="submit" disabled={busy} className={primaryButton}>
                {busy ? "Please wait..." : "Test the connection"}
              </button>
              <button type="button" disabled={busy} onClick={sync} className={plainButton}>
                Synchronise the list
              </button>
            </div>
          </form>
        </Card>
        <Card title="Last synchronisations" action={<button type="button" onClick={logs.reload} className={plainButton}>Refresh</button>}>
          <SectionState loading={logs.loading && !logs.data} error={logs.error} onRetry={logs.reload} isEmpty={!logs.data?.logs?.length} emptyText="No synchronisation yet.">
            <ul className="max-h-80 divide-y divide-sc-border overflow-y-auto text-xs">
              {(logs.data?.logs || []).slice(0, 20).map((l) => (
                <li key={l.id} className="flex items-center justify-between gap-3 py-2.5">
                  <span>
                    <span className="block font-medium">{SYNC_MODES[l.abdm_mode] || words(l.abdm_mode)}</span>
                    <span className="text-sc-muted">{l.records_fetched} records</span>
                  </span>
                  <StatusPill status={l.status === "success" ? "completed" : l.status} label={words(l.status)} />
                </li>
              ))}
            </ul>
          </SectionState>
        </Card>
      </div>
    </div>
  );
}

export function SuperAdminDashboard() {
  const [tab, go] = useTab(TABS);
  const overview = useApiResource("/admin/overview");
  const items = useMemo(() => reviewItems(overview.data), [overview.data]);
  const [, , , title, subtitle] = PAGES[tab];

  return (
    <DashboardShell
      title={title}
      subtitle={subtitle}
      navItems={TABS.map((id) => ({ id, label: PAGES[id][0], icon: PAGES[id][1], group: PAGES[id][2] || undefined, badge: id === "review" ? items.length || null : null }))}
      activeTab={tab}
      onTabChange={go}
    >
      {tab === "overview" && <Overview overview={overview} items={items} go={go} />}
      {tab === "review" && <ReviewPanel overview={overview} items={items} />}
      {tab === "users" && <UserManagementPanel />}
      {tab === "partners" && <PartnerVerificationPanel />}
      {tab === "nationwide" && <NationwideImportDashboard onHospitalMutated={overview.reload} />}
      {tab === "importer" && <HospitalAggregationConsole onHospitalMutated={overview.reload} />}
      {tab === "registry" && <RegistryPanel />}
      {tab === "fleet" && <DemoFleetPanel />}
      {tab === "audit" && <AuditLogPanel />}
      {tab === "system" && <SystemStatusPanel />}
      {tab === "notifications" && <NotificationsPanel />}
      {tab === "account" && <AccountProfilePanel />}
    </DashboardShell>
  );
}
