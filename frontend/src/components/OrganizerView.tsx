import React, { useEffect, useState } from 'react';
import { api, getToken } from '../api';
import { EventItem, User } from '../types';

interface Props {
  user: User;
  liveTick: number;
}

function toLocalDateTimeInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const OrganizerView: React.FC<Props> = ({ user, liveTick }) => {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [orgs, setOrgs] = useState<{ id: number; name: string }[]>([]);
  const [venues, setVenues] = useState<{ id: number; name: string; capacity: number }[]>([]);
  const [cats, setCats] = useState<{ id: number; name: string }[]>([]);
  const [selectedMetrics, setSelectedMetrics] = useState<any>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [title, setTitle] = useState('');
  const [desc, setDesc] = useState('');
  const [orgId, setOrgId] = useState<number>(user.memberships[0]?.organization_id || 0);
  const [catId, setCatId] = useState<number>(0);
  const [venueId, setVenueId] = useState<number>(0);
  const [capacity, setCapacity] = useState<number>(40);
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [deadline, setDeadline] = useState('');
  const [conflictStatus, setConflictStatus] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    const [evs, o, v, c] = await Promise.all([
      api<EventItem[]>('/api/events/managed'),
      api<{ id: number; name: string }[]>('/api/organizations'),
      api<{ id: number; name: string; capacity: number }[]>('/api/venues'),
      api<{ id: number; name: string }[]>('/api/organizations/categories'),
    ]);
    setEvents(evs);
    setOrgs(o);
    setVenues(v);
    setCats(c);
    const availableOrgs = o.filter((org) => user.memberships.some((m) => m.organization_id === org.id));
    if (availableOrgs.length > 0 && !availableOrgs.some((org) => org.id === orgId)) {
      setOrgId(availableOrgs[0].id);
    }
    if (c.length > 0 && !c.some((cat) => cat.id === catId)) {
      setCatId(c[0].id);
    }
    if (v.length > 0 && !v.some((ven) => ven.id === venueId)) {
      setVenueId(v[0].id);
    }
    if (selectedMetrics) {
      const m = await api(`/api/reporting/events/${selectedMetrics.event_id}`).catch(() => null);
      if (m) setSelectedMetrics(m);
    }
  };

  useEffect(() => {
    load().catch((e) => setErr(e.message));
  }, [liveTick]);

  const checkAvailability = async () => {
    if (!start || !end) return;
    setConflictStatus(null);
    const excludeParam = editingId ? `&exclude_event_id=${editingId}` : '';
    const res = await api(
      `/api/venues/availability?venue_id=${venueId}&start_time=${encodeURIComponent(
        new Date(start).toISOString()
      )}&end_time=${encodeURIComponent(new Date(end).toISOString())}${excludeParam}`
    );
    setConflictStatus(
      res.available
        ? 'Venue is available!'
        : `Conflict detected! Alternatives: ${res.alternatives.map((a: any) => a.name).join(', ') || 'None'}`
    );
  };

  const startEdit = (ev: EventItem) => {
    setEditingId(ev.id);
    setTitle(ev.title);
    setDesc(ev.description);
    setOrgId(ev.host_organization_id);
    setCatId(ev.category_id);
    setVenueId(ev.venue_id);
    setCapacity(ev.capacity);
    setStart(toLocalDateTimeInput(ev.start_time));
    setEnd(toLocalDateTimeInput(ev.end_time));
    setDeadline(toLocalDateTimeInput(ev.registration_deadline));
    setConflictStatus(null);
    setMsg(null);
    setErr(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const cancelEdit = () => {
    setEditingId(null);
    setTitle('');
    setDesc('');
    setStart('');
    setEnd('');
    setDeadline('');
    setCapacity(40);
    setConflictStatus(null);
  };

  const saveDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    try {
      if (editingId !== null) {
        await api(`/api/events/${editingId}`, {
          method: 'PUT',
          body: JSON.stringify({
            category_id: Number(catId),
            venue_id: Number(venueId),
            title,
            description: desc,
            start_time: new Date(start).toISOString(),
            end_time: new Date(end).toISOString(),
            registration_deadline: new Date(deadline).toISOString(),
            capacity: Number(capacity),
          }),
        });
        setMsg('Draft event updated.');
        cancelEdit();
      } else {
        await api('/api/events', {
          method: 'POST',
          body: JSON.stringify({
            host_organization_id: Number(orgId),
            category_id: Number(catId),
            venue_id: Number(venueId),
            title,
            description: desc,
            start_time: new Date(start).toISOString(),
            end_time: new Date(end).toISOString(),
            registration_deadline: new Date(deadline).toISOString(),
            capacity: Number(capacity),
          }),
        });
        setMsg('Draft event created.');
        setTitle('');
        setDesc('');
      }
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const actionEvent = async (id: number, action: 'submit' | 'publish' | 'cancel' | 'complete') => {
    setErr(null);
    setMsg(null);
    try {
      await api(`/api/events/${id}/${action}`, { method: 'POST', body: action === 'cancel' ? '{}' : undefined });
      setMsg(`Event ${action}ed.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const viewMetrics = async (id: number) => {
    try {
      const m = await api(`/api/reporting/events/${id}`);
      setSelectedMetrics(m);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const exportReport = async (id: number, fmt: 'csv' | 'pdf') => {
    const res = await fetch(`/api/reporting/events/${id}/export?fmt=${fmt}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `event_${id}_report.${fmt}`;
    a.click();
  };

  return (
    <div>
      <h2>Organizer Workspace & Live Reporting</h2>
      {msg && <div className="alert success">{msg}</div>}
      {err && <div className="alert error">{err}</div>}

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ marginTop: 0 }}>{editingId ? 'Edit Event Draft' : 'Create Event Draft'}</h3>
        {(orgs.length === 0 || cats.length === 0 || venues.length === 0) && (
          <div className="alert error">
            Create at least one society, category, and venue in the Admin tab before creating events.
          </div>
        )}
        <form onSubmit={saveDraft}>
          <div className="row">
            <div style={{ flex: 2, minWidth: 220 }}>
              <label>Event Title</label>
              <input value={title} onChange={(e) => setTitle(e.target.value)} required />
            </div>
            <div style={{ flex: 1, minWidth: 160 }}>
              <label>Society</label>
              <select value={orgId} disabled={editingId !== null} onChange={(e) => setOrgId(Number(e.target.value))}>
                {orgs
                  .filter((o) => user.memberships.some((m) => m.organization_id === o.id))
                  .map((o) => (
                    <option key={o.id} value={o.id}>{o.name}</option>
                  ))}
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 160 }}>
              <label>Category</label>
              <select value={catId} onChange={(e) => setCatId(Number(e.target.value))}>
                {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 160 }}>
              <label>Venue</label>
              <select value={venueId} onChange={(e) => setVenueId(Number(e.target.value))}>
                {venues.map((v) => <option key={v.id} value={v.id}>{v.name} (Cap {v.capacity})</option>)}
              </select>
            </div>
          </div>
          <label>Description</label>
          <textarea rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} required />
          <div className="row">
            <div style={{ flex: 1, minWidth: 180 }}>
              <label>Start Time</label>
              <input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} required />
            </div>
            <div style={{ flex: 1, minWidth: 180 }}>
              <label>End Time</label>
              <input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} required />
            </div>
            <div style={{ flex: 1, minWidth: 180 }}>
              <label>Registration Deadline</label>
              <input type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} required />
            </div>
            <div style={{ width: 120 }}>
              <label>Capacity</label>
              <input type="number" value={capacity} onChange={(e) => setCapacity(Number(e.target.value))} required />
            </div>
          </div>
          {conflictStatus && <div className="alert success">{conflictStatus}</div>}
          <div className="row">
            <button className="btn" type="submit" disabled={!orgId || !catId || !venueId}>
              {editingId ? 'Save Changes' : 'Create Draft'}
            </button>
            {editingId !== null && (
              <button className="btn secondary" type="button" onClick={cancelEdit}>
                Cancel Edit
              </button>
            )}
            <button className="btn secondary" type="button" disabled={!venueId} onClick={checkAvailability}>Check Venue Availability</button>
          </div>
        </form>
      </div>

      {selectedMetrics && (
        <div className="card" style={{ marginBottom: 20, borderColor: 'var(--primary)' }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h3 style={{ margin: 0 }}>Live Dashboard: {selectedMetrics.title}</h3>
            <div className="row">
              <button className="btn secondary sm" onClick={() => exportReport(selectedMetrics.event_id, 'csv')}>Export CSV</button>
              <button className="btn secondary sm" onClick={() => exportReport(selectedMetrics.event_id, 'pdf')}>Export PDF</button>
            </div>
          </div>
          <div className="row" style={{ marginTop: 12, gap: 24 }}>
            <div><strong>Confirmed:</strong> {selectedMetrics.confirmed_count} / {selectedMetrics.capacity}</div>
            <div><strong>Held (Offers):</strong> {selectedMetrics.held_seats_count}</div>
            <div><strong>Waitlisted:</strong> {selectedMetrics.waitlist_count}</div>
            <div><strong>Checked-in:</strong> {selectedMetrics.attended_count} ({selectedMetrics.attendance_percentage}%)</div>
            <div><strong>No-Shows:</strong> {selectedMetrics.no_show_count}</div>
          </div>
          <div className="muted" style={{ marginTop: 8 }}>
            Last refreshed (via Pub/Sub projection): {new Date(selectedMetrics.refreshed_at).toLocaleTimeString()}
          </div>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Manage Events</h3>
        <table>
          <thead>
            <tr>
              <th>Title</th>
              <th>Status</th>
              <th>Venue</th>
              <th>Seats</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {events.map((ev) => (
              <tr key={ev.id}>
                <td>{ev.title}</td>
                <td><span className="badge blue">{ev.status}</span></td>
                <td>{ev.venue_name}</td>
                <td>{ev.confirmed_count}/{ev.capacity}</td>
                <td>
                  <div className="row">
                    {ev.status === 'Draft' && (
                      <>
                        <button className="btn secondary sm" onClick={() => startEdit(ev)}>Edit</button>
                        <button className="btn sm" onClick={() => actionEvent(ev.id, 'submit')}>Submit</button>
                      </>
                    )}
                    {ev.status === 'Approved' && <button className="btn success sm" onClick={() => actionEvent(ev.id, 'publish')}>Publish</button>}
                    {ev.status === 'Published' && (
                      <>
                        <button className="btn secondary sm" onClick={() => viewMetrics(ev.id)}>Live Stats</button>
                        <button className="btn success sm" onClick={() => actionEvent(ev.id, 'complete')}>Complete</button>
                        <button className="btn danger sm" onClick={() => actionEvent(ev.id, 'cancel')}>Cancel</button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
