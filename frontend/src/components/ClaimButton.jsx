import { useState } from "react";
import { claimDesk, releaseDesk } from "../api/desks.js";

export default function ClaimButton({ desk, onChanged, disabled = false }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const mine = desk.claim.is_me;

  if (desk.claim.claimed && !mine) return <span>Taken</span>;

  async function toggle() {
    setBusy(true);
    setError(null);
    try {
      if (mine) await releaseDesk(desk.desk_id);
      else await claimDesk(desk.desk_id);
      onChanged();
    } catch (err) {
      setError(err.message || "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" disabled={busy || disabled} onClick={toggle}>
        {mine ? "Release this desk" : "Claim"}
      </button>
      {error && (
        <span className="form-error" role="alert">
          {" "}
          {error}
        </span>
      )}
    </>
  );
}
