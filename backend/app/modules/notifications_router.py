import asyncio
import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.events import sse_broadcaster
from app.core.models import Notification, Subscription, User

router = APIRouter(prefix="/api/notifications", tags=["Notifications & Live Stream"])


class SubscriptionRequest(BaseModel):
    organization_id: Optional[int] = None
    category_id: Optional[int] = None


@router.get("")
def list_my_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Notification)
        .filter(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": n.id,
            "type": n.notif_type,
            "title": n.title,
            "message": n.message,
            "read_at": n.read_at.isoformat() if n.read_at else None,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/{notif_id}/read")
def mark_read(notif_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter(Notification.id == notif_id, Notification.user_id == user.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    if not n.read_at:
        n.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": n.id, "read_at": n.read_at.isoformat()}


@router.get("/subscriptions")
def list_subscriptions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    subs = db.query(Subscription).filter(Subscription.user_id == user.id).all()
    return [
        {"id": s.id, "organization_id": s.organization_id, "category_id": s.category_id}
        for s in subs
    ]


@router.post("/subscriptions")
def follow_topic(body: SubscriptionRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.organization_id and not body.category_id:
        raise HTTPException(status_code=400, detail="Provide organization_id or category_id")
    existing = (
        db.query(Subscription)
        .filter(
            Subscription.user_id == user.id,
            Subscription.organization_id == body.organization_id,
            Subscription.category_id == body.category_id,
        )
        .first()
    )
    if existing:
        return {"id": existing.id, "message": "Already subscribed"}
    sub = Subscription(user_id=user.id, organization_id=body.organization_id, category_id=body.category_id)
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return {"id": sub.id, "organization_id": sub.organization_id, "category_id": sub.category_id}


@router.delete("/subscriptions/{sub_id}")
def unfollow_topic(sub_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.query(Subscription).filter(Subscription.id == sub_id, Subscription.user_id == user.id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    db.delete(sub)
    db.commit()
    return {"message": "Unsubscribed"}


@router.get("/stream")
async def sse_stream(request: Request):
    """Server-Sent Events endpoint for real-time dashboard & notification updates."""
    queue = sse_broadcaster.subscribe()

    async def event_generator():
        try:
            yield "event: connected\ndata: {\"status\": \"ok\"}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            sse_broadcaster.unsubscribe(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
