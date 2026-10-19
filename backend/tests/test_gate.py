import pytest

from app.config import settings


@pytest.fixture
def gated():
    settings.demo_password = "letmein"
    yield
    settings.demo_password = ""


def test_open_endpoints_stay_open(client, gated):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/config").json() == {"protected": True}


def test_blocked_without_password(client, gated):
    assert client.get("/api/reviews").status_code == 401
    assert client.get("/api/reviews", headers={"x-demo-key": "wrong"}).status_code == 401


def test_allowed_with_password_header_or_query(client, gated):
    assert client.get("/api/reviews", headers={"x-demo-key": "letmein"}).status_code == 200
    assert client.get("/api/auth/check?key=letmein").status_code == 200


def test_no_gate_when_unset(client):
    assert client.get("/api/config").json() == {"protected": False}
    assert client.get("/api/reviews").status_code == 200


def test_postgres_url_is_normalised(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h:5432/d")
    from app.config import Settings
    assert Settings().database_url == "postgresql+psycopg2://u:p@h:5432/d"
