"""Desk claims, movement batches and desk commands (stage 05).

Revision ID: 0005
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0003"
branch_labels = None
depends_on = None

BATCH_KINDS = "'manual', 'group', 'recovery', 'cleaning_raise', 'cleaning_return', 'standup_raise', 'standup_return'"
BATCH_STATES = (
    "'queued', 'pending_delivery', 'countdown', 'awaiting_clear', 'dispatching', 'executing', "
    "'completed', 'partial', 'failed', 'unverified', 'cancelled', 'blocked'"
)
COMMAND_STATES = "'pending', 'executing', 'completed', 'failed', 'unverified', 'cancelled', 'blocked'"


def upgrade() -> None:
    op.create_table(
        "desk_claims",
        sa.Column("claim_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("desk_id", sa.Text, sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.Column("release_reason", sa.Text),
    )
    op.create_index(
        "uq_desk_claims_active_desk",
        "desk_claims",
        ["desk_id"],
        unique=True,
        postgresql_where=sa.text("released_at IS NULL"),
    )
    op.create_index(
        "uq_desk_claims_active_user",
        "desk_claims",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("released_at IS NULL"),
    )

    op.create_table(
        "movement_batches",
        sa.Column("batch_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("zone", sa.Text, nullable=False),
        sa.Column("requested_by", sa.Integer, sa.ForeignKey("users.user_id")),
        sa.Column("requires_warning", sa.Boolean, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("state_reason", sa.Text),
        sa.Column("pico_id", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivery_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("countdown_ends_at", sa.DateTime(timezone=True)),
        sa.Column("clear_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"kind IN ({BATCH_KINDS})", name="ck_movement_batches_kind"),
        sa.CheckConstraint(f"state IN ({BATCH_STATES})", name="ck_movement_batches_state"),
    )

    op.create_table(
        "desk_commands",
        sa.Column("command_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("batch_id", sa.Integer, sa.ForeignKey("movement_batches.batch_id"), nullable=False),
        sa.Column("desk_id", sa.Text, sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("target_height_mm", sa.Integer, nullable=False),
        sa.Column("accepted_height_mm", sa.Integer),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("state_reason", sa.Text),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"state IN ({COMMAND_STATES})", name="ck_desk_commands_state"),
    )
    op.create_index(
        "uq_desk_commands_active_desk",
        "desk_commands",
        ["desk_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('pending', 'executing')"),
    )
    op.create_index("ix_desk_commands_batch", "desk_commands", ["batch_id"])


def downgrade() -> None:
    op.drop_table("desk_commands")
    op.drop_table("movement_batches")
    op.drop_table("desk_claims")
