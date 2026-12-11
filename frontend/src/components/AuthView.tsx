import React, { useState } from 'react';
import { api, setToken } from '../api';
import { User } from '../types';

interface Props {
  onAuthSuccess: (user: User) => void;
}

export const AuthView: React.FC<Props> = ({ onAuthSuccess }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [universityId, setUniversityId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const data =
        mode === 'login'
          ? await api('/api/auth/login', {
              method: 'POST',
              body: JSON.stringify({ email, password }),
            })
          : await api('/api/auth/register', {
              method: 'POST',
              body: JSON.stringify({
                email,
                full_name: fullName,
                university_id: universityId,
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

  const quickLogin = async (demoEmail: string, demoPass: string) => {
    setError(null);
    setLoading(true);
    try {
      const data = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: demoEmail, password: demoPass }),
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
              <label>University ID</label>
              <input
                value={universityId}
                onChange={(e) => setUniversityId(e.target.value)}
                placeholder="e.g. CS-2024-105"
                required
              />
            </>
          )}
          <label>University Email</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@university.edu"
            required
          />
          <label>Password</label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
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
            onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
          >
            {mode === 'login' ? 'Need a student account? Register' : 'Already have an account? Sign In'}
          </button>
        </div>

        <hr style={{ margin: '18px 0', border: 'none', borderTop: '1px solid var(--border)' }} />
        <div className="muted" style={{ marginBottom: 8 }}>Quick Demo Accounts:</div>
        <div className="row">
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('student@university.edu', 'student123')}>
            Student
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('lead@university.edu', 'lead123')}>
            Society Lead
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('staff@university.edu', 'staff123')}>
            Check-in Staff
          </button>
          <button className="btn secondary sm" type="button" onClick={() => quickLogin('admin@university.edu', 'admin123')}>
            Admin
          </button>
        </div>
      </div>
    </div>
  );
};
