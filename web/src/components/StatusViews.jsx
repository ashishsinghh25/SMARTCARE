import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Inbox, Loader2, RefreshCw } from "lucide-react";
import { apiFetch } from "../services/api";
import { ProjectCredit } from "./PublicFooter";

/**
 * Load one API resource for one dashboard section.
 *
 * Each section loads on its own, so one failing request shows an error (with Retry) in that section
 * only, instead of leaving the whole dashboard blank. A response that arrives after the component is
 * gone, or after a newer reload started, is ignored.
 */
export function useApiResource(path, { enabled = true, select } = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(Boolean(enabled && path));
  const [error, setError] = useState(null);
  const requestId = useRef(0);
  const selectRef = useRef(select);
  selectRef.current = select;

  const reload = useCallback(async () => {
    if (!enabled || !path) {
      setLoading(false);
      return null;
    }
    const id = ++requestId.current;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch(path);
      const value = selectRef.current ? selectRef.current(res) : res;
      if (id === requestId.current) setData(value);
      return value;
    } catch (err) {
      if (id === requestId.current) setError(err);
      return null;
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [path, enabled]);

  useEffect(() => {
    reload();
    return () => {
      requestId.current += 1; // ignore late answers after unmount / path change
    };
  }, [reload]);

  return { data, loading, error, reload, setData };
}

/** Loading / error (+ Retry) / empty / content for one section. */
export function SectionState({ loading, error, onRetry, isEmpty = false, emptyText = "Nothing here yet.", children }) {
  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-8 text-xs text-sc-muted" role="status">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading...
      </div>
    );
  }
  if (error) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-3 text-xs text-sc-danger"
      >
        <span className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error.message || "This section could not be loaded."}
        </span>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 rounded-full border border-red-500/40 px-2.5 py-1 font-semibold hover:bg-red-500/10"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        )}
      </div>
    );
  }
  if (isEmpty) {
    return (
      <div className="flex flex-col items-center gap-2 py-8 text-center text-xs text-sc-muted">
        <Inbox className="h-5 w-5" />
        {emptyText}
      </div>
    );
  }
  return children;
}

/** A short-lived success / error message after an action (accept, save, ...). */
export function ActionMessage({ message, onClose }) {
  if (!message) return null;
  const isError = message.type === "error";
  return (
    <div
      role={isError ? "alert" : "status"}
      className={`flex items-start justify-between gap-3 rounded-xl border p-3 text-xs ${
        isError ? "border-red-500/30 bg-red-500/10 text-sc-danger" : "border-emerald-500/30 bg-emerald-500/10 text-sc-success"
      }`}
    >
      <span>{message.text}</span>
      {onClose && (
        <button type="button" onClick={onClose} className="font-bold opacity-70 hover:opacity-100" aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

/**
 * Catches a crash while drawing a screen, so the user sees a message and a way out instead of a
 * blank page. Only the error message goes to the browser console (never patient data).
 */
export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    // eslint-disable-next-line no-console
    console.error("SMARTCARE screen error:", error?.message || error);
  }

  componentDidUpdate(prevProps) {
    if (this.state.failed && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ failed: false });
    }
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="flex min-h-screen flex-col bg-sc-bg p-6 text-sc-text">
        <div className="flex flex-1 items-center justify-center">
        <div role="alert" className="max-w-md rounded-2xl border border-sc-border bg-sc-surface p-6 text-center shadow-clinical">
          <AlertTriangle className="mx-auto h-8 w-8 text-sc-danger" />
          <h1 className="mt-3 font-display text-lg font-extrabold">This screen could not be displayed</h1>
          <p className="mt-2 text-xs text-sc-muted">
            Something went wrong while showing this page. Your data has not been changed. Reload the page, or go back to the
            start.
          </p>
          <div className="mt-5 flex justify-center gap-2">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white"
            >
              Reload
            </button>
            <a href="/" className="rounded-full border border-sc-border px-4 py-2 text-xs font-semibold">
              Home
            </a>
          </div>
        </div>
        </div>
        <ProjectCredit />
      </div>
    );
  }
}

export function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-sc-bg p-6 text-sc-text">
      <div className="flex flex-1 items-center justify-center">
      <div className="max-w-md rounded-2xl border border-sc-border bg-sc-surface p-6 text-center shadow-clinical">
        <p className="font-display text-4xl font-extrabold text-sc-primary">404</p>
        <h1 className="mt-2 font-display text-lg font-extrabold">Page not found</h1>
        <p className="mt-2 text-xs text-sc-muted">The address you opened does not exist in SMARTCARE.</p>
        <Link to="/" className="mt-5 inline-block rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white">
          Go to the home page
        </Link>
      </div>
      </div>
      <ProjectCredit />
    </div>
  );
}
