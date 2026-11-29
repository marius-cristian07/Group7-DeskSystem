"""Cancellation of an occurrence and its linked movement warning."""
from .group_operations import GroupOperationError


class CleaningRunError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def cancel_run(run_id, group_service, storage):
    run = storage.get_cleaning_run(run_id)
    if run is None:
        raise CleaningRunError(404, "Cleaning run not found")
    status = run["status"]
    if status == "cancelled":
        return {"run_id": run_id, "status": "cancelled"}

    if status in ("raising", "returning"):
        operation_id = (run["raise_operation_id"] if status == "raising"
                        else run["return_operation_id"])
        if not operation_id:
            raise CleaningRunError(409, "Operation is not yet linked; cancellation is unsafe")
        try:
            operation = group_service.cancel(operation_id)
        except GroupOperationError as error:
            raise CleaningRunError(409, str(error)) from None
        if operation.state != "cancelled":
            raise CleaningRunError(409, "Movement was not cancelled")
    elif status not in ("scheduled", "cleaning"):
        raise CleaningRunError(409, f"Cannot cancel a run in state {status}")

    if not storage.set_run_status(run_id, status, "cancelled"):
        raise CleaningRunError(409, "Run changed concurrently; check its current state")
    return {
        "run_id": run_id,
        "status": "cancelled",
        "message": "No automatic return will occur. Inspect desk positions if already raised.",
    }
