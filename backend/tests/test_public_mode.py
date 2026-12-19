from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, inspect, text

from app import sessions
from app.config import settings
from app.db import SessionLocal, ensure_schema
from app.models import Review

from .conftest import SAMPLE, make_zip

ALICE = {"x-visitor-id": "alice-visitor-0001"}
BOB = {"x-visitor-id": "bob-visitor-000002"}


def _upload(client, headers, files=SAMPLE):
    return client.post("/api/reviews", files={"file": ("p.zip", make_zip(files), "application/zip")}, headers=headers)


def test_a_new_visitor_sees_an_empty_dashboard(client):
    _upload(client, ALICE, {"a/one.py": "x = 1\n"})
    assert client.get("/api/reviews", headers=BOB).json() == []
    assert len(client.get("/api/reviews", headers=ALICE).json()) >= 1


def test_visitors_cannot_open_each_others_reviews_or_docs(client):
    rid = _upload(client, ALICE, {"a/two.py": "y = 2\n"}).json()["id"]
    assert client.get(f"/api/reviews/{rid}", headers=ALICE).status_code == 200
    assert client.get(f"/api/reviews/{rid}", headers=BOB).status_code == 404
    assert client.get(f"/api/reviews/{rid}/docs/README.md", headers=BOB).status_code == 404
    assert client.get(f"/api/reviews/{rid}/docs/README.md?vid=alice-visitor-0001", headers={"x-visitor-id": ""}).status_code == 200


def test_same_file_from_two_visitors_gives_two_private_reviews(client):
    files = {"a/three.py": "z = 3\n"}
    a = _upload(client, ALICE, files).json()["id"]
    b = _upload(client, BOB, files).json()["id"]
    assert a != b
    assert _upload(client, ALICE, files).json()["id"] == a  # per-visitor duplicate check still works


@pytest.mark.parametrize("headers", [{}, {"x-visitor-id": "short"}, {"x-visitor-id": "bad id with spaces!!"}])
def test_visitor_id_is_required_and_validated(client, headers):
    r = client.get("/api/reviews", headers={**headers, "x-visitor-id": headers.get("x-visitor-id", "")})
    assert r.status_code == 400


def test_per_visitor_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_reviews_per_visitor", 1)
    carol = {"x-visitor-id": "carol-visitor-00003"}
    assert _upload(client, carol, {"a/four.py": "a = 4\n"}).status_code == 202
    r = _upload(client, carol, {"a/five.py": "a = 5\n"})
    assert r.status_code == 429 and "at a time" in r.json()["detail"]


def test_server_busy_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_active_jobs", 0)
    r = _upload(client, {"x-visitor-id": "dave-visitor-000004"}, {"a/six.py": "a = 6\n"})
    assert r.status_code == 503


def test_leaving_deletes_reviews_after_the_grace_period(client, monkeypatch):
    monkeypatch.setattr(settings, "leave_grace_seconds", 0)
    erin = {"x-visitor-id": "erin-visitor-000005"}
    _upload(client, erin, {"a/seven.py": "a = 7\n"})
    assert client.post("/api/session/end", json={"visitor_id": "erin-visitor-000005"}).status_code == 204
    db = SessionLocal()
    try:
        assert sessions.purge(db) >= 1
    finally:
        db.close()
    assert client.get("/api/reviews", headers=erin).json() == []


def test_a_refresh_cancels_leaving(client, monkeypatch):
    monkeypatch.setattr(settings, "leave_grace_seconds", 0)
    fay = {"x-visitor-id": "fay-visitor-0000006"}
    _upload(client, fay, {"a/eight.py": "a = 8\n"})
    client.post("/api/session/end", json={"visitor_id": "fay-visitor-0000006"})
    client.get("/api/reviews", headers=fay)  # the refreshed page talks to the server again
    db = SessionLocal()
    try:
        sessions.purge(db)
    finally:
        db.close()
    assert len(client.get("/api/reviews", headers=fay).json()) == 1


def test_old_reviews_expire_but_running_ones_are_kept(client):
    old = datetime.now(timezone.utc) - timedelta(minutes=settings.session_ttl_minutes + 5)
    db = SessionLocal()
    try:
        common = {"owner": "ttl-visitor-0000007", "source_type": "zip", "created_at": old}
        db.add_all([
            Review(source_ref="old.zip", content_hash="1" * 64, status="done", **common),
            Review(source_ref="run.zip", content_hash="2" * 64, status="running", **common),
        ])
        db.commit()
        sessions.purge(db)
        left = {r.source_ref for r in db.query(Review).filter(Review.owner == "ttl-visitor-0000007")}
    finally:
        db.close()
    assert left == {"run.zip"}


def test_session_end_works_even_when_the_demo_password_is_on(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_password", "letmein")
    assert client.post("/api/session/end", json={"visitor_id": "gus-visitor-0000008"}).status_code == 204
    assert client.get("/api/reviews", headers=ALICE).status_code == 401


def test_old_databases_get_the_owner_column(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/old.db")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE reviews (id VARCHAR(36) PRIMARY KEY, source_type VARCHAR(10), source_ref VARCHAR(500), "
                          "content_hash VARCHAR(64), status VARCHAR(10), attempts INTEGER, error TEXT, findings JSON, docs JSON, "
                          "stats JSON, created_at DATETIME, finished_at DATETIME)"))
    ensure_schema(eng)
    assert "owner" in {c["name"] for c in inspect(eng).get_columns("reviews")}
