import { useState } from "react";
import { savePreferences } from "../api/desks.js";

export default function PreferencesForm({ sitHeightMm, standHeightMm, onSaved }) {
  const [sit, setSit] = useState(String(sitHeightMm));
  const [stand, setStand] = useState(String(standHeightMm));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      // The backend owns the rules (range, 100 mm gap) and answers in words if one is broken.
      const user = await savePreferences({ sit_height_mm: Number(sit), stand_height_mm: Number(stand) });
      onSaved(user);
      setMessage("Saved.");
    } catch (err) {
      setError(err.message || "The heights could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel preferences">
      <h2>My heights</h2>
      <form className="login-form" onSubmit={submit}>
        <label>
          Sitting height (mm)
          <input type="number" step="1" value={sit} onChange={(e) => setSit(e.target.value)} required />
        </label>
        <label>
          Standing height (mm)
          <input type="number" step="1" value={stand} onChange={(e) => setStand(e.target.value)} required />
        </label>
        <button type="submit" disabled={busy}>
          Save heights
        </button>
        {message && <p role="status">{message}</p>}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
      </form>
    </section>
  );
}
