"""One-time, read-only-source import of the legacy JSON store into SQL, plus verification.

Source: storage/dev_firestore.json ({"collections": {name: {doc_id: doc}}, "rtdb": {...}}).
Target: table app_documents (collection, doc_id, data) in DATABASE_URL.

Safety rules
* The source file is opened read-only ("rb") and never written, renamed or deleted.
* Documents are inserted verbatim (same IDs, same fields, same order). Nothing in SQL is overwritten:
  if a document already exists with different content it is reported as a conflict and kept as is.
* Every applied import is recorded in legacy_import_runs with the source SHA-256, so the same file is
  never imported twice (re-running is a no-op unless --force is used).
* Reports contain collection names, counts and document IDs only; never document contents.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import insert, inspect, select, update

from app.config.settings import settings
from app.db.models import DocumentRecord, LegacyImportRun
from app.services.document_store import RTDB_COLLECTION, normalize_document

logger = logging.getLogger(__name__)
_DOCS = DocumentRecord.__table__
_RUNS = LegacyImportRun.__table__
MAX_LISTED_IDS = 50


@dataclass
class LegacySnapshot:
    path: str
    sha256: str
    size: int
    collections: dict[str, dict[str, Any]]
    rtdb: dict[str, Any]

    @property
    def document_count(self) -> int:
        return sum(len(docs) for docs in self.collections.values())


def _engine(engine=None):
    if engine is not None:
        return engine
    from app.db import session as db_session

    return db_session.engine


def read_legacy_store(path: str) -> LegacySnapshot:
    with open(path, "rb") as fh:  # read-only; the file is never modified
        raw = fh.read()
    payload = json.loads(raw.decode("utf-8")) if raw.strip() else {}
    if not isinstance(payload, dict):
        raise ValueError("Legacy store is not a JSON object")
    collections = payload.get("collections") or {}
    rtdb = payload.get("rtdb") or {}
    if not isinstance(collections, dict) or not all(isinstance(v, dict) for v in collections.values()):
        raise ValueError("Legacy store has an unexpected 'collections' structure")
    return LegacySnapshot(
        path=os.path.abspath(path),
        sha256=hashlib.sha256(raw).hexdigest(),
        size=len(raw),
        collections=collections,
        rtdb=rtdb if isinstance(rtdb, dict) else {},
    )


def flatten_rtdb(rtdb: dict[str, Any]) -> list[tuple[str, Any]]:
    """Store realtime values one level below each top-level node (e.g. ambulance_locations/amb-1)."""
    items: list[tuple[str, Any]] = []
    for top, sub in rtdb.items():
        if isinstance(sub, dict) and sub:
            items.extend((f"{top}/{key}", value) for key, value in sub.items())
        else:
            items.append((str(top), sub))
    return items


def _existing_documents(conn, collections: list[str]) -> dict[tuple[str, str], Any]:
    if not collections or not inspect(conn).has_table(_DOCS.name):
        return {}
    rows = conn.execute(
        select(_DOCS.c.collection, _DOCS.c.doc_id, _DOCS.c.data).where(_DOCS.c.collection.in_(collections))
    ).all()
    return {(r.collection, r.doc_id): r.data for r in rows}


def _completed_run_for(conn, sha256: str):
    if not inspect(conn).has_table(_RUNS.name):
        return None
    return conn.execute(
        select(_RUNS).where(_RUNS.c.source_sha256 == sha256, _RUNS.c.status == "completed").order_by(_RUNS.c.started_at.desc())
    ).first()


def import_legacy_store(
    path: Optional[str] = None,
    *,
    apply: bool = False,
    trigger: str = "cli",
    force: bool = False,
    engine=None,
) -> dict[str, Any]:
    """Dry run by default (no writes at all). With apply=True, insert missing documents in one transaction."""
    path = path or settings.LOCAL_STORE_PATH
    snapshot = read_legacy_store(path)
    engine = _engine(engine)
    started = datetime.now(timezone.utc)
    rtdb_items = flatten_rtdb(snapshot.rtdb)
    report: dict[str, Any] = {
        "mode": "apply" if apply else "dry_run",
        "source_path": snapshot.path,
        "source_sha256": snapshot.sha256,
        "source_bytes": snapshot.size,
        "documents_in_source": snapshot.document_count,
        "rtdb_paths_in_source": len(rtdb_items),
        "collections": {},
        "conflicts": [],
    }

    with engine.begin() as conn:
        previous = _completed_run_for(conn, snapshot.sha256)
        if previous is not None and not force:
            report.update(status="already_imported", run_id=previous.id, imported_at=str(previous.completed_at))
            return report

        names = list(snapshot.collections.keys())
        existing = _existing_documents(conn, names + [RTDB_COLLECTION])
        now = datetime.now(timezone.utc)
        to_insert: list[dict[str, Any]] = []
        totals = {"inserted": 0, "identical": 0, "conflict": 0}

        for collection, docs in snapshot.collections.items():
            stats = {"source": len(docs), "inserted": 0, "identical": 0, "conflict": 0}
            for doc_id, doc in docs.items():
                data = normalize_document(doc)
                current = existing.get((collection, str(doc_id)))
                if current is None:
                    stats["inserted"] += 1
                    to_insert.append({"collection": collection, "doc_id": str(doc_id), "data": data, "created_at": now, "updated_at": now})
                elif current == data:
                    stats["identical"] += 1
                else:
                    stats["conflict"] += 1
                    report["conflicts"].append({"collection": collection, "doc_id": str(doc_id)})
            report["collections"][collection] = stats
            for key in totals:
                totals[key] += stats[key]

        rtdb_inserted = 0
        for rpath, value in rtdb_items:
            data = {"value": normalize_document(value)}
            current = existing.get((RTDB_COLLECTION, rpath))
            if current is None:
                rtdb_inserted += 1
                to_insert.append({"collection": RTDB_COLLECTION, "doc_id": rpath, "data": data, "created_at": now, "updated_at": now})
            elif current != data:
                report["conflicts"].append({"collection": RTDB_COLLECTION, "doc_id": rpath})

        report.update(
            documents_to_insert=totals["inserted"],
            documents_already_present=totals["identical"],
            documents_conflicting=totals["conflict"],
            rtdb_paths_to_insert=rtdb_inserted,
        )

        if not apply:
            report["status"] = "dry_run"
            return report

        if to_insert:
            conn.execute(insert(_DOCS), to_insert)
        run_id = f"legacy-import-{uuid.uuid4().hex[:12]}"
        conn.execute(
            insert(_RUNS).values(
                id=run_id,
                source_path=snapshot.path,
                source_sha256=snapshot.sha256,
                source_bytes=snapshot.size,
                status="completed",
                trigger=trigger,
                documents_in_source=snapshot.document_count,
                documents_inserted=totals["inserted"],
                documents_already_present=totals["identical"],
                documents_conflicting=totals["conflict"],
                rtdb_paths_in_source=len(rtdb_items),
                rtdb_paths_inserted=rtdb_inserted,
                collection_stats=report["collections"],
                conflicts=report["conflicts"][:MAX_LISTED_IDS],
                verification={},
                started_at=started,
                completed_at=datetime.now(timezone.utc),
                notes="Source opened read-only; existing SQL documents were not overwritten.",
            )
        )
        report.update(status="completed", run_id=run_id)
    return report


def verify_legacy_import(path: Optional[str] = None, *, engine=None, record: bool = True) -> dict[str, Any]:
    """Compare every source document with SQL. Missing documents are failures; differences are listed."""
    path = path or settings.LOCAL_STORE_PATH
    snapshot = read_legacy_store(path)
    engine = _engine(engine)
    rtdb_items = flatten_rtdb(snapshot.rtdb)
    with engine.connect() as conn:
        existing = _existing_documents(conn, list(snapshot.collections.keys()) + [RTDB_COLLECTION])

    per_collection: dict[str, dict[str, int]] = {}
    missing: list[dict[str, str]] = []
    different: list[dict[str, str]] = []
    matched = 0
    for collection, docs in snapshot.collections.items():
        stats = {"source": len(docs), "matched": 0, "missing": 0, "changed_since_import": 0}
        for doc_id, doc in docs.items():
            current = existing.get((collection, str(doc_id)))
            if current is None:
                stats["missing"] += 1
                missing.append({"collection": collection, "doc_id": str(doc_id)})
            elif current == normalize_document(doc):
                stats["matched"] += 1
                matched += 1
            else:
                stats["changed_since_import"] += 1
                different.append({"collection": collection, "doc_id": str(doc_id)})
        per_collection[collection] = stats

    rtdb_matched = 0
    rtdb_missing = 0
    for rpath, value in rtdb_items:
        current = existing.get((RTDB_COLLECTION, rpath))
        if current is None:
            rtdb_missing += 1
            missing.append({"collection": RTDB_COLLECTION, "doc_id": rpath})
        elif current == {"value": normalize_document(value)}:
            rtdb_matched += 1
        else:
            different.append({"collection": RTDB_COLLECTION, "doc_id": rpath})

    if missing:
        status = "failed_missing_documents"
    elif different:
        status = "verified_with_later_changes"
    else:
        status = "verified_exact_match"

    result = {
        "status": status,
        "source_sha256": snapshot.sha256,
        "documents_in_source": snapshot.document_count,
        "documents_matched": matched,
        "documents_missing": len([m for m in missing if m["collection"] != RTDB_COLLECTION]),
        "documents_changed_since_import": len([d for d in different if d["collection"] != RTDB_COLLECTION]),
        "rtdb_paths_in_source": len(rtdb_items),
        "rtdb_paths_matched": rtdb_matched,
        "rtdb_paths_missing": rtdb_missing,
        "collections": per_collection,
        "missing": missing[:MAX_LISTED_IDS],
        "changed_since_import": different[:MAX_LISTED_IDS],
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }

    if record:
        with engine.begin() as conn:
            run = _completed_run_for(conn, snapshot.sha256)
            if run is not None:
                summary = {k: v for k, v in result.items() if k not in {"missing", "changed_since_import"}}
                conn.execute(
                    update(_RUNS)
                    .where(_RUNS.c.id == run.id)
                    .values(verification=summary, verified_at=datetime.now(timezone.utc))
                )
                result["run_id"] = run.id
    return result


def maybe_auto_import_legacy_store() -> Optional[dict[str, Any]]:
    """At startup: import the legacy JSON store once, if the SQL document store is in use."""
    if settings.DOCUMENT_STORE_BACKEND != "sql" or not settings.LEGACY_JSON_AUTO_IMPORT:
        return None
    path = settings.LOCAL_STORE_PATH
    if not path or not os.path.isfile(path):
        return None
    if not settings.DATABASE_URL.startswith("sqlite"):
        # The file holds private data of this computer. Started here with the address of an online database,
        # the server must not publish it. scripts/migrate_legacy_json_store.py --apply can still do it on purpose.
        logger.warning("The local JSON store is not copied into an online database automatically.")
        return None
    report = import_legacy_store(path, apply=True, trigger="startup")
    if report["status"] == "already_imported":
        return report
    verification = verify_legacy_import(path)
    report["verification"] = {k: verification[k] for k in ("status", "documents_matched", "documents_missing", "rtdb_paths_matched")}
    logger.info(
        "Legacy JSON store imported into SQL (run %s): %s documents inserted, %s already present, %s conflicts; verification: %s",
        report.get("run_id"),
        report.get("documents_to_insert"),
        report.get("documents_already_present"),
        report.get("documents_conflicting"),
        verification["status"],
    )
    if verification["status"] == "failed_missing_documents":
        logger.error("Legacy import verification found missing documents; see legacy_import_runs.%s", report.get("run_id"))
    return report
