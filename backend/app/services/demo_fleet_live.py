"""Sends the SIMULATED ambulance fleet to signed-in viewers over the live connection (Socket.IO).

One background task serves all viewers. It starts with the first viewer, looks at the fleet every two seconds
and ends by itself when nobody is watching any more, so nothing runs while the page is closed.

There is no shared room: every viewer gets an own message. A patient therefore receives the place of the own
ambulance only, and never sees where somebody else asked to be picked up.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Optional

from app.services import demo_fleet_service as fleet

logger = logging.getLogger("smartcare.demo_fleet")

EVENT = "demo_fleet"
MAX_VIEWERS = 80  # every live connection needs a thread of the server; others ask over HTTP instead


class FleetBroadcaster:
    def __init__(self, seconds: float = 2.0) -> None:
        self.seconds = seconds
        self._viewers: dict[str, tuple[dict[str, Any], bool, Optional[float]]] = {}
        self._lock = threading.Lock()
        self._news = threading.Event()
        self._emit: Optional[Callable[..., None]] = None
        self._start: Optional[Callable[..., Any]] = None
        self.running = False

    def use(self, socketio: Any) -> None:
        self._emit, self._start = socketio.emit, socketio.start_background_task

    def viewer_count(self) -> int:
        with self._lock:
            return len(self._viewers)

    def watch(self, sid: str, user: dict[str, Any], sees_all: bool, until: Optional[float] = None) -> bool:
        """until: when the sign-in of this viewer ends. Returns False when too many are watching."""
        with self._lock:
            if sid not in self._viewers and len(self._viewers) >= MAX_VIEWERS:
                return False
            self._viewers[sid] = (user, sees_all, until)
            start = not self.running
            self.running = True
        if start:
            self._start(self._run)
        else:
            self._news.set()
        return True

    def leave(self, sid: str) -> None:
        with self._lock:
            self._viewers.pop(sid, None)
        self._news.set()

    def tell_now(self) -> None:
        """Something changed (a booking, the control panel): do not wait for the next turn."""
        self._news.set()

    def _run(self) -> None:
        while True:
            self._news.clear()
            with self._lock:
                now = time.time()
                for sid in [s for s, (_, _, until) in self._viewers.items() if until and until < now]:
                    del self._viewers[sid]
                viewers = {sid: (user, sees_all) for sid, (user, sees_all, _) in self._viewers.items()}
                if not viewers:
                    self.running = False
                    return
            try:
                views = fleet.fleet_views(viewers)
            except Exception as exc:  # the database may be away for a moment: the next turn tries again
                logger.warning("The demo fleet could not be read: %s", type(exc).__name__)
                views = {}
            for sid, view in views.items():
                self._emit(EVENT, view, to=sid)
            self._news.wait(self.seconds)


broadcaster = FleetBroadcaster()
