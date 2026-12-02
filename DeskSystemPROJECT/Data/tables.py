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
    # The foreign key to users is added in stage 03, when that table exists.
    Column("acknowledged_by", Integer),
    CheckConstraint(one_of("kind", ERROR_KIND_VALUES), name="ck_desk_errors_kind"),
    Index(
        "uq_desk_errors_open_incident",
        "desk_id",
        "kind",
        unique=True,
        postgresql_where=text("cleared_at IS NULL AND kind <> 'error_code'"),
    ),
)
