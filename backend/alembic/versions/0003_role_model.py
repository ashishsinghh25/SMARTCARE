"""Stage 3 role model: ambulance drivers become their own role.

Before Stage 3 an ambulance driver was stored as role `hospital_staff` with
`extra_data.staff_subrole = "ambulance_driver"`. Stage 3 adds the dedicated roles
`ambulance_driver`, `diagnostic_admin` and `pharmacy_admin` (master prompt section 4).

Upgrade (data only, no schema change):
  every user with role `hospital_staff` and staff_subrole `ambulance_driver` gets role
  `ambulance_driver`; `hospital_staff` is replaced by `ambulance_driver` in approved_roles, and
  extra_data records `role_migrated_from = "hospital_staff"`. Nothing else is touched: no account
  is created or deleted, passwords, e-mails, hospital links and the sub-role value stay as they are.

Downgrade:
  every `ambulance_driver` account goes back to the legacy shape (`hospital_staff` +
  staff_subrole `ambulance_driver`), which is how the pre-Stage-3 code recognised drivers.
  `diagnostic_admin` and `pharmacy_admin` accounts have no legacy shape and are left unchanged.

Revision ID: 0003_role_model
Revises: 0002_document_store
Create Date: 2026-12-11 18:00:00
"""
from typing import Any, Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "0003_role_model"
down_revision: Union[str, Sequence[str], None] = "0002_document_store"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGACY_ROLE = "hospital_staff"
DRIVER_ROLE = "ambulance_driver"
MARKER = "role_migrated_from"

users = sa.table(
    "users",
    sa.column("id", sa.String),
    sa.column("role", sa.String),
    sa.column("approved_roles", sa.JSON),
    sa.column("extra_data", sa.JSON),
)


def _swap(roles: Any, old: str, new: str) -> list:
    out = []
    for role in roles if isinstance(roles, list) else []:
        role = new if role == old else role
        if role not in out:
            out.append(role)
    if new not in out:
        out.insert(0, new)
    return out


def _offline_note() -> bool:
    """Offline (--sql) mode cannot read rows, so this data migration only runs online."""
    if context.is_offline_mode():
        op.execute("-- 0003_role_model converts legacy driver accounts; run `alembic upgrade head` against the database")
        return True
    return False


def upgrade() -> None:
    if _offline_note():
        return
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(users.c.id, users.c.approved_roles, users.c.extra_data).where(users.c.role == LEGACY_ROLE)
    ).all()
    for user_id, approved, extra in rows:
        extra = dict(extra or {})
        if extra.get("staff_subrole") != DRIVER_ROLE:
            continue  # other hospital staff keep their role
        extra[MARKER] = LEGACY_ROLE
        bind.execute(
            users.update()
            .where(users.c.id == user_id)
            .values(role=DRIVER_ROLE, approved_roles=_swap(approved, LEGACY_ROLE, DRIVER_ROLE), extra_data=extra)
        )


def downgrade() -> None:
    if _offline_note():
        return
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(users.c.id, users.c.approved_roles, users.c.extra_data).where(users.c.role == DRIVER_ROLE)
    ).all()
    for user_id, approved, extra in rows:
        extra = dict(extra or {})
        extra.pop(MARKER, None)
        extra["staff_subrole"] = DRIVER_ROLE
        bind.execute(
            users.update()
            .where(users.c.id == user_id)
            .values(role=LEGACY_ROLE, approved_roles=_swap(approved, DRIVER_ROLE, LEGACY_ROLE), extra_data=extra)
        )
