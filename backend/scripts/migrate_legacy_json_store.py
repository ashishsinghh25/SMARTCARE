"""Move the legacy JSON document store into the SQL database — safely.

Run from the backend folder:

    cd "D:\\DTI PROJECT\\backend"
    python scripts\\migrate_legacy_json_store.py              # dry run: shows what WOULD happen, writes nothing
    python scripts\\migrate_legacy_json_store.py --apply      # migrate schema, import once, then verify
    python scripts\\migrate_legacy_json_store.py --verify     # compare every JSON document with SQL again
    python scripts\\migrate_legacy_json_store.py --status     # schema revision + previous import runs

The JSON file is only ever opened for reading. Nothing in SQL is overwritten: documents that already
exist with different content are listed as conflicts and left untouched. Output contains collection
names, counts and document IDs only — never the contents of records.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _print_collections(title: str, stats: dict, columns: list[str]) -> None:
    print(f"\n{title}")
    header = f"  {'collection':<28}" + "".join(f"{c:>22}" for c in columns)
    print(header)
    print("  " + "-" * (len(header) - 2))
    for name in sorted(stats):
        row = stats[name]
        print(f"  {name:<28}" + "".join(f"{row.get(c, 0):>22}" for c in columns))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="migrate the schema, import, then verify")
    mode.add_argument("--verify", action="store_true", help="verify a previous import")
    mode.add_argument("--status", action="store_true", help="show schema revision and import history")
    parser.add_argument("--source", help="path of the legacy JSON store (default: LOCAL_STORE_PATH)")
    parser.add_argument("--force", action="store_true", help="import again even if this exact file was imported before")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    from sqlalchemy import inspect, select

    from app.config.settings import settings
    from app.db import session as db_session
    from app.db.migrations import database_status, init_database
    from app.db.models import LegacyImportRun
    from app.services.legacy_store_migration import import_legacy_store, verify_legacy_import

    source = os.path.abspath(args.source or settings.LOCAL_STORE_PATH)
    print(f"Database : {db_session.engine.url.render_as_string(hide_password=True)}")
    print(f"Source   : {source}")

    if args.status:
        status = database_status()
        print(f"Schema   : current={status['current_revision']} head={status['head_revision']} "
              f"legacy_unversioned={status['legacy_unversioned']} tables={status['table_count']}")
        with db_session.engine.connect() as conn:
            if not inspect(conn).has_table("legacy_import_runs"):
                print("Imports  : none (table not created yet)")
                return 0
            runs = conn.execute(select(LegacyImportRun.__table__).order_by(LegacyImportRun.started_at)).all()
        for run in runs:
            verification = (run.verification or {}).get("status", "not verified")
            print(f"Import   : {run.id} {run.status} trigger={run.trigger} inserted={run.documents_inserted} "
                  f"present={run.documents_already_present} conflicts={run.documents_conflicting} "
                  f"verification={verification} sha256={run.source_sha256[:16]}...")
        if not runs:
            print("Imports  : none")
        return 0

    if not os.path.isfile(source):
        print("ERROR: source file not found.")
        return 2

    if args.verify:
        result = verify_legacy_import(source)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"\nVerification: {result['status']}")
            print(f"  documents in source : {result['documents_in_source']}")
            print(f"  matched exactly     : {result['documents_matched']}")
            print(f"  missing in SQL      : {result['documents_missing']}")
            print(f"  changed since import: {result['documents_changed_since_import']}")
            print(f"  realtime paths      : {result['rtdb_paths_matched']}/{result['rtdb_paths_in_source']} matched")
            _print_collections("Per collection", result["collections"], ["source", "matched", "missing", "changed_since_import"])
        return 0 if result["documents_missing"] == 0 and result["rtdb_paths_missing"] == 0 else 1

    if args.apply:
        migration = init_database()
        print(f"Schema   : {migration.get('action')} -> {migration.get('head')}"
              + (" (existing database stamped at baseline; no rows changed)" if migration.get("legacy_stamped") else ""))

    report = import_legacy_store(source, apply=args.apply, force=args.force)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"\nImport ({report['mode']}): {report['status']}")
        if report["status"] == "already_imported":
            print(f"  This exact file (sha256 {report['source_sha256'][:16]}...) was already imported as {report['run_id']}.")
        else:
            print(f"  documents in source  : {report['documents_in_source']}")
            print(f"  to insert / inserted : {report['documents_to_insert']}")
            print(f"  already present      : {report['documents_already_present']}")
            print(f"  conflicts (kept SQL) : {report['documents_conflicting']}")
            print(f"  realtime paths       : {report['rtdb_paths_to_insert']} of {report['rtdb_paths_in_source']} to insert")
            _print_collections("Per collection", report["collections"], ["source", "inserted", "identical", "conflict"])
            if report["conflicts"]:
                print("\nConflicts (document IDs only):")
                for c in report["conflicts"]:
                    print(f"  {c['collection']}/{c['doc_id']}")

    if args.apply and report["status"] in {"completed", "already_imported"}:
        result = verify_legacy_import(source)
        print(f"\nVerification: {result['status']} - matched {result['documents_matched']}/{result['documents_in_source']} documents, "
              f"{result['rtdb_paths_matched']}/{result['rtdb_paths_in_source']} realtime paths, missing {result['documents_missing']}")
        return 0 if result["documents_missing"] == 0 and result["rtdb_paths_missing"] == 0 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
