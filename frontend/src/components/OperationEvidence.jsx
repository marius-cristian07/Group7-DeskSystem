const words = value => value?.replaceAll('_', ' ') || 'Unknown';
const time = value => value ? new Date(value).toLocaleString() : 'Unknown';

export default function OperationEvidence({ op, deskName = id => id }) {
  return <>
    <p>{op.reason} · Target {op.target_position_mm} mm · {words(op.state)}</p>
    <p>Started {time(op.created_at)} · {op.finished_at ? 'Finished ' + time(op.finished_at) : 'In progress'}</p>
    <p>{op.blocked_message || op.message}</p>
    <ul>{op.desks.map(d => <li key={d.desk_id}>
      <strong>{deskName(d.desk_id)}</strong> · {words(d.result)} · {d.detail}
      {d.last_position_mm != null && <> · {d.last_position_mm} mm</>}
      {d.last_observed_at && <> · Observed {time(d.last_observed_at)}</>}
      {d.fault_codes?.length > 0 && <> · {d.fault_codes.map(words).join(', ')}</>}
    </li>)}</ul>
  </>;
}
