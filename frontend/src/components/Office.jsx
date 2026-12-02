import { useState } from 'react';
import { sendJson } from '../api/desks';
import { useAction } from '../hooks/useAction';
import { useSavedResource } from '../hooks/useSavedResource';
import { getDeskState } from '../utils/deskStatus';
import { Feedback } from './SessionControls';
import DeskDetails from './DeskDetails';

function duration(seconds) {
  const minutes = Math.floor((seconds || 0) / 60);
  return Math.floor(minutes / 60) + ' h ' + minutes % 60 + ' min';
}

function DeskPlacement({ rows, selected, select, onSaved }) {
  const row = rows.find(d => d.desk_id === selected) || rows[0];
  const action = useAction();
  function save(e) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    action.perform(async () => {
      const x = Number(form.get('x')), y = Number(form.get('y'));
      if (rows.some(d => d.desk_id !== row.desk_id && d.x === x && d.y === y)) {
        throw new Error('Another desk is already at those coordinates.');
      }
      await sendJson('/api/office/' + encodeURIComponent(row.desk_id) + '/position', 'PUT', { x, y });
      onSaved();
      return 'Position saved for ' + row.name + '.';
    });
  }
  return <form className="control-form" onSubmit={save}><h3>Place a desk</h3>
    <label>Desk<select value={row.desk_id} onChange={e => select(e.target.value)}>
      {rows.map(d => <option key={d.desk_id} value={d.desk_id}>{d.name || d.desk_id}{d.x == null ? ' · Unplaced' : ''}</option>)}</select></label>
    <div key={row.desk_id + '-' + row.x + '-' + row.y} className="field-pair">
      <label>Column (0–19)<input name="x" required type="number" min="0" max="19" defaultValue={row.x ?? ''}/></label>
      <label>Row (0–19)<input name="y" required type="number" min="0" max="19" defaultValue={row.y ?? ''}/></label>
    </div><button className="primary" disabled={action.busy}>Save position</button><Feedback action={action}/></form>;
}

export default function Office({ page, desks, stale, reserved = new Set() }) {
  const [revision, setRevision] = useState(0);
  const [selected, select] = useState('');
  const [detailId, setDetailId] = useState(null);
  const office = useSavedResource('/api/office', revision, 10000);
  const rows = office.data || [];
  const placed = rows.filter(d => d.x != null && d.y != null);
  const columns = Math.max(3, ...placed.map(d => d.x + 1));
  const rowCount = Math.max(2, ...placed.map(d => d.y + 1));
  const live = new Map(desks.map(d => [d.desk_id, d]));
  return <section className="panel"><h2>{page === 'Usage' ? 'Desk usage · last 7 days' : 'Office floor plan'}</h2>
    {office.error && <p role="alert">{office.error}</p>}
    {!office.data && !office.error && <p>Loading office…</p>}
    {office.data && !rows.length && <p>No desks have been recorded.</p>}
    {rows.length > 0 && (page === 'Usage' ? <div className="report-scroll"><table className="report"><thead><tr>
      {['Desk','Movements','Sitting','Standing','Incidents','Maintenance'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{rows.map(d => <tr key={d.desk_id}><th scope="row">{d.name || d.desk_id}</th><td>{d.movements}</td>
        <td>{duration(d.sitting_seconds)}</td><td>{duration(d.standing_seconds)}</td><td>{d.incidents}</td>
        <td>{d.maintenance?.length ? d.maintenance.join(', ').replaceAll('_',' ') : 'None flagged'}</td></tr>)}</tbody></table></div>
      : <><div className="floor-scroll"><div className="floor-grid" style={{'--columns': columns, '--rows': rowCount}}>
        {placed.map(d => {
          const reading = live.get(d.desk_id);
          const state = !reading || stale || reading.online === false ? 'offline' : getDeskState(reading);
          const label = state === 'idle' ? (reading.posture || d.posture || 'Idle') : state;
          return <button key={d.desk_id} className={'floor-desk floor-' + state} aria-haspopup="dialog"
            onClick={() => setDetailId(d.desk_id)} style={{gridColumn:d.x + 1,gridRow:d.y + 1}}>
            <strong>{d.name || d.desk_id}</strong><span>{label}{reading?.position_mm != null ? ' · ' + reading.position_mm + ' mm' + (state === 'offline' ? ' last known' : '') : ''}</span></button>;
        })}</div></div>{!placed.length && <p>Choose coordinates to place your first desk.</p>}
        <DeskPlacement rows={rows} selected={selected} select={select} onSaved={() => setRevision(x => x + 1)}/></>)}
    {detailId && <DeskDetails deskId={detailId} desk={stale ? undefined : live.get(detailId)}
      movementBlocked={reserved.has(detailId)} onClose={() => setDetailId(null)} />}
  </section>;
}
