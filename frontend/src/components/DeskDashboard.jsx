import { useState, useEffect } from 'react';
import { summarize, hasError } from '../utils/deskStatus';
import GroupHeightControl from './GroupHeightControl';
import { OperationProgress, isWarning, isMovingGroup } from './GroupOperations';
import DeskCard from './DeskCard';
import StoredDesks from './StoredDesks';
import DeskDetails from './DeskDetails';

export default function DeskDashboard({ catalogue, desks, lastUpdated, liveError, feed }) {
  // Remember the ID, not the desk object: the object is replaced at every refresh.
  const [selectedId, setSelectedId] = useState(null);
  const [groupIds, setGroupIds] = useState([]);
  const [locked, setLocked] = useState(false);
  const [names, setNames] = useState({});
  const selectedWarned = feed.operations.some(op => isWarning(op) && op.desk_ids.includes(selectedId));
  const reserved = new Set(feed.operations.filter(op => isWarning(op) || isMovingGroup(op)).flatMap(op => op.desk_ids));
  const ready = Boolean(lastUpdated && !liveError && feed.updated && !feed.error);
  const available = desks.filter(desk => !hasError(desk) && !reserved.has(desk.desk_id)).map(desk => desk.desk_id);
  const offline = Object.keys(names).filter(id => !desks.some(desk => desk.desk_id === id));
  const counts = summarize(desks);
  useEffect(() => {
    if (desks.length) setNames(previous => ({
      ...previous, ...Object.fromEntries(desks.map(desk => [desk.desk_id, desk.name])),
    }));
  }, [desks]);
  useEffect(() => {
    if (selectedWarned) setSelectedId(null);
  }, [selectedWarned]);

  function toggle(id) {
    setGroupIds(ids => ids.includes(id) ? ids.filter(other => other !== id) : [...ids, id]);
  }

  return (
    <section className="dashboard" aria-labelledby="desk-grid-title">
      <GroupHeightControl selected={groupIds} names={names} available={available} ready={ready}
        onSelect={setGroupIds} locked={locked} onLock={setLocked} />
      <h2 id="desk-grid-title">Desk list</h2>

      <ul className="summary" aria-label="Summary">
        <li>{counts.total} desk{counts.total === 1 ? '' : 's'}</li>
        <li className="summary__moving">{counts.moving} moving</li>
        <li className="summary__error">{counts.error} with an error</li>
        <li>{counts.offline} unavailable</li>
      </ul>

      <ul className="desk-grid" aria-label="Desks">
        {/* The ID lets React match cards across refreshes. */}
        {desks.map((desk) => (
          <DeskCard key={desk.desk_id} desk={desk} onSelect={setSelectedId} detailsDisabled={reserved.has(desk.desk_id)}
            selected={groupIds.includes(desk.desk_id)} onToggle={() => toggle(desk.desk_id)}
            locked={locked} unavailable={availabilityLabel(desk, ready, reserved)} />
        ))}
      </ul>
      {offline.length > 0 && <p>{lastUpdated ? 'Offline' : 'Availability unconfirmed'}: {offline.map(id => `${names[id]} (${id})`).join(', ')}</p>}
      <StoredDesks catalogue={catalogue} desks={desks} lastUpdated={lastUpdated} liveError={liveError} onSelect={setSelectedId} disabled={false} />
      <OperationProgress operations={feed.operations} names={names} />

      {selectedId !== null && !selectedWarned && (
        <DeskDetails
          deskId={selectedId}
          desk={liveError ? undefined : desks.find((desk) => desk.desk_id === selectedId && desk.online !== false)}
          lastUpdated={lastUpdated}
          onClose={() => setSelectedId(null)}
        />
      )}
    </section>
  );
}

function availabilityLabel(desk, ready, reserved) {
  if (!ready) return 'Availability unconfirmed';
  if (desk.online === false) return 'Unavailable · ' + desk.status;
  if (hasError(desk)) return 'Unavailable · desk error';
  if (reserved.has(desk.desk_id)) return 'Unavailable · group in progress';
  return '';
}
