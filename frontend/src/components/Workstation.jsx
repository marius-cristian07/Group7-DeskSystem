import { useState } from 'react';
import { sendJson, moveDesk } from '../api/desks';
import { useAction } from '../hooks/useAction';
import { useSavedResource } from '../hooks/useSavedResource';
import { hasError } from '../utils/deskStatus';
import { MAX_HEIGHT_MM, MIN_HEIGHT_MM } from '../utils/height';
import WarningClock from './WarningClock';
import { Feedback } from './SessionControls';

function ClaimForm({ me, onSaved, onClose }) {
  const [revision, setRevision] = useState(0);
  const choices = useSavedResource('/api/available-desks', revision, 5000);
  const [selection, setSelection] = useState(me.desk_id || me.last_desk_id || '');
  const action = useAction();
  const desks = choices.data || [];
  const selected = desks.find(d => d.desk_id === selection);
  const lastDeskTaken = !me.desk_id && selection === me.last_desk_id && choices.data && (!selected?.online || !selected.available);
  const valid = selected?.online && (selected.available || selection === me.desk_id);
  function save(e) {
    e.preventDefault();
    const raw = new FormData(e.currentTarget);
    action.perform(async () => {
      const prefs = { desk_id: selection, sitting_mm: Number(raw.get('sitting')),
        standing_mm: Number(raw.get('standing')), reminder_minutes: Number(raw.get('minutes')) };
      if (prefs.sitting_mm >= prefs.standing_mm) throw new Error('Standing height must be higher than sitting height.');
      try {
        await sendJson('/api/claim', 'PUT', prefs);
        onSaved();
      } finally { setRevision(x => x + 1); }
    });
  }
  return <section className="panel"><h2>{me.desk_id ? 'Change desk or preferences' : 'Choose your desk'}</h2>
    <form className="control-form" onSubmit={save}>
      <label>Desk<select required value={lastDeskTaken ? '' : selection} onChange={e => setSelection(e.target.value)}>
        <option value="">Select a desk</option>
        {desks.map(d => <option key={d.desk_id} value={d.desk_id} disabled={!d.online || (!d.available && d.desk_id !== me.desk_id)}>
          {d.name || d.desk_id}{!d.online ? ' · Offline' : !d.available && d.desk_id !== me.desk_id ? ' · In use' : ''}</option>)}
      </select></label>
      <p className="muted">{choices.error || (!choices.data ? 'Loading desks…' : !desks.some(d => d.available && d.online) && !me.desk_id ? 'No desks available for a new claim.' : '')}</p>
      <div className="field-pair">{[['sitting','Sitting height (mm)',me.sitting_mm],['standing','Standing height (mm)',me.standing_mm]].map(
        ([name,label,value]) => <label key={name}>{label}<input required type="number" step="1" min={MIN_HEIGHT_MM} max={MAX_HEIGHT_MM}
          name={name} defaultValue={value ?? (name === 'sitting' ? 740 : 1100)} /></label>)}</div>
      <label>Remind me after (minutes)<input required type="number" name="minutes" min="1" max="240" step="1" defaultValue={me.reminder_minutes ?? 45} /></label>
      <div className="button-row"><button className="primary" disabled={action.busy || !valid || Boolean(choices.error)}>Save desk and preferences</button>
        {onClose && <button type="button" onClick={onClose}>Cancel changes</button>}</div>
      <Feedback action={action} />
    </form></section>;
}

function MyWarnings({ deskId }) {
  const [revision, setRevision] = useState(0);
  const feed = useSavedResource('/api/my-warnings', revision, 1000);
  const action = useAction();
  return <section aria-label="Movement warnings" aria-live="polite">
    {feed.error && <p role="alert" className="notice notice--error">Movement warnings unavailable. {feed.error}</p>}
    {(feed.data || []).filter(op => op.desk_ids?.includes(deskId)).map(op => <article className="group-warning" key={op.operation_id}>
      <h2>Automatic movement warning</h2><p>{op.reason}</p><WarningClock operation={op} stale={Boolean(feed.error)} />
      <button className="cancel-movement" disabled={action.busy || !op.cancellable} onClick={() => action.perform(async () => {
        await sendJson('/api/my-warnings/' + encodeURIComponent(op.operation_id) + '/cancel', 'POST');
        setRevision(x => x + 1); return 'Movement cancelled.';
      })}>Cancel movement</button></article>)}
    <Feedback action={action} /></section>;
}

export default function Workstation({ me, refresh, stale }) {
  const [editing, setEditing] = useState(false);
  const reading = useSavedResource(me.desk_id ? '/api/desks/' + encodeURIComponent(me.desk_id) : null, 0, 1000);
  const action = useAction();
  const desk = reading.data;
  const movementInProgress = desk?.movement_reserved || Boolean(desk?.speed_mms);
  const blocked = stale || !desk || Boolean(reading.error) || hasError(desk) || movementInProgress;
  return <>{me.desk_id && <MyWarnings key={me.desk_id} deskId={me.desk_id} />}
    {me.desk_id && me.reminder_active && <section className="nudge panel"><h2>Time to stand up</h2>
      <p>You have been sitting for {Math.floor(me.sitting_seconds / 60)} minutes.</p>
      <div className="button-row">{['acknowledge','snooze'].map(choice => <button key={choice} disabled={action.busy || stale}
        onClick={() => action.perform(async () => { await sendJson('/api/reminder/' + choice, 'POST'); refresh(); })}>
        {choice === 'snooze' ? 'Snooze 10 minutes' : 'Acknowledge'}</button>)}</div></section>}
    {me.desk_id && <section className="panel"><div className="section-head"><h2>{desk?.name || me.desk_id}</h2>
      <button onClick={() => setEditing(true)}>Change desk or preferences</button></div>
      <div className="metrics"><div><span>Desk height</span><strong>{desk?.position_mm != null && desk.online !== false && !reading.error ? desk.position_mm + ' mm' : 'Unknown'}</strong></div>
        <div><span>Posture</span><strong>{stale || reading.error ? 'Unknown' : me.posture || 'Unknown'}</strong></div>
        <div><span>Continuous sitting</span><strong>{Math.floor((me.sitting_seconds || 0) / 60)} min</strong></div></div>
      {reading.error && <p role="alert">{reading.error}</p>}{desk && hasError(desk) && <p role="alert">Desk unavailable · {desk.status}</p>}
      {movementInProgress && <p role="status">Desk movement in progress.</p>}
      <div className="button-row"><button className="primary" disabled={blocked || action.busy} onClick={() => action.perform(() => moveDesk(me.desk_id, me.sitting_mm))}>Sit · {me.sitting_mm} mm</button>
        <button className="primary" disabled={blocked || action.busy} onClick={() => action.perform(() => moveDesk(me.desk_id, me.standing_mm))}>Stand · {me.standing_mm} mm</button>
        <button disabled={action.busy} onClick={() => action.perform(async () => { await sendJson('/api/claim', 'DELETE'); setEditing(false); refresh(); })}>Release desk</button></div></section>}
    <Feedback action={action} />
    {(!me.desk_id || editing) && <ClaimForm key={me.desk_id || 'new'} me={me}
      onSaved={() => { setEditing(false); refresh(); }} onClose={me.desk_id ? () => setEditing(false) : null} />}
  </>;
}
