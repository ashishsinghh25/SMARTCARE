import React from "react";
import { RefreshCw } from "lucide-react";
import { apiFetch } from "../services/api";
import { Card, formatWhen, plainButton, useAction } from "./PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "./StatusViews";

// status -> [label, colours, what it means]
const STATES = {
  LIVE: ["LIVE", "bg-emerald-500/10 text-sc-success", "a real request to it worked"],
  DEMO: ["DEMO", "bg-amber-500/10 text-sc-warning", "you can try it, the result is simulated"],
  NOT_CONFIGURED: ["NOT CONFIGURED", "bg-sc-elevated text-sc-muted", "nobody has connected it"],
  ERROR: ["ERROR", "bg-red-500/10 text-sc-danger", "it is connected, but the last request failed"],
};

function StateTag({ status }) {
  const [label, tone] = STATES[status] || STATES.ERROR;
  return <span className={`shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-bold ${tone}`}>{label}</span>;
}

/** What is really connected, as the server found out by trying. The super admin can start the checks. */
export function ConnectedServices({ title = "Connected services", canCheck = false }) {
  const list = useApiResource("/system/integrations", { select: (r) => r.integrations || [] });
  const { busy, message, setMessage, run } = useAction();
  const checkNow = () =>
    run(async () => list.setData((await apiFetch("/system/integrations/check", { method: "POST", timeoutMs: 30000 })).integrations), "Checked just now.");

  return (
    <Card
      title={title}
      action={
        canCheck && (
          <button type="button" onClick={checkNow} disabled={busy} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
            <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} /> {busy ? "Checking..." : "Check now"}
          </button>
        )
      }
    >
      <ul className="mb-4 flex flex-wrap gap-x-5 gap-y-2 text-xs text-sc-muted">
        {Object.entries(STATES).map(([status, [, , meaning]]) => (
          <li key={status} className="flex items-center gap-2">
            <StateTag status={status} /> {meaning}
          </li>
        ))}
      </ul>
      {message && (
        <div className="mb-4">
          <ActionMessage message={message} onClose={() => setMessage(null)} />
        </div>
      )}
      <SectionState loading={list.loading && !list.data} error={list.error} onRetry={list.reload} isEmpty={(list.data || []).length === 0} emptyText="The server did not report any services.">
        <ul className="divide-y divide-sc-border text-xs">
          {(list.data || []).map((item) => (
            <li key={item.key} className="flex items-start justify-between gap-4 py-3.5 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <p className="text-sm font-semibold">{item.service}</p>
                <p className="mt-0.5 text-sc-muted">{item.details}</p>
                {item.checked_at && (
                  <p className="mt-0.5 text-[11px] text-sc-muted">
                    Last tried {formatWhen(item.checked_at)}
                    {item.status === "ERROR" && item.last_success_at ? `, last worked ${formatWhen(item.last_success_at)}` : ""}
                  </p>
                )}
              </div>
              <StateTag status={item.status} />
            </li>
          ))}
        </ul>
      </SectionState>
    </Card>
  );
}
