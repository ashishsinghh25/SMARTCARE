import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  History,
  RefreshCw,
  Upload,
  Users,
} from "lucide-react";
import { apiFetch } from "../services/api";
import { formatWhen, StatTile, words } from "./PartnerUI";
import { ActionMessage } from "./StatusViews";

const fileClass =
  "w-full text-[12px] text-sc-muted file:mr-3 file:cursor-pointer file:rounded-xl file:border-0 file:bg-sc-elevated file:px-3 file:py-2 file:text-xs file:font-semibold file:text-sc-text";

export function NationwideImportDashboard({ onHospitalMutated }) {
  const [states, setStates] = useState([]);
  const [coverage, setCoverage] = useState(null);
  const [summary, setSummary] = useState(null);
  const [history, setHistory] = useState([]);
  const [outdated, setOutdated] = useState([]);
  const [activeSubTab, setActiveSubTab] = useState("import");
  const [find, setFind] = useState("");

  const [sourceName, setSourceName] = useState("ogd_directory");
  const [fileFormat, setFileFormat] = useState("csv");
  const [stateFilter, setStateFilter] = useState("");
  const [rawContent, setRawContent] = useState("");
  const [previewResult, setPreviewResult] = useState(null);
  const [staffHospitalId, setStaffHospitalId] = useState("");
  const [staffSourceName, setStaffSourceName] = useState("nmc_registry");
  const [staffFileFormat, setStaffFileFormat] = useState("json");
  const [staffRawContent, setStaffRawContent] = useState("");
  const [staffPreviewResult, setStaffPreviewResult] = useState(null);
  const [verificationEvidence, setVerificationEvidence] = useState({});
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [loadError, setLoadError] = useState(null);

  const loadAll = () => {
    Promise.all([
      apiFetch("/hospitals/states", { auth: false }),
      apiFetch("/admin/hospitals/coverage"),
      apiFetch("/admin/hospitals/import-history"),
      apiFetch("/admin/hospitals/outdated?days=90"),
      apiFetch("/admin/hospital-data/summary"),
    ])
      .then(([st, cov, hist, out, summaryResponse]) => {
        setLoadError(null);
        setStates(st.states || []);
        setCoverage(cov);
        setHistory(hist.batches || []);
        setOutdated(out.outdated || []);
        setSummary(summaryResponse);
      })
      .catch((err) => setLoadError(err.message || "Unable to load hospital data metrics."));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleFileUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const lower = file.name.toLowerCase();
    const reader = new FileReader();
    if (lower.endsWith(".xlsx")) {
      // Excel is sent as base64; the server reads the first worksheet (first row = column names).
      setFileFormat("xlsx");
      reader.onload = () => setRawContent(String(reader.result || "").split(",")[1] || "");
      reader.readAsDataURL(file);
      return;
    }
    setFileFormat(lower.endsWith(".json") ? "json" : "csv");
    reader.onload = () => setRawContent(String(reader.result || ""));
    reader.readAsText(file);
  };

  const handleStaffFileUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const isJson = file.name.toLowerCase().endsWith(".json");
    setStaffFileFormat(isJson ? "json" : "csv");
    const reader = new FileReader();
    reader.onload = () => setStaffRawContent(String(reader.result || ""));
    reader.readAsText(file);
  };

  const runImport = async (dryRun) => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await apiFetch("/admin/hospitals/import", {
        method: "POST",
        body: JSON.stringify({
          source_name: sourceName,
          file_format: fileFormat,
          state_filter: stateFilter,
          ...(fileFormat === "xlsx" ? { raw_base64: rawContent } : { raw_content: rawContent }),
          dry_run: dryRun,
        }),
      });
      setPreviewResult(res);
      if (!dryRun) {
        setFeedback({
          type: "success",
          text: `Imported: ${res.imported_count} new, ${res.updated_count} updated, ${res.rejected_count} refused.`,
        });
        loadAll();
        onHospitalMutated?.();
      }
    } catch (err) {
      setFeedback({ type: "error", text: err.message || "Import failed validation." });
    } finally {
      setBusy(false);
    }
  };

  const runStaffImport = async (dryRun) => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await apiFetch("/admin/staff/import", {
        method: "POST",
        body: JSON.stringify({
          source_name: staffSourceName,
          file_format: staffFileFormat,
          hospital_id: staffHospitalId,
          raw_content: staffRawContent,
          dry_run: dryRun,
        }),
      });
      setStaffPreviewResult(res);
      if (!dryRun) {
        setFeedback({
          type: "success",
          text: `Imported: ${res.imported_count} new, ${res.updated_count} updated, ${res.rejected_count} refused.`,
        });
        loadAll();
        onHospitalMutated?.();
      }
    } catch (err) {
      setFeedback({ type: "error", text: err.message || "Staff import failed validation." });
    } finally {
      setBusy(false);
    }
  };

  const verifyHospitalRecord = async (hospId, status) => {
    try {
      await apiFetch(`/admin/hospitals/${hospId}/verify`, {
        method: "PATCH",
        body: JSON.stringify({
          nationwide_status: status,
          reviewer_notes: `Checked by the super admin: ${status}`,
          evidence_reference: verificationEvidence[hospId],
        }),
      });
      setFeedback({ type: "success", text: `Saved: ${status}.` });
      loadAll();
      onHospitalMutated?.();
    } catch (err) {
      setFeedback({ type: "error", text: err.message });
    }
  };

  // Fresh entries from public sources are not overdue; they stay searchable so one can be verified with proof.
  const overdue = outdated.filter((h) => h.reason !== "listed");
  const listed = outdated.filter((h) => h.reason === "listed");
  const needle = find.trim().toLowerCase();
  const matches = needle ? listed.filter((h) => `${h.name} ${h.district} ${h.state}`.toLowerCase().includes(needle)) : [];

  const checkRow = (h) => (
    <div key={h.id} className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-sc-elevated p-3">
      <div>
        <p className="font-bold">{h.name}</p>
        <p className="text-[12px] text-sc-muted">
          {h.district}, {h.state}. Source: {words(h.source_type).toLowerCase()}. Status: {h.nationwide_status}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <input
          type="url"
          value={verificationEvidence[h.id] || ""}
          onChange={(e) => setVerificationEvidence({ ...verificationEvidence, [h.id]: e.target.value })}
          placeholder="https:// link to the proof"
          aria-label={`Link to the proof for ${h.name}`}
          className="min-w-56 rounded-lg border border-sc-border bg-sc-surface px-2 py-1.5 text-[12px]"
        />
        <button
          type="button"
          disabled={!verificationEvidence[h.id]}
          onClick={() => verifyHospitalRecord(h.id, "Hospital verified")}
          className="inline-flex items-center gap-1 rounded-full bg-sc-success px-3 py-1.5 text-[12px] font-bold text-white disabled:opacity-50"
        >
          <CheckCircle2 className="h-3.5 w-3.5" /> Verify
        </button>
        {h.reason !== "listed" && (
          <button
            type="button"
            onClick={() => verifyHospitalRecord(h.id, "Pending verification")}
            className="inline-flex items-center gap-1 rounded-full border border-sc-border bg-sc-surface px-3 py-1.5 text-[12px] font-semibold"
          >
            Mark as waiting
          </button>
        )}
      </div>
    </div>
  );

  return (
    <div className="space-y-5">
      <div role="tablist" aria-label="Import hospitals" className="flex flex-wrap gap-2 text-xs">
        {[
          { id: "import", label: "Hospitals from a file", icon: <Upload className="h-3.5 w-3.5" /> },
          { id: "staff", label: "Staff from a file", icon: <Users className="h-3.5 w-3.5" /> },
          { id: "coverage", label: "All states", icon: <Database className="h-3.5 w-3.5" /> },
          { id: "history", label: `Earlier imports (${history.length})`, icon: <History className="h-3.5 w-3.5" /> },
          { id: "outdated", label: `To check again (${overdue.length})`, icon: <RefreshCw className="h-3.5 w-3.5" /> },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={activeSubTab === t.id}
            onClick={() => setActiveSubTab(t.id)}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 font-semibold ${
              activeSubTab === t.id ? "bg-sc-primary text-white" : "border border-sc-border bg-sc-surface text-sc-muted hover:text-sc-text"
            }`}
          >
            {t.icon} {t.label}
          </button>
        ))}
      </div>

      {coverage?.honesty_notice && (
        <div className="flex items-start gap-2 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-sc-warning">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">About these numbers</p>
            <p>{coverage.honesty_notice}</p>
          </div>
        </div>
      )}

      {loadError && (
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs font-semibold text-sc-danger">
          {loadError}
        </div>
      )}

      <ActionMessage message={feedback} onClose={() => setFeedback(null)} />

      {coverage && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label="Real records" value={coverage.real_non_mock_records} note={`${coverage.mock_records} demo records are not counted`} />
          <StatTile label="States with records" value={`${coverage.states_with_records} of 36`} note={`${coverage.total_states} states and ${coverage.total_union_territories} union territories`} />
          <StatTile label="Verified hospitals" value={summary?.metrics?.verified_hospitals ?? "–"} note="Only with proof" />
          <StatTile label="Last import" value={coverage.last_successful_import ? formatWhen(coverage.last_successful_import) : "None yet"} />
        </div>
      )}

      {summary?.metrics && (
        <details className="rounded-2xl border border-sc-border bg-sc-surface p-5 text-xs shadow-clinical">
          <summary className="cursor-pointer text-sm font-semibold">All data quality numbers</summary>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["Records with a known source", summary.metrics.source_backed_hospitals, "Source ID and link, or the live registry"],
              ["Records without a source", summary.metrics.hospitals_without_record_source, "Not counted as source-backed"],
              ["Not verified", summary.metrics.unverified_hospitals, "Waiting or only listed"],
              ["Demo records", summary.metrics.simulated_hospitals_preserved, "Never counted as real"],
              ["Staff records with a source", summary.metrics.total_sourced_staff, "No staff are invented"],
              ["Verified qualifications", summary.metrics.verified_professional_credentials, "Checked apart from the workplace"],
              ["Verified workplaces", summary.metrics.verified_hospital_affiliations, "Needs its own proof"],
              ["Hospitals with fewer than 50 staff records", summary.metrics.hospitals_below_50_sourced_staff, "A goal, never filled with invented people"],
              ["Failed imports", summary.metrics.failed_import_batches, "Files that could not be read"],
            ].map(([label, value, note]) => (
              <StatTile key={label} label={label} value={value ?? 0} note={note} />
            ))}
          </div>
        </details>
      )}

      {/* Subtab 1: CSV / JSON Importer */}
      {activeSubTab === "import" && (
        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-4">
          <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-sc-warning">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <p>
              Only import lists you are allowed to use. Every row needs the record ID of the source and an https link to
              it. Imported hospitals are shown as "listed", never as verified.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-4 text-xs">
            <div>
              <label className="mb-1 block font-semibold text-sc-muted">Where the file comes from</label>
              <select
                value={sourceName}
                onChange={(e) => setSourceName(e.target.value)}
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              >
                <option value="ogd_directory">data.gov.in hospital directory</option>
                <option value="openstreetmap">OpenStreetMap export</option>
                <option value="nha_pmjay">NHA or state directory</option>
                <option value="hospital_submitted">Sent by the hospital itself</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-sc-muted">Format</label>
              <select
                value={fileFormat}
                onChange={(e) => setFileFormat(e.target.value)}
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              >
                <option value="csv">CSV</option>
                <option value="json">JSON</option>
                <option value="xlsx" disabled>
                  Excel (choose a file)
                </option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-sc-muted">Only this state</label>
              <select
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              >
                <option value="">All of India</option>
                {states.map((s) => (
                  <option key={s.state_name} value={s.state_name}>
                    {s.state_name} {s.is_union_territory ? "(UT)" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-sc-muted">File (.csv, .xlsx or .json)</label>
              <input type="file" accept=".csv,.xlsx,.json" onChange={handleFileUpload} className={fileClass} />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-bold flex items-center gap-1.5">
              <FileSpreadsheet className="h-3.5 w-3.5 text-sc-primary" /> Or paste the content here
            </label>
            {fileFormat === "xlsx" ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sc-border bg-sc-elevated p-3 text-[12px]">
                <span>Excel workbook loaded. The first worksheet is read; its first row must hold the column names.</span>
                <button
                  type="button"
                  onClick={() => {
                    setRawContent("");
                    setFileFormat("csv");
                  }}
                  className="rounded-full border border-sc-border px-2 py-1 font-semibold"
                >
                  Clear
                </button>
              </div>
            ) : (
              <textarea
                rows={6}
                value={rawContent}
                onChange={(e) => setRawContent(e.target.value)}
                aria-label="Content of the file" placeholder="CSV or JSON"
                className="w-full rounded-xl border border-sc-border bg-sc-elevated p-3 text-[12px]"
              />
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !rawContent.trim()}
              onClick={() => runImport(true)}
              className="rounded-full border border-sc-primary bg-sc-primary/10 px-4 py-2 text-xs font-bold text-sc-primary hover:bg-sc-primary/20"
            >
              {busy ? "Checking..." : "1. Check the file"}
            </button>
            <button
              type="button"
              disabled={busy || !rawContent.trim()}
              onClick={() => runImport(false)}
              className="rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white hover:bg-sc-primary-hover"
            >
              {busy ? "Importing..." : "2. Import the valid rows"}
            </button>
          </div>

          {previewResult && (
            <div className="space-y-3 rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-bold">
                  {previewResult.dry_run ? "Check only, nothing was saved" : "Imported"}. Status of these rows: {previewResult.assigned_status}
                </p>
                <div className="flex flex-wrap gap-3 text-[12px]">
                  <span>{previewResult.total_rows} rows</span>
                  <span className="text-sc-success">{previewResult.imported_count} new</span>
                  <span>{previewResult.updated_count} updated</span>
                  <span className="text-sc-warning">{previewResult.duplicate_count} possible duplicates</span>
                  <span className="text-sc-danger">{previewResult.rejected_count} refused</span>
                </div>
              </div>

              {previewResult.rejected_rows?.length > 0 && (
                <div className="rounded-xl border border-red-500/30 bg-red-500/5 p-3 space-y-1">
                  <p className="font-bold text-sc-danger">These rows cannot be imported:</p>
                  {previewResult.rejected_rows.map((r, i) => (
                    <p key={i} className="text-[12px]">
                      Row {r.row_number} ({r.name}): {r.reason}
                    </p>
                  ))}
                </div>
              )}

              {previewResult.preview?.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[12px]">
                    <thead>
                      <tr className="border-b border-sc-border text-sc-muted">
                        <th className="py-1.5 pr-3">Hospital</th>
                        <th className="py-1.5 pr-3">Place</th>
                        <th className="py-1.5 pr-3">Run by</th>
                        <th className="py-1.5 pr-3">What happens</th>
                        <th className="py-1.5">Warning</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previewResult.preview.map((item) => (
                        <tr key={item.row_number} className="border-b border-sc-border/50">
                          <td className="py-1.5 pr-3 font-semibold">{item.cleaned.name}</td>
                          <td className="py-1.5 pr-3">{item.cleaned.district}, {item.cleaned.state}</td>
                          <td className="py-1.5 pr-3">{item.cleaned.ownership_type}</td>
                          <td className="py-1.5 pr-3">{words(item.action)}</td>
                          <td className="py-1.5 text-sc-warning">{item.duplicate_warning || "None"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {summary?.sources?.length > 0 && (
            <div className="rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
              <h3 className="mb-2 font-bold">Where data may come from</h3>
              <div className="grid gap-2 md:grid-cols-2">
                {summary.sources.map((source) => (
                  <div key={source.source_key} className="rounded-lg border border-sc-border bg-sc-surface p-3">
                    <p className="font-semibold">{source.display_name}</p>
                    <p className="mt-1 text-[12px] text-sc-muted">
                      Access: {words(source.auth_type)}. {source.license_notes}
                    </p>
                    {source.source_url && (
                      <a className="mt-1 inline-block break-all text-[12px] text-sc-primary underline" href={source.source_url} target="_blank" rel="noreferrer">
                        {source.source_url}
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {activeSubTab === "staff" && (
        <div className="space-y-4 rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical">
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-sc-warning">
            Only import public or authorised staff records, each with its source link and record ID. Qualifications and
            workplace are checked separately. Contact details are never imported.
          </div>
          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <label className="space-y-1">
              <span className="block font-bold">SMARTCARE ID of the hospital</span>
              <input
                value={staffHospitalId}
                onChange={(e) => setStaffHospitalId(e.target.value)}
                placeholder="For example hfr-..."
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span className="block font-bold">Where the list comes from</span>
              <select
                value={staffSourceName}
                onChange={(e) => setStaffSourceName(e.target.value)}
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              >
                <option value="nmc_registry">National Medical Commission / Indian Medical Register</option>
                <option value="state_medical_council">State Medical Council</option>
                <option value="official_website">Official hospital website</option>
                <option value="state_health_directory">Official State/UT directory</option>
                <option value="hospital_submitted">Authorized hospital submission</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="block font-bold">Format</span>
              <select
                value={staffFileFormat}
                onChange={(e) => setStaffFileFormat(e.target.value)}
                className="w-full rounded-xl border border-sc-border bg-sc-elevated px-3 py-2"
              >
                <option value="json">JSON</option>
                <option value="csv">CSV</option>
              </select>
            </label>
          </div>
          <label className="block text-xs font-bold">
            File (.csv or .json)
            <input type="file" accept=".csv,.json" onChange={handleStaffFileUpload} className={`mt-1 block ${fileClass}`} />
          </label>
          <textarea
            rows={6}
            value={staffRawContent}
            onChange={(e) => setStaffRawContent(e.target.value)}
            aria-label="Content of the staff file" placeholder="Or paste CSV or JSON here"
            className="w-full rounded-xl border border-sc-border bg-sc-elevated p-3 text-[12px]"
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !staffHospitalId.trim() || !staffRawContent.trim()}
              onClick={() => runStaffImport(true)}
              className="rounded-full border border-sc-primary bg-sc-primary/10 px-4 py-2 text-xs font-bold text-sc-primary disabled:opacity-50"
            >
              1. Check the file
            </button>
            <button
              type="button"
              disabled={busy || !staffHospitalId.trim() || !staffRawContent.trim()}
              onClick={() => runStaffImport(false)}
              className="rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white disabled:opacity-50"
            >
              2. Import the valid rows
            </button>
          </div>
          {staffPreviewResult && (
            <div className="space-y-2 rounded-xl border border-sc-border bg-sc-elevated p-4 text-xs">
              <p className="font-bold">
                {staffPreviewResult.dry_run ? "Check only, nothing was saved" : "Imported"}: {staffPreviewResult.imported_count} new, {staffPreviewResult.updated_count} updated,{" "}
                {staffPreviewResult.rejected_count} refused
              </p>
              <p className="text-sc-muted">{staffPreviewResult.verification_notice}</p>
              {staffPreviewResult.rejected_rows?.map((row) => (
                <p key={row.row_number} className="text-sc-danger">Row {row.row_number}: {row.reason}</p>
              ))}
              {staffPreviewResult.preview?.map((row) => (
                <p key={row.row_number}>
                  Row {row.row_number}: {row.full_name}, {words(row.staff_type)}, {words(row.action)}. Qualification: {words(row.professional_credential_status)}. Workplace:{" "}
                  {words(row.affiliation_verification_status)}
                </p>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Subtab 2: State-wise Coverage across All 36 States & UTs */}
      {activeSubTab === "coverage" && coverage && (
        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <h3 className="font-display text-sm font-bold">Records in all states and union territories</h3>
            <div className="flex flex-wrap gap-2 text-[12px]">
              {Object.entries(coverage.source_breakdown || {}).map(([k, v]) => (
                <span key={k} className="rounded-full bg-sc-elevated px-2.5 py-0.5">
                  {words(k)}: {v}
                </span>
              ))}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-sc-border text-[12px] text-sc-muted">
                  <th className="py-2 pr-3">State</th>
                  <th className="py-2 pr-3">Official code</th>
                  <th className="py-2 pr-3">All</th>
                  <th className="py-2 pr-3">In ABDM</th>
                  <th className="py-2 pr-3">Verified</th>
                  <th className="py-2 pr-3">Listed</th>
                  <th className="py-2 pr-3">Waiting</th>
                  <th className="py-2 pr-3">Demo</th>
                  <th className="py-2">Sources</th>
                </tr>
              </thead>
              <tbody>
                {coverage.states.map((st) => (
                  <tr key={st.state_name} className="border-b border-sc-border/50">
                    <td className="py-2 pr-3 font-semibold">
                      {st.state_name}{" "}
                      {st.is_union_territory && (
                        <span className="ml-1 rounded bg-sc-elevated px-1.5 py-0.5 text-[11px]">UT</span>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-sc-muted">{st.state_lgd_code}</td>
                    <td className="py-2 pr-3 font-bold">{st.collected_count}</td>
                    <td className="py-2 pr-3 text-sc-success">{st.abdm_registered_count}</td>
                    <td className="py-2 pr-3 text-sc-success">{st.hospital_verified_count}</td>
                    <td className="py-2 pr-3 text-sc-primary">{st.source_listed_count}</td>
                    <td className="py-2 pr-3">{st.pending_count}</td>
                    <td className="py-2 pr-3 text-sc-warning">{st.mock_count}</td>
                    <td className="py-2 text-[12px] text-sc-muted">{st.sources.map(words).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Subtab 3: Import History */}
      {activeSubTab === "history" && (
        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-2 text-xs">
          <h3 className="font-display text-sm font-bold">Earlier imports</h3>
          {history.length === 0 ? (
            <p className="text-sc-muted">Nothing was imported from a file yet.</p>
          ) : (
            history.map((b) => (
              <div key={b.id} className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-sc-elevated p-3">
                <div>
                  <p className="font-bold">
                    {words(b.source_name)} ({b.file_format.toUpperCase()}){b.state_filter ? `, ${b.state_filter}` : ""}
                  </p>
                  <p className="text-[12px] text-sc-muted">
                    {formatWhen(b.created_at)}
                  </p>
                </div>
                <div className="flex gap-3 text-[12px]">
                  <span className="text-sc-success">{b.imported_count} new</span>
                  <span>{b.updated_count} updated</span>
                  <span className="text-sc-warning">{b.duplicate_count} possible duplicates</span>
                  <span className="text-sc-danger">{b.rejected_count} refused</span>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* Subtab 4: Verification & Outdated Record Review */}
      {activeSubTab === "outdated" && (
        <div className="rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical space-y-2 text-xs">
          <h3 className="font-display text-sm font-bold">Real hospitals whose details should be checked again</h3>
          {overdue.length === 0 ? <p className="text-sc-muted">Everything is up to date.</p> : overdue.map(checkRow)}
          {listed.length > 0 && (
            <div className="space-y-2 border-t border-sc-border pt-4">
              <label className="block">
                <span className="mb-1 block font-semibold">Verify a place from the public list</span>
                <span className="mb-2 block text-sc-muted">
                  {listed.length} places are listed from public sources. They need no action. If you have proof for one, find it by name.
                </span>
                <input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Name or district" className="w-full max-w-sm rounded-xl border border-sc-border bg-sc-elevated px-3 py-2" />
              </label>
              {needle && matches.length === 0 && <p className="text-sc-muted">No listed place has this name.</p>}
              {matches.slice(0, 10).map(checkRow)}
              {matches.length > 10 && <p className="text-sc-muted">{matches.length - 10} more. Type more of the name.</p>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
