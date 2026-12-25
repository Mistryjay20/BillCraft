import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { configurationReady, supabase } from './supabase.js';
import { fetchTenantRecords } from './api.js';
import './style.css';

function App() {
  const [session, setSession] = useState(null);
  const [mode, setMode] = useState('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [organizationId, setOrganizationId] = useState('');
  const [records, setRecords] = useState(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [sessionLoading, setSessionLoading] = useState(true);

  useEffect(() => {
    if (!supabase) {
      setSessionLoading(false);
      return undefined;
    }
    let active = true;
    let authEventSeen = false;
    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      authEventSeen = true;
      setSession(nextSession);
      setSessionLoading(false);
      setRecords(null);
    });
    supabase.auth.getSession().then(({ data, error }) => {
      if (active && !authEventSeen) setSession(data.session);
      if (active) {
        setSessionLoading(false);
        if (error) setMessage('Unable to restore the saved test session. Please sign in again.');
      }
    }).catch(() => {
      if (active) {
        setSessionLoading(false);
        setMessage('Unable to restore the saved test session. Please sign in again.');
      }
    });
    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, []);

  async function submitAuth(event) {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    try {
      const result = mode === 'signin'
        ? await supabase.auth.signInWithPassword({ email, password })
        : await supabase.auth.signUp({ email, password });
      if (result.error) throw result.error;
      setMessage(mode === 'signup' && !result.data.session
        ? 'Check the test mailbox to confirm this account.'
        : 'Authentication succeeded.');
    } catch {
      setMessage('Authentication failed. Check the test account and project configuration.');
    } finally {
      setBusy(false);
    }
  }

  async function loadRecords(event) {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    try {
      setRecords(await fetchTenantRecords(organizationId.trim()));
      setMessage('Read completed. An empty list can mean the caller has no membership.');
    } catch (error) {
      setRecords(null);
      setMessage(error.message || 'Tenant read failed.');
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setMessage('');
    try {
      const { error } = await supabase.auth.signOut();
      if (error) throw error;
      setRecords(null);
      setMessage('Signed out.');
    } catch {
      setMessage('Sign out failed. Please retry.');
    } finally {
      setBusy(false);
    }
  }

  if (!configurationReady) {
    return <main className="panel"><h1>Prototype configuration needed</h1><p>Set the Vite variables from the disposable-project placeholder example. Do not use BillCraft production values.</p></main>;
  }
  if (sessionLoading) {
    return <main className="panel" aria-busy="true"><h1>Restoring session…</h1><p role="status">Checking the local Supabase Auth session.</p></main>;
  }

  return (
    <main className="panel">
      <p className="eyebrow">ISOLATED SECURITY PROTOTYPE</p>
      <h1>Supabase Auth + RLS</h1>
      {!session ? (
        <form onSubmit={submitAuth}>
          <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label>Password<input type="password" autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <div className="actions">
            <button disabled={busy}>{mode === 'signin' ? 'Sign in' : 'Create test account'}</button>
            <button type="button" className="secondary" onClick={() => setMode(mode === 'signin' ? 'signup' : 'signin')}>{mode === 'signin' ? 'Sign up' : 'Back to sign in'}</button>
          </div>
        </form>
      ) : (
        <>
          <p>Signed in as <strong>{session.user.email}</strong></p>
          <form onSubmit={loadRecords}>
            <label>Organization UUID<input value={organizationId} onChange={(e) => setOrganizationId(e.target.value)} placeholder="Disposable test organization ID" required /></label>
            <button disabled={busy}>Read tenant records</button>
          </form>
          <button className="secondary signout" disabled={busy} onClick={signOut}>Sign out</button>
          {records && <pre>{JSON.stringify(records, null, 2)}</pre>}
        </>
      )}
      {message && <p role="status" className="message">{message}</p>}
    </main>
  );
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
