"""Job runner: thread pool locally. Swap `submit` for Celery/SQS later without touching the rest."""
import logging
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from .analysis import analyze
from .config import settings
from .db import SessionLocal
from .docgen import generate_docs
from .llm import summarize
from .models import Review
from .security import UnsafeInput, safe_extract_zip

log = logging.getLogger("jobs")
_pool = ThreadPoolExecutor(max_workers=settings.worker_threads)


# Only what git needs to run on Linux and Windows. Secrets such as API keys are deliberately not passed on.
_GIT_ENV_KEYS = ("PATH", "SYSTEMROOT", "SystemRoot", "SYSTEMDRIVE", "WINDIR", "USERPROFILE", "HOME", "TEMP", "TMP", "TMPDIR",
                 "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
                 "SSL_CERT_FILE", "SSL_CERT_DIR", "GIT_SSL_CAINFO")


def _git_env() -> dict:
    env = {k: os.environ[k] for k in _GIT_ENV_KEYS if k in os.environ}
    env.setdefault("PATH", "/usr/bin:/bin:/usr/local/bin")
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https")
    return env


def upload_path(content_hash: str) -> Path:
    return settings.upload_dir / f"{content_hash}.zip"


def submit(review_id: str) -> None:
    if settings.inline_jobs:
        process_review(review_id)
    else:
        _pool.submit(process_review, review_id)


def _materialize(review: Review, workdir: Path) -> Path:
    if review.source_type == "zip":
        safe_extract_zip(upload_path(review.content_hash), workdir)
    else:
        proc = subprocess.run(
            ["git", "-c", "core.longpaths=true", "-c", "core.symlinks=false", "-c", "protocol.file.allow=never",
             "clone", "--depth", "1", "--single-branch", "--no-tags", "--quiet", review.source_ref, str(workdir / "repo")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, check=False, env=_git_env(),
        )
        if proc.returncode != 0:
            lines = (proc.stderr or "").strip().splitlines()
            raise RuntimeError("git clone failed (is the repository public?)" + (f": {lines[-1][:200]}" if lines else ""))
    entries = [p for p in workdir.iterdir() if p.name != "__MACOSX"]
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else workdir


def recover_interrupted() -> int:
    """At startup, a review still marked queued/running was cut off by a restart: fail it clearly."""
    db = SessionLocal()
    try:
        stuck = db.scalars(select(Review).where(Review.status.in_(["queued", "running"]))).all()
        for r in stuck:
            r.status = "failed"
            r.error = "The server restarted while this review was running. Please upload it again."
            r.finished_at = datetime.now(timezone.utc)
        db.commit()
        return len(stuck)
    finally:
        db.close()


def process_review(review_id: str) -> None:
    db = SessionLocal()
    review = None
    try:
        review = db.get(Review, review_id)
        if review is None:
            return
        last_error = ""
        for attempt in range(1, settings.max_attempts + 1):
            review.status, review.attempts = "running", attempt
            db.commit()
            workdir = Path(tempfile.mkdtemp(prefix="review-"))
            try:
                root = _materialize(review, workdir)
                result = analyze(root)
                findings = result["findings"]
                name = review.source_ref.rsplit("/", 1)[-1].removesuffix(".zip") or "repository"
                docs, stats = generate_docs(root, name, findings)
                summary = summarize(name, stats, findings)
                if summary:
                    docs, stats = generate_docs(root, name, findings, summary)
                stats["warnings"] = result["warnings"]
                stats["noise_removed"] = result["raw_count"] - len(findings)
                review.findings, review.docs, review.stats = findings, docs, stats
                review.status, review.error = "done", None
                review.finished_at = datetime.now(timezone.utc)
                db.commit()
                return
            except UnsafeInput as exc:  # bad input: retrying cannot help
                last_error = str(exc)
                break
            except Exception as exc:  # transient: retry with exponential backoff
                log.exception("review %s attempt %s failed", review_id, attempt)
                last_error = str(exc) or exc.__class__.__name__
                if attempt < settings.max_attempts and settings.retry_backoff > 0:
                    time.sleep(settings.retry_backoff * 2 ** (attempt - 1))
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
        review.status, review.error = "failed", last_error
        review.finished_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        # Results live in the database, so the uploaded ZIP is no longer needed.
        if review is not None and review.source_type == "zip":
            upload_path(review.content_hash).unlink(missing_ok=True)
        db.close()
