from types import SimpleNamespace

from app import jobs


def test_git_env_keeps_what_git_needs_and_drops_secrets(monkeypatch):
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    monkeypatch.setenv("DEMO_PASSWORD", "pw")
    env = jobs._git_env()
    assert env["SYSTEMROOT"] == r"C:\Windows" and "PATH" in env
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_ALLOW_PROTOCOL"] == "https"
    assert "ANTHROPIC_API_KEY" not in env and "DEMO_PASSWORD" not in env


def test_clone_failure_shows_the_real_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=128, stderr="x\nfatal: repository not found\n"))
    review = SimpleNamespace(source_type="github", source_ref="https://github.com/a/b", content_hash="x")
    try:
        jobs._materialize(review, tmp_path)
    except RuntimeError as exc:
        assert "repository not found" in str(exc) and "public" in str(exc)
    else:
        raise AssertionError("expected a failure")
