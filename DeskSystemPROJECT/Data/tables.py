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
