from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.modules import (
    attendance_router,
    audit_router,
    events_router,
    identity_router,
    notifications_router,
    organizations_router,
    passport_router,
    registration_router,
    reporting_router,
    venues_router,
)
from app.seed import seed_database
from app.subscribers.handlers import register_all_subscribers

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    register_all_subscribers()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(identity_router.router)
app.include_router(organizations_router.router)
app.include_router(venues_router.router)
app.include_router(events_router.router)
app.include_router(registration_router.router)
app.include_router(attendance_router.router)
app.include_router(notifications_router.router)
app.include_router(reporting_router.router)
app.include_router(passport_router.router)
app.include_router(audit_router.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": settings.app_version}
