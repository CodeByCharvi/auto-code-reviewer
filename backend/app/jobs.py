"""Job runner: thread pool locally. Swap `submit` for Celery/SQS later without touching the rest."""
import logging
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .analysis import run_analysis
from .config import settings
from .db import SessionLocal
from .docgen import generate_docs
from .llm import summarize
from .models import Review
from .security import UnsafeInput, safe_extract_zip

log = logging.getLogger("jobs")
_pool = ThreadPoolExecutor(max_workers=settings.worker_threads)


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
            ["git", "clone", "--depth", "1", "--single-branch", "--no-tags", review.source_ref, str(workdir / "repo")],
            capture_output=True, text=True, timeout=180, check=False,
            env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"},
        )
        if proc.returncode != 0:
            raise RuntimeError("git clone failed (is the repository public?)")
    entries = [p for p in workdir.iterdir() if p.name != "__MACOSX"]
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else workdir


def process_review(review_id: str) -> None:
    db = SessionLocal()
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
                findings = run_analysis(root)
                name = review.source_ref.rsplit("/", 1)[-1].removesuffix(".zip") or "repository"
                _, pre_stats = generate_docs(root, name, findings)
                docs, stats = generate_docs(root, name, findings, summarize(name, pre_stats, findings))
                review.findings, review.docs, review.stats = findings, docs, stats
                review.status, review.error = "done", None
                review.finished_at = datetime.now(timezone.utc)
                db.commit()
                return
            except UnsafeInput as exc:  # bad input: retrying cannot help
                last_error = str(exc)
                break
            except Exception as exc:  # transient: retry
                log.exception("review %s attempt %s failed", review_id, attempt)
                last_error = str(exc) or exc.__class__.__name__
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
        review.status, review.error = "failed", last_error
        review.finished_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()
