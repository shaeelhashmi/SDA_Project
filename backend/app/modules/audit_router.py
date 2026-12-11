from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_admin
from app.core.events import flush_outbox
from app.core.models import AuditLog, OutboxEvent, User

router = APIRouter(prefix="/api/audit", tags=["Audit & Observability"])


@router.get("/logs")
def list_audit_logs(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(100).all()
    return [
        {
            "id": l.id,
            "actor_id": l.actor_id,
            "action": l.action,
            "target": l.target,
            "reason": l.reason,
            "correlation_id": l.correlation_id,
            "occurred_at": l.occurred_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/outbox")
def outbox_status(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    pending = db.query(OutboxEvent).filter(OutboxEvent.status == "Pending").count()
    published = db.query(OutboxEvent).filter(OutboxEvent.status == "Published").count()
    dead_letter = db.query(OutboxEvent).filter(OutboxEvent.status == "DeadLetter").count()
    return {
        "pending": pending,
        "published": published,
        "dead_letter": dead_letter,
    }


@router.post("/outbox/replay-dlq")
def replay_dead_letters(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    dead = db.query(OutboxEvent).filter(OutboxEvent.status == "DeadLetter").all()
    for row in dead:
        row.status = "Pending"
        row.retry_count = 0
    db.commit()
    replayed = flush_outbox(db)
    return {"replayed": replayed}
