import { deskState, formatHeight } from "../utils/deskState.js";

export default function DeskTile({ desk, selected, onSelect, style }) {
  const state = deskState(desk);
  // Without a fresh reading the height is the last one received, not the current one.
  const old = state.key === "offline" || state.key === "unknown";

  return (
    <button
      type="button"
      className={`desk-tile state-${state.key}`}
      aria-pressed={selected}
      onClick={() => onSelect(desk.desk_id)}
      style={style}
    >
      <span className="desk-name">{desk.name}</span>
      <span className="desk-height">
        {formatHeight(desk.height_mm)}
        {old && desk.height_mm !== null && <span className="desk-old"> (last known)</span>}
      </span>
      <span className="desk-state">
        <span aria-hidden="true">{state.symbol}</span> {state.label}
      </span>
    </button>
  );
}
