# Capstone Project Vault

This repository contains a health-focused web app with:

- FastAPI backend (`main.py`, `backend/app/*`)
- Single-file frontend SPA (`frontend/app.html`)
- AI pipelines for extraction, chat, insights, and doctor report generation

## Quick Start

1. Create and activate your Python virtual environment.
2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Create `.env` from `.env.example` and fill required values.
4. Run backend:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

5. Run frontend:

```powershell
cd frontend
python -m http.server 5500
```

6. Open `http://localhost:5500/app.html`.

## Documentation Index

- [Deploy without GitHub (Railway + Netlify CLI)](docs/deploy-without-github.md)
- [Health chat routing (selective RAG)](docs/health-chat-routing.md)
- [Backend recap (post-cleanup)](docs/backend-recap.md)
- [Full application architecture](docs/application-architecture.md)
- [Frontend onboarding guide](docs/frontend.md)
- [Frontend API integration map](docs/frontend-api.md)
- [Local development and troubleshooting](docs/local-dev.md)
- [Original PRD and feature plan](docs/initial_prd.plan.md)

## Project Layout

- `main.py` — FastAPI entrypoint, router mounting, schedulers
- `backend/app/api/` — API aggregation and auth dependencies
- `backend/app/features/` — feature route modules
- `backend/app/domain/` — shared enums and Pydantic schemas
- `backend/app/repositories/` — Supabase data access layer
- `backend/app/pipeline/` — model orchestration pipelines
- `backend/app/services/` — model engines and background logic
- `frontend/app.html` — full frontend (HTML/CSS/JS in one file)
- `frontend/api-config.js` — backend base URL for local and production static hosting
- `railway.toml` / `netlify.toml` — optional deploy-without-GitHub config (see `docs/deploy-without-github.md`)
- `docs/` — onboarding and project docs

## Frontend Developer First Steps

1. Read [docs/frontend.md](docs/frontend.md) for architecture and code map.
2. Read [docs/frontend-api.md](docs/frontend-api.md) before changing API integration.
3. Start with UI features in `frontend/app.html` and validate with live backend data.
4. Use [docs/local-dev.md](docs/local-dev.md) when setup or runtime issues happen.