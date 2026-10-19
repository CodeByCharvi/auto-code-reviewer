from .conftest import SAMPLE, make_zip


def _upload(client, files=SAMPLE, name="demo.zip"):
    return client.post("/api/reviews", files={"file": (name, make_zip(files), "application/zip")})


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_zip_review_end_to_end(client):
    r = _upload(client)
    assert r.status_code == 202
    rid = r.json()["id"]
    detail = client.get(f"/api/reviews/{rid}").json()
    assert detail["status"] == "done"
    assert detail["stats"]["routes"] == 1
    assert any(f["tool"] == "secrets" for f in detail["findings"])
    assert "REVIEW_REPORT.md" in detail["doc_names"]
    doc = client.get(f"/api/reviews/{rid}/docs/API_REFERENCE.md")
    assert doc.status_code == 200 and "/ping" in doc.text


def test_duplicate_upload_returns_same_review(client):
    files = {"a/x.py": "print('dup')\n"}
    first = _upload(client, files).json()["id"]
    second = _upload(client, files).json()["id"]
    assert first == second


def test_rejects_non_zip(client):
    r = client.post("/api/reviews", files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/api/reviews", files={"file": ("a.zip", b"hello", "application/zip")})
    assert r.status_code == 400


def test_zip_slip_review_fails_without_retry(client):
    r = _upload(client, {"../evil.py": "x=1\n"}, name="evil.zip")
    detail = client.get(f"/api/reviews/{r.json()['id']}").json()
    assert detail["status"] == "failed" and detail["attempts"] == 1
    assert "Unsafe path" in detail["error"]


def test_github_validation(client):
    assert client.post("/api/reviews/github", json={"url": "https://evil.com/a/b"}).status_code == 400


def test_list_and_404(client):
    assert len(client.get("/api/reviews").json()) >= 1
    assert client.get("/api/reviews/nope").status_code == 404
    assert client.get("/api/reviews/nope/docs/README.md").status_code == 404
