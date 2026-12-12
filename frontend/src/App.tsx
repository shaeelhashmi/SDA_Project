import React, { Suspense, lazy, useEffect, useState } from 'react';
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { api, getToken, setToken } from './api';
import { NotificationItem, User } from './types';

const AuthView = lazy(() => import('./components/AuthView').then((m) => ({ default: m.AuthView })));
const EventsView = lazy(() => import('./components/EventsView').then((m) => ({ default: m.EventsView })));
const StudentHubView = lazy(() => import('./components/StudentHubView').then((m) => ({ default: m.StudentHubView })));
const OrganizerView = lazy(() => import('./components/OrganizerView').then((m) => ({ default: m.OrganizerView })));
const CheckInView = lazy(() => import('./components/CheckInView').then((m) => ({ default: m.CheckInView })));
const AdminView = lazy(() => import('./components/AdminView').then((m) => ({ default: m.AdminView })));

export function App() {
  const navigate = useNavigate();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [notifs, setNotifs] = useState<NotificationItem[]>([]);
  const [liveTick, setLiveTick] = useState(0);

  const loadNotifs = async () => {
    try {
      const list = await api<NotificationItem[]>('/api/notifications');
      setNotifs(list);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setLoading(false);
      return;
    }
    api<User>('/api/auth/me')
      .then((u) => {
        setUser(u);
        loadNotifs();
      })
      .catch(() => setToken(null))
      .finally(() => setLoading(false));
  }, []);

  // Connect to SSE stream for real-time updates (NFR-12)
  useEffect(() => {
    if (!user) return;
    const es = new EventSource('/api/notifications/stream');
    es.addEventListener('metrics_updated', () => setLiveTick((t) => t + 1));
    es.addEventListener('data_changed', (ev: MessageEvent) => {
      setLiveTick((t) => t + 1);
      try {
        const parsed = JSON.parse(ev.data || '{}');
        if (parsed.event_type === 'MemberChanged') {
          api<User>('/api/auth/me').then(setUser).catch(() => {});
        }
      } catch {
        // ignore
      }
    });
    es.addEventListener('notification', () => {
      loadNotifs();
      setLiveTick((t) => t + 1);
    });
    return () => es.close();
  }, [user]);

  const logout = () => {
    setToken(null);
    setUser(null);
    navigate('/login', { replace: true });
  };

  const markRead = async (id: number) => {
    await api(`/api/notifications/${id}/read`, { method: 'POST' });
    await loadNotifs();
  };

  if (loading) return <div className="container">Loading UEMS...</div>;

  if (!user) {
    return (
      <Suspense fallback={<div className="container">Loading...</div>}>
        <Routes>
          <Route path="/login" element={<AuthView mode="login" onAuthSuccess={(u) => { setUser(u); loadNotifs(); }} />} />
          <Route path="/register" element={<AuthView mode="register" onAuthSuccess={(u) => { setUser(u); loadNotifs(); }} />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </Suspense>
    );
  }

  const isAdmin = user.platform_role === 'Admin';
  const isOrganizer = !isAdmin && user.memberships.length > 0;
  const unreadCount = notifs.filter((n) => !n.read_at).length;

  return (
    <div>
      <header className="topbar">
        <Link to="/discover" className="topbar-brand">UEMS · University Events</Link>
        <nav className="nav-tabs">
          <NavLink to="/discover" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
            Discover
          </NavLink>
          <NavLink to="/tickets" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
            My Tickets & Passport
          </NavLink>
          {isOrganizer && (
            <NavLink to="/organizer" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
              Organizer
            </NavLink>
          )}
          <NavLink to="/checkin" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
            Check-in Staff
          </NavLink>
          {isAdmin && (
            <NavLink to="/admin" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
              Admin
            </NavLink>
          )}
          <NavLink to="/inbox" className={({ isActive }) => `nav-btn ${isActive ? 'active' : ''}`}>
            Inbox {unreadCount > 0 ? `(${unreadCount})` : ''}
          </NavLink>
        </nav>
        <div className="row">
          <span style={{ fontSize: '0.85rem', color: '#cbd5e1' }}>
            {user.full_name} ({user.platform_role})
          </span>
          <button className="btn secondary sm" onClick={logout}>Logout</button>
        </div>
      </header>

      <main className="container">
        <Suspense fallback={<div className="card">Loading page...</div>}>
          <Routes>
            <Route path="/discover" element={<EventsView onRegistered={loadNotifs} liveTick={liveTick} />} />
            <Route path="/tickets" element={<StudentHubView liveTick={liveTick} />} />
            <Route
              path="/organizer"
              element={isOrganizer ? <OrganizerView user={user} liveTick={liveTick} /> : <Navigate to="/discover" replace />}
            />
            <Route path="/checkin" element={<CheckInView liveTick={liveTick} />} />
            <Route
              path="/admin"
              element={isAdmin ? <AdminView liveTick={liveTick} /> : <Navigate to="/discover" replace />}
            />
          <Route
            path="/inbox"
            element={
              <div>
                <h2>In-App Notifications</h2>
                <div className="card">
                  {notifs.length === 0 && <p className="muted">No notifications yet.</p>}
                  {notifs.map((n) => (
                    <div key={n.id} style={{ borderBottom: '1px solid var(--border)', padding: '10px 0' }}>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <div>
                          <strong>{n.title}</strong> {!n.read_at && <span className="badge blue">New</span>}
                          <div className="muted">{n.message}</div>
                          <div className="muted" style={{ fontSize: '0.75rem' }}>{new Date(n.created_at).toLocaleString()}</div>
                        </div>
                        {!n.read_at && (
                          <button className="btn secondary sm" onClick={() => markRead(n.id)}>Mark Read</button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            }
          />
          <Route path="/" element={<Navigate to="/discover" replace />} />
            <Route path="*" element={<Navigate to="/discover" replace />} />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}

export default App;
