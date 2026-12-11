"""Reporting & Live Dashboard module with Strategy Pattern for CSV/PDF export."""
import csv
import io
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_admin, user_can_manage_event, user_can_manage_org
from app.core.models import Event, EventMetrics, Organization, Registration, User
from app.subscribers.handlers import _recompute_event_metrics

router = APIRouter(prefix="/api/reporting", tags=["Reporting"])


# ============================================================================
# Strategy Pattern: Report Exporters (CSVExporter, PDFExporter)
# ============================================================================

class ReportExporter(ABC):
    @abstractmethod
    def export(self, event: Event, rows: List[Registration]) -> tuple[bytes, str, str]:
        pass


class CSVExporter(ReportExporter):
    def export(self, event: Event, rows: List[Registration]) -> tuple[bytes, str, str]:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Registration ID", "Student Name", "Username", "University ID", "Status", "Registered At"])
        for r in rows:
            writer.writerow([
                r.id,
                r.student.full_name if r.student else "",
                r.student.username if r.student else "",
                r.student.university_id if r.student else "",
                r.status,
                r.registered_at.isoformat(),
            ])
        return buf.getvalue().encode("utf-8"), "text/csv", f"event_{event.id}_report.csv"


class PDFExporter(ReportExporter):
    def export(self, event: Event, rows: List[Registration]) -> tuple[bytes, str, str]:
        buf = io.BytesIO()
        p = canvas.Canvas(buf, pagesize=letter)
        p.setFont("Helvetica-Bold", 14)
        p.drawString(40, 750, f"UEMS Event Report: {event.title}")
        p.setFont("Helvetica", 10)
        p.drawString(40, 732, f"Generated: {datetime.now(timezone.utc).isoformat()} | Total Records: {len(rows)}")
        y = 700
        for r in rows:
            if y < 50:
                p.showPage()
                y = 750
            name = r.student.full_name if r.student else "Unknown"
            uid = (r.student.university_id or r.student.username) if r.student else "-"
            p.drawString(40, y, f"#{r.id} | {name} ({uid}) | Status: {r.status}")
            y -= 16
        p.save()
        return buf.getvalue(), "application/pdf", f"event_{event.id}_report.pdf"


EXPORTERS = {"csv": CSVExporter(), "pdf": PDFExporter()}


@router.get("/events/{event_id}")
def get_event_metrics(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized to view event metrics")

    metrics = db.query(EventMetrics).filter(EventMetrics.event_id == event_id).first()
    if not metrics:
        metrics = _recompute_event_metrics(db, event_id)
        db.commit()

    attendance_pct = (
        round((metrics.attended_count / metrics.confirmed_count) * 100, 1) if metrics.confirmed_count > 0 else 0.0
    )
    return {
        "event_id": event_id,
        "title": ev.title,
        "capacity": ev.capacity,
        "confirmed_count": metrics.confirmed_count,
        "held_seats_count": metrics.held_seats_count,
        "waitlist_count": metrics.waitlist_count,
        "attended_count": metrics.attended_count,
        "no_show_count": metrics.no_show_count,
        "attendance_percentage": attendance_pct,
        "refreshed_at": metrics.refreshed_at.isoformat(),
    }


@router.get("/events/{event_id}/export")
def export_event_report(
    event_id: int,
    fmt: str = Query("csv"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    exporter = EXPORTERS.get(fmt.lower())
    if not exporter:
        raise HTTPException(status_code=400, detail="Format must be csv or pdf")

    rows = db.query(Registration).filter(Registration.event_id == event_id).order_by(Registration.id.asc()).all()
    data, media_type, filename = exporter.export(ev, rows)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/organization/{org_id}")
def get_org_aggregate(org_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user_can_manage_org(db, user, org_id):
        raise HTTPException(status_code=403, detail="Not authorized for organization reporting")
    events = db.query(Event).filter(Event.host_organization_id == org_id).all()
    ev_ids = [e.id for e in events]
    metrics = db.query(EventMetrics).filter(EventMetrics.event_id.in_(ev_ids)).all() if ev_ids else []
    return {
        "organization_id": org_id,
        "total_events": len(events),
        "total_confirmed": sum(m.confirmed_count for m in metrics),
        "total_attended": sum(m.attended_count for m in metrics),
        "total_waitlisted": sum(m.waitlist_count for m in metrics),
    }


@router.get("/university")
def get_university_aggregate(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """FR-10.05: University totals count each event once (no co-host double counting)."""
    total_events = db.query(Event).count()
    published_events = db.query(Event).filter(Event.status == "Published").count()
    total_orgs = db.query(Organization).filter(Organization.status == "Active").count()
    metrics = db.query(EventMetrics).all()
    return {
        "total_organizations": total_orgs,
        "total_events": total_events,
        "published_events": published_events,
        "total_confirmed_registrations": sum(m.confirmed_count for m in metrics),
        "total_attended": sum(m.attended_count for m in metrics),
        "total_waitlisted": sum(m.waitlist_count for m in metrics),
        "refreshed_at": datetime.now(timezone.utc).isoformat(),
    }
