from datetime import UTC, datetime
from typing import Annotated

from pydantic import BaseModel, PlainSerializer


def _utc_iso(value: datetime) -> str:
    # psycopg returns the session time zone's offset; the contract always uses UTC with "Z".
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_utc_iso, return_type=str)]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorBody(BaseModel):
    error: ErrorDetail
