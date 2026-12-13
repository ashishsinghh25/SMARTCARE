"""Small sliding-window rate limiter (in memory).

SMARTCARE runs one Gunicorn worker process (required by Flask-SocketIO's threading mode), so an
in-process counter sees every request. If the app is ever scaled to several processes, move these
counters to a shared store (e.g. Redis); until then this is sufficient and needs no extra service.
"""
from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Callable, Optional

from flask import jsonify, request

from app.config.settings import settings


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, bucket: str, key: str, limit: int, window_seconds: int, record: bool = True) -> Optional[int]:
        """Record one attempt. Returns None if allowed, else the seconds until the next allowed attempt.

        record=False only asks whether another attempt is allowed."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[(bucket, key)]
            while hits and hits[0] <= now - window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return max(1, int(hits[0] + window_seconds - now) + 1)
            if record:
                hits.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def client_ip() -> str:
    # ProxyFix and VisitorAddress (app/__init__.py) have already replaced the hosting proxy's own address.
    return request.remote_addr or "unknown"


def too_many_requests(retry_after: int, what: str = "attempts"):
    minutes = math.ceil(retry_after / 60)
    wait = f"{retry_after} seconds" if retry_after <= 90 else f"about {minutes} minutes"
    response = jsonify(
        {
            "error": f"Too many {what}. Please wait {wait} and try again.",
            "error_code": "RATE_LIMITED",
            "retry_after_seconds": retry_after,
        }
    )
    response.status_code = 429
    response.headers["Retry-After"] = str(retry_after)
    return response


def check_limits(rules: list[tuple[str, str, int, int]], what: str = "attempts", record: bool = True):
    """rules: (bucket, key, limit, window_seconds). Returns a 429 response or None."""
    if not settings.RATE_LIMIT_ENABLED:
        return None
    for bucket, key, limit, window in rules:
        if not key:
            continue
        retry_after = limiter.hit(bucket, key, limit, window, record)
        if retry_after is not None:
            return too_many_requests(retry_after, what)
    return None


def rate_limit(bucket: str, limit: int, window_seconds: int, key_func: Callable[[], str] = client_ip, what: str = "requests"):
    """Decorator: at most `limit` calls per `window_seconds` per key (default: client IP)."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            blocked = check_limits([(bucket, key_func(), limit, window_seconds)], what)
            if blocked is not None:
                return blocked
            return fn(*args, **kwargs)

        return wrapper

    return decorator
