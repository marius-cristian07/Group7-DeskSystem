import { useEffect, useRef, useState } from "react";
import { getMovement } from "../api/movements.js";

const POLL_MS = 1000;

export const FINAL_STATES = ["completed", "partial", "failed", "unverified", "cancelled", "blocked"];

const STATE_WORDS = {
  dispatching: "Checking the desk before moving",
  executing: "Moving",
  completed: "Done: the desk reached the height",
  partial: "Only some desks reached the height",
  failed: "The movement failed",
  unverified: "The movement could not be confirmed",
  cancelled: "Cancelled",
  blocked: "The desk was not moved",
};

const REASON_WORDS = {
  desk_unreachable: "The desk did not answer.",
  stale_reading: "The desk's latest reading was too old to trust.",
  desk_faulty: "The desk reports a fault.",
  height_out_of_range: "The height is outside the desk's range.",
  not_claimed: "You no longer have this desk.",
  outcome_unknown: "The desk system did not confirm the command. It was not sent again.",
  rejected: "The desk system did not accept that height.",
  not_sent: "The desk system could not be reached.",
  desk_fault: "The desk reported a fault while moving and was stopped.",
  stopped_short: "The desk stopped before reaching the height.",
  timeout: "The desk did not report reaching the height in time.",
  backend_restart: "The server restarted during the movement. Nothing was sent again.",
};

export function describeState(state) {
  return STATE_WORDS[state] ?? state;
}

export function describeReason(reason) {
  return reason ? (REASON_WORDS[reason] ?? reason) : null;
}

export default function MovementStatus({ batchId, onUpdate }) {
  const [batch, setBatch] = useState(null);
  const [error, setError] = useState(null);
  // A ref, so a new callback from the parent does not restart polling of the same batch.
  const onUpdateRef = useRef(onUpdate);
  onUpdateRef.current = onUpdate;

  useEffect(() => {
    let cancelled = false;
    let timer = null;

    async function load() {
      try {
        const result = await getMovement(batchId);
        if (cancelled) return;
        setBatch(result);
        setError(null);
        if (onUpdateRef.current) onUpdateRef.current(result);
        // A final batch never changes again, so polling stops there.
        if (FINAL_STATES.includes(result.state)) return;
      } catch (err) {
        if (!cancelled) setError(err.message || "The status could not be loaded.");
      }
      if (!cancelled) timer = setTimeout(load, POLL_MS);
    }

    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [batchId]);

  if (!batch) {
    return (
      <section className="panel movement-status">
        <h2>Movement</h2>
        <p>{error ?? "Loading…"}</p>
      </section>
    );
  }

  const reason = describeReason(batch.state_reason);
  return (
    <section className="panel movement-status" aria-live="polite">
      <h2>Movement</h2>
      <p>
        <strong>{describeState(batch.state)}</strong>
        {batch.commands.length > 0 && ` (target ${batch.commands[0].target_height_mm} mm)`}
      </p>
      {reason && <p>{reason}</p>}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
