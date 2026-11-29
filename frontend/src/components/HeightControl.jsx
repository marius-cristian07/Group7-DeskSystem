// Created by : Edris Fiazi
// Created on : 15.11.2026
// Purpose    : KAN-24 Select a desk and request a target height through the dashboard



import { useRef, useState } from 'react';
import { requestDeskHeight } from '../api/desks';
import { isValidHeight, MIN_HEIGHT_MM, MAX_HEIGHT_MM } from '../utils/height';

export default function HeightControl({ desk, unavailable }) {
  const [height, setHeight] = useState('');
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const inFlight = useRef(false);

  async function submit(event) {
    event.preventDefault();
    if (inFlight.current || unavailable || !desk) return;
    const target = Number(height);
    if (!isValidHeight(target)) {
      setFeedback({ error: true, text: `Enter a whole number between ${MIN_HEIGHT_MM} and ${MAX_HEIGHT_MM} mm.` });
      return;
    }
    inFlight.current = true;
    setPending(true);
    setFeedback(null);
    try {
      const result = await requestDeskHeight(desk.desk_id, target);
      const delivery = {
        accepted: `Request accepted for ${desk.name} at ${result.accepted_position_mm ?? target} mm.`,
        failed: 'The desk rejected the request.',
        unknown: 'Acceptance could not be confirmed.',
      };
      const observations = {
        reached: 'The desk was observed at the target.',
        moving: 'The desk was observed moving.',
        awaiting_movement: 'The desk is stationary and has not reached the target.',
      };
      const warnings = [result.error, result.fault_codes?.join(', '),
        result.recording_error, result.follow_up_error].filter(Boolean);
      setFeedback({ error: result.status !== 'accepted' || warnings.length > 0,
        text: [delivery[result.status], observations[result.movement_outcome]].filter(Boolean).join(' '),
        warnings });
    } catch (error) {
      setFeedback({ error: true, text: error.message });
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  }

  return (
    <section className="height-control" aria-labelledby="height-control-title">
      <h3 id="height-control-title">Adjust desk height</h3>
      {unavailable ? <p>{unavailable}</p> : <form onSubmit={submit}>
        <label htmlFor="target-height">Target height (mm)</label>
        <p id="height-help">Enter a number between {MIN_HEIGHT_MM} and {MAX_HEIGHT_MM} mm for {desk.name}. The current height: {desk.position_mm} mm.</p>
        <div className="height-control__fields">
          <input id="target-height" type="number" min={MIN_HEIGHT_MM} max={MAX_HEIGHT_MM} step="1" required
            value={height} onChange={(event) => setHeight(event.target.value)}
            aria-describedby="height-help" disabled={pending} />
          <button type="submit" disabled={pending}>{pending ? 'Sending…' : 'Set height'}</button>
        </div>
      </form>}
      {pending && <p role="status">Sending height request…</p>}
      {feedback && <div role={feedback.error ? 'alert' : 'status'}>
        <p>{feedback.text}</p>
        {feedback.warnings?.map((warning) => <p key={warning}>{warning}</p>)}
      </div>}
    </section>
  );
}
