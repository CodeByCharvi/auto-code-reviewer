"""Auto Code Reviewer API."""
import hashlib
import hmac
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import jobs
from .config import settings
from .db import Base, engine, get_db
from .models import Review
from .schemas import GithubReviewRequest, ReviewDetail, ReviewSummary
from .security import UnsafeInput, validate_github_url


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    jobs.recover_interrupted()
    yield


app = FastAPI(title="Auto Code Reviewer", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])


OPEN_PATHS = {"/api/health", "/api/config"}


@app.middleware("http")
async def demo_gate(request: Request, call_next):
    """If DEMO_PASSWORD is set, every other /api call needs it (header, or ?key= for downloads)."""
    if settings.demo_password and request.url.path.startswith("/api/") and request.url.path not in OPEN_PATHS:
        supplied = request.headers.get("x-demo-key") or request.query_params.get("key") or ""
        if not hmac.compare_digest(supplied.encode(), settings.demo_password.encode()):
            return JSONResponse({"detail": "Wrong or missing demo password"}, status_code=401)
    return await call_next(request)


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


def _existing(db: Session, content_hash: str) -> Review | None:
    """Duplicate-job prevention: reuse a queued, running or finished review of identical input."""
    return db.scalars(
        select(Review).where(Review.content_hash == content_hash, Review.status != "failed")
        .order_by(Review.created_at.desc())
    ).first()


def _enqueue(db: Session, source_type: str, ref: str, content_hash: str) -> tuple[Review, bool]:
    dup = _existing(db, content_hash)
    if dup:
        return dup, False
    review = Review(source_type=source_type, source_ref=ref, content_hash=content_hash)
    db.add(review)
    db.commit()
    jobs.submit(review.id)
    db.refresh(review)
    return review, True


@app.post("/api/reviews", response_model=ReviewSummary, status_code=202)
async def create_review_from_zip(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Upload a ZIP of source code. Identical uploads return the existing review."""
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(400, "Upload a .zip file")
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
    if not data.startswith(b"PK"):
        raise HTTPException(400, "The file is not a valid ZIP archive")
    content_hash = hashlib.sha256(data).hexdigest()
    existing = _existing(db, content_hash)
    if existing:  # identical upload: reuse the result and do not touch the disk
        return existing
    jobs.upload_path(content_hash).write_bytes(data)
    review, _ = _enqueue(db, "zip", (file.filename or "upload.zip")[:200], content_hash)
    return review


@app.post("/api/reviews/github", response_model=ReviewSummary, status_code=202)
def create_review_from_github(body: GithubReviewRequest, db: Session = Depends(get_db)):
    """Review a public GitHub repository by URL."""
    try:
        url = validate_github_url(body.url)
    except UnsafeInput as exc:
        raise HTTPException(400, str(exc)) from exc
    review, _ = _enqueue(db, "github", url, hashlib.sha256(url.lower().encode()).hexdigest())
    return review


@app.get("/api/reviews", response_model=list[ReviewSummary])
def list_reviews(db: Session = Depends(get_db)):
    """Review history, newest first."""
    return db.scalars(select(Review).order_by(Review.created_at.desc()).limit(100)).all()


def _get(db: Session, review_id: str) -> Review:
    review = db.get(Review, review_id)
    if not review:
        raise HTTPException(404, "Review not found")
    return review


@app.get("/api/reviews/{review_id}", response_model=ReviewDetail)
def get_review(review_id: str, db: Session = Depends(get_db)):
    """Status, stats and findings for one review."""
    r = _get(db, review_id)
    return ReviewDetail(**ReviewSummary.model_validate(r).model_dump(), findings=r.findings or [],
                        doc_names=sorted((r.docs or {}).keys()))


@app.get("/api/reviews/{review_id}/docs/{name}", response_class=PlainTextResponse)
def get_doc(review_id: str, name: str, db: Session = Depends(get_db)):
    """Download one generated document as Markdown."""
    r = _get(db, review_id)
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
