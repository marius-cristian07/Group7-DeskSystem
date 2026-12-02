import { useState } from "react";
import { listDesks, listErrors } from "../api/desks.js";
import DeskDetails from "../components/DeskDetails.jsx";
import ErrorList from "../components/ErrorList.jsx";
import FloorPlan from "../components/FloorPlan.jsx";
import HistoryTable from "../components/HistoryTable.jsx";
import SummaryBar from "../components/SummaryBar.jsx";
import usePolling from "../hooks/usePolling.js";

const POLL_MS = 2000;

function noErrors() {
  return Promise.resolve([]);
}

export default function DashboardPage({ user }) {
  const isManager = user.role === "manager";
  const desksPoll = usePolling(listDesks, POLL_MS);
  // Users only see errors of their own desk, which needs a claim; claims come later.
  const errorsPoll = usePolling(isManager ? listErrors : noErrors, POLL_MS);
  const [selectedId, setSelectedId] = useState(null);

  const desks = desksPoll.data ?? [];
  const selected = desks.find((desk) => desk.desk_id === selectedId) ?? null;
  const deskNames = Object.fromEntries(desks.map((desk) => [desk.desk_id, desk.name]));

  return (
    <main className="dashboard">
      <SummaryBar desks={desks} updatedAt={desksPoll.updatedAt} error={desksPoll.error} />
      {!desksPoll.data && !desksPoll.error && <p className="page-message">Loading desks…</p>}
      <div className="dashboard-body">
        <FloorPlan desks={desks} selectedId={selectedId} onSelect={setSelectedId} />
        <div className="dashboard-side">
          <DeskDetails desk={selected}>
            {selected && isManager && <HistoryTable key={selected.desk_id} deskId={selected.desk_id} />}
          </DeskDetails>
          {isManager && (
            <ErrorList errors={errorsPoll.data ?? []} deskNames={deskNames} onChanged={errorsPoll.reload} />
          )}
        </div>
      </div>
    </main>
  );
}
