import { useState } from 'react';
import { useSavedResource } from '../hooks/useSavedResource';
import { useCleaningSchedules } from '../hooks/useCleaningSchedules';
import DeskDashboard from './DeskDashboard';
import { WarningPanel } from './GroupOperations';
import Office from './Office';
import RecoveryPanel from './RecoveryPanel';
import CleaningSchedules from './CleaningSchedules';
import { AccountForm } from './SessionControls';

function Schedules({ desks, unavailable }) {
  const feed = useCleaningSchedules();
  return <CleaningSchedules feed={feed} desks={desks} desksUnavailable={unavailable} />;
}

export default function ManagerDashboard() {
  const [page, setPage] = useState('Desks');
  const [revision, setRevision] = useState(0);
  const fleet = useSavedResource('/api/desks', revision, 1000);
  const desks = fleet.data || [];
  const catalogue = useSavedResource(['Desks','Faults'].includes(page) ? '/api/stored-desks' : null);
  const operationFeed = useSavedResource('/api/group-operations', 0, 1000);
  const operations = { ...operationFeed, operations: operationFeed.data || [] };
  const names = Object.fromEntries(desks.map(d => [d.desk_id, d.name]));
  const unavailable = !fleet.updated || Boolean(fleet.error);
  return <><nav className="workspace-nav" aria-label="Office dashboard">
    {['Desks','Floor plan','Schedules','Faults','Usage','Accounts'].map(item => <button key={item}
      aria-current={page === item ? 'page' : undefined} onClick={() => setPage(item)}>{item}</button>)}</nav>
    <WarningPanel feed={operations} names={names} />
    {fleet.error && <div role="alert" className="notice notice--error"><p>{fleet.error}
      {fleet.updated && ' Last fleet update ' + fleet.updated.toLocaleTimeString() + '.'}</p>
      <button onClick={() => setRevision(x => x + 1)}>Retry connection</button></div>}
    {page === 'Desks' && <><div className="section-head"><h2>Live desks</h2>{fleet.updated && <small>Updated {fleet.updated.toLocaleTimeString()}</small>}</div>
      {!fleet.updated && !fleet.error && <p role="status">Loading desks…</p>}
      <DeskDashboard desks={desks} catalogue={catalogue} lastUpdated={fleet.updated} liveError={fleet.error} feed={operations}/></>}
    {page === 'Schedules' && <Schedules desks={desks.filter(d => d.online !== false)} unavailable={unavailable} />}
    {page === 'Faults' && <RecoveryPanel catalogue={catalogue.data?.desks} desks={desks} lastUpdated={fleet.updated} liveError={fleet.error} />}
    {['Floor plan','Usage'].includes(page) && <Office page={page} desks={desks} stale={unavailable}
      reserved={new Set(operations.operations.filter(op => ['pending_warning','countdown','dispatching','monitoring'].includes(op.state)).flatMap(op => op.desk_ids))}/>}
    {page === 'Accounts' && <section className="panel"><h2>Create account</h2><AccountForm /></section>}
  </>;
}
