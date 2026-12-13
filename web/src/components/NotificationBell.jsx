import React, { useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { apiFetch } from "../services/api";
import { SectionState, useApiResource } from "./StatusViews";

const REFRESH_MS = 60000;

/** One shared place for "how long ago". */
export function timeAgo(iso) {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const minutes = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.round(minutes / 60)} h ago`;
  if (minutes < 43200) return `${Math.round(minutes / 1440)} d ago`;
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** Closes a menu on an outside click or Escape. */
export function useDismiss(open, close) {
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (ref.current && !ref.current.contains(e.target)) close();
    };
    const onKey = (e) => e.key === "Escape" && close();
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, close]);
  return ref;
}

export function NotificationBell({ onViewAll }) {
  const [open, setOpen] = useState(false);
  const list = useApiResource("/notifications", { select: (r) => r.notifications || [] });
  const { reload } = list;
  const ref = useDismiss(open, () => setOpen(false));
  const rows = list.data || [];
  const unread = rows.filter((n) => !n.is_read).length;

  useEffect(() => {
    const timer = setInterval(() => document.visibilityState === "visible" && reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  const markRead = async (n) => {
    if (n.is_read) return;
    list.setData(rows.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
    try {
      await apiFetch(`/notifications/${n.id}/read`, { method: "PATCH" });
    } catch {
      reload(); // show the real state again
    }
  };
  const markAllRead = async () => {
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
    } finally {
      reload();
    }
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
          if (!open) reload();
        }}
        className="relative inline-flex h-11 w-11 items-center justify-center rounded-full border border-sc-border bg-sc-surface hover:bg-sc-elevated"
      >
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-5 items-center justify-center rounded-full bg-sc-danger px-1 text-[11px] font-bold text-white">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 top-[calc(100%+8px)] z-50 w-[min(22rem,calc(100vw-2rem))] rounded-2xl border border-sc-border bg-sc-surface p-2 shadow-clinical-lg">
          <div className="flex items-center justify-between gap-2 px-3 py-2">
            <p className="text-sm font-bold">Notifications</p>
            {unread > 0 && (
              <button type="button" onClick={markAllRead} className="text-xs font-semibold text-sc-primary hover:underline">
                Mark all as read
              </button>
            )}
          </div>
          <SectionState loading={list.loading && !list.data} error={list.error} onRetry={reload} isEmpty={rows.length === 0} emptyText="Nothing new.">
            <ul className="max-h-80 overflow-y-auto">
              {rows.slice(0, 8).map((n) => (
                <li key={n.id}>
                  <button type="button" onClick={() => markRead(n)} className="flex w-full items-start gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs hover:bg-sc-elevated">
                    <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.is_read ? "bg-transparent" : "bg-sc-primary"}`} />
                    <span className="min-w-0 flex-1">
                      <span className="flex justify-between gap-2">
                        <span className="font-semibold">{n.title}</span>
                        <span className="shrink-0 text-[11px] text-sc-muted">{timeAgo(n.created_at)}</span>
                      </span>
                      <span className="text-sc-muted">{n.body}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </SectionState>
          {onViewAll && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onViewAll();
              }}
              className="mt-1 w-full rounded-full py-2 text-xs font-semibold text-sc-primary hover:bg-sc-elevated"
            >
              View all
            </button>
          )}
        </div>
      )}
    </div>
  );
}
