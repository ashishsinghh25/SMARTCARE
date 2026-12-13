"""Stage 5 hospital profile and staff directory fields.

Add-only: nullable columns. No existing row or value is changed; a hospital or staff record without
them simply shows "Not provided" on its profile page. A column that already exists (for example in a
legacy database whose missing columns were filled in before stamping) is skipped, so the upgrade
can never fail half-way on a duplicate column.

hospitals
- opening_hours: JSON, e.g. {"monday": "09:00-17:00", ..., "emergency": "24x7", "notes": ""}.
  Entered by the hospital's own administrator (or imported with a source); never invented.
- logo_url: HTTPS URL of the hospital's own logo, entered by its administrator.

hospital_staff (master prompt: Staff ID, Name, Role, Department, Designation, Contact, Employment
status, Hospital ID)
- staff_role, contact, employment_status
- data_classification: GENUINE_VERIFIED / GENUINE_UNVERIFIED / SIMULATED_DEMO. Rows made by the demo
  generator are SIMULATED_DEMO; null means "decide from the source" (older rows).

Downgrade drops these columns (only data entered after this upgrade is lost).

Revision ID: 0004_hospital_profile_fields
Revises: 0003_role_model
Create Date: 2026-12-11 22:30:00
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "0004_hospital_profile_fields"
down_revision: Union[str, Sequence[str], None] = "0003_role_model"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (column name, type factory) per table; a fresh Column is built for each use.
NEW_COLUMNS = {
    "hospitals": [("opening_hours", sa.JSON), ("logo_url", lambda: sa.String(length=500))],
    "hospital_staff": [
        ("staff_role", lambda: sa.String(length=60)),
        ("contact", lambda: sa.String(length=120)),
        ("employment_status", lambda: sa.String(length=30)),
        ("data_classification", lambda: sa.String(length=30)),
    ],
}


def _existing_columns(table: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    for table, columns in NEW_COLUMNS.items():
        existing = _existing_columns(table)
        missing = [(name, type_) for name, type_ in columns if name not in existing]
        if not missing:
            continue
        with op.batch_alter_table(table, schema=None) as batch_op:
            for name, type_ in missing:
                batch_op.add_column(sa.Column(name, type_(), nullable=True))


def downgrade() -> None:
    for table, columns in NEW_COLUMNS.items():
        existing = _existing_columns(table)
        present = [name for name, _ in reversed(columns) if name in existing or context.is_offline_mode()]
        if not present:
            continue
        with op.batch_alter_table(table, schema=None) as batch_op:
            for name in present:
                batch_op.drop_column(name)
