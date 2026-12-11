import React, { useEffect, useState } from 'react';
import { api, getToken } from '../api';
import { PassportEntry, RegistrationItem } from '../types';

export const StudentHubView: React.FC = () => {
  const [regs, setRegs] = useState<RegistrationItem[]>([]);
  const [passport, setPassport] = useState<PassportEntry[]>([]);
  const [qrImages, setQrImages] = useState<Record<number, string>>({});
  const [verifyCode, setVerifyCode] = useState('');
  const [verifyResult, setVerifyResult] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    const [r, p] = await Promise.all([
      api<RegistrationItem[]>('/api/registrations/me'),
      api<{ entries: PassportEntry[] }>('/api/passport/me'),
    ]);
    setRegs(r);
    setPassport(p.entries);
  };

  useEffect(() => {
    load().catch((e) => setErr(e.message));
  }, []);

  const loadQrImage = async (regId: number) => {
    const res = await fetch(`/api/attendance/qr-image/${regId}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (res.ok) {
      const blob = await res.blob();
      setQrImages((prev) => ({ ...prev, [regId]: URL.createObjectURL(blob) }));
    }
  };

  const cancelReg = async (eventId: number) => {
    setErr(null);
    setMsg(null);
    try {
      await api(`/api/registrations/events/${eventId}`, { method: 'DELETE' });
      setMsg('Registration cancelled.');
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const respondOffer = async (offerId: number, accept: boolean) => {
    setErr(null);
    setMsg(null);
    try {
      await api(`/api/registrations/offers/${offerId}/${accept ? 'accept' : 'decline'}`, { method: 'POST' });
      setMsg(accept ? 'Seat offer accepted! QR ticket generated.' : 'Seat offer declined.');
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const downloadPassportPdf = async () => {
    const res = await fetch('/api/passport/me/export', {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'uems_activity_passport.pdf';
    a.click();
  };

  const verifyPassport = async (e: React.FormEvent) => {
    e.preventDefault();
    setVerifyResult(null);
    try {
      const res = await api(`/api/passport/verify/${verifyCode.trim()}`);
      setVerifyResult(res);
    } catch (err: any) {
      setVerifyResult({ valid: false, error: err.message });
    }
  };

  return (
    <div>
      <h2>My Registrations & Activity Passport</h2>
      {msg && <div className="alert success">{msg}</div>}
      {err && <div className="alert error">{err}</div>}

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ marginTop: 0 }}>My Event Registrations & QR Tickets</h3>
        {regs.length === 0 && <p className="muted">You have no registrations yet.</p>}
        {regs.map((r) => (
          <div key={r.id} style={{ borderBottom: '1px solid var(--border)', padding: '12px 0' }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div>
                <strong>{r.event_title}</strong> · <span className="muted">{r.venue_name}</span>
                <div className="muted">
                  Status: <span className="badge blue">{r.status}</span>
                </div>
              </div>
              <div className="row">
                {r.qr_token && r.status === 'Confirmed' && (
                  <button className="btn sm" onClick={() => loadQrImage(r.id)}>
                    Show QR Ticket
                  </button>
                )}
                {['Confirmed', 'Waitlisted', 'Offered'].includes(r.status) && (
                  <button className="btn danger sm" onClick={() => cancelReg(r.event_id)}>
                    Cancel
                  </button>
                )}
              </div>
            </div>

            {r.pending_offer && (
              <div className="alert success" style={{ marginTop: 10 }}>
                <strong>Waitlist Seat Offered!</strong> Expires at {new Date(r.pending_offer.expires_at).toLocaleString()}
                <div className="row" style={{ marginTop: 8 }}>
                  <button className="btn success sm" onClick={() => respondOffer(r.pending_offer!.offer_id, true)}>
                    Accept Seat
                  </button>
                  <button className="btn secondary sm" onClick={() => respondOffer(r.pending_offer!.offer_id, false)}>
                    Decline
                  </button>
                </div>
              </div>
            )}

            {qrImages[r.id] && (
              <div style={{ marginTop: 10 }}>
                <img src={qrImages[r.id]} alt="QR Ticket" style={{ width: 170, border: '1px solid var(--border)' }} />
                <div className="muted" style={{ wordBreak: 'break-all', fontSize: '0.75rem', marginTop: 4 }}>
                  Token (for manual paste test): <code>{r.qr_token}</code>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h3 style={{ margin: 0 }}>Verified Student Activity Passport</h3>
          <button className="btn sm" onClick={downloadPassportPdf}>Export Verifiable PDF</button>
        </div>
        {passport.length === 0 ? (
          <p className="muted">No verified attendance or organizer contributions yet.</p>
        ) : (
          <table style={{ marginTop: 12 }}>
            <thead>
              <tr>
                <th>Event</th>
                <th>Organization</th>
                <th>Role</th>
                <th>Verification Code</th>
              </tr>
            </thead>
            <tbody>
              {passport.map((e) => (
                <tr key={e.id}>
                  <td>{e.event_title}</td>
                  <td>{e.organization_name}</td>
                  <td><span className="badge green">{e.participation_type}</span></td>
                  <td><code>{e.verification_code}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <form onSubmit={verifyPassport} className="row" style={{ marginTop: 16 }}>
          <input
            placeholder="Verify a Passport Code (e.g. UEMS-XXXX)"
            value={verifyCode}
            onChange={(e) => setVerifyCode(e.target.value)}
            style={{ maxWidth: 280, margin: 0 }}
          />
          <button className="btn secondary sm" type="submit">Verify Code</button>
        </form>
        {verifyResult && (
          <div className={`alert ${verifyResult.valid ? 'success' : 'error'}`} style={{ marginTop: 10 }}>
            {verifyResult.valid
              ? `Verified: ${verifyResult.student_name} (${verifyResult.university_id || verifyResult.username}) — ${verifyResult.event_title} [${verifyResult.participation_type}]`
              : `Invalid: ${verifyResult.error || 'Revoked'}`}
          </div>
        )}
      </div>
    </div>
  );
};
