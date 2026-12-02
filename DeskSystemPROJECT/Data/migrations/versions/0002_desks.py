"""Desks, readings and errors (stage 02).

Revision ID: 0002
Revises:
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "desks",
        sa.Column("desk_id", sa.Text, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("manufacturer", sa.Text, nullable=False),
        sa.Column("zone", sa.Text, nullable=False, server_default="A"),
        sa.Column("pos_x", sa.Integer),
        sa.Column("pos_y", sa.Integer),
        sa.Column("min_height_mm", sa.Integer, nullable=False, server_default="680"),
        sa.Column("max_height_mm", sa.Integer, nullable=False, server_default="1320"),
        sa.Column("height_mm", sa.Integer),
        sa.Column("speed_mms", sa.Integer),
        sa.Column("status", sa.Text),
        sa.Column("is_position_lost", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_overload_up", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_overload_down", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_anti_collision", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("activations_counter", sa.Integer),
        sa.Column("sit_stand_counter", sa.Integer),
        sa.Column("connectivity", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("posture", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("last_errors", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.UniqueConstraint("pos_x", "pos_y", name="uq_desks_position"),
        sa.CheckConstraint(
            "connectivity IN ('online', 'offline', 'unknown')", name="ck_desks_connectivity"
        ),
        sa.CheckConstraint(
            "posture IN ('sitting', 'standing', 'moving', 'unknown')", name="ck_desks_posture"
        ),
    )

    op.create_table(
        "desk_readings",
        sa.Column("reading_id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("desk_id", sa.Text, sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("height_mm", sa.Integer, nullable=False),
        sa.Column("speed_mms", sa.Integer, nullable=False),
        sa.Column("posture", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("activations_counter", sa.Integer, nullable=False),
        sa.CheckConstraint(
            "posture IN ('sitting', 'standing', 'moving', 'unknown')",
            name="ck_desk_readings_posture",
        ),
    )
    op.create_index(
        "ix_desk_readings_desk_recorded",
        "desk_readings",
        ["desk_id", sa.text("recorded_at DESC")],
    )

    op.create_table(
        "desk_errors",
        sa.Column("error_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("desk_id", sa.Text, sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("error_code", sa.Integer),
        sa.Column("source_time_s", sa.Integer),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cleared_at", sa.DateTime(timezone=True)),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("acknowledged_by", sa.Integer),
        sa.CheckConstraint(
            "kind IN ('error_code', 'anti_collision', 'position_lost', 'overload_up', "
            "'overload_down', 'status_fault', 'offline')",
            name="ck_desk_errors_kind",
        ),
    )
    op.create_index(
        "uq_desk_errors_open_incident",
        "desk_errors",
        ["desk_id", "kind"],
        unique=True,
        postgresql_where=sa.text("cleared_at IS NULL AND kind <> 'error_code'"),
    )


def downgrade() -> None:
    op.drop_table("desk_errors")
    op.drop_table("desk_readings")
    op.drop_table("desks")
