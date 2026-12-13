"""Stage 6 real-time ambulance tracking fields.

Add-only: nullable columns. No existing row or value is changed. A column that already exists (for
example in a legacy database whose missing columns were filled in before stamping) is skipped.

ambulance_tracking_sessions
- gps_status: what the assigned driver's device last reported: sharing, permission_denied,
  unavailable or stopped. Null means "nothing reported yet".
- gps_status_at: when that report arrived.
- last_location_at: time of the most recent real GPS fix for this trip (the device's fix time when it
  sent one, otherwise the time the server received it). Used to detect stale locations.

location_updates
- accuracy_m: accuracy radius reported by the device, in metres.
- device_timestamp: the fix time reported by the device.
- speed_reported: False when the device sent no speed (speed_kmh is then stored as 0 but shown as
  "not reported"); null on older rows.

Downgrade drops these columns (only data recorded after this upgrade is lost).

Revision ID: 0005_ambulance_tracking_fields
Revises: 0004_hospital_profile_fields
Create Date: 2026-12-11 22:00:00
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "0005_ambulance_tracking_fields"
down_revision: Union[str, Sequence[str], None] = "0004_hospital_profile_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_COLUMNS = {
    "ambulance_tracking_sessions": [
        ("gps_status", lambda: sa.String(length=30)),
        ("gps_status_at", lambda: sa.DateTime(timezone=True)),
        ("last_location_at", lambda: sa.DateTime(timezone=True)),
    ],
    "location_updates": [
        ("accuracy_m", sa.Float),
        ("device_timestamp", lambda: sa.DateTime(timezone=True)),
        ("speed_reported", sa.Boolean),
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
