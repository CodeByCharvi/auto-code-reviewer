from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema(eng=engine) -> None:
    """Create tables, and add columns that older databases are missing (no migration tool yet)."""
    Base.metadata.create_all(eng)
    columns = {c["name"] for c in inspect(eng).get_columns("reviews")}
    if "owner" not in columns:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE reviews ADD COLUMN owner VARCHAR(64)"))
