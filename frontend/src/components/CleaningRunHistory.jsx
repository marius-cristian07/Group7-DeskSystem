import { useState } from 'react';
import { useSavedResource } from '../hooks/useSavedResource';
import { formatOccurrence, runLabel } from '../utils/cleaningSchedule';

function Run({ summary, timezone }) {
  const [open, setOpen] = useState(false);
  const detail = useSavedResource(open ? '/api/cleaning-schedules/runs/' + summary.run_id : null, 0, 5000);
  const run = detail.data || summary;
  return <details className="cleaning-panel" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{summary.schedule_name} · {summary.occurrence_date} · {runLabel(run)}</summary>
    {open && <><p>Run #{summary.run_id}</p>
      {detail.error && <p role="alert">{detail.error}</p>}
      {run.blocked_reason && <p>{run.blocked_reason}</p>}
      {run.raise_requested_at && <p>Raise requested {formatOccurrence(run.raise_requested_at, timezone)}</p>}
      {run.return_requested_at && <p>Return requested {formatOccurrence(run.return_requested_at, timezone)}</p>}
      {(run.operations || []).map(op => <section key={op.operation_id}><h4>{op.phase === 'return' ? 'Return' : 'Raise'}</h4>
        <p>{op.blocked_message || op.message || op.state}</p>
        <ul>{(op.desks || []).map(d => <li key={d.desk_id}>{d.desk_id} · {d.result.replaceAll('_',' ')} {d.detail}</li>)}</ul></section>)}
    </>}</details>;
}

export default function CleaningRunHistory({ runs, timezone, stale }) {
  return <section><h3>Recent scheduled runs</h3>
    {stale && <p>Run status is stale.</p>}
    {!runs.length && <p>No runs recorded.</p>}
    {runs.map(run => <Run key={run.run_id} summary={run} timezone={run.timezone || timezone} />)}
  </section>;
}
