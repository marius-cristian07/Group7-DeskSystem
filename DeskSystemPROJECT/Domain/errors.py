class DomainError(Exception):
    """Base of every error a service raises; code is the machine-readable API error code."""

    default_code = "error"

    def __init__(self, code: str | None = None, message: str = "") -> None:
        self.code = code or self.default_code
        self.message = message or self.code
        super().__init__(self.message)


class Invalid(DomainError):
    default_code = "invalid"


class Unauthorized(DomainError):
    default_code = "unauthorized"


class Forbidden(DomainError):
    default_code = "forbidden"


class NotFound(DomainError):
    default_code = "not_found"


class Conflict(DomainError):
    default_code = "conflict"


# Gateway errors never carry the simulator URL or key in their message.
class GatewayUnavailable(DomainError):
    default_code = "gateway_unavailable"


class DeskNotFound(DomainError):
    default_code = "desk_not_found"


class GatewayRejected(DomainError):
    default_code = "gateway_rejected"


class GatewayOutcomeUnknown(DomainError):
    """The command may or may not have been applied. It must never be resent."""

    default_code = "gateway_outcome_unknown"
