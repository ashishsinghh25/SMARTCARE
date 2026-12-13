"""Import the real healthcare directory around Sapthagiri College into the SMARTCARE database.

The facilities in data/directory/sapthagiri_10km.json are real places. Each one was found in at least
two separate sources; every source address and the date it was checked are stored with it. They are
labelled "Source listed", never "verified", and details no source gives stay empty.

It never runs on its own. The default is a DRY RUN that only prints what it would do.

Run from the backend folder:

    cd "D:\\DTI PROJECT\\backend"
    python scripts\\import_healthcare_directory.py
    python scripts\\import_healthcare_directory.py --apply

It only adds: no existing record is deleted, demo records are not touched, details edited by a hospital
are kept, and running it again adds nothing twice. Uses DATABASE_URL like the app.
Make a backup of the database first.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", default=None, help="another directory file (default: data/directory/sapthagiri_10km.json)")
    parser.add_argument("--apply", action="store_true", help="write to the database (default: dry run)")
    args = parser.parse_args(argv)

    from app.db import session as db_session
    from app.db.migrations import database_status, init_database
    from app.services.directory_import_service import DEFAULT_DATA_FILE, DirectoryDataError, import_directory, load_directory

    try:
        data = load_directory(args.file or DEFAULT_DATA_FILE)
    except DirectoryDataError as exc:
        print("The file was NOT imported. Problems found:")
        for problem in exc.problems[:40]:
            print(f"  - {problem}")
        return 2

    print(f"Database: {db_session.engine.url.render_as_string(hide_password=True)}")
    print("Mode: APPLY (writing)" if args.apply else "Mode: DRY RUN (nothing is written; add --apply to write)")
    print(f"File checked on {data['checked_at']}: {len(data['facilities'])} facilities within {data['radius_km']} km, {len(data['ambulance_operators'])} ambulance operators")
    if args.apply:
        init_database()  # adds the new (empty) columns of migration 0006 when they are missing
    elif not database_status()["is_current"]:
        print("This database needs the latest table update first. --apply does that automatically (it only adds empty columns).")
        print("Nothing else can be previewed until then.")
        return 0

    with db_session.get_db_session() as db:
        summary = import_directory(db, data)
        if not args.apply:
            db.rollback()

    verb = "Added" if args.apply else "Would add"
    print(f"{verb} {len(summary['new'])} new facilities; {len(summary['updated'])} updated; {len(summary['unchanged'])} already up to date.")
    print("All facilities in the file: " + ", ".join(f"{count} {kind}" for kind, count in sorted(summary["by_type"].items(), key=lambda kv: -kv[1])))
    print(f"{verb} {summary['source_records_added']} source records, {summary['specialties_added']} specialities, {summary['emergency_records_added']} emergency records.")
    print(f"Ambulance operators: {len(summary['operators_new'])} new, {len(summary['operators_updated'])} updated (no vehicles and no GPS positions: none are published).")
    for link in summary["linked_to_existing"]:
        print(f"  Linked to an existing record: {link['id']} -> {link['existing_id']} ({link['reason']})")
    for conflict in summary["conflicts"]:
        print(f"  SKIPPED {conflict['id']}: {conflict['reason']}")
    for operator_id in summary["operators_conflicts"]:
        print(f"  SKIPPED operator {operator_id}: that id is used by another record")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
