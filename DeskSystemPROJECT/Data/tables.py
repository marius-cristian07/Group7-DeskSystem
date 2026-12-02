from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

CONNECTIVITY_VALUES = ("online", "offline", "unknown")
POSTURE_VALUES = ("sitting", "standing", "moving", "unknown")
ERROR_KIND_VALUES = (
    "error_code",
    "anti_collision",
    "position_lost",
    "overload_up",
    "overload_down",
    "status_fault",
    "offline",
)
ROLE_VALUES = ("user", "manager")
BATCH_KIND_VALUES = (
    "manual",
    "group",
    "recovery",
    "cleaning_raise",
    "cleaning_return",
    "standup_raise",
    "standup_return",
)
BATCH_STATE_VALUES = (
    "queued",
    "pending_delivery",
    "countdown",
    "awaiting_clear",
    "dispatching",
    "executing",
    "completed",
    "partial",
    "failed",
    "unverified",
    "cancelled",
    "blocked",
)
COMMAND_STATE_VALUES = ("pending", "executing", "completed", "failed", "unverified", "cancelled", "blocked")


def one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


desks = Table(
    "desks",
    metadata,
    Column("desk_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("manufacturer", Text, nullable=False),
    Column("zone", Text, nullable=False, server_default="A"),
    Column("pos_x", Integer),
    Column("pos_y", Integer),
    Column("min_height_mm", Integer, nullable=False, server_default="680"),
    Column("max_height_mm", Integer, nullable=False, server_default="1320"),
    Column("height_mm", Integer),
    Column("speed_mms", Integer),
    Column("status", Text),
    Column("is_position_lost", Boolean, nullable=False, server_default=false()),
    Column("is_overload_up", Boolean, nullable=False, server_default=false()),
    Column("is_overload_down", Boolean, nullable=False, server_default=false()),
    Column("is_anti_collision", Boolean, nullable=False, server_default=false()),
    Column("activations_counter", Integer),
    Column("sit_stand_counter", Integer),
    Column("connectivity", Text, nullable=False, server_default="unknown"),
    Column("posture", Text, nullable=False, server_default="unknown"),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("last_errors", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    UniqueConstraint("pos_x", "pos_y", name="uq_desks_position"),
    CheckConstraint(one_of("connectivity", CONNECTIVITY_VALUES), name="ck_desks_connectivity"),
    CheckConstraint(one_of("posture", POSTURE_VALUES), name="ck_desks_posture"),
)

desk_readings = Table(
    "desk_readings",
    metadata,
    Column("reading_id", BigInteger, Identity(), primary_key=True),
    Column("desk_id", Text, ForeignKey("desks.desk_id"), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("height_mm", Integer, nullable=False),
    Column("speed_mms", Integer, nullable=False),
    Column("posture", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("activations_counter", Integer, nullable=False),
    CheckConstraint(one_of("posture", POSTURE_VALUES), name="ck_desk_readings_posture"),
    Index("ix_desk_readings_desk_recorded", "desk_id", text("recorded_at DESC")),
)

desk_errors = Table(
    "desk_errors",
    metadata,
    Column("error_id", Integer, Identity(), primary_key=True),
    Column("desk_id", Text, ForeignKey("desks.desk_id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("error_code", Integer),
    Column("source_time_s", Integer),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
    Column("cleared_at", DateTime(timezone=True)),
    Column("acknowledged_at", DateTime(timezone=True)),
    Column("acknowledged_by", Integer, ForeignKey("users.user_id", name="fk_desk_errors_acknowledged_by")),
    CheckConstraint(one_of("kind", ERROR_KIND_VALUES), name="ck_desk_errors_kind"),
    Index(
        "uq_desk_errors_open_incident",
        "desk_id",
        "kind",
        unique=True,
        postgresql_where=text("cleared_at IS NULL AND kind <> 'error_code'"),
    ),
)

users = Table(
    "users",
    metadata,
    Column("user_id", Integer, Identity(), primary_key=True),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("sit_height_mm", Integer, nullable=False, server_default="720"),
    Column("stand_height_mm", Integer, nullable=False, server_default="1100"),
    Column("sit_limit_min", Integer, nullable=False, server_default="45"),
    CheckConstraint(one_of("role", ROLE_VALUES), name="ck_users_role"),
    CheckConstraint("sit_height_mm BETWEEN 680 AND 1320", name="ck_users_sit_height"),
    CheckConstraint("stand_height_mm BETWEEN 680 AND 1320", name="ck_users_stand_height"),
    CheckConstraint("stand_height_mm - sit_height_mm >= 100", name="ck_users_sit_stand_gap"),
    CheckConstraint("sit_limit_min BETWEEN 1 AND 240", name="ck_users_sit_limit"),
)
# Emails are stored lower case; the index also stops a second account differing only in case.
Index("uq_users_email_lower", func.lower(users.c.email), unique=True)

sessions = Table(
    "sessions",
    metadata,
    Column("token_hash", Text, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Index("ix_sessions_expires_at", "expires_at"),
)

desk_claims = Table(
    "desk_claims",
    metadata,
    Column("claim_id", Integer, Identity(), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.user_id"), nullable=False),
    Column("desk_id", Text, ForeignKey("desks.desk_id"), nullable=False),
    Column("claimed_at", DateTime(timezone=True), nullable=False),
    Column("released_at", DateTime(timezone=True)),
    Column("release_reason", Text),
    Index("uq_desk_claims_active_desk", "desk_id", unique=True, postgresql_where=text("released_at IS NULL")),
    Index("uq_desk_claims_active_user", "user_id", unique=True, postgresql_where=text("released_at IS NULL")),
)

movement_batches = Table(
    "movement_batches",
    metadata,
    Column("batch_id", Integer, Identity(), primary_key=True),
    Column("kind", Text, nullable=False),
    Column("zone", Text, nullable=False),
    Column("requested_by", Integer, ForeignKey("users.user_id")),
    Column("requires_warning", Boolean, nullable=False),
    Column("state", Text, nullable=False),
    Column("state_reason", Text),
    Column("pico_id", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("delivery_deadline_at", DateTime(timezone=True)),
    Column("delivered_at", DateTime(timezone=True)),
    Column("countdown_ends_at", DateTime(timezone=True)),
    Column("clear_deadline_at", DateTime(timezone=True)),
    Column("dispatched_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    CheckConstraint(one_of("kind", BATCH_KIND_VALUES), name="ck_movement_batches_kind"),
    CheckConstraint(one_of("state", BATCH_STATE_VALUES), name="ck_movement_batches_state"),
)

desk_commands = Table(
    "desk_commands",
    metadata,
    Column("command_id", Integer, Identity(), primary_key=True),
    Column("batch_id", Integer, ForeignKey("movement_batches.batch_id"), nullable=False),
    Column("desk_id", Text, ForeignKey("desks.desk_id"), nullable=False),
    Column("target_height_mm", Integer, nullable=False),
    Column("accepted_height_mm", Integer),
    Column("state", Text, nullable=False),
    Column("state_reason", Text),
    Column("sent_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    CheckConstraint(one_of("state", COMMAND_STATE_VALUES), name="ck_desk_commands_state"),
    # The database, not only the service, guarantees one moving command per desk.
    Index(
        "uq_desk_commands_active_desk",
        "desk_id",
        unique=True,
        postgresql_where=text("state IN ('pending', 'executing')"),
    ),
    Index("ix_desk_commands_batch", "batch_id"),
)
