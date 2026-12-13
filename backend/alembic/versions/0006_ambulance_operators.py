"""Directory details for real ambulance operators.

Add-only: nullable columns on ambulance_providers. No existing row or value is changed; an operator
without them simply shows "not stated". A column that already exists is skipped.

- website, service_area, address, latitude, longitude: only what the operator publishes; null = unknown.
- available_24x7: True only when the operator itself says so; null = not stated.
- hospital_id: the hospital that runs the service (id in the hospitals table; checked by the importer).
- phone_note, evidence, source_url, checked_at: where each detail came from and when it was checked.
- listing_source: "directory_listing" for operators added from public sources; null for operators
  registered by a SMARTCARE user.

No vehicle, registration number or GPS position is stored for listed operators: none is published.

Downgrade drops these columns (only data recorded after this upgrade is lost).

Revision ID: 0006_ambulance_operators
Revises: 0005_ambulance_tracking_fields
Create Date: 2026-12-12 18:00:00
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "0006_ambulance_operators"
down_revision: Union[str, Sequence[str], None] = "0005_ambulance_tracking_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "ambulance_providers"
NEW_COLUMNS = [
    ("website", lambda: sa.String(length=255)),
    ("service_area", lambda: sa.String(length=200)),
    ("address", sa.Text),
    ("latitude", sa.Float),
    ("longitude", sa.Float),
    ("available_24x7", sa.Boolean),
    ("hospital_id", lambda: sa.String(length=64)),
    ("phone_note", lambda: sa.String(length=255)),
    ("evidence", sa.Text),
    ("source_url", lambda: sa.String(length=1000)),
    ("checked_at", lambda: sa.DateTime(timezone=True)),
    ("listing_source", lambda: sa.String(length=40)),
]


def _existing_columns() -> set[str]:
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(TABLE)}


def upgrade() -> None:
    existing = _existing_columns()
    missing = [(name, type_) for name, type_ in NEW_COLUMNS if name not in existing]
    if not missing:
        return
    with op.batch_alter_table(TABLE, schema=None) as batch_op:
        for name, type_ in missing:
            batch_op.add_column(sa.Column(name, type_(), nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    present = [name for name, _ in reversed(NEW_COLUMNS) if name in existing or context.is_offline_mode()]
    if not present:
        return
    with op.batch_alter_table(TABLE, schema=None) as batch_op:
        for name in present:
            batch_op.drop_column(name)
