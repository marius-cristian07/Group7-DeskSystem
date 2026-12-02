"""Users and sessions (stage 03).

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("email", sa.Text, nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("sit_height_mm", sa.Integer, nullable=False, server_default="720"),
        sa.Column("stand_height_mm", sa.Integer, nullable=False, server_default="1100"),
        sa.Column("sit_limit_min", sa.Integer, nullable=False, server_default="45"),
        sa.CheckConstraint("role IN ('user', 'manager')", name="ck_users_role"),
        sa.CheckConstraint("sit_height_mm BETWEEN 680 AND 1320", name="ck_users_sit_height"),
        sa.CheckConstraint("stand_height_mm BETWEEN 680 AND 1320", name="ck_users_stand_height"),
        sa.CheckConstraint("stand_height_mm - sit_height_mm >= 100", name="ck_users_sit_stand_gap"),
        sa.CheckConstraint("sit_limit_min BETWEEN 1 AND 240", name="ck_users_sit_limit"),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.Text, primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer,
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])

    op.create_foreign_key(
        "fk_desk_errors_acknowledged_by", "desk_errors", "users", ["acknowledged_by"], ["user_id"]
    )


def downgrade() -> None:
    op.drop_constraint("fk_desk_errors_acknowledged_by", "desk_errors", type_="foreignkey")
    op.drop_table("sessions")
    op.drop_table("users")
