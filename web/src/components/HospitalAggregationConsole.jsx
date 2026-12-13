import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  GitCompare,
  Pencil,
  RefreshCw,
  RotateCcw,
  Search,
  XCircle,
} from "lucide-react";
import { apiFetch } from "../services/api";
import { DemoTag, StatusPill, words } from "./PartnerUI";
import { ActionMessage } from "./StatusViews";

export function HospitalAggregationConsole({ onHospitalMutated }) {
  const [sources, setSources] = useState([]);
  const [records, setRecords] = useState([]);
  const [syncLogs, setSyncLogs] = useState([]);
  const [hospitals, setHospitals] = useState([]);

  const [statusFilter, setStatusFilter] = useState("open");
  const [selectedSources, setSelectedSources] = useState(["abdm_hfr", "google_places", "nha_pmjay", "nabh_accreditation"]);
  const [searchForm, setSearchForm] = useState({ city: "Bengaluru", district: "", state: "Karnataka", pincode: "", query: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);

  const [compareData, setCompareData] = useState(null);
  const [correctTarget, setCorrectTarget] = useState(null);
  const [correctForm, setCorrectForm] = useState({ name: "", phone: "", address: "", website: "" });

  const loadAll = async () => {
    try {
      const [sRes, rRes, lRes, hRes] = await Promise.all([
        apiFetch("/aggregation/sources"),
        apiFetch(`/aggregation/records${statusFilter ? `?status=${statusFilter}` : ""}`),
        apiFetch("/aggregation/sync-logs"),
        apiFetch("/hfr/hospitals/search?per_page=40", { auth: false }),
      ]);
      setSources(sRes.sources || []);
      setRecords(rRes.records || []);
      setSyncLogs(lRes.logs || []);
      setHospitals(hRes.hospitals || []);
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  const toggleSource = (key) => {
    setSelectedSources((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  const runDiscovery = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await apiFetch("/aggregation/discover", {
        method: "POST",
        body: JSON.stringify({ ...searchForm, sources: selectedSources }),
      });
      setMsg(`${res.discovered} places found, ${res.duplicates_flagged} may already be in the list.`);
      await loadAll();
      onHospitalMutated?.();
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setBusy(false);
    }
  };

  const openCompare = async (recId) => {
    setErr(null);
    try {
      const res = await apiFetch(`/aggregation/records/${recId}/compare`);
      setCompareData(res);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleImport = async (recId, mode) => {
    setErr(null);
    try {
      const res = await apiFetch(`/aggregation/records/${recId}/import`, {
        method: "POST",
        body: JSON.stringify({ mode }),
      });
      setMsg(`Record ${res.status} (Hospital ID: ${res.hospital_id}).`);
      setCompareData(null);
      await loadAll();
      onHospitalMutated?.();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleRetry = async (recId) => {
    setErr(null);
    try {
      const res = await apiFetch(`/aggregation/records/${recId}/retry`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setMsg(`Retry completed: ${res.status}`);
      await loadAll();
      onHospitalMutated?.();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleReject = async (recId) => {
    setErr(null);
    try {
      await apiFetch(`/aggregation/records/${recId}/reject`, { method: "POST" });
      setCompareData(null);
      await loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const runSweep = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await apiFetch("/aggregation/schedule/run", { method: "POST", timeoutMs: 60000 });
      setMsg(`${res.discovered} records were checked.`);
      await loadAll();
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setBusy(false);
    }
  };

  const submitCorrection = async (e) => {
    e.preventDefault();
    if (!correctTarget) return;
    setErr(null);
    try {
      await apiFetch(`/aggregation/hospitals/${correctTarget.id}/correct`, {
        method: "PATCH",
        body: JSON.stringify(correctForm),
      });
      setMsg(`The details of ${correctForm.name} were saved.`);
      setCorrectTarget(null);
      await loadAll();
      onHospitalMutated?.();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const searchable = sources.filter((s) => s.effective_mode !== "file");
  const fromFiles = sources.filter((s) => s.effective_mode === "file");

  return (
    <div className="space-y-5">
      <ActionMessage message={msg ? { type: "success", text: msg } : null} onClose={() => setMsg(null)} />
      <ActionMessage message={err ? { type: "error", text: err } : null} onClose={() => setErr(null)} />

      {/* Connected Sources Grid */}
      <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-base font-bold flex items-center gap-2">
              <Database className="h-4 w-4 text-sc-primary" /> Data sources
            </h2>
            <p className="text-xs text-sc-muted">
              Choose which sources to search. "Simulated" means there are no credentials for the live service, so only marked sample data comes back.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={runSweep}
            className="inline-flex items-center gap-1.5 rounded-full border border-sc-border bg-sc-elevated px-3.5 py-2 text-xs font-bold hover:border-sc-primary"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Check all sources now
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {searchable.map((s) => {
            const checked = selectedSources.includes(s.source_key);
            return (
              <button
                type="button"
                key={s.id}
                aria-pressed={checked}
                onClick={() => toggleSource(s.source_key)}
                className={`rounded-xl border p-3.5 text-left align-top text-xs ${
                  checked ? "border-sc-primary bg-sc-primary/5" : "border-sc-border bg-sc-elevated/60"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="font-bold">{s.display_name}</p>
                  <StatusPill status={s.effective_mode === "live" ? "available" : "pending"} label={s.effective_mode === "live" ? "Live" : "Simulated"} />
                </div>
                <p className="mt-1 text-[12px] text-sc-muted">{s.license_notes}</p>
                <p className="mt-1.5 text-[11px] text-sc-muted">
                  {checked ? "Selected" : "Click to include"}, up to {s.rate_limit_per_min} requests a minute
                </p>
              </button>
            );
          })}
        </div>
        {fromFiles.length > 0 && (
          <p className="text-xs text-sc-muted">
            <span className="font-semibold text-sc-text">Only as imported files:</span> {fromFiles.map((s) => s.display_name).join(", ")}. These are real public lists, but they cannot be searched from here.
          </p>
        )}
      </div>

      {/* Automatic Discovery Form */}
      <form onSubmit={runDiscovery} className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-3">
        <h3 className="font-display text-sm font-bold flex items-center gap-2">
          <Search className="h-4 w-4 text-sc-primary" /> Search the selected sources
        </h3>
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5 text-xs">
          <input placeholder="City" value={searchForm.city} onChange={(e) => setSearchForm({ ...searchForm, city: e.target.value })} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
          <input placeholder="District" value={searchForm.district} onChange={(e) => setSearchForm({ ...searchForm, district: e.target.value })} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
          <input placeholder="State" value={searchForm.state} onChange={(e) => setSearchForm({ ...searchForm, state: e.target.value })} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
          <input placeholder="PIN code" value={searchForm.pincode} onChange={(e) => setSearchForm({ ...searchForm, pincode: e.target.value })} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
          <input placeholder="Hospital name" value={searchForm.query} onChange={(e) => setSearchForm({ ...searchForm, query: e.target.value })} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
        </div>
        <button type="submit" disabled={busy} className="rounded-full bg-sc-primary px-5 py-2.5 text-xs font-bold text-white hover:bg-sc-primary-hover">
          {busy ? "Searching..." : "Search"}
        </button>
      </form>

      {/* Staged Source Records + Duplicate Detection */}
      <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-bold">{statusFilter === "open" ? "Found places waiting for your decision" : "Found places"} ({records.length >= 100 ? "latest 100" : records.length})</h3>
          <div className="flex flex-wrap gap-1.5 text-[12px]">
            {[
              { id: "open", label: "To decide" },
              { id: "pending_import", label: "New" },
              { id: "duplicate_flagged", label: "Possible duplicates" },
              { id: "failed", label: "Failed" },
              { id: "imported", label: "Imported" },
              { id: "merged", label: "Merged" },
              { id: "", label: "All" },
            ].map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setStatusFilter(f.id)}
                className={`rounded-full border px-2.5 py-1 font-semibold ${
                  statusFilter === f.id ? "border-sc-primary bg-sc-primary text-white" : "border-sc-border bg-sc-elevated"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-2.5 max-h-96 overflow-y-auto pr-1">
          {records.map((r) => {
            const p = r.normalized_payload || {};
            return (
              <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sc-border bg-sc-elevated p-3.5 text-xs">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold text-sm">{p.name || "No name"}</span>
                    <DemoTag show={r.is_mock_data} />
                    <StatusPill status={{ imported: "completed", merged: "completed", duplicate_flagged: "pending", pending_import: "pending" }[r.import_status] || r.import_status} label={words(r.import_status)} />
                    <span className="text-[11px] text-sc-muted">from {words(r.source_key)}</span>
                  </div>
                  <p className="text-sc-muted">
                    {[p.address, p.city, [p.state, p.pincode].filter(Boolean).join(" "), p.phone || "no phone number"].filter(Boolean).join(", ")}
                  </p>
                  {r.match_reason && r.import_status === "duplicate_flagged" && (
                    <p className="text-[12px] font-semibold text-sc-warning flex items-center gap-1">
                      <AlertTriangle className="h-3 w-3" /> Probably already in the list ({Math.round(r.match_confidence * 100)}%): {r.match_reason}
                    </p>
                  )}
                  {r.error_message && <p className="text-[12px] text-sc-danger">Error: {r.error_message}</p>}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {r.import_status === "duplicate_flagged" && (
                    <button
                      type="button"
                      onClick={() => openCompare(r.id)}
                      className="inline-flex items-center gap-1 rounded-full bg-sc-primary px-3 py-1.5 font-bold text-white"
                    >
                      <GitCompare className="h-3.5 w-3.5" /> Compare
                    </button>
                  )}
                  {r.import_status === "pending_import" && (
                    <button
                      type="button"
                      onClick={() => handleImport(r.id, "import_new")}
                      className="inline-flex items-center gap-1 rounded-full bg-sc-success px-3 py-1.5 font-bold text-white"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Add
                    </button>
                  )}
                  {r.import_status === "failed" && (
                    <button
                      type="button"
                      onClick={() => handleRetry(r.id)}
                      className="inline-flex items-center gap-1 rounded-full bg-amber-600 px-3 py-1.5 font-bold text-white"
                    >
                      <RotateCcw className="h-3.5 w-3.5" /> Try again
                    </button>
                  )}
                  {!["imported", "merged", "rejected"].includes(r.import_status) && (
                    <button
                      type="button"
                      onClick={() => handleReject(r.id)}
                      className="inline-flex items-center gap-1 rounded-full border border-sc-border bg-sc-surface px-2.5 py-1.5 font-semibold text-sc-danger"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          {records.length === 0 && (
            <p className="py-6 text-center text-xs text-sc-muted">Nothing here. Search the sources above.</p>
          )}
        </div>
      </div>

      {/* Side-by-Side Duplicate Record Comparison */}
      {compareData && (
        <div className="rounded-2xl border-2 border-sc-primary bg-sc-surface p-5 shadow-clinical-lg space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-display text-base font-bold">Compare the two records</h3>
              <p className="text-xs text-sc-muted">
                {words(compareData.record.source_key)} and the SMARTCARE entry "{compareData.existing_hospital?.name}"
              </p>
            </div>
            <button type="button" onClick={() => setCompareData(null)} className="text-xs font-bold text-sc-muted hover:text-sc-text">
              Close
            </button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-sc-border text-[12px] text-sc-muted">
                  <th className="py-2 pr-3">Field</th>
                  <th className="py-2 pr-3">New record</th>
                  <th className="py-2 pr-3">In SMARTCARE now</th>
                  <th className="py-2">Source of that</th>
                </tr>
              </thead>
              <tbody>
                {compareData.comparisons.map((c) => (
                  <tr key={c.field} className={`border-b border-sc-border/60 ${c.differs ? "bg-amber-500/5" : ""}`}>
                    <td className="py-2 pr-3 font-semibold">{c.label}</td>
                    <td className="py-2 pr-3">{String(c.incoming_value || "")}</td>
                    <td className="py-2 pr-3">{String(c.existing_value || "")}</td>
                    <td className="py-2 text-sc-muted">{c.existing_source || ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => handleImport(compareData.record.id, "merge")}
              className="rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white"
            >
              Merge into the existing entry
            </button>
            <button
              type="button"
              onClick={() => handleImport(compareData.record.id, "import_new")}
              className="rounded-full border border-sc-border bg-sc-elevated px-4 py-2 text-xs font-bold"
            >
              Add as a separate hospital
            </button>
            <button
              type="button"
              onClick={() => handleReject(compareData.record.id)}
              className="rounded-full border border-sc-border px-4 py-2 text-xs font-bold text-sc-danger"
            >
              Do not use
            </button>
          </div>
        </div>
      )}

      {/* Manual Correction + Sync Logs */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-3">
          <h3 className="font-display text-sm font-bold flex items-center gap-2">
            <Pencil className="h-4 w-4 text-sc-primary" /> Correct a hospital by hand
          </h3>
          <select
            value={correctTarget?.id || ""}
            onChange={(e) => {
              const found = hospitals.find((h) => h.id === e.target.value);
              setCorrectTarget(found || null);
              if (found) {
                setCorrectForm({ name: found.name, phone: found.phone || "", address: found.address || "", website: found.website || "" });
              }
            }}
            className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 text-xs"
          >
            <option value="">Choose a hospital</option>
            {hospitals.map((h) => (
              <option key={h.id} value={h.id}>{h.name} ({h.city})</option>
            ))}
          </select>
          {correctTarget && (
            <form onSubmit={submitCorrection} className="space-y-2 text-xs">
              <input value={correctForm.name} onChange={(e) => setCorrectForm({ ...correctForm, name: e.target.value })} placeholder="Hospital name" className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
              <input value={correctForm.phone} onChange={(e) => setCorrectForm({ ...correctForm, phone: e.target.value })} placeholder="Phone" className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
              <input value={correctForm.address} onChange={(e) => setCorrectForm({ ...correctForm, address: e.target.value })} placeholder="Address" className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
              <button type="submit" className="rounded-full bg-sc-secondary px-4 py-2 font-bold text-white">
                Save
              </button>
            </form>
          )}
        </div>

        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-2 max-h-80 overflow-y-auto">
          <h3 className="font-display text-sm font-bold flex items-center gap-2">
            Last checks of the sources
          </h3>
          {syncLogs.map((l) => (
            <div key={l.id} className="flex flex-wrap justify-between gap-2 rounded-xl bg-sc-elevated px-3 py-2 text-xs">
              <span>
                <strong>{sources.find((s) => s.source_key === l.source_key)?.display_name || words(l.source_key)}</strong> ({l.mode_used === "live" ? "live" : "simulated"})
              </span>
              <span className="text-sc-muted">
                {l.records_discovered} found, {l.duplicates_flagged} possible duplicates{l.status === "error" ? ", failed" : ""}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
