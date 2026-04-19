# Application Architecture

## Purpose

This document explains the full system: tech stack, major components, and how data flows through the application.

## System Summary

Capstone Project Vault is a health management web application with:

- A single-page frontend (`frontend/app.html`)
- A FastAPI backend (`main.py`, `backend/app/*`)
- Supabase for authentication and storage
- AI pipelines for:
  - Model 1: lab report extraction (VLM)
  - Model 2: health chat (RAG + LLM)
  - Model 3: proactive insights
  - Model 4: doctor report generation (PDF)

## Tech Stack

### Frontend

- HTML/CSS/JavaScript (single-file SPA)
- Browser `fetch` API
- `localStorage` for session tokens and user id

### Backend

- Python
- FastAPI + Uvicorn
- Pydantic schemas and enums (`backend/app/domain`)
- Background scheduler loops inside `main.py`

### Data and Auth

- Supabase Auth for signup/signin/token validation/refresh
- Supabase PostgREST access via Supabase Python client
- Core tables used by app logic:
  - `users`
  - `lab_records`
  - `medications`
  - `symptoms`
  - `family_conditions`
  - `insights`
  - `chat_messages`
  - `conditions` (for doctor report payload)

### AI and Document Processing

- OpenAI + Anthropic integrations (via backend services)
- YAML/Jinja2 prompt and template support
- Pillow for image processing/privacy masking
- FPDF2 for backend PDF generation

## High-Level Component Map

```mermaid
flowchart LR
  Frontend["Frontend SPA\nfrontend/app.html"] -->|HTTP JSON/Multipart| FastAPI["FastAPI App\nmain.py"]
  FastAPI --> Routes["Feature Routers\nbackend/app/features"]
  Routes --> Repos["Repositories\nbackend/app/repositories"]
  Repos --> Supabase["Supabase\nAuth + Database"]
  Routes --> Pipelines["Pipelines\nchat_pipeline + insights_pipeline"]
  Pipelines --> Services["AI Services\nmodel1/2/3/4"]
  Services --> Providers["LLM/VLM Providers"]
  Services --> Supabase
```

## Backend Layer Responsibilities

### Entrypoint

- `main.py`
  - Creates FastAPI app
  - Configures CORS
  - Mounts routers
  - Starts reminder and nightly insights loops

### API Layer

- `backend/app/api/routes.py`: aggregates core feature routers
- `backend/app/api/auth_dependencies.py`: bearer auth dependencies and user guard helpers

### Feature Routes

- `backend/app/features/auth_routes.py`: auth + user profile flows
- `backend/app/features/records_routes.py`: lab CRUD and extraction upload
- `backend/app/features/medications_routes.py`: medication/adherence/refill flows
- `backend/app/features/symptoms_routes.py`: symptom logging/retrieval
- `backend/app/features/family_routes.py`: family history and risk-related updates
- `backend/app/features/insights_routes.py`: insights list/run/dismiss
- `backend/app/features/context_routes.py`: assembled context endpoint
- `backend/app/features/chat_routes.py`: AI chat endpoints
- `backend/app/features/model4_routes.py`: doctor report preview/PDF

### Domain Models

- `backend/app/domain/models.py`: enums
- `backend/app/domain/schemas.py`: typed request/response/domain structures

### Repositories

- `backend/app/repositories/data_repo.py`: Supabase reads/writes for pipelines and context
- `backend/app/repositories/doc_report_repo.py`: report-specific data assembly queries

### Pipelines

- `backend/app/pipeline/chat_pipeline.py`: orchestrates context -> retrieval -> LLM -> message persistence
- `backend/app/pipeline/insights_pipeline.py`: orchestrates context -> reasoning -> validation -> dedup -> save

### Services

- `backend/app/services/model1_extraction/*`: VLM extraction/parsing/validation
- `backend/app/services/model2_rag/*`: context building, retrieval, LLM answer generation, output validation
- `backend/app/services/model3_insights/*`: reasoning, validation, deduplication
- `backend/app/services/model4_doc_report/*`: report payload + PDF rendering
- `backend/app/services/reminder_engine.py`: medication reminder dispatch logic
- `backend/app/services/insights_scheduler.py`: nightly run window logic

## Key Runtime Flows

### 1) Authenticated Request Flow

```mermaid
sequenceDiagram
  participant UI as Frontend
  participant API as FastAPI Route
  participant Auth as auth_dependencies
  participant SB as Supabase Auth/DB

  UI->>API: Request with Bearer token
  API->>Auth: get_current_user_id()
  Auth->>SB: Validate token
  SB-->>Auth: user_id
  Auth-->>API: Authorized user_id
  API->>SB: Query/Mutate data
  SB-->>API: Result
  API-->>UI: JSON response
```

### 2) Lab Extraction Flow (Model 1)

1. Frontend uploads lab image (`multipart/form-data`) to `POST /records/{user_id}/extract`.
2. Route calls `extract_convert_store_lab_report`.
3. Service masks private regions, calls VLM provider, parses and validates structured results.
4. Validated records are inserted into `lab_records`.
5. Insights refresh may be triggered.

### 3) Chat Flow (Model 2)

1. Frontend calls `POST /ai/chat/{user_id}`.
2. `chat_pipeline` builds user context from repository data.
3. Retriever selects relevant context snippets.
4. LLM engine generates answer with evidence references.
5. User and assistant messages persist to `chat_messages`.
6. Response returns answer + citations + findings.

### 4) Insights Flow (Model 3)

1. Triggered manually (`/insights/run/{user_id}`), by events, or nightly scheduler.
2. Pipeline checks longitudinal preconditions.
3. Runs reasoning engine, validates outputs, removes duplicates.
4. Saves new insights to `insights` table.

### 5) Doctor Report Flow (Model 4)

1. Frontend requests preview or PDF endpoint.
2. Report repository gathers profile/conditions/medications/labs/family/insights.
3. Service builds `DoctorReportPayload`.
4. PDF renderer returns binary PDF bytes for download/preview.

## Frontend-Backend Integration Model

- Frontend is stateful in-browser and directly consumes backend endpoints.
- Access and refresh tokens are managed in frontend JS.
- `user_id` in path parameters must match authenticated user.
- Most responses are JSON; doctor report endpoint returns blob/PDF.

## Configuration and Environment

Primary runtime configuration is loaded from `.env`:

- `SUPABASE_URL`
- `SUPABASE_KEY`
- Provider/model keys for extraction/chat/insights services
- Optional model tuning and image processing settings

Use `.env.example` as the template and keep `.env` local only.

## Operational Notes

- CORS in `main.py` is currently permissive (`*`) for local development.
- Scheduler loops run every 60 seconds and decide whether to execute work.
- API includes a debug endpoint for insight pipeline diagnostics:
  - `POST /insights/run/{user_id}/debug`

## Related Documentation

- [Frontend onboarding](frontend.md)
- [Frontend API integration](frontend-api.md)
- [Local development guide](local-dev.md)
- [Product requirements and planning](initial_prd.plan.md)
