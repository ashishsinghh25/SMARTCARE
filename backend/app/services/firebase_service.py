import copy
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.config.settings import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalFirestoreEmulator:
    """
    Thread-safe disk-backed local Firestore + RTDB + OTP store used when FIREBASE_MODE != 'live'.
    Persists collections cleanly across backend restarts while avoiding disk pollution in unit tests.
    """

    def __init__(self, persist_path: Optional[str] = None) -> None:
        self._lock = threading.RLock()
        self._collections: dict[str, dict[str, dict[str, Any]]] = {}
        self._rtdb: dict[str, Any] = {"ambulance_locations": {}, "active_trip_tracking": {}}
        self._ephemeral: dict[str, tuple[Any, float]] = {}
        self._persist_path = persist_path
        self._persistence_enabled = bool(persist_path)
        self._load_from_disk()

    def disable_persistence(self) -> None:
        with self._lock:
            self._persistence_enabled = False

    def _load_from_disk(self) -> None:
        if not self._persistence_enabled or not self._persist_path:
            return
        if not os.path.exists(self._persist_path):
            return
        try:
            with open(self._persist_path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                self._collections = raw.get("collections") or {}
                self._rtdb = raw.get("rtdb") or {"ambulance_locations": {}, "active_trip_tracking": {}}
        except Exception:
            # Never crash boot if an old store file was partially written
            pass

    def _save_to_disk(self) -> None:
        if not self._persistence_enabled or not self._persist_path:
            return
        try:
            parent = os.path.dirname(os.path.abspath(self._persist_path))
            os.makedirs(parent, exist_ok=True)
            tmp = f"{self._persist_path}.tmp"
            payload = {"collections": self._collections, "rtdb": self._rtdb}
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp, self._persist_path)
        except Exception:
            pass

    def reset(self) -> None:
        with self._lock:
            self._collections = {}
            self._rtdb = {"ambulance_locations": {}, "active_trip_tracking": {}}
            self._ephemeral = {}
            self._save_to_disk()

    def get_doc(self, collection: str, doc_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            doc = self._collections.get(collection, {}).get(doc_id)
            return copy.deepcopy(doc) if doc is not None else None

    def set_doc(self, collection: str, doc_id: str, data: dict[str, Any], merge: bool = False) -> dict[str, Any]:
        with self._lock:
            col = self._collections.setdefault(collection, {})
            now = utc_now_iso()
            if merge and doc_id in col:
                updated = copy.deepcopy(col[doc_id])
                updated.update(copy.deepcopy(data))
                updated["updated_at"] = now
                col[doc_id] = updated
            else:
                record = copy.deepcopy(data)
                record.setdefault("id", doc_id)
                record.setdefault("created_at", now)
                record["updated_at"] = now
                col[doc_id] = record
            self._save_to_disk()
            return copy.deepcopy(col[doc_id])

    def add_doc(self, collection: str, data: dict[str, Any], doc_id: Optional[str] = None) -> dict[str, Any]:
        new_id = doc_id or str(uuid.uuid4())
        return self.set_doc(collection, new_id, {**data, "id": new_id}, merge=False)

    def delete_doc(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            col = self._collections.get(collection, {})
            if doc_id in col:
                del col[doc_id]
                self._save_to_disk()
                return True
            return False

    def query(
        self,
        collection: str,
        filters: Optional[list[tuple[str, str, Any]]] = None,
        order_by: Optional[str] = None,
        descending: bool = False,
        limit: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [copy.deepcopy(v) for v in self._collections.get(collection, {}).values()]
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

    def run_atomic(self, fn: Callable[["LocalFirestoreEmulator"], Any]) -> Any:
        with self._lock:
            return fn(self)

    def rtdb_set(self, path: str, value: Any) -> None:
        with self._lock:
            parts = [p for p in path.strip("/").split("/") if p]
            target = self._rtdb
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            if parts:
                target[parts[-1]] = copy.deepcopy(value)
            self._save_to_disk()

    def rtdb_get(self, path: str) -> Any:
        with self._lock:
            parts = [p for p in path.strip("/").split("/") if p]
            target: Any = self._rtdb
            for part in parts:
                if not isinstance(target, dict) or part not in target:
                    return None
                target = target[part]
            return copy.deepcopy(target)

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


def create_document_store(backend: Optional[str] = None):
    """Pick the document store.

    "sql"  (default): SqlDocumentStore — documents live in the app_documents table of DATABASE_URL.
                       The legacy JSON file is never written in this mode (it is only read once by the
                       importer in app/services/legacy_store_migration.py).
    "json" (fallback): the original LocalFirestoreEmulator reading/writing LOCAL_STORE_PATH. Use only to
                       roll back locally; production refuses this mode.
    """
    backend = (backend or settings.DOCUMENT_STORE_BACKEND or "sql").lower()
    if backend == "json":
        store = LocalFirestoreEmulator(settings.LOCAL_STORE_PATH)
        store.backend_name = "json"
        return store
    from app.services.document_store import SqlDocumentStore

    return SqlDocumentStore()


class FirebaseGateway:
    """Unified gateway: document store (SQL by default, legacy JSON as fallback) + optional live Firebase Auth."""

    def __init__(self) -> None:
        self.mode = "simulated"
        self.store = create_document_store()
        self.store_backend = getattr(self.store, "backend_name", "json")
        self.live_firestore = None
        self.live_auth = None
        self._init_firebase()

    def _init_firebase(self) -> None:
        if settings.FIREBASE_MODE == "live" and settings.FIREBASE_CREDENTIALS_PATH and os.path.exists(
            settings.FIREBASE_CREDENTIALS_PATH
        ):
            try:
                import firebase_admin
                from firebase_admin import auth, credentials, firestore

                if not firebase_admin._apps:
                    cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
                    opts = {}
                    if settings.FIREBASE_DATABASE_URL:
                        opts["databaseURL"] = settings.FIREBASE_DATABASE_URL
                    if settings.FIREBASE_STORAGE_BUCKET:
                        opts["storageBucket"] = settings.FIREBASE_STORAGE_BUCKET
                    firebase_admin.initialize_app(cred, opts)
                self.live_firestore = firestore.client()
                self.live_auth = auth
                self.mode = "live"
            except Exception:
                self.mode = "simulated"


firebase_gw = FirebaseGateway()
