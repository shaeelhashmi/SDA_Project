import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { EventItem, RegistrationItem } from '../types';

interface Props {
  onRegistered: () => void;
  liveTick?: number;
}

export const EventsView: React.FC<Props> = ({ onRegistered, liveTick = 0 }) => {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [orgs, setOrgs] = useState<{ id: number; name: string }[]>([]);
  const [cats, setCats] = useState<{ id: number; name: string }[]>([]);
  const [subs, setSubs] = useState<{ id: number; organization_id: number | null; category_id: number | null }[]>([]);
  const [myRegs, setMyRegs] = useState<Record<number, string>>({});
  const [search, setSearch] = useState('');
  const [catFilter, setCatFilter] = useState('');
  const [orgFilter, setOrgFilter] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (catFilter) params.set('category_id', catFilter);
    if (orgFilter) params.set('organization_id', orgFilter);
    const [evs, o, c, s, regs] = await Promise.all([
      api<EventItem[]>(`/api/events?${params.toString()}`),
      api('/api/organizations'),
      api('/api/organizations/categories'),
      api('/api/notifications/subscriptions'),
      api<RegistrationItem[]>('/api/registrations/me'),
    ]);
    setEvents(evs);
    setOrgs(o);
    setCats(c);
    setSubs(s);
    const activeMap: Record<number, string> = {};
    for (const r of regs) {
      if (['Confirmed', 'Waitlisted', 'Offered', 'Attended'].includes(r.status)) {
        activeMap[r.event_id] = r.status;
      }
    }
    setMyRegs(activeMap);
  };

  useEffect(() => {
    load().catch((e) => setErr(e.message));
  }, [search, catFilter, orgFilter, liveTick]);

  const register = async (eventId: number) => {
    setErr(null);
    setMsg(null);
    try {
      const res = await api(`/api/registrations/events/${eventId}`, { method: 'POST' });
      setMsg(`Registration status: ${res.status}`);
      await load();
      onRegistered();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const toggleFollowOrg = async (orgId: number) => {
    const existing = subs.find((s) => s.organization_id === orgId);
    if (existing) {
      await api(`/api/notifications/subscriptions/${existing.id}`, { method: 'DELETE' });
    } else {
      await api('/api/notifications/subscriptions', {
        method: 'POST',
        body: JSON.stringify({ organization_id: orgId }),
      });
    }
    await load();
  };

  return (
    <div>
      <h2>Discover University Events</h2>
      {msg && <div className="alert success">{msg}</div>}
      {err && <div className="alert error">{err}</div>}

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row">
          <div style={{ flex: 2, minWidth: 200 }}>
            <input
              placeholder="Search events..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ margin: 0 }}
            />
          </div>
          <div style={{ flex: 1, minWidth: 160 }}>
            <select value={catFilter} onChange={(e) => setCatFilter(e.target.value)} style={{ margin: 0 }}>
              <option value="">All Categories</option>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <div style={{ flex: 1, minWidth: 160 }}>
            <select value={orgFilter} onChange={(e) => setOrgFilter(e.target.value)} style={{ margin: 0 }}>
              <option value="">All Societies</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>{o.name}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <span className="muted">Follow societies for instant alerts:</span>
          {orgs.map((o) => {
            const followed = subs.some((s) => s.organization_id === o.id);
            return (
              <button
                key={o.id}
                className={`btn sm ${followed ? 'success' : 'secondary'}`}
                onClick={() => toggleFollowOrg(o.id)}
              >
                {followed ? `Following ${o.name}` : `+ Follow ${o.name}`}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid">
        {events.map((ev) => {
          const regStatus = myRegs[ev.id];
          const acceptedCohosts = (ev.cohosts || [])
            .filter((c) => c.status === 'Accepted' && c.organization_name)
            .map((c) => c.organization_name);
          return (
            <div key={ev.id} className="card">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <span className="badge blue">{ev.category_name}</span>
                <span className={`badge ${ev.seats_available > 0 ? 'green' : 'amber'}`}>
                  {ev.seats_available > 0 ? `${ev.seats_available} seats left` : `Full (${ev.waitlist_count} waitlisted)`}
                </span>
              </div>
              <h3 style={{ margin: '10px 0 6px' }}>{ev.title}</h3>
              <div className="muted" style={{ marginBottom: 8 }}>
                By <strong>{ev.host_organization_name}</strong>
                {acceptedCohosts.length > 0 && (
                  <> · Co-hosted by <strong>{acceptedCohosts.join(', ')}</strong></>
                )}{' '}
                · {ev.venue_name}
              </div>
              <p style={{ fontSize: '0.9rem', margin: '0 0 10px' }}>{ev.description}</p>
              <div className="muted" style={{ marginBottom: 12 }}>
                Starts: {new Date(ev.start_time).toLocaleString()}
              </div>
              {regStatus === 'Confirmed' || regStatus === 'Attended' ? (
                <button className="btn secondary" disabled>Already Registered</button>
              ) : regStatus === 'Waitlisted' ? (
                <button className="btn secondary" disabled>On Waiting List</button>
              ) : regStatus === 'Offered' ? (
                <button className="btn success" disabled>Seat Offered</button>
              ) : (
                <button className="btn" onClick={() => register(ev.id)}>
                  {ev.seats_available > 0 ? 'Register Now' : 'Join Waiting List'}
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
