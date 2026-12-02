from pydantic import BaseModel, StrictFloat, StrictInt

from DeskSystemPROJECT.Domain.models import BatchView, DeskCommand
from DeskSystemPROJECT.UI.schemas.common import UtcDatetime


class MoveRequest(BaseModel):
    # Decimals get through to the service, which answers height_out_of_range: the contract code
    # for any target the desk cannot take. Strings and booleans are not numbers (invalid_request).
    target_height_mm: StrictInt | StrictFloat


class CommandOut(BaseModel):
    command_id: int
    desk_id: str
    target_height_mm: int
    state: str
    state_reason: str | None

    @classmethod
    def of(cls, command: DeskCommand) -> "CommandOut":
        return cls(
            command_id=command.command_id,
            desk_id=command.desk_id,
            target_height_mm=command.target_height_mm,
            state=command.state.value,
            state_reason=command.state_reason,
        )


class BatchOut(BaseModel):
    batch_id: int
    kind: str
    zone: str
    state: str
    state_reason: str | None
    requires_warning: bool
    seconds_remaining: int | None
    created_at: UtcDatetime
    commands: list[CommandOut]

    @classmethod
    def of(cls, batch: BatchView) -> "BatchOut":
        return cls(
            batch_id=batch.batch_id,
            kind=batch.kind.value,
            zone=batch.zone,
            state=batch.state.value,
            state_reason=batch.state_reason,
            requires_warning=batch.requires_warning,
            seconds_remaining=batch.seconds_remaining,
            created_at=batch.created_at,
            commands=[CommandOut.of(command) for command in batch.commands],
        )
