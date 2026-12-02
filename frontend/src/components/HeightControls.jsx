import { useState } from "react";
import { formatHeight } from "../utils/deskState.js";

export default function HeightControls({ desk, sitHeightMm, standHeightMm, busy, onMove }) {
  const [custom, setCustom] = useState("");
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const disabled = busy || sending;

  async function move(target) {
    setError(null);
    setSending(true);
    try {
      await onMove(target);
    } catch (err) {
      setError(err.message || "The desk could not be moved.");
    } finally {
      setSending(false);
    }
  }

  function submitCustom(event) {
    event.preventDefault();
    const target = Number(custom);
    // The backend checks again; this only saves a round trip for an obvious typo.
    if (!Number.isInteger(target) || target < desk.min_height_mm || target > desk.max_height_mm) {
      setError(`Enter a whole number from ${desk.min_height_mm} to ${desk.max_height_mm} mm.`);
      return;
    }
    move(target);
  }

  return (
    <section className="panel height-controls">
      <h2>Move my desk</h2>
      <div>
        <button type="button" disabled={disabled} onClick={() => move(sitHeightMm)}>
          Sit ({formatHeight(sitHeightMm)})
        </button>{" "}
        <button type="button" disabled={disabled} onClick={() => move(standHeightMm)}>
          Stand ({formatHeight(standHeightMm)})
        </button>
      </div>
      <form className="login-form" onSubmit={submitCustom}>
        <label>
          Other height (mm)
          <input
            type="number"
            min={desk.min_height_mm}
            max={desk.max_height_mm}
            step="1"
            value={custom}
            disabled={disabled}
            onChange={(e) => setCustom(e.target.value)}
            required
          />
        </label>
        <button type="submit" disabled={disabled}>
          Move
        </button>
      </form>
      {busy && <p>The desk is busy with a movement. The buttons come back when it is finished.</p>}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
