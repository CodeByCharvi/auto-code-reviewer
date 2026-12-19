import os
from pathlib import Path

JSTOOLS_DEFAULT = Path(__file__).resolve().parent.parent / "jstools"


class Settings:
    def __init__(self) -> None:
        db = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
        # Hosts often hand out postgres:// URLs; SQLAlchemy needs an explicit driver.
        for prefix in ("postgres://", "postgresql://"):
            if db.startswith(prefix):
                db = "postgresql+psycopg2://" + db[len(prefix):]
        self.database_url = db
        # Shared password for a public demo. Empty = no gate (local dev).
        self.demo_password = os.getenv("DEMO_PASSWORD", "")
        # Built frontend, served by the API in the single-container deployment.
        self.static_dir = Path(os.getenv("STATIC_DIR", "./static"))
        self.upload_dir = Path(os.getenv("UPLOAD_DIR", "./data/uploads"))
        self.max_upload_mb = int(os.getenv("MAX_UPLOAD_MB", "20"))
        self.max_unzipped_mb = int(os.getenv("MAX_UNZIPPED_MB", "100"))
        self.max_files = int(os.getenv("MAX_FILES", "5000"))
        self.max_attempts = int(os.getenv("MAX_ATTEMPTS", "3"))
        # Public-mode limits: each visitor only sees their own reviews.
        self.session_ttl_minutes = int(os.getenv("SESSION_TTL_MINUTES", "60"))
        self.leave_grace_seconds = int(os.getenv("LEAVE_GRACE_SECONDS", "90"))
        self.cleanup_interval = int(os.getenv("CLEANUP_INTERVAL_SECONDS", "30"))
        self.max_reviews_per_visitor = int(os.getenv("MAX_REVIEWS_PER_VISITOR", "5"))
        self.max_active_jobs = int(os.getenv("MAX_ACTIVE_JOBS", "8"))
        self.jstools_dir = Path(os.getenv("JSTOOLS_DIR", str(JSTOOLS_DEFAULT)))
        self.retry_backoff = float(os.getenv("RETRY_BACKOFF_SECONDS", "2"))
        self.tool_timeout = int(os.getenv("TOOL_TIMEOUT_SECONDS", "120"))
        # Run jobs synchronously (used by tests); otherwise a thread pool is used.
        self.inline_jobs = os.getenv("INLINE_JOBS", "0") == "1"
        self.worker_threads = int(os.getenv("WORKER_THREADS", "2"))
        # Optional LLM explanations. Empty key = feature off.
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.llm_model = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
        self.cors_origins = [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
            if o.strip()
        ]


settings = Settings()
