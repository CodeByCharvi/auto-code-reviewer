import hashlib
import json
import subprocess
from datetime import datetime, timezone

from app import analysis, jobs
from app.analysis import analyze
from app.db import SessionLocal
from app.docgen import analyze_repo
from app.models import Review
from evaluation.run_eval import evaluate
from evaluation.sample_project import write_sample

from .conftest import SAMPLE, make_zip


def _sample(tmp_path):
    return write_sample(tmp_path / "sample")


def test_credential_reported_once_even_when_two_tools_see_it(tmp_path):
    result = analyze(_sample(tmp_path))
    on_line = [f for f in result["findings"] if f["file"] == "app/config.py" and f["rule"] in ("B105", "hardcoded-password")]
    assert len(on_line) == 1 and on_line[0]["severity"] == "high"


def test_noise_is_removed_but_real_issues_stay(tmp_path):
    result = analyze(_sample(tmp_path))
    rules = {f["rule"] for f in result["findings"]}
    assert "B404" not in rules and not any(f["rule"] == "B101" for f in result["findings"])
    assert {"B324", "B602", "B608", "B506", "F821", "F401", "hardcoded-aws-key"} <= rules
    assert result["raw_count"] > len(result["findings"])


def test_env_style_names_are_caught_and_placeholders_are_not(tmp_path):
    (tmp_path / "a.py").write_text('ADMIN_PASSWORD = "realsecret99"\nDB_PASSWORD = "changeme"\nTOKEN = "${TOKEN_FROM_ENV}"\n')
    hits = [f for f in analyze(tmp_path)["findings"] if f["tool"] == "secrets"]
    assert [f["line"] for f in hits] == [1]


def test_huge_single_line_files_are_skipped_fast(tmp_path):
    (tmp_path / "min.js").write_text("a=" + "x" * 5000 + ';password="abcdefgh"')
    assert not [f for f in analyze(tmp_path)["findings"] if f["tool"] == "secrets"]


def test_timeout_is_reported_not_hidden(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    monkeypatch.setattr(analysis.subprocess, "run", boom)
    warnings = analyze(tmp_path)["warnings"]
    assert len(warnings) == 2 and all("timed out" in w for w in warnings)


def test_unreadable_tool_output_is_reported(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")
    monkeypatch.setattr(analysis, "_run", lambda name, cmd, cwd: ("garbage", None))
    assert all("could not be read" in w for w in analyze(tmp_path)["warnings"])


def test_evaluation_on_planted_sample(tmp_path):
    report = evaluate(_sample(tmp_path))
    assert report["labeled_flaws"] == 8
    assert report["recall"] == 1.0 and report["precision"] == 1.0
    assert report["after_cleanup"] < report["raw_tool_findings"]


def test_flask_and_express_routes_are_documented(tmp_path):
    flask_src = (
        "from flask import Flask\napp = Flask(__name__)\n\n"
        '@app.route("/a", methods=["POST"])\ndef a():\n    pass\n'
    )
    express_src = (
        "const app = require('express')();\n"
        "app.get('/users', (req, res) => {});\n"
        'router.post("/login", h);\n'
    )
    (tmp_path / "app.py").write_text(flask_src)
    (tmp_path / "server.js").write_text(express_src)
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"express": "^4", "cors": "^2"}}))
    info = analyze_repo(tmp_path)
    got = {(r["method"], r["path"]) for r in info["routes"]}
    assert got == {("POST", "/a"), ("GET", "/users"), ("POST", "/login")}
    assert info["js_deps"] == ["cors", "express"]


def test_review_reports_warnings_field_and_deletes_the_upload(client):
    data = make_zip(SAMPLE)
    r = client.post("/api/reviews", files={"file": ("w.zip", data, "application/zip")})
    detail = client.get(f"/api/reviews/{r.json()['id']}").json()
    assert detail["status"] == "done" and detail["stats"]["warnings"] == []
    assert not jobs.upload_path(hashlib.sha256(data).hexdigest()).exists()


def test_interrupted_reviews_are_failed_clearly_on_startup(client):
    db = SessionLocal()
    review = Review(
        owner="test-visitor-0001", source_type="zip", source_ref="x.zip", content_hash="f" * 64,
        status="running", created_at=datetime.now(timezone.utc),
    )
    db.add(review)
    db.commit()
    rid = review.id
    db.close()
    assert jobs.recover_interrupted() >= 1
    detail = client.get(f"/api/reviews/{rid}").json()
    assert detail["status"] == "failed" and "restarted" in detail["error"]


def test_style_rules_and_test_file_credentials_are_hidden(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text('password = "hunter2hunter2"\nassert 1 == 1\n')
    (tmp_path / "a.py").write_text("x = 1; y = 2\nimport os\n" + "z = '" + "q" * 100 + "'\n")
    rules = {(f["file"], f["rule"]) for f in analyze(tmp_path)["findings"]}
    assert ("a.py", "F401") in rules
    assert not any(r in ("E501", "E402", "B101", "hardcoded-password") for _, r in rules)
