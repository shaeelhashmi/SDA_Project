import re
from urllib.parse import quote

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import get_settings

LOCAL_POSTGRES_HOSTS = {"localhost", "127.0.0.1", "::1", "db", "postgres"}


def normalize_database_url(raw_url: str) -> str:
    """Normalize Postgres/Supabase URIs to use the psycopg3 SQLAlchemy dialect and encode raw password chars."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]

    if url.startswith("postgresql") and "://" in url and "@" in url:
        scheme, rest = url.split("://", 1)
        userinfo, host_and_path = rest.rsplit("@", 1)
        if ":" in userinfo:
            username, password = userinfo.split(":", 1)
            if re.search(r"[^A-Za-z0-9._~%-]", password) or re.search(r"%(?![0-9A-Fa-f]{2})", password):
                password = quote(password, safe="")
            url = f"{scheme}://{username}:{password}@{host_and_path}"
    return url


def build_engine_kwargs(normalized_url: str) -> dict:
    """Build SQLAlchemy engine kwargs for SQLite (tests) or Supabase PostgreSQL."""
    if normalized_url.startswith("sqlite"):
        return {
            "connect_args": {"check_same_thread": False},
            "pool_pre_ping": True,
        }

    parsed = make_url(normalized_url)
    connect_args: dict = {
        # Disable psycopg3 server-side prepared statements for Supavisor transaction mode (:6543)
        "prepare_threshold": None,
    }
    host = (parsed.host or "").lower()
    if "sslmode" not in parsed.query and host not in LOCAL_POSTGRES_HOSTS:
        connect_args["sslmode"] = "require"

    return {
        "connect_args": connect_args,
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 5,
        "max_overflow": 10,
    }


settings = get_settings()
DATABASE_URL = normalize_database_url(settings.database_url)
engine = create_engine(DATABASE_URL, **build_engine_kwargs(DATABASE_URL))

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def enable_rls_on_postgres(target_engine) -> None:
    """Enable Row Level Security on all public tables so Supabase PostgREST Data API is locked down."""
    if target_engine.dialect.name != "postgresql":
        return
    with target_engine.begin() as conn:
        for table_name in Base.metadata.tables:
            conn.execute(text(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY'))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
