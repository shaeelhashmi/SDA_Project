import React, { useState } from 'react';
import { api, setToken } from '../api';
import { User } from '../types';

interface Props {
  onAuthSuccess: (user: User) => void;
}

const USERNAME_PATTERN = /^[A-Za-z0-9]{3,32}$/;

export const AuthView: React.FC<Props> = ({ onAuthSuccess }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const cleanedUsername = username.trim();
    if (mode === 'register' && !USERNAME_PATTERN.test(cleanedUsername)) {
      setError('Username must be 3–32 characters and contain only letters and numbers (no spaces or special characters).');
      return;
    }

    setLoading(true);
    try {
      const data =
        mode === 'login'
          ? await api('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username: cleanedUsername, password }),
          })
          : await api('/api/auth/register', {
            method: 'POST',
            body: JSON.stringify({
              full_name: fullName.trim(),
              username: cleanedUsername,
              password,
            }),
          });
      setToken(data.access_token);
      onAuthSuccess(data.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const quickLogin = async (demoUsername: string, demoPass: string) => {
    setError(null);
    setLoading(true);
    try {
      const data = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: demoUsername, password: demoPass }),
      });
      setToken(data.access_token);
      onAuthSuccess(data.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="container" style={{ maxWidth: 460, marginTop: 48 }}>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>UEMS — {mode === 'login' ? 'Sign In' : 'Student Sign Up'}</h2>
        <p className="muted">University Event Management System (Pub/Sub Architecture)</p>
        {error && <div className="alert error">{error}</div>}
        <form onSubmit={submit}>
          {mode === 'register' && (
            <>
              <label>Full Name</label>
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </>
          )}
          <label>Username</label>
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="e.g. alex2026"
            pattern="[A-Za-z0-9]{3,32}"
            title="3 to 32 letters and numbers only (no spaces or special characters)"
            autoComplete="username"
            required
          />
          {mode === 'register' && (
            <div className="muted" style={{ fontSize: '0.78rem', marginTop: -8, marginBottom: 10 }}>
              Letters and numbers only (3–32 characters, no spaces or special characters).
            </div>
          )}
          <label>Password</label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={mode === 'register' ? 6 : undefined}
            required
          />
          <button className="btn" type="submit" disabled={loading} style={{ width: '100%', justifyContent: 'center' }}>
            {loading ? 'Please wait...' : mode === 'login' ? 'Sign In' : 'Create Student Account'}
          </button>
        </form>

        <div style={{ marginTop: 14, textAlign: 'center' }}>
          <button
            className="btn secondary sm"
            type="button"
            onClick={() => {
              setError(null);
              setMode(mode === 'login' ? 'register' : 'login');
            }}
          >
            {mode === 'login' ? 'Need a student account? Register' : 'Already have an account? Sign In'}
          </button>
        </div>

        <hr style={{ margin: '18px 0', border: 'none', borderTop: '1px solid var(--border)' }} />
        <div className="muted" style={{ marginBottom: 8 }}>Quick Demo Accounts:</div>
        <div className="row">
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('student', 'student123')}>
            Student
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('lead', 'lead123')}>
            Society Lead
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('staff', 'staff123')}>
            Check-in Staff
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('admin', 'admin123')}>
            Admin
          </button>
        </div>
      </div>
    </div>
  );
};
