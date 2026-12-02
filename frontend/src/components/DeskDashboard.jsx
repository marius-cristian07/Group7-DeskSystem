import { useState, useEffect } from 'react';
import { summarize, hasError } from '../utils/deskStatus';
import GroupHeightControl from './GroupHeightControl';
import { OperationProgress } from './GroupOperations';
import DeskCard from './DeskCard';
import StoredDesks from './StoredDesks';

export default function DeskDashboard({ catalogue, desks, lastUpdated, liveError, feed, reserved, onSelectDesk }) {
  const [groupIds, setGroupIds] = useState([]);
  const [locked, setLocked] = useState(false);
  const [names, setNames] = useState({});
  const ready = Boolean(lastUpdated && !liveError && feed.updated && !feed.error);
  const available = desks.filter(desk => !availabilityLabel(desk, ready, reserved)).map(desk => desk.desk_id);
  const offline = Object.keys(names).filter(id => !desks.some(desk => desk.desk_id === id));
  const counts = summarize(desks);
  useEffect(() => {
    if (desks.length) setNames(previous => ({
      ...previous, ...Object.fromEntries(desks.map(desk => [desk.desk_id, desk.name])),
    }));
  }, [desks]);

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
          <DeskCard key={desk.desk_id} desk={desk} onSelect={onSelectDesk}
            selected={groupIds.includes(desk.desk_id)} onToggle={() => toggle(desk.desk_id)}
            locked={locked} unavailable={availabilityLabel(desk, ready, reserved)} />
        ))}
      </ul>
      {offline.length > 0 && <p>{lastUpdated ? 'Offline' : 'Availability unconfirmed'}: {offline.map(id => `${names[id]} (${id})`).join(', ')}</p>}
      <StoredDesks catalogue={catalogue} desks={desks} lastUpdated={lastUpdated} liveError={liveError} onSelect={onSelectDesk} disabled={false} />
      <OperationProgress operations={feed.operations} names={names} />
    </section>
  );
}

function availabilityLabel(desk, ready, reserved) {
  if (!ready) return 'Availability unconfirmed';
  if (desk.online === false) return 'Unavailable · ' + desk.status;
  if (hasError(desk)) return 'Unavailable · desk error';
  if (reserved.has(desk.desk_id)) return 'Unavailable · group in progress';
  if (desk.movement_reserved || desk.speed_mms) return 'Unavailable · desk movement in progress';
  return '';
}
