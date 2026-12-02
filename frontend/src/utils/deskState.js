// Order of the summary counts; it matches the priority in deskState.
export const STATES = [
  { key: "fault", label: "Fault", symbol: "⚠" },
  { key: "offline", label: "Offline", symbol: "✕" },
  { key: "unknown", label: "Unknown", symbol: "?" },
  { key: "moving", label: "Moving", symbol: "↕" },
  { key: "standing", label: "Standing", symbol: "▲" },
  { key: "sitting", label: "Sitting", symbol: "▼" },
];

const BY_KEY = Object.fromEntries(STATES.map((state) => [state.key, state]));

export function deskState(desk) {
  if (desk.faults && desk.faults.length > 0) return BY_KEY.fault;
  if (desk.connectivity === "offline") return BY_KEY.offline;
  // An old reading is treated like no reading: the desk may have moved since.
  if (desk.connectivity !== "online" || desk.stale) return BY_KEY.unknown;
  if (desk.posture === "moving") return BY_KEY.moving;
  if (desk.posture === "standing") return BY_KEY.standing;
  return BY_KEY.sitting;
}

export function formatHeight(heightMm) {
  if (heightMm === null || heightMm === undefined) return "—";
  return `${(heightMm / 10).toFixed(1)} cm`;
}

export function formatTime(iso) {
  return iso ? new Date(iso).toLocaleString() : "never";
}
