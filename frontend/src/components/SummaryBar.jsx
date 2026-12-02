import { STATES, deskState } from "../utils/deskState.js";

export default function SummaryBar({ desks, updatedAt, error }) {
  const counts = Object.fromEntries(STATES.map((state) => [state.key, 0]));
  for (const desk of desks) counts[deskState(desk).key] += 1;

  return (
    <section className="summary-bar" aria-label="Summary">
      {error && (
        <p className="connection-lost" role="alert">
          Connection lost, data may be old.
        </p>
      )}
      <ul className="summary-counts">
        {STATES.map((state) => (
          <li key={state.key} className={`state-${state.key}`}>
            <span aria-hidden="true">{state.symbol}</span> {state.label}: {counts[state.key]}
          </li>
        ))}
      </ul>
      <p className="summary-updated">
        Last update: {updatedAt ? updatedAt.toLocaleTimeString() : "not yet"}
      </p>
    </section>
  );
}
