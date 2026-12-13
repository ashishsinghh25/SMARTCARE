"""Remembers whether outside services really answered.

A service is LIVE only because a real call succeeded recently, never because a key exists
(owner's brief, sections 13 and 25). The services that make calls report the outcome here; the
status page reads it. Kept in memory: after a restart everything is checked again.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Optional

_lock = threading.Lock()
_results: dict[str, dict[str, Any]] = {}


def record(key: str, ok: bool, detail: str = "") -> None:
    """Store the outcome of a real call. `detail` is shown to people: no keys, URLs with keys or health data."""
    now = datetime.now(timezone.utc)
    with _lock:
        entry = _results.setdefault(key, {"last_success_at": None, "last_error_at": None})
        entry.update(ok=ok, detail=detail[:200], checked_at=now)
        entry["last_success_at" if ok else "last_error_at"] = now


def reason(err: Exception) -> str:
    """Why a request failed, in plain words. The error's own text can contain searched places or keys."""
    name = type(err).__name__
    if "Timeout" in name:
        return "it took too long to answer"
    if "Connection" in name or "SSL" in name:
        return "it could not be reached"
    status = getattr(getattr(err, "response", None), "status_code", None)
    return f"it answered with error {status}" if status else name


def last(key: str) -> Optional[dict[str, Any]]:
    with _lock:
        entry = _results.get(key)
        return dict(entry) if entry else None


def reset() -> None:
    with _lock:
        _results.clear()
