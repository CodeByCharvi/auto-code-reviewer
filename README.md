# Auto Code Reviewer + Technical Document Generator

Upload a ZIP of source code (or paste a public GitHub URL) and get back a ranked list of bugs, security
issues and leaked secrets, plus a **README, API reference, architecture summary and review report**
generated from the code itself.

**Live demo:** https://auto-code-reviewer.onrender.com (password on request)

![Review results for a sample project](docs/screenshot.png)

*A review of the bundled sample project: findings are sorted worst-first, with the file, line and tool that raised each one.*

## What it does

- **Finds problems.** Runs [ruff](https://docs.astral.sh/ruff/) (bugs), [bandit](https://bandit.readthedocs.io/) (security) and a built-in secrets scan (AWS keys, private keys, hardcoded passwords).
- **Writes the docs.** Reads the project structure and Python AST to produce a README, an API reference (including FastAPI routes), an architecture summary and a review report, all downloadable as Markdown.
- **Optional AI summary.** Set `ANTHROPIC_API_KEY` and the generated README opens with a short plain-English summary of what to fix first. Off by default; failures never break a review.
- **Safe on untrusted input.** Uploaded code is only read and analyzed, never executed.

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React + TypeScript] -->|upload ZIP / GitHub URL| API[FastAPI]
    API -->|create job| DB[(SQLite or PostgreSQL)]
    API -->|submit| W[Worker threads]
    W --> A[ruff + bandit + secrets scan]
    W --> D[Doc generator<br/>AST + repo layout]
    W -.optional.-> L[LLM summary]
    A --> DB
    D --> DB
    DB --> API --> U
```

1. The API validates the upload, hashes it, and records a job. An identical upload returns the existing review instead of repeating the work.
2. A worker safely extracts the ZIP (or shallow-clones the repo) into a temporary folder, runs the analyzers, generates the docs, saves everything, and deletes the folder.
3. The dashboard polls until the job finishes, then shows findings and documents.

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy |
| Analysis | ruff, bandit, custom secrets scanner, Python `ast` |
| Data | SQLite by default, PostgreSQL via `DATABASE_URL` |
| Testing | pytest (backend), Vitest + Testing Library (frontend) |
| DevOps | Docker, Docker Compose, GitHub Actions, Render blueprint |

## Security design

- **Archive safety:** blocks path traversal (zip-slip), symlinks, oversized archives, zip bombs and excessive file counts.
- **Input validation:** only `https://github.com/owner/repo` URLs are accepted; git runs with prompts disabled, no shell, and a timeout. Upload size is capped.
- **No code execution:** analyzers read files; nothing from an upload is ever run.
- **Retries only when useful:** transient failures retry; unsafe input fails immediately.
- **Access control for public demos:** set `DEMO_PASSWORD` and every API call except health/config needs it.
- **Secrets stay out of the repo:** configuration is read from environment variables; `.env` is git-ignored.
- Containers run as a non-root user.

## Run it locally

Requires Python 3.12+, Node 20+ and git.

```bash
# backend  ->  http://localhost:8000/docs
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload

# frontend (second terminal)  ->  http://localhost:5173
cd frontend
npm install
npm run dev
```

Try it with a ZIP of any Python project.

### Docker

```bash
cp .env.example .env             # then edit the values
docker compose up --build        # http://localhost:8080 (frontend + API + PostgreSQL)
```

## Deploy

The root `Dockerfile` builds the frontend and serves it from the API as one container, and `render.yaml` is a ready-made [Render](https://render.com) blueprint. Step-by-step instructions are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/app.db` | Database connection (PostgreSQL URLs are accepted) |
| `DEMO_PASSWORD` | *(empty = open)* | Shared password for a public demo |
| `ANTHROPIC_API_KEY` | *(empty = off)* | Enables the AI summary |
| `LLM_MODEL` | `claude-sonnet-4-6` | Model used for the summary |
| `MAX_UPLOAD_MB` / `MAX_UNZIPPED_MB` / `MAX_FILES` | `20` / `100` / `5000` | Upload safety limits |
| `MAX_ATTEMPTS` | `3` | Retries for transient failures |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed browser origins in development |

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/reviews` | Upload a ZIP and start a review |
| `POST` | `/api/reviews/github` | Review a public GitHub repo (`{"url": "..."}`) |
| `GET` | `/api/reviews` | Review history |
| `GET` | `/api/reviews/{id}` | Status, stats and findings |
| `GET` | `/api/reviews/{id}/docs/{name}` | Download a generated Markdown document |
| `GET` | `/api/health` | Liveness check |

Interactive docs are served at `/docs` when running locally.

## Tests

```bash
cd backend && pytest -q          # 22 tests: API, security, analysis, doc generation, demo gate
cd frontend && npm test          # 4 tests: password gate, review page, tabs, error state
```

GitHub Actions runs lint, tests and the frontend build on every push.

## Project layout

```text
backend/app/     FastAPI app: main.py (routes), jobs.py, analysis.py, docgen.py, security.py, llm.py
backend/tests/   pytest suite
frontend/src/    React + TypeScript dashboard
docs/            screenshot and deployment guide
Dockerfile       single-container build used for deployment
docker-compose.yml   local stack with PostgreSQL
render.yaml      Render blueprint
```

## Known limitations and next steps

- Python gets the deepest analysis; JavaScript/TypeScript support (ESLint) is not wired in yet.
- Jobs run in an in-process thread pool. For heavy traffic, move to a queue (SQS or Celery) with separate workers; the runner in `jobs.py` is the only place that would change.
- Reports are stored in the database; moving large artifacts to S3 is a planned improvement.
- Tables are created at startup; add Alembic migrations before changing the schema in production.
- On free hosting tiers the demo sleeps when idle and may lose saved reviews on restart.
