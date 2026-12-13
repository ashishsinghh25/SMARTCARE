"""Create (or reset the password of) a private SMARTCARE super admin.

There is no public super admin login: the demo seed never creates one and registration refuses the
role. Run this once on your own computer, or in the hosting provider's shell, and keep the password
private. The password is typed in hidden (never put it on the command line or in a file).

Run from the backend folder:

    cd "D:\\DTI PROJECT\\backend"
    python scripts\\create_super_admin.py --email you@your-domain.example --name "Your Name"
    python scripts\\create_super_admin.py --email you@your-domain.example --reset-password

Rules: at least 12 characters, and not the public demo password. Uses DATABASE_URL like the app.
"""
from __future__ import annotations

import argparse
import getpass
import re
import sys
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 12


def _ask_password() -> str:
    from app.db.demo_identity import DEMO_PASSWORD

    for _ in range(3):
        first = getpass.getpass("New super admin password (hidden): ")
        if len(first) < MIN_PASSWORD_LENGTH:
            print(f"Too short: use at least {MIN_PASSWORD_LENGTH} characters.")
            continue
        if first == DEMO_PASSWORD:
            print("That is the public demo password. Choose a private one.")
            continue
        if getpass.getpass("Type it again: ") != first:
            print("The two passwords are different.")
            continue
        return first
    raise SystemExit("No password set.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True, help="login e-mail of the super admin")
    parser.add_argument("--name", default="SMARTCARE Super Admin", help="display name (new account only)")
    parser.add_argument("--reset-password", action="store_true", help="set a new password for an existing super admin")
    args = parser.parse_args(argv)

    email = args.email.strip().lower()
    if not EMAIL_RE.match(email):
        print("Please give a valid e-mail address.")
        return 2

    from app.db import session as db_session
    from app.db.migrations import init_database
    from app.middleware.auth_middleware import ROLE_SUPER_ADMIN, log_audit
    from app.services.user_service import create_user, find_user_by_identifier, update_user
    from app.utils.security import hash_password

    print(f"Database: {db_session.engine.url.render_as_string(hide_password=True)}")
    init_database()  # bring the schema up to date first (never deletes data)

    existing = find_user_by_identifier(email)
    if args.reset_password:
        if not existing or existing.get("role") != ROLE_SUPER_ADMIN:
            print("No super admin with that e-mail exists. Run without --reset-password to create one.")
            return 1
        update_user(existing["id"], {"password_hash": hash_password(_ask_password()), "is_active": True})
        log_audit(actor_user_id=existing["id"], actor_role="system_cli", action="SUPER_ADMIN_PASSWORD_RESET", resource_type="users", resource_id=existing["id"])
        print("Password updated. Old sessions stay valid until they expire; log out everywhere if in doubt.")
        return 0

    if existing:
        print("An account with that e-mail already exists. It was NOT changed.")
        print("Use --reset-password for an existing super admin, or choose another e-mail.")
        return 1

    user_id = f"user-admin-{uuid.uuid4().hex[:10]}"
    create_user(
        user_id=user_id,
        email=email,
        phone=None,
        password_hash=hash_password(_ask_password()),
        full_name=args.name.strip()[:120] or "SMARTCARE Super Admin",
        role=ROLE_SUPER_ADMIN,
        verification_status="verified",
        is_verified=True,
        approved_roles=[ROLE_SUPER_ADMIN],
    )
    log_audit(actor_user_id=user_id, actor_role="system_cli", action="SUPER_ADMIN_CREATED", resource_type="users", resource_id=user_id)
    print(f"Super admin created (id {user_id}). Log in with this e-mail and the password you typed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
