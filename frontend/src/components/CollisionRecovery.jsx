import { useRef, useState } from 'react';
import { requestDeskHeight } from '../api/desks';

export default function CollisionRecovery({ desk, unavailable }) {
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState('');
  const inFlight = useRef(false);
  const eligible = desk?.is_anti_collision === true && desk.speed_mms === 0
    && String(desk.status).trim().toLowerCase() === 'collision'
    && !desk.fault_codes?.some(code => !['collision', 'status_fault'].includes(code));
  const target = desk?.position_mm >= 690 ? desk.position_mm - 10 : desk?.position_mm + 10;

  async function recover() {
    if (inFlight.current || unavailable || !eligible) return;
    inFlight.current = true;
    setPending(true);
    setFeedback('');
    try {
      const result = await requestDeskHeight(desk.desk_id, target, true);
      setFeedback([
        result.status === 'accepted'
          ? 'Recovery movement accepted. Wait for a fresh Normal status before selecting this desk for a group.'
          : 'Recovery was not confirmed. Check the desk state before another request.',
        result.error, result.recording_error, result.follow_up_error,
      ].filter(Boolean).join(' '));
    } catch (error) {
      setFeedback(error.message);
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  }

  if (!eligible && !feedback && !pending) return null;
  return <section aria-label="Collision recovery">
    <h3>Collision recovery</h3>
    {eligible && <>
      <p>The simulator clears a collision when the desk moves again. Check that the desk is clear;
        recovery requests a 10 mm movement to {target} mm.</p>
      <button type="button" disabled={pending || Boolean(unavailable)} onClick={recover}>
        {pending ? 'Sending recovery…' : 'Recover collision'}
      </button>
      {unavailable && <p>{unavailable}</p>}
    </>}
    {feedback && <p role="status">{feedback}</p>}
  </section>;
}
