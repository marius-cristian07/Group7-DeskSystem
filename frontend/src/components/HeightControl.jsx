import { useState } from 'react';
import { moveDesk } from '../api/desks';
import { MIN_HEIGHT_MM, MAX_HEIGHT_MM } from '../utils/height';
import { useAction } from '../hooks/useAction';
import { Feedback } from './SessionControls';

export default function HeightControl({ desk, disabled }) {
  const [height, setHeight] = useState('');
  const action = useAction();
  function submit(e) {
    e.preventDefault();
    action.perform(() => moveDesk(desk.desk_id, Number(height)));
  }
  return <section className="height-control"><h3>Adjust desk height</h3>
    <form onSubmit={submit}><label htmlFor="target-height">Target height (mm)</label>
      <div className="height-control__fields">
        <input id="target-height" type="number" min={MIN_HEIGHT_MM} max={MAX_HEIGHT_MM} step="1" required
          value={height} onChange={event => setHeight(event.target.value)} disabled={disabled || action.busy}/>
        <button disabled={disabled || action.busy}>{action.busy ? 'Sending…' : disabled ? 'Desk movement in progress' : 'Set height'}</button>
      </div></form><Feedback action={action}/></section>;
}
