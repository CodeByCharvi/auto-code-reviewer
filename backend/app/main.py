"""Auto Code Reviewer API."""
import asyncio
import hashlib
import hmac
import json
import logging
import re
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import jobs, sessions
from .config import settings
from .db import SessionLocal, ensure_schema, get_db
from .models import Review
from .schemas import GithubReviewRequest, ReviewDetail, ReviewSummary
from .security import UnsafeInput, validate_github_url

log = logging.getLogger("app")
VISITOR_RE = re.compile(r"[A-Za-z0-9-]{8,64}")


def _purge_once() -> None:
    db = SessionLocal()
    try:
        sessions.purge(db)
    finally:
        db.close()


async def _cleanup_loop() -> None:
    while True:
        await asyncio.sleep(settings.cleanup_interval)
        try:
            await asyncio.to_thread(_purge_once)
        except Exception:
            log.exception("cleanup failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    ensure_schema()
    jobs.recover_interrupted()
    task = asyncio.create_task(_cleanup_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Auto Code Reviewer", version="0.3.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

OPEN_PATHS = {"/api/health", "/api/config", "/api/session/end"}


@app.middleware("http")
async def demo_gate(request: Request, call_next):
    """Optional shared password: if DEMO_PASSWORD is set, other /api calls need it (header or ?key=)."""
    if settings.demo_password and request.url.path.startswith("/api/") and request.url.path not in OPEN_PATHS:
        supplied = request.headers.get("x-demo-key") or request.query_params.get("key") or ""
        if not hmac.compare_digest(supplied.encode(), settings.demo_password.encode()):
            return JSONResponse({"detail": "Wrong or missing demo password"}, status_code=401)
    return await call_next(request)


def visitor(request: Request) -> str:
    """The random id the browser tab made for itself. Reviews are private to it."""
    vid = request.headers.get("x-visitor-id") or request.query_params.get("vid") or ""
    if not VISITOR_RE.fullmatch(vid):
        raise HTTPException(400, "Missing or invalid visitor id")
    sessions.touch(vid)
    return vid


@app.get("/api/config")
def public_config():
    """Tells the frontend whether it must ask for the demo password."""
    return {"protected": bool(settings.demo_password)}


@app.get("/api/auth/check")
def auth_check():
    """Returns 200 only when the demo password is right (the gate does the checking)."""
    return {"ok": True}


@app.get("/api/health")
def health():
    """Liveness probe used by Docker and the load balancer."""
    return {"status": "ok"}


@app.post("/api/session/end", status_code=204)
async def end_session(request: Request):
    """Sent by the browser when a tab is closed. Reviews are removed after a short grace period."""
    try:
        vid = json.loads(await request.body()).get("visitor_id", "")
    except (ValueError, AttributeError):
        vid = ""
    if isinstance(vid, str) and VISITOR_RE.fullmatch(vid):
        sessions.mark_leaving(vid)
    return Response(status_code=204)


def _existing(db: Session, content_hash: str, owner: str) -> Review | None:
    """Duplicate-job prevention, per visitor: reuse this visitor's queued, running or finished review."""
    return db.scalars(
        select(Review).where(Review.content_hash == content_hash, Review.owner == owner, Review.status != "failed")
        .order_by(Review.created_at.desc())
    ).first()


def _check_capacity(db: Session, owner: str) -> None:
    active = db.scalar(select(func.count()).select_from(Review).where(Review.status.in_(("queued", "running"))))
    if active >= settings.max_active_jobs:
        raise HTTPException(503, "The server is busy right now. Please try again in a minute.")
    mine = db.scalar(select(func.count()).select_from(Review).where(Review.owner == owner))
    if mine >= settings.max_reviews_per_visitor:
        raise HTTPException(429, f"You can keep up to {settings.max_reviews_per_visitor} reviews at a time. "
                                 "They are deleted when you leave.")


def _enqueue(db: Session, owner: str, source_type: str, ref: str, content_hash: str) -> Review:
    review = Review(owner=owner, source_type=source_type, source_ref=ref, content_hash=content_hash)
    db.add(review)
    db.commit()
    jobs.submit(review.id)
    db.refresh(review)
    return review


@app.post("/api/reviews", response_model=ReviewSummary, status_code=202)
async def create_review_from_zip(file: UploadFile = File(...), owner: str = Depends(visitor), db: Session = Depends(get_db)):
    """Upload a ZIP of source code. An identical upload by the same visitor returns the existing review."""
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(400, "Upload a .zip file")
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
    if not data.startswith(b"PK"):
        raise HTTPException(400, "The file is not a valid ZIP archive")
    content_hash = hashlib.sha256(data).hexdigest()
    existing = _existing(db, content_hash, owner)
    if existing:  # identical upload: reuse the result and do not touch the disk
        return existing
    _check_capacity(db, owner)
    jobs.upload_path(content_hash).write_bytes(data)
    return _enqueue(db, owner, "zip", (file.filename or "upload.zip")[:200], content_hash)


@app.post("/api/reviews/github", response_model=ReviewSummary, status_code=202)
def create_review_from_github(body: GithubReviewRequest, owner: str = Depends(visitor), db: Session = Depends(get_db)):
    """Review a public GitHub repository by URL."""
    try:
        url = validate_github_url(body.url)
    except UnsafeInput as exc:
        raise HTTPException(400, str(exc)) from exc
    content_hash = hashlib.sha256(url.lower().encode()).hexdigest()
    existing = _existing(db, content_hash, owner)
    if existing:
        return existing
    _check_capacity(db, owner)
    return _enqueue(db, owner, "github", url, content_hash)


@app.get("/api/reviews", response_model=list[ReviewSummary])
def list_reviews(owner: str = Depends(visitor), db: Session = Depends(get_db)):
    """This visitor's reviews, newest first. Other visitors' reviews are never listed."""
    return db.scalars(select(Review).where(Review.owner == owner).order_by(Review.created_at.desc()).limit(100)).all()


def _get(db: Session, review_id: str, owner: str) -> Review:
    review = db.get(Review, review_id)
    if not review or review.owner != owner:  # same answer for "missing" and "someone else's"
        raise HTTPException(404, "Review not found")
    return review


@app.get("/api/reviews/{review_id}", response_model=ReviewDetail)
def get_review(review_id: str, owner: str = Depends(visitor), db: Session = Depends(get_db)):
    """Status, stats and findings for one review."""
    r = _get(db, review_id, owner)
    return ReviewDetail(**ReviewSummary.model_validate(r).model_dump(), findings=r.findings or [],
                        doc_names=sorted((r.docs or {}).keys()))


@app.get("/api/reviews/{review_id}/docs/{name}", response_class=PlainTextResponse)
def get_doc(review_id: str, name: str, owner: str = Depends(visitor), db: Session = Depends(get_db)):
    """Download one generated document as Markdown."""
    r = _get(db, review_id, owner)
    if name not in (r.docs or {}):
        raise HTTPException(404, "Document not found")
    return PlainTextResponse(r.docs[name], media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- Serve the built React app when present (single-container deployment) ---
if settings.static_dir.is_dir():
    if (settings.static_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=settings.static_dir / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        candidate = (settings.static_dir / full_path).resolve()
        if full_path and settings.static_dir.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(settings.static_dir / "index.html")
