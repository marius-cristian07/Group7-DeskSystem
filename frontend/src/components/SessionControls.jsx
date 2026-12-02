import { useState } from 'react';
import { sendJson } from '../api/desks';
import { useAction } from '../hooks/useAction';

export function Feedback({ action }) {
  if (action.error) return <p className="notice notice--error" role="alert">{action.error}</p>;
  return action.message ? <p className="notice" role="status">{action.message}</p> : null;
}

export function AccountForm({ login = false, onSuccess }) {
  const action = useAction();
  function submit(e) {
    e.preventDefault();
    const form = e.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    action.perform(async () => {
      await sendJson(login ? '/api/login' : '/api/accounts', 'POST', values);
      if (login) { onSuccess(); return; }
      form.reset();
      return 'Account created for ' + values.username + '.';
    });
  }
  return <form className="control-form" onSubmit={submit}>
    <label>Username<input name="username" maxLength={64} required autoComplete={login ? 'username' : 'off'} /></label>
    <label>Password<input type="password" name="password" minLength={login ? undefined : 8} maxLength={128} required
      autoComplete={login ? 'current-password' : 'new-password'} /></label>
    {!login && <label>Role<select name="role"><option value="user">User</option><option value="admin">Admin</option></select></label>}
    <button className="primary" disabled={action.busy}>{login ? 'Sign in' : 'Create account'}</button>
    <Feedback action={action} />
  </form>;
}

export function PicoStatus({ pico }) {
  const assignment = pico?.assignment;
  return <span className="pico-status"><i aria-hidden="true" className={pico?.connected ? 'online' : ''} />
    Pico {pico?.connected ? 'connected' : 'offline'}{typeof assignment === 'string' && assignment ? ' · ' + assignment : ''}</span>;
}

export function SessionHeader({ me, onExit }) {
  const action = useAction();
  return <><header className="session-header"><div>
    <p className="brand">Desk System</p>
    <h1>{me.role === 'admin' ? 'Office dashboard' : 'My workstation'}</h1>
    </div><div className="session-controls"><PicoStatus pico={me.pico} /><span>{me.username} · {me.role === 'admin' ? 'Admin' : 'User'}</span>
      <button disabled={action.busy} onClick={() => action.perform(async () => {
        await sendJson('/api/logout', 'POST'); onExit();
      })}>Sign out</button></div></header><Feedback action={action} /></>;
}
