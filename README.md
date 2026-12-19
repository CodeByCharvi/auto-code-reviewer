# Auto Code Reviewer + Technical Document Generator

[![CI](https://github.com/CodeByCharvi/auto-code-reviewer/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeByCharvi/auto-code-reviewer/actions)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![ESLint](https://img.shields.io/badge/ESLint-4B32C3?logo=eslint&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

Upload a ZIP of source code, or paste a public GitHub link. In seconds you get a **severity-ranked list of bugs, security
weaknesses and leaked secrets**, plus a **README, API reference and architecture summary** written from the code itself.
Nothing from an upload is ever executed.

**Live demo:** https://YOUR-APP.onrender.com &nbsp;|&nbsp; **Overview PDF:** [docs/Auto-Code-Reviewer-Overview.pdf](docs/Auto-Code-Reviewer-Overview.pdf)

![Review results](docs/screenshot.png)

## At a glance

| | |
|---|---|
| **Checks** | Python (ruff, bandit), JavaScript and TypeScript (ESLint + security plugin), secrets in any text file |
| **Generates** | README, API reference, architecture summary, review report (Markdown) |
| **Safe by design** | Zip-slip, zip-bomb and URL checks; analyzers only read files; per-visitor private reviews |
| **Measured** | 130 findings from 9 open-source repos labeled by hand: precision 14%, then 77% after filtering noise (same sample, see [Evaluation](#evaluation)) |
| **Quality** | 59 backend tests, CI on every push, one Docker image, deployed on Render |

## Architecture

![Architecture](docs/architecture.png)

| Component | Role | Where |
|---|---|---|
| Browser UI | Upload, live status, filters, document viewer, menu and page transitions | `backend/static/index.html` |
| API | Validation, per-visitor privacy, limits, optional password | `backend/app/main.py` |
| Job runner | Thread pool, retries with backoff, restart recovery | `backend/app/jobs.py` |
| Analysis engine | ruff, bandit, ESLint, secrets scan, noise filter, duplicate merge | `backend/app/analysis.py`, `backend/jstools/` |
| Document generator | README, API reference, architecture, report | `backend/app/docgen.py` |
| Safety helpers | Safe unzip, GitHub URL checks | `backend/app/security.py` |
| Sessions | Owner of each review, who left, what to delete | `backend/app/sessions.py` |
| Optional AI summary | Short summary of what to fix first (off unless `ANTHROPIC_API_KEY` is set) | `backend/app/llm.py` |

## Life of a review

![Lifecycle](docs/lifecycle.png)

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as FastAPI
    participant W as Worker
    participant D as Database
    U->>A: POST /api/reviews (ZIP) with private tab ID
    A->>A: validate, hash, check limits
    A->>D: create review (queued)
    A-->>U: 202 + review id
    A->>W: submit job
    W->>W: safe extract, run analyzers, generate docs
    W->>D: save findings, docs, stats (done)
    loop every 1.5 seconds
        U->>A: GET /api/reviews/{id}
        A-->>U: status, then findings
    end
    U->>A: tab closes: POST /api/session/end
    A->>D: delete this visitor's reviews after a grace period
```

## Analysis engine

![Pipeline](docs/pipeline.png)

| Tool | Looks for | Languages |
|---|---|---|
| ruff | Syntax errors, undefined names, unused imports, bug patterns | Python |
| bandit | Weak hashing, shell injection, SQL from strings, unsafe YAML | Python |
| ESLint + eslint-plugin-security | Undefined variables, `eval`, shell commands from input, unsafe `require` | JavaScript, TypeScript |
| Secrets scan | AWS keys, private keys, hardcoded passwords (placeholders ignored) | Any text file |

A tool that times out or prints unreadable output adds a **visible warning** to the review instead of silently reporting nothing.

## Evaluation

![Evaluation](docs/evaluation.png)

I labeled a random sample of 15 findings from each of 9 public repositories (6 popular Python libraries, 3 intentionally
vulnerable apps), 130 in total. Raw precision was **14%**, mostly style rules, `assert` statements and test files.
After removing noisy rules, precision on the same sample was **77%** (17 real of 22). Method, labels and caveats:
[`backend/evaluation/results/results.md`](backend/evaluation/results/results.md).

> **Read carefully.** Precision only, not recall. The filter was designed after seeing these labels, so 77% is optimistic.
> One labeler, with AI assistance. JavaScript accuracy is not measured yet.

Reproduce or extend it:

```bash
cd backend
python -m evaluation.collect repos.txt --per-repo 15   # clone, scan, write labels.csv
python -m evaluation.score labels.csv --times scan_times.csv
```

## Security and privacy

- **Archives:** path traversal, symlinks, 20 MB upload, 100 MB expanded size and 5,000 file limits.
- **URLs:** only `https://github.com/owner/repo`; git runs without a shell or prompts, with a timeout and a stripped environment.
- **No code execution:** analyzers read files only.
- **Private by default:** each browser tab gets a random ID, sees only its own reviews, and they are deleted when the tab closes (60 minute backup expiry).
- **Abuse limits:** 5 reviews per visitor, 8 running jobs. Optional shared password via `DEMO_PASSWORD`.

The tab ID is not a login. It stops casual snooping, not a determined attacker, so use sample projects on the public demo.

## Run it locally

Requires Python 3.12+, Node 20+ and git.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
(cd jstools && npm ci)             # ESLint for JavaScript and TypeScript
uvicorn app.main:app --reload      # http://localhost:8000 (UI) and /docs (API)
```

If port 8000 is blocked on Windows, add `--port 8001`.

**Docker:** `docker compose up --build` (frontend, API and PostgreSQL), or build the single-container image from the root `Dockerfile`.

## Deploy

The root `Dockerfile` builds one image (Python and Node) that serves the UI and API. `render.yaml` is a ready Render blueprint.
Step by step: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/app.db` | Database (PostgreSQL URLs accepted) |
| `DEMO_PASSWORD` | empty (open) | Optional shared password |
| `ANTHROPIC_API_KEY` | empty (off) | Enables the AI summary |
| `MAX_UPLOAD_MB`, `MAX_UNZIPPED_MB`, `MAX_FILES` | 20, 100, 5000 | Upload safety limits |
| `MAX_REVIEWS_PER_VISITOR`, `MAX_ACTIVE_JOBS` | 5, 8 | Abuse limits |
| `SESSION_TTL_MINUTES`, `LEAVE_GRACE_SECONDS` | 60, 90 | When private reviews are deleted |
| `TOOL_TIMEOUT_SECONDS`, `MAX_ATTEMPTS` | 120, 3 | Analyzer timeout, retries |

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/reviews` | Upload a ZIP and start a review |
| `POST` | `/api/reviews/github` | Review a public repo (`{"url": "..."}`) |
| `GET` | `/api/reviews` | This visitor's reviews |
| `GET` | `/api/reviews/{id}` | Status, stats, findings, warnings |
| `GET` | `/api/reviews/{id}/docs/{name}` | Download a generated Markdown document |
| `POST` | `/api/session/end` | Tab closed: schedule deletion |
| `GET` | `/api/health`, `/api/config` | Health check, password-required flag |

## Tests

```bash
cd backend && pytest -q            # 59 tests: API, security, analysis, docs, privacy, evaluation tools, encoding, git, JavaScript
```

GitHub Actions runs lint, backend tests (with ESLint installed) and the earlier React app's tests and build on every push.

## Project layout

```text
backend/app/          FastAPI app: main, jobs, analysis, docgen, security, sessions, llm
backend/static/       The current UI: one HTML file
backend/jstools/      ESLint toolchain used to review JavaScript and TypeScript
backend/evaluation/   Precision measurement tools, labeled results, sample project
backend/tests/        pytest suite
frontend/             Earlier React version of the UI (kept for reference, still tested in CI)
docs/                 Diagrams, overview PDF, deployment guide
Dockerfile            Single-container image used for deployment
```

## Limitations and next steps

| Limitation | Next step |
|---|---|
| Deep analysis only for Python, JavaScript, TypeScript | Add Semgrep for many more languages |
| Accuracy measured for Python only; precision only | Label JavaScript repos and a fresh Python set; estimate recall on known-vulnerable projects |
| Jobs run in threads inside the web server | Queue (SQS or Celery) with separate workers; the runner is isolated in `jobs.py` |
| SQLite on a free host loses reviews on restart | PostgreSQL and migrations |
| Privacy is per browser tab, no accounts | Login and an owner per review |
| Free tier sleeps when idle, 512 MB memory | Always-on plan for real traffic |
