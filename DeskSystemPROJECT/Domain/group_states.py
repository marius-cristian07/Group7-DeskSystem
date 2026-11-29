"""Operation and desk states shared by orchestration, recovery and SQL filters."""

# ---------- states of a whole operation ----------

PENDING_WARNING = "pending_warning"  # warning published; waiting for acknowledgements
COUNTDOWN = "countdown"              # all required channels acknowledged; counting down
DISPATCHING = "dispatching"          # point of no return: commands are being sent
MONITORING = "monitoring"            # commands sent; waiting for fresh readings
COMPLETED = "completed"              # every desk confirmed at the target by a fresh reading
PARTIAL_FAILURE = "partial_failure"  # some desks reached the target, others did not
FAILED = "failed"                    # commands were sent but no desk reached the target
CANCELLED = "cancelled"              # cancelled before dispatch; nothing was sent
BLOCKED = "blocked"                  # stopped before dispatch; nothing was sent
INTERRUPTED = "interrupted"

ACTIVE_STATES = (PENDING_WARNING, COUNTDOWN, DISPATCHING, MONITORING)
WARNING_STATES = (PENDING_WARNING, COUNTDOWN)  # the states in which cancelling still works
REVIEW_NOT_REQUIRED = "not_required"
REVIEW_NEEDED = "needs_review"
REVIEW_RESOLVED = "resolved"
REVIEW_STATES = (PARTIAL_FAILURE, FAILED, INTERRUPTED)
# ---------- result for one desk ----------

R_PENDING = "pending"          # not sent yet
R_MOVING = "moving"            # command accepted; waiting for a fresh reading at the target
R_REACHED = "reached"          # a fresh reading shows the desk at the target
R_NOT_REACHED = "not_reached"  # accepted, but not at the target when monitoring stopped
R_UNVERIFIED = "unverified"    # accepted, but no fresh reading could be taken at the end
R_DESK_ERROR = "desk_error"    # the desk reported an error while moving
R_REJECTED = "rejected"        # the simulator explicitly rejected the command
R_UNKNOWN = "unknown"          # outcome uncertain; the desk may have moved; never retried
R_NOT_SENT = "not_sent"        # nothing was sent to this desk
R_CANCELLED = "cancelled"      # the operation was cancelled before dispatch


def warning_transition(operation, now, stale_s, pico_clear):
    """Return the deadline decision without sending, persisting or mutating."""
    if operation.state == PENDING_WARNING and now >= operation.ack_deadline:
        missing = [ch for ch in operation.required_channels if ch not in operation.acks]
        return BLOCKED, "warning_not_acknowledged", f"The warning was not acknowledged by: {', '.join(missing)}. No desk was moved."
    if operation.state != COUNTDOWN or now < operation.warning_deadline:
        return None
    stale = [ch for ch in operation.required_channels if now - operation.acks[ch][1] > stale_s]
    if stale:
        return BLOCKED, "warning_stale", f"The warning was not confirmed recently enough by: {', '.join(stale)}. No desk was moved."
    if "pico" in operation.required_channels:
        if now >= operation.warning_deadline + stale_s:
            return BLOCKED, "pico_release_timeout", "No final button check from the Pico."
        if not pico_clear:
            return None
    return DISPATCHING, None, None
