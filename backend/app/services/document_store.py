"""SQL-backed document store: same interface and behaviour as LocalFirestoreEmulator.

Before Stage 2 the app's document collections lived in one JSON file that was rewritten on every
write and that Render wipes on every restart. This store keeps the same API (get_doc, set_doc,
add_doc, delete_doc, query, run_atomic, rtdb_*, *_ephemeral) so none of the route code changes, but
stores every document as a row of the `app_documents` table in the main SQL database.

Concurrency: like the JSON store, all operations are serialised by one process-wide re-entrant lock
(`run_atomic` relies on this). Each operation is its own short transaction on its own connection, so
documents are durable as soon as the call returns, exactly like the JSON store's write-through.
Run a single server process (gunicorn -w 1 with threads), as Flask-SocketIO requires anyway.

Ephemeral values (OTPs, webhook de-duplication) stay in memory, as before.
"""
from __future__ import annotations

import copy
import json
import math
import threading
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Optional

from sqlalchemy import delete, insert, inspect, select, update

from app.db.models import DocumentRecord

RTDB_COLLECTION = "__rtdb__"
SEED_MARKER_COLLECTION = "_seed_markers"
_TABLE = DocumentRecord.__table__


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    return str(value)


def _clean_floats(value: Any) -> Any:
    # PostgreSQL's json type rejects NaN/Infinity; store them as null instead of failing the request.
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean_floats(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean_floats(v) for v in value]
    return value


def normalize_document(data: Any) -> Any:
    """Return a JSON-safe deep copy (what the JSON file would have stored)."""
    return _clean_floats(json.loads(json.dumps(data, default=_json_default)))


def _rtdb_path(path: str) -> str:
    return "/".join(p for p in path.strip("/").split("/") if p)


class SqlDocumentStore:
    backend_name = "sql"

    def __init__(self, engine=None) -> None:
        self._engine_override = engine
        self._lock = threading.RLock()
        self._ephemeral: dict[str, tuple[Any, float]] = {}

    # -- plumbing -------------------------------------------------------------------------------
    @property
    def engine(self):
        if self._engine_override is not None:
            return self._engine_override
        from app.db import session as db_session

        return db_session.engine

    def table_ready(self) -> bool:
        return inspect(self.engine).has_table(_TABLE.name)

    def disable_persistence(self) -> None:
        """Kept for API compatibility with the JSON store (tests call it). Persistence is the database."""

    def reset(self) -> None:
        """Delete every document (used by tests to simulate a restart). Never called by the app."""
        with self._lock:
            self._ephemeral = {}
            if self.table_ready():
                with self.engine.begin() as conn:
                    conn.execute(delete(_TABLE))

    def _find(self, conn, collection: str, doc_id: str):
        doc_id = str(doc_id)  # an ID from a request may be anything; then nothing is found
        return conn.execute(
            select(_TABLE.c.id, _TABLE.c.data).where(_TABLE.c.collection == collection, _TABLE.c.doc_id == doc_id)
        ).first()

    # -- documents ------------------------------------------------------------------------------
    def get_doc(self, collection: str, doc_id: str) -> Optional[dict[str, Any]]:
        with self._lock, self.engine.connect() as conn:
            row = self._find(conn, collection, doc_id)
            return copy.deepcopy(row.data) if row is not None else None

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any], merge: bool = False) -> dict[str, Any]:
        payload = normalize_document(data)
        with self._lock, self.engine.begin() as conn:
            existing = self._find(conn, collection, doc_id)
            now_iso = utc_now_iso()
            now_dt = datetime.now(timezone.utc)
            if merge and existing is not None:
                record = dict(existing.data or {})
                record.update(payload)
                record["updated_at"] = now_iso
            else:
                record = dict(payload)
                record.setdefault("id", doc_id)
                record.setdefault("created_at", now_iso)
                record["updated_at"] = now_iso
            if existing is None:
                conn.execute(
                    insert(_TABLE).values(collection=collection, doc_id=doc_id, data=record, created_at=now_dt, updated_at=now_dt)
                )
            else:
                conn.execute(update(_TABLE).where(_TABLE.c.id == existing.id).values(data=record, updated_at=now_dt))
            return copy.deepcopy(record)

    def add_doc(self, collection: str, data: dict[str, Any], doc_id: Optional[str] = None) -> dict[str, Any]:
        new_id = doc_id or str(uuid.uuid4())
        return self.set_doc(collection, new_id, {**data, "id": new_id}, merge=False)

    def delete_doc(self, collection: str, doc_id: str) -> bool:
        with self._lock, self.engine.begin() as conn:
            result = conn.execute(delete(_TABLE).where(_TABLE.c.collection == collection, _TABLE.c.doc_id == doc_id))
            return (result.rowcount or 0) > 0

    def query(
        self,
        collection: str,
        filters: Optional[list[tuple[str, str, Any]]] = None,
        order_by: Optional[str] = None,
        descending: bool = False,
        limit: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        with self._lock, self.engine.connect() as conn:
            rows = conn.execute(select(_TABLE.c.data).where(_TABLE.c.collection == collection).order_by(_TABLE.c.id)).all()
        items = [row.data for row in rows]
        # Same filtering/sorting semantics as LocalFirestoreEmulator.query
        if filters:
            for field, op, val in filters:
                if op == "==":
                    items = [i for i in items if i.get(field) == val]
                elif op == "in":
                    items = [i for i in items if i.get(field) in val]
                elif op == "!=":
                    items = [i for i in items if i.get(field) != val]
        if order_by:
            items.sort(key=lambda x: str(x.get(order_by, "")), reverse=descending)
        if limit is not None:
            items = items[:limit]
        return items

    def run_atomic(self, fn: Callable[["SqlDocumentStore"], Any]) -> Any:
        with self._lock:
            return fn(self)

    def collection_names(self) -> list[str]:
        with self.engine.connect() as conn:
            return [r[0] for r in conn.execute(select(_TABLE.c.collection).distinct().order_by(_TABLE.c.collection))]

    # -- realtime-database style values -----------------------------------------------------------
    def rtdb_set(self, path: str, value: Any) -> None:
        key = _rtdb_path(path)
        if not key:
            return
        payload = {"value": normalize_document(value)}
        now_dt = datetime.now(timezone.utc)
        with self._lock, self.engine.begin() as conn:
            # Setting a node replaces its whole subtree, as in the JSON store.
            conn.execute(
                delete(_TABLE).where(
                    _TABLE.c.collection == RTDB_COLLECTION,
                    _TABLE.c.doc_id.startswith(key + "/", autoescape=True),
                )
            )
            existing = self._find(conn, RTDB_COLLECTION, key)
            if existing is None:
                conn.execute(
                    insert(_TABLE).values(collection=RTDB_COLLECTION, doc_id=key, data=payload, created_at=now_dt, updated_at=now_dt)
                )
            else:
                conn.execute(update(_TABLE).where(_TABLE.c.id == existing.id).values(data=payload, updated_at=now_dt))

    def rtdb_get(self, path: str) -> Any:
        key = _rtdb_path(path)
        with self._lock, self.engine.connect() as conn:
            if not key:
                rows = conn.execute(
                    select(_TABLE.c.doc_id, _TABLE.c.data).where(_TABLE.c.collection == RTDB_COLLECTION).order_by(_TABLE.c.id)
                ).all()
                tree: dict[str, Any] = {}
                for doc_id, data in rows:
                    _assign(tree, doc_id.split("/"), copy.deepcopy(data["value"]))
                return tree

            exact = self._find(conn, RTDB_COLLECTION, key)
            descendants = conn.execute(
                select(_TABLE.c.doc_id, _TABLE.c.data)
                .where(_TABLE.c.collection == RTDB_COLLECTION, _TABLE.c.doc_id.startswith(key + "/", autoescape=True))
                .order_by(_TABLE.c.id)
            ).all()
            if exact is not None or descendants:
                value: Any = copy.deepcopy(exact.data["value"]) if exact is not None else {}
                for doc_id, data in descendants:
                    if not isinstance(value, dict):
                        value = {}
                    _assign(value, doc_id[len(key) + 1:].split("/"), copy.deepcopy(data["value"]))
                return value

            # Look inside an ancestor node that was stored as a whole subtree.
            parts = key.split("/")
            for cut in range(len(parts) - 1, 0, -1):
                ancestor = self._find(conn, RTDB_COLLECTION, "/".join(parts[:cut]))
                if ancestor is None:
                    continue
                target: Any = ancestor.data["value"]
                for part in parts[cut:]:
                    if not isinstance(target, dict) or part not in target:
                        return None
                    target = target[part]
                return copy.deepcopy(target)
            return None

    # -- ephemeral (in-memory, TTL) ---------------------------------------------------------------
    def set_ephemeral(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        with self._lock:
            self._ephemeral[key] = (value, time.time() + ttl_seconds)

    def get_ephemeral(self, key: str) -> Any:
        with self._lock:
            item = self._ephemeral.get(key)
            if not item:
                return None
            val, exp = item
            if time.time() > exp:
                del self._ephemeral[key]
                return None
            return val

    def delete_ephemeral(self, key: str) -> None:
        with self._lock:
            self._ephemeral.pop(key, None)


def _assign(tree: dict[str, Any], parts: list[str], value: Any) -> None:
    target = tree
    for part in parts[:-1]:
        nxt = target.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            target[part] = nxt
        target = nxt
    target[parts[-1]] = value
