# Backend recap — after repo cleanup

This note is for backend developers who onboarded before the refactor. It explains **where code moved**, **how layers fit together**, and **how to extend the API** without fighting imports or folder layout.

---

## What changed (high level)

- **Monolithic API file** was split into **one router file per feature** under `backend/app/features/`, named `*_routes.py` (not one subfolder per feature).
- The old `backend/app/models/` tree was renamed to **`backend/app/domain/`** (enums + shared Pydantic schemas only).
- **Doctor report (Model 4)** logic was split consistently: HTTP in `features/model4_routes.py`, business logic in `services/model4_doc_report/`, DB helpers in `repositories/doc_report_repo.py`, payloads/types in `domain/schemas.py`.
- **Package markers** (`__init__.py`) were added so imports behave like a normal Python package.
- Each source file should have a short **header comment** (purpose + who uses it).

If you still have bookmarks to `api/routes.py` as the only place with endpoints: that file is now an **aggregator**; real handlers live under `features/`.

---

## How to run and import paths

- Run the API from the **repository root**: `python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000`.
- `main.py` prepends `backend/` to `sys.path`, then imports `backend.app...`. Inside `backend/app`, routes and services use **`from app....`** (e.g. `from app.features.auth_routes import router`).

Do **not** assume `app` resolves if you run random scripts from `backend/` without the same path setup; prefer running through `main.py` or tests that mirror that layout.

---

## Router mounting (two-tier)

| Mount in `main.py` | Module | Prefix / role |
|--------------------|--------|----------------|
| `app.include_router(router)` | `backend/app/api/routes.py` | **Core** feature routers (no global prefix on the aggregator). |
| `app.include_router(doctor_report_router)` | `features/model4_routes.py` | `prefix="/reports"` — doctor preview + PDF. |
| `app.include_router(chat_router)` | `features/chat_routes.py` | `prefix="/ai"` — RAG chat + embeddings + history. |

The **aggregator** (`api/routes.py`) only includes:

`auth`, `records`, `medications`, `symptoms`, `family`, `insights`, `context`.

**Reports** and **AI chat** are mounted separately in `main.py` for historical clarity; behavior is the same as any other `APIRouter`.

---

## Directory map (where does my code go?)

| Path | Responsibility |
|------|------------------|
| `main.py` | FastAPI app, CORS, **scheduler loops** (reminders + nightly insights), includes routers. |
| `backend/app/api/routes.py` | **Only** `include_router(...)` for core features. |
| `backend/app/api/auth_dependencies.py` | `HTTPBearer`, `get_current_user_id`, `require_same_user`, JWT validation via Supabase. |
| `backend/app/features/*_routes.py` | **HTTP layer** for a feature: path handlers, `Depends`, `HTTPException`, call services/repos. |
| `backend/app/features/common.py` | Shared helpers (e.g. `supabase_auth_request` for Auth REST, `trigger_insights_refresh`). |
| `backend/app/domain/models.py` | Enums (e.g. lab status, family member). |
| `backend/app/domain/schemas.py` | Pydantic models shared across API + pipelines (including doctor report payloads). |
| `backend/app/repositories/` | **Supabase I/O** — `data_repo.py` (patient context, lab insert, etc.), `doc_report_repo.py` (report inputs). |
| `backend/app/services/` | **Business / AI** implementations, grouped by model: |
| `services/model1_extraction/` | VLM lab extraction (image/PDF normalize, mask, parse, validate, store). |
| `services/model2_rag/` | RAG chat (retriever, context builder, LLM, validation). |
| `services/model3_insights/` | Insight generation / dedupe / reasoning helpers used by pipelines. |
| `services/model4_doc_report/` | Doctor report JSON + **fpdf2** PDF. |
| `services/reminder_engine.py` | Medication reminder dispatch (scheduler calls it). |
| `services/insights_scheduler.py` | Nightly insights window (scheduler calls it). |
| `backend/app/pipeline/` | **Orchestration** — `chat_pipeline.py`, `insights_pipeline.py` glue services + repos. |

---

## “Model 1–4” quick reference

- **Model 1** — Lab report extraction (`model1_extraction`, used from `records_routes`).
- **Model 2** — RAG chat (`model2_rag` + `chat_pipeline`, `chat_routes`).
- **Model 3** — Proactive insights (`model3_insights` + `insights_pipeline`, `insights_routes` + schedulers).
- **Model 4** — Doctor visit report (`model4_doc_report` + `model4_routes`).

---

## Auth patterns (don’t skip this)

- **Sign-in** uses Supabase Auth REST (`common.supabase_auth_request`) for password grant; **refresh** uses the same helper.
- Protected routes take `current_user_id: str = Depends(get_current_user_id)`.
- Any `{user_id}` in the path should be checked with **`require_same_user(user_id, current_user_id)`** so users cannot read each other’s data.

---

## Adding a new endpoint (checklist)

1. Prefer a new handler in the right **`features/<area>_routes.py`**, or add a file `features/foo_routes.py` and **`include_router`** it from `api/routes.py` (or `main.py` if it needs a dedicated prefix).
2. Put **DB access** in `repositories/`, not in the route file.
3. Put **non-trivial logic** in `services/` or `pipeline/`.
4. Put **request/response shapes** in `domain/schemas.py` if shared; otherwise small `BaseModel` classes can live next to the route module.
5. Reuse **`get_current_user_id`** / **`require_same_user`** for anything user-specific.

---

## Docs and deeper architecture

- **[application-architecture.md](application-architecture.md)** — stack, diagrams, data flow.
- **[local-dev.md](local-dev.md)** — env, ports, common errors.
- **[frontend-api.md](frontend-api.md)** — path inventory from the client’s perspective.

If something still “used to be in one file” and you cannot find it, search the repo for the **route path** (e.g. `/records/`) or the **old function name** — it should land in the matching `*_routes.py` or a `services/` module.
