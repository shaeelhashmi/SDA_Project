from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_admin
from app.core.models import User, Venue, VenueReservation

router = APIRouter(prefix="/api/venues", tags=["Venues"])


class VenueCreate(BaseModel):
    name: str
    location: str
    capacity: int


@router.get("")
def list_venues(db: Session = Depends(get_db)):
    venues = db.query(Venue).order_by(Venue.name.asc()).all()
    return [
        {
            "id": v.id,
            "name": v.name,
            "location": v.location,
            "capacity": v.capacity,
            "is_available": v.is_available,
        }
        for v in venues
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_venue(body: VenueCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.capacity <= 0:
        raise HTTPException(status_code=400, detail="Capacity must be positive")
    if db.query(Venue).filter(Venue.name == body.name.strip()).first():
        raise HTTPException(status_code=409, detail="Venue already exists")
    venue = Venue(name=body.name.strip(), location=body.location.strip(), capacity=body.capacity, is_available=True)
    db.add(venue)
    db.commit()
    db.refresh(venue)
    return {"id": venue.id, "name": venue.name, "location": venue.location, "capacity": venue.capacity}


@router.get("/availability")
def check_venue_availability(
    venue_id: int = Query(...),
    start_time: datetime = Query(...),
    end_time: datetime = Query(...),
    exclude_event_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    venue = db.query(Venue).filter(Venue.id == venue_id).first()
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")

    q = db.query(VenueReservation).filter(
        VenueReservation.venue_id == venue_id,
        VenueReservation.status == "Confirmed",
        VenueReservation.start_time < end_time,
        VenueReservation.end_time > start_time,
    )
    if exclude_event_id is not None:
        q = q.filter(VenueReservation.event_id != exclude_event_id)
    conflicts = q.all()

    alternatives = []
    if conflicts:
        all_venues = db.query(Venue).filter(Venue.is_available == True, Venue.id != venue_id).all()
        for alt in all_venues:
            alt_conflict = (
                db.query(VenueReservation)
                .filter(
                    VenueReservation.venue_id == alt.id,
                    VenueReservation.status == "Confirmed",
                    VenueReservation.start_time < end_time,
                    VenueReservation.end_time > start_time,
                )
                .first()
            )
            if not alt_conflict:
                alternatives.append({"id": alt.id, "name": alt.name, "capacity": alt.capacity})

    return {
        "venue_id": venue_id,
        "available": len(conflicts) == 0 and venue.is_available,
        "conflict_count": len(conflicts),
        "alternatives": alternatives,
    }
