import { deskState, formatHeight, formatTime } from "../utils/deskState.js";

export default function DeskDetails({ desk, children }) {
  if (!desk) {
    return (
      <section className="panel desk-details">
        <p>Select a desk to see its details.</p>
      </section>
    );
  }

  const state = deskState(desk);
  const position = desk.pos_x === null ? "not placed" : `${desk.pos_x}, ${desk.pos_y}`;
  let claimedBy = "Free";
  if (desk.claim.is_me) claimedBy = "You";
  else if (desk.claim.claimed) claimedBy = desk.claim.user_name ?? "Someone else";

  return (
    <section className="panel desk-details">
      <h2>{desk.name}</h2>
      <dl>
        <dt>State</dt>
        <dd>
          <span aria-hidden="true">{state.symbol}</span> {state.label}
        </dd>
        <dt>Claimed by</dt>
        <dd>{claimedBy}</dd>
        <dt>Desk id</dt>
        <dd>{desk.desk_id}</dd>
        <dt>Zone</dt>
        <dd>{desk.zone}</dd>
        <dt>Position</dt>
        <dd>{position}</dd>
        <dt>Height</dt>
        <dd>{formatHeight(desk.height_mm)}</dd>
        <dt>Speed</dt>
        <dd>{desk.speed_mms === null ? "—" : `${desk.speed_mms} mm/s`}</dd>
        <dt>Posture</dt>
        <dd>{desk.posture}</dd>
        <dt>Connectivity</dt>
        <dd>
          {desk.connectivity}
          {desk.stale ? " (reading is old)" : ""}
        </dd>
        <dt>Range</dt>
        <dd>
          {formatHeight(desk.min_height_mm)} to {formatHeight(desk.max_height_mm)}
        </dd>
        <dt>Last seen</dt>
        <dd>{formatTime(desk.last_seen_at)}</dd>
        <dt>Faults</dt>
        <dd>{desk.faults.length > 0 ? desk.faults.join(", ") : "None"}</dd>
      </dl>
      {children}
    </section>
  );
}
