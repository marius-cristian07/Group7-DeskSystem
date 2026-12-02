import { useCallback } from "react";
import { deskHistory } from "../api/desks.js";
import usePolling from "../hooks/usePolling.js";
import { formatHeight, formatTime } from "../utils/deskState.js";

export default function HistoryTable({ deskId }) {
  const loader = useCallback(() => deskHistory(deskId, 24, 50), [deskId]);
  const { data, error } = usePolling(loader, 2000);

  return (
    <div className="history">
      <h3>History, last 24 h (newest 50)</h3>
      {error && <p className="form-error">History could not be loaded: {error.message}</p>}
      {data && data.length === 0 && <p>No readings in the last 24 h.</p>}
      {data && data.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Height</th>
                <th>Speed</th>
                <th>Posture</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.map((reading) => (
                <tr key={reading.recorded_at}>
                  <td>{formatTime(reading.recorded_at)}</td>
                  <td>{formatHeight(reading.height_mm)}</td>
                  <td>{reading.speed_mms} mm/s</td>
                  <td>{reading.posture}</td>
                  <td>{reading.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
