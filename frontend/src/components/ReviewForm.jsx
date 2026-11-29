import { useRef, useState } from 'react';
import { submitReview } from '../api/reviews';
const words = value => value?.replaceAll('_', ' ') || 'Unknown';
const time = value => value ? new Date(value).toLocaleString() : 'Unknown';
const decisions = ['inspected_ok', 'moved_manually', 'fault_repaired', 'nothing_to_review'];

export default function ReviewForm({ kind, resource, id, acknowledged, onSaved }) {
  const [decision, setDecision] = useState('');
  const [explanation, setExplanation] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef(false);
  async function submit(action) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    const resolving = action === 'resolve';
    const body = resolving ? { decision, explanation: explanation.trim(), resolved_by: name || null } :
      { acknowledged_by: name || null };
    try {
      const result = await submitReview(resource, id, action, body);
      onSaved(result.message + ' Review record #' + result.record_id + '.');
    } catch (failure) {
      setError((resolving ? 'Resolution' : 'Acknowledgement') + ' could not be confirmed. ' + failure.message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return <form className="review-form" onSubmit={event => { event.preventDefault(); submit('resolve'); }}>
    <fieldset disabled={busy}><legend>Review {kind.toLowerCase()}</legend>
      <label>Reviewer (optional)<input value={name} maxLength={100} onChange={e => setName(e.target.value)} /></label>
      {kind === 'Incident' && (acknowledged ? <p>Acknowledged {time(acknowledged)}</p> :
        <button type="button" onClick={() => submit('acknowledge')}>Acknowledge incident</button>)}
      <label>Decision<select required value={decision} onChange={e => setDecision(e.target.value)}>
        <option value="">Select a decision</option>
        {decisions.map(d => <option key={d} value={d}>{words(d)}</option>)}
      </select></label>
      <label>Resolution explanation<textarea required minLength={10} maxLength={1000} value={explanation}
        onChange={e => setExplanation(e.target.value)} /></label>
      <p>Resolution records your decision after fresh checks. It does not move a desk or repair a physical fault.</p>
      <button disabled={!decision || explanation.trim().length < 10}>Resolve {kind.toLowerCase()}</button>
    </fieldset>
    {error && <p role="alert">{error}</p>}
  </form>;
}
