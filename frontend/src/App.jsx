import { useEffect, useState } from 'react';
import { useSavedResource } from './hooks/useSavedResource';
import { AccountForm, SessionHeader } from './components/SessionControls';
import ManagerDashboard from './components/ManagerDashboard';
import Workstation from './components/Workstation';
import './dashboard.css';
import './group-control.css';
import './workspace.css';

export default function App() {
  const [revision, setRevision] = useState(0);
  const [sessionKey, setSessionKey] = useState(0);
  const refresh = () => setRevision(x => x + 1);
  function restartSession() { setSessionKey(x => x + 1); }
  return <Session key={sessionKey} revision={revision} refresh={refresh} restart={restartSession} />;
}

function Session({ revision, refresh, restart }) {
  const session = useSavedResource('/api/me', revision, 3000);
  useEffect(() => {
    window.addEventListener('session-expired', restart);
    return () => window.removeEventListener('session-expired', restart);
  }, [restart]);
  const me = session.data;
  if (session.status === 401) return <main className="signin"><section className="panel">
    <p className="brand">Desk System</p><h1>Sign in</h1><AccountForm login onSuccess={restart} /></section></main>;
  if (!me) return <main className="app"><p role={session.error ? 'alert' : 'status'}>
    {session.error || 'Connecting to the desk system…'}</p>{session.error && <button onClick={refresh}>Try again</button>}</main>;
  return <main className="app"><SessionHeader me={me} onExit={restart} />
    {session.error && <p role="alert" className="notice notice--error">Session details are stale. {session.error}</p>}
    {me.role === 'admin' ? <ManagerDashboard key={me.username} />
      : <Workstation key={me.username} me={me} refresh={refresh} stale={Boolean(session.error)} />}
  </main>;
}
