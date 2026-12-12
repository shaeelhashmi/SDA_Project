import React, { useEffect, useState } from 'react';
import { api } from '../api';
import { EventItem } from '../types';

interface Props {
  liveTick?: number;
}

export const AdminView: React.FC<Props> = ({ liveTick = 0 }) => {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [orgs, setOrgs] = useState<{ id: number; name: string }[]>([]);
  const [stats, setStats] = useState<any>(null);
  const [outbox, setOutbox] = useState<any>(null);
  const [orgName, setOrgName] = useState('');
  const [catName, setCatName] = useState('');
  const [venueName, setVenueName] = useState('');
  const [venueLoc, setVenueLoc] = useState('');
  const [venueCap, setVenueCap] = useState(100);
  const [assignOrgId, setAssignOrgId] = useState<number>(0);
  const [assignOrgMembers, setAssignOrgMembers] = useState<{ id: number; user_id: number; full_name: string; username: string; role: string }[]>([]);
  const [assignUsername, setAssignUsername] = useState('');
  const [assignRole, setAssignRole] = useState<'Lead' | 'Organizer'>('Lead');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    const [evs, orgList, st, ob] = await Promise.all([
      api<EventItem[]>('/api/events?include_all=true'),
      api<{ id: number; name: string }[]>('/api/organizations'),
      api('/api/reporting/university'),
      api('/api/audit/outbox'),
    ]);
    setEvents(evs);
    setOrgs(orgList);
    if (orgList.length > 0 && !orgList.some((o) => o.id === assignOrgId)) {
      setAssignOrgId(orgList[0].id);
    }
    setStats(st);
    setOutbox(ob);
  };

  const loadOrgMembers = async (orgId: number) => {
    if (!orgId) {
      setAssignOrgMembers([]);
      return;
    }
    const members = await api<any[]>(`/api/organizations/${orgId}/members`).catch(() => []);
    setAssignOrgMembers(members);
  };

  useEffect(() => {
    load().catch((e) => setErr(e.message));
    if (assignOrgId) loadOrgMembers(assignOrgId);
  }, [liveTick]);

  useEffect(() => {
    loadOrgMembers(assignOrgId);
  }, [assignOrgId]);

  const approve = async (id: number) => {
    setErr(null);
    try {
      await api(`/api/events/${id}/approve`, { method: 'POST', body: JSON.stringify({ reason: 'Approved by Admin' }) });
      setMsg('Event approved & venue reserved atomically.');
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const reject = async (id: number) => {
    const reason = window.prompt('Rejection reason:') || 'Schedule conflict';
    await api(`/api/events/${id}/reject`, { method: 'POST', body: JSON.stringify({ reason }) });
    setMsg('Event rejected.');
    await load();
  };

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    await api('/api/organizations', { method: 'POST', body: JSON.stringify({ name: orgName, org_type: 'Society' }) });
    setOrgName('');
    setMsg('Society created.');
    await load();
  };

  const createCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    await api('/api/organizations/categories', { method: 'POST', body: JSON.stringify({ name: catName }) });
    setCatName('');
    setMsg('Category created.');
    await load();
  };

  const createVenue = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    await api('/api/venues', {
      method: 'POST',
      body: JSON.stringify({ name: venueName, location: venueLoc, capacity: Number(venueCap) }),
    });
    setVenueName('');
    setVenueLoc('');
    setMsg('Venue created.');
    await load();
  };

  const currentLead = assignOrgMembers.find((m) => m.role === 'Lead');

  const assignMember = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    const cleaned = assignUsername.trim().toLowerCase();
    if (assignRole === 'Lead' && currentLead && currentLead.username.toLowerCase() !== cleaned) {
      const ok = window.confirm(
        `Warning: "${currentLead.full_name}" (${currentLead.username}) is already the Lead for this society. Assigning "${assignUsername.trim()}" as Lead will remove the current Lead. Continue?`
      );
      if (!ok) return;
    }
    try {
      const res = await api<{ replaced_lead?: string | null }>(`/api/organizations/${assignOrgId}/members`, {
        method: 'POST',
        body: JSON.stringify({ username: assignUsername.trim(), role: assignRole }),
      });
      setMsg(
        res.replaced_lead
          ? `Assigned ${assignUsername.trim()} as ${assignRole} (replaced previous lead ${res.replaced_lead}).`
          : `Assigned ${assignUsername.trim()} as ${assignRole}.`
      );
      setAssignUsername('');
      await Promise.all([load(), loadOrgMembers(assignOrgId)]);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div>
      <h2>University Administrator Panel</h2>
      {msg && <div className="alert success">{msg}</div>}
      {err && <div className="alert error">{err}</div>}

      {stats && (
        <div className="grid" style={{ marginBottom: 20 }}>
          <div className="card"><strong>Active Societies:</strong> {stats.total_organizations}</div>
          <div className="card"><strong>Total Events:</strong> {stats.total_events} ({stats.published_events} published)</div>
          <div className="card"><strong>Confirmed / Attended:</strong> {stats.total_confirmed_registrations} / {stats.total_attended}</div>
          {outbox && (
            <div className="card">
              <strong>Outbox / Pub-Sub:</strong> {outbox.published} published · {outbox.pending} pending · {outbox.dead_letter} DLQ
            </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ marginTop: 0 }}>Pending Event Approvals</h3>
        <table>
          <thead>
            <tr>
              <th>Title</th>
              <th>Society</th>
              <th>Venue</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {events.filter((e) => e.status === 'Submitted').map((ev) => (
              <tr key={ev.id}>
                <td>{ev.title}</td>
                <td>{ev.host_organization_name}</td>
                <td>{ev.venue_name}</td>
                <td><span className="badge amber">{ev.status}</span></td>
                <td>
                  <div className="row">
                    <button className="btn success sm" onClick={() => approve(ev.id)}>Approve</button>
                    <button className="btn danger sm" onClick={() => reject(ev.id)}>Reject</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid" style={{ marginBottom: 20 }}>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Add Society</h3>
          <form onSubmit={createOrg}>
            <input placeholder="Society Name" value={orgName} onChange={(e) => setOrgName(e.target.value)} required />
            <button className="btn sm" type="submit">Create Society</button>
          </form>
        </div>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Add Category</h3>
          <form onSubmit={createCategory}>
            <input placeholder="Category Name" value={catName} onChange={(e) => setCatName(e.target.value)} required />
            <button className="btn sm" type="submit">Create Category</button>
          </form>
        </div>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Add Venue</h3>
          <form onSubmit={createVenue}>
            <input placeholder="Venue Name" value={venueName} onChange={(e) => setVenueName(e.target.value)} required />
            <input placeholder="Location" value={venueLoc} onChange={(e) => setVenueLoc(e.target.value)} required />
            <input type="number" placeholder="Capacity" value={venueCap} onChange={(e) => setVenueCap(Number(e.target.value))} required />
            <button className="btn sm" type="submit">Create Venue</button>
          </form>
        </div>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Assign Society Lead / Organizer</h3>
          <form onSubmit={assignMember}>
            <select value={assignOrgId} onChange={(e) => setAssignOrgId(Number(e.target.value))} required>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>{o.name}</option>
              ))}
            </select>
            <input
              placeholder="Username (e.g. alex2026)"
              value={assignUsername}
              onChange={(e) => setAssignUsername(e.target.value)}
              required
            />
            <select value={assignRole} onChange={(e) => setAssignRole(e.target.value as 'Lead' | 'Organizer')}>
              <option value="Lead">Lead</option>
              <option value="Organizer">Organizer</option>
            </select>
            {assignRole === 'Lead' && currentLead && currentLead.username.toLowerCase() !== assignUsername.trim().toLowerCase() && (
              <div className="alert error" style={{ marginBottom: 10 }}>
                Warning: <strong>{currentLead.full_name}</strong> ({currentLead.username}) is currently Lead. Assigning a new Lead will remove them.
              </div>
            )}
            <button className="btn sm" type="submit" disabled={!assignOrgId}>Assign Member</button>
          </form>
        </div>
      </div>
    </div>
  );
};
