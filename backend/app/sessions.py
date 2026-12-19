"""Per-visitor sessions: who is leaving, and what to delete.

A visitor is a random id made by the browser tab (it is not a login). Reviews belong to the visitor
that created them and are deleted when that visitor leaves, or after a time limit as a fallback.
"""
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Review

_ACTIVE = ("queued", "running")
_leaving: dict[str, float] = {}
_lock = threading.Lock()


def mark_leaving(visitor_id: str) -> None:
    with _lock:
        _leaving[visitor_id] = time.monotonic()


def touch(visitor_id: str) -> None:
    """Any request from the visitor cancels a pending 'leaving' (a page refresh looks like leaving)."""
    with _lock:
        _leaving.pop(visitor_id, None)


def purge(db: Session) -> int:
    """Delete finished reviews of visitors who left, and any review past the time limit."""
    removed = 0
    now = time.monotonic()
    with _lock:
        due = [v for v, t in _leaving.items() if now - t >= settings.leave_grace_seconds]
    for owner in due:
        res = db.execute(delete(Review).where(Review.owner == owner, Review.status.notin_(_ACTIVE)))
        removed += res.rowcount or 0
        if not db.scalar(select(func.count()).select_from(Review).where(Review.owner == owner)):
            with _lock:
                _leaving.pop(owner, None)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.session_ttl_minutes)
    res = db.execute(delete(Review).where(Review.created_at < cutoff, Review.status.notin_(_ACTIVE)))
    removed += res.rowcount or 0
    db.commit()
    return removed
