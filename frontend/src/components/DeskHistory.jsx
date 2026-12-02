import { useState } from 'react';
import { useSavedResource } from '../hooks/useSavedResource';
import { DEFAULT_RANGE_ID, HISTORY_RANGES, READINGS_LIMIT, getWindowStart, prepareReadings } from '../utils/historyRules';
import HeightChart from './HeightChart';
import '../history.css';

export default function DeskHistory({ deskId, deskName }) {
  const [rangeId, setRange] = useState(DEFAULT_RANGE_ID);
  const [end, setEnd] = useState(Date.now);
  const start = getWindowStart(rangeId, end);
  const query = new URLSearchParams({ start: start.toISOString(), limit: READINGS_LIMIT });
  const result = useSavedResource('/api/desks/' + encodeURIComponent(deskId) + '/history?' + query, 0, 0);
  const prepared = result.data && prepareReadings(result.data.readings, { rangeId, now: end });
  return <section className="history" aria-label={'Height history for ' + deskName}>
    <h3>Height history</h3>
    <div className="history__controls">
      <div className="range-picker" role="group" aria-label="Time range">
        {HISTORY_RANGES.map(range => <button key={range.id} aria-pressed={range.id === rangeId}
          onClick={() => { setRange(range.id); setEnd(Date.now()); }}>{range.label}</button>)}
      </div>
      <button onClick={() => setEnd(Date.now())}>Refresh history</button>
    </div>
    {result.error && result.status !== 404 && <p role="alert">{result.error}</p>}
    {result.status === 404 || prepared?.points.length === 0 ? <p>No readings in this period.</p>
      : prepared ? <>{prepared.truncated && <p>Showing the {READINGS_LIMIT} latest readings.</p>}
        <HeightChart prepared={prepared} /></> : !result.error && <p role="status">Loading readings…</p>}
  </section>;
}
