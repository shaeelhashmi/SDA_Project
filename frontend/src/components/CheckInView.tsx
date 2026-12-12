import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode } from 'html5-qrcode';
import { api } from '../api';
import { EventItem } from '../types';

interface Props {
  liveTick?: number;
}

export const CheckInView: React.FC<Props> = ({ liveTick = 0 }) => {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [eventId, setEventId] = useState<number>(0);
  const [participants, setParticipants] = useState<any[]>([]);
  const [manualToken, setManualToken] = useState('');
  const [scanning, setScanning] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [scanResult, setScanResult] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const scannerRef = useRef<Html5Qrcode | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    api<EventItem[]>('/api/events/checkin').then((evs) => {
      setEvents(evs);
      if (evs.length > 0) {
        const nextId = evs.some((e) => e.id === eventId) ? eventId : evs[0].id;
        setEventId(nextId);
        loadParticipants(nextId);
      } else {
        setEventId(0);
        setParticipants([]);
      }
    });
  }, [liveTick]);

  useEffect(() => {
    return () => {
      if (scannerRef.current && scannerRef.current.isScanning) {
        scannerRef.current.stop().catch(() => {});
      }
    };
  }, []);

  const loadParticipants = async (eid: number) => {
    try {
      const list = await api(`/api/registrations/event/${eid}/participants`);
      setParticipants(list);
    } catch {
      setParticipants([]);
    }
  };

  useEffect(() => {
    if (eventId) loadParticipants(eventId);
  }, [eventId]);

  const submitToken = async (token: string) => {
    setErr(null);
    setScanResult(null);
    try {
      const res = await api('/api/attendance/scan', {
        method: 'POST',
        body: JSON.stringify({ event_id: eventId, qr_token: token.trim() }),
      });
      setScanResult(res);
      setManualToken('');
      await loadParticipants(eventId);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const manualCheckIn = async (regId: number) => {
    setErr(null);
    setScanResult(null);
    try {
      const res = await api('/api/attendance/manual', {
        method: 'POST',
        body: JSON.stringify({ event_id: eventId, registration_id: regId }),
      });
      setScanResult(res);
      await loadParticipants(eventId);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const toggleCamera = async () => {
    if (scanning) {
      if (scannerRef.current) {
        await scannerRef.current.stop().catch(() => {});
      }
      setScanning(false);
      return;
    }
    setErr(null);
    try {
      const qr = new Html5Qrcode('qr-reader');
      scannerRef.current = qr;
      setScanning(true);
      await qr.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => {
          submitToken(decodedText);
          qr.stop().catch(() => {});
          setScanning(false);
        },
        () => {}
      );
    } catch (e: any) {
      setScanning(false);
      setErr(`Camera unavailable (${e?.message || e}). Use image upload, token paste, or manual lookup below.`);
    }
  };

  const handleImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setErr(null);
    setScanResult(null);
    setUploading(true);
    const fileQr = new Html5Qrcode('qr-file-reader');
    try {
      const decodedText = await fileQr.scanFile(file, false);
      await submitToken(decodedText);
    } catch (ex: any) {
      setErr(`Could not read a QR code from that image (${ex?.message || ex}).`);
    } finally {
      try {
        fileQr.clear();
      } catch {
        // ignore cleanup errors
      }
      setUploading(false);
    }
  };

  return (
    <div>
      <h2>Check-in Staff Console (QR & Manual)</h2>
      <div className="card" style={{ marginBottom: 16 }}>
        <label>Select Event</label>
        {events.length === 0 ? (
          <p className="muted">No published events assigned to you for check-in.</p>
        ) : (
          <select value={eventId} onChange={(e) => setEventId(Number(e.target.value))}>
            {events.map((ev) => (
              <option key={ev.id} value={ev.id}>{ev.title}</option>
            ))}
          </select>
        )}

        <div className="row" style={{ marginBottom: 12 }}>
          <button className="btn" type="button" disabled={!eventId} onClick={toggleCamera}>
            {scanning ? 'Stop Camera Scanner' : 'Start Browser QR Camera'}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            style={{ display: 'none' }}
            onChange={handleImageUpload}
          />
          <button
            className="btn secondary"
            type="button"
            disabled={!eventId || uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploading ? 'Scanning Image...' : 'Upload QR Image'}
          </button>
        </div>
        <div id="qr-reader" style={{ width: 280, marginBottom: 12 }} />
        <div id="qr-file-reader" style={{ display: 'none' }} />

        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitToken(manualToken);
          }}
          className="row"
        >
          <input
            placeholder="Or paste QR token here to simulate scan..."
            value={manualToken}
            onChange={(e) => setManualToken(e.target.value)}
            style={{ flex: 1, margin: 0 }}
            disabled={!eventId}
          />
          <button className="btn secondary" type="submit" disabled={!eventId}>Validate QR</button>
        </form>
      </div>

      {err && <div className="alert error">{err}</div>}
      {scanResult && (
        <div className="alert success">
          <strong>Check-in Recorded!</strong> Verify Student Identity: <strong>{scanResult.student?.full_name}</strong> ({scanResult.student?.university_id || scanResult.student?.username})
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Participant Lookup (Manual Fallback)</h3>
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Username / ID</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {participants.map((p) => (
              <tr key={p.registration_id}>
                <td>{p.full_name}</td>
                <td>{p.university_id || p.username}</td>
                <td><span className="badge blue">{p.status}</span></td>
                <td>
                  {p.status === 'Confirmed' && (
                    <button className="btn success sm" onClick={() => manualCheckIn(p.registration_id)}>
                      Mark Present
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
