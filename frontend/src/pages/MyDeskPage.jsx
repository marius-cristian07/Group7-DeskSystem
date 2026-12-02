import { useEffect, useState } from "react";
import { me } from "../api/auth.js";
import { listDesks } from "../api/desks.js";
import { moveDesk } from "../api/movements.js";
import ClaimButton from "../components/ClaimButton.jsx";
import DeskDetails from "../components/DeskDetails.jsx";
import HeightControls from "../components/HeightControls.jsx";
import MovementStatus, { FINAL_STATES } from "../components/MovementStatus.jsx";
import PreferencesForm from "../components/PreferencesForm.jsx";
import usePolling from "../hooks/usePolling.js";
import { deskState, formatHeight } from "../utils/deskState.js";

const POLL_MS = 2000;

export default function MyDeskPage({ user }) {
  const desksPoll = usePolling(listDesks, POLL_MS);
  const [profile, setProfile] = useState(user);
  const [profileLoaded, setProfileLoaded] = useState(false);
  // The batch this page follows, tied to the desk it belongs to.
  const [current, setCurrent] = useState(null);
  const [batchActive, setBatchActive] = useState(false);

  useEffect(() => {
    // The signed-in user in the context is from login time; saved heights may have changed since.
    let cancelled = false;
    me()
      .then((fresh) => {
        if (!cancelled) {
          setProfile(fresh);
          setProfileLoaded(true);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const desks = desksPoll.data ?? [];
  const myDesk = desks.find((desk) => desk.claim.is_me) ?? null;

  if (!desksPoll.data) {
    return <p className="page-message">{desksPoll.error ? desksPoll.error.message : "Loading desks…"}</p>;
  }

  if (!myDesk) {
    return (
      <main className="dashboard">
        <section className="panel">
          <h2>Claim a desk</h2>
          <p>You have no desk yet. Claim one to move it and see its history.</p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Desk</th>
                  <th>Zone</th>
                  <th>State</th>
                  <th>Height</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {desks.map((desk) => (
                  <tr key={desk.desk_id}>
                    <td>{desk.name}</td>
                    <td>{desk.zone}</td>
                    <td>{deskState(desk).label}</td>
                    <td>{formatHeight(desk.height_mm)}</td>
                    <td>
                      <ClaimButton desk={desk} onChanged={desksPoll.reload} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    );
  }

  const followed = current && current.deskId === myDesk.desk_id ? current.batchId : null;
  const shownBatchId = followed ?? myDesk.active_batch_id;
  const busy = (followed !== null && batchActive) || myDesk.active_batch_id !== null;

  async function move(target) {
    const batch = await moveDesk(myDesk.desk_id, target);
    setCurrent({ deskId: myDesk.desk_id, batchId: batch.batch_id });
    setBatchActive(true);
    desksPoll.reload();
  }

  function onBatchUpdate(batch) {
    // Pin the batch, so its final result stays on screen after the desk is free again.
    setCurrent({ deskId: myDesk.desk_id, batchId: batch.batch_id });
    setBatchActive(!FINAL_STATES.includes(batch.state));
  }

  return (
    <main className="dashboard">
      <div className="dashboard-body">
        <DeskDetails desk={myDesk}>
          {/* Releasing mid-movement would leave the desk travelling for nobody. */}
          <ClaimButton desk={myDesk} onChanged={desksPoll.reload} disabled={busy} />
        </DeskDetails>
        <div className="dashboard-side">
          <HeightControls
            desk={myDesk}
            sitHeightMm={profile.sit_height_mm}
            standHeightMm={profile.stand_height_mm}
            busy={busy}
            onMove={move}
          />
          {shownBatchId !== null && <MovementStatus batchId={shownBatchId} onUpdate={onBatchUpdate} />}
          <PreferencesForm
            key={profileLoaded ? "loaded" : "initial"}
            sitHeightMm={profile.sit_height_mm}
            standHeightMm={profile.stand_height_mm}
            onSaved={setProfile}
          />
        </div>
      </div>
    </main>
  );
}
