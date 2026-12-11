import React, { useEffect, useState } from 'react';
import { api, getToken, setToken } from './api';
import { NotificationItem, User } from './types';
import { AuthView } from './components/AuthView';
import { EventsView } from './components/EventsView';
import { StudentHubView } from './components/StudentHubView';
import { OrganizerView } from './components/OrganizerView';
import { CheckInView } from './components/CheckInView';
import { AdminView } from './components/AdminView';

type Tab = 'discover' | 'student' | 'organizer' | 'checkin' | 'admin' | 'notifications';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<Tab>('discover');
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
    es.addEventListener('notification', () => loadNotifs());
    return () => es.close();
  }, [user]);

  const logout = () => {
    setToken(null);
    setUser(null);
    setTab('discover');
  };

  const markRead = async (id: number) => {
    await api(`/api/notifications/${id}/read`, { method: 'POST' });
    await loadNotifs();
  };

  if (loading) return <div className="container">Loading UEMS...</div>;
  if (!user) return <AuthView onAuthSuccess={(u) => { setUser(u); loadNotifs(); }} />;

  const isOrganizer = user.platform_role === 'Admin' || user.memberships.length > 0;
  const isAdmin = user.platform_role === 'Admin';
  const unreadCount = notifs.filter((n) => !n.read_at).length;

  return (
    <div>
      <header className="topbar">
        <div className="topbar-brand">UEMS · University Events</div>
        <nav className="nav-tabs">
          <button className={`nav-btn ${tab === 'discover' ? 'active' : ''}`} onClick={() => setTab('discover')}>
            Discover
          </button>
          <button className={`nav-btn ${tab === 'student' ? 'active' : ''}`} onClick={() => setTab('student')}>
            My Tickets & Passport
          </button>
          {isOrganizer && (
            <button className={`nav-btn ${tab === 'organizer' ? 'active' : ''}`} onClick={() => setTab('organizer')}>
              Organizer
            </button>
          )}
          <button className={`nav-btn ${tab === 'checkin' ? 'active' : ''}`} onClick={() => setTab('checkin')}>
            Check-in Staff
          </button>
          {isAdmin && (
            <button className={`nav-btn ${tab === 'admin' ? 'active' : ''}`} onClick={() => setTab('admin')}>
              Admin
            </button>
          )}
          <button className={`nav-btn ${tab === 'notifications' ? 'active' : ''}`} onClick={() => setTab('notifications')}>
            Inbox {unreadCount > 0 ? `(${unreadCount})` : ''}
          </button>
        </nav>
        <div className="row">
          <span style={{ fontSize: '0.85rem', color: '#cbd5e1' }}>
            {user.full_name} ({user.platform_role})
          </span>
          <button className="btn secondary sm" onClick={logout}>Logout</button>
        </div>
      </header>

      <main className="container">
        {tab === 'discover' && <EventsView onRegistered={loadNotifs} />}
        {tab === 'student' && <StudentHubView />}
        {tab === 'organizer' && <OrganizerView user={user} liveTick={liveTick} />}
        {tab === 'checkin' && <CheckInView />}
        {tab === 'admin' && <AdminView />}
        {tab === 'notifications' && (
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
        )}
      </main>
    </div>
  );
}

export default App;
