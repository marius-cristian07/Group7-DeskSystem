import { useState } from "react";
import { acknowledgeError } from "../api/desks.js";
import { formatTime } from "../utils/deskState.js";

export default function ErrorList({ errors, deskNames, onChanged }) {
  const [busyId, setBusyId] = useState(null);
  const [failure, setFailure] = useState(null);

  async function acknowledge(errorId) {
    setBusyId(errorId);
    setFailure(null);
    try {
      await acknowledgeError(errorId);
      onChanged();
    } catch (err) {
      setFailure(err.message || "Could not acknowledge.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="panel error-list">
      <h2>Open errors</h2>
      {failure && (
        <p className="form-error" role="alert">
          {failure}
        </p>
      )}
      {errors.length === 0 ? (
        <p>No open errors.</p>
      ) : (
        <ul>
          {errors.map((error) => (
            <li key={error.error_id}>
              <div>
                <strong>{deskNames[error.desk_id] ?? error.desk_id}</strong>: {error.kind}
                {error.error_code !== null && ` (code ${error.error_code})`}
              </div>
              <div className="error-meta">
                Since {formatTime(error.first_seen_at)},{" "}
                {error.cleared_at ? `cleared ${formatTime(error.cleared_at)}` : "still active"}
              </div>
              {error.acknowledged_at ? (
                <span className="error-ack">Acknowledged</span>
              ) : (
                <button
                  type="button"
                  disabled={busyId === error.error_id}
                  onClick={() => acknowledge(error.error_id)}
                >
                  Acknowledge
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
