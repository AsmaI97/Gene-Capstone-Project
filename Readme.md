<!-- # Capstone Project Vault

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
4. Use [docs/local-dev.md](docs/local-dev.md) when setup or runtime issues happen. -->

<div align="center">

# 🧬 جين · Gene

### Personal Health Vault

**Your health data, unified. Your patterns, surfaced. Your doctor, informed.**

_Capstone Project — Tuwaiq Academy Bootcamp 2026_

</div>

---

## 📖 Overview

Gene (جين) is an AI-powered personal health management system built for Saudi users. It consolidates fragmented health data — lab reports, medications, symptoms, and family history — into a single intelligent record, then applies four AI models to surface meaningful patterns, answer health questions, and generate professional doctor reports.

**Core principle:** Gene provides _insights_, never _diagnoses_. Every AI response cites real records and frames findings as patterns worth discussing with a clinician — never as medical conclusions.

---

## ✨ Features

| Feature                      | Description                                                                                    |
| ---------------------------- | ---------------------------------------------------------------------------------------------- |
| 🔬 **Lab Report Extraction** | Upload a photo or PDF — Gene reads it with Vision AI, extracts all values, and flags abnormals |
| 💬 **AI Health Chat**        | Ask Gene about your results in Arabic — answers grounded exclusively in your real records      |
| 📈 **Health Insights**       | Automatic time-series analysis: trends, medication correlations, hereditary risk patterns      |
| 💊 **Medication Tracking**   | Daily adherence, refill reminders, dosage history                                              |
| 🧬 **Family History**        | Hereditary risk scoring based on family conditions and age-of-onset                            |
| 🌡️ **Symptom Log**           | Timestamped symptom tracking with severity levels                                              |
| 📄 **Doctor Report**         | One-click professional PDF report ready to share with your physician                           |

---

## 🤖 AI Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Model 1 — VLM (Llama 4 Scout / Groq)                  │
│  Lab report image → structured JSON → Supabase          │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Model 2 — RAG Chat (GPT-4o / OpenAI)                  │
│  User question → Semantic Search → Cited Arabic answer  │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Model 3 — Insights (Claude Sonnet / Anthropic)         │
│  Full health timeline → Patterns, trends, risk alerts   │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│  Model 4 — Doctor Report (Claude Sonnet / Anthropic)    │
│  All data → Professional Arabic PDF for physician       │
└─────────────────────────────────────────────────────────┘
```

| Model         | Technology                | Key Features                                                      |
| ------------- | ------------------------- | ----------------------------------------------------------------- |
| VLM           | Llama 4 Scout (Groq)      | PDF → PNG rendering, selective PII masking, multi-page merge      |
| RAG Chat      | GPT-4o (OpenAI)           | pgvector cosine similarity, top-6 retrieval, citation enforcement |
| Insights      | Claude Sonnet (Anthropic) | Time-series reasoning, temporal correlations, family linkage      |
| Doctor Report | Claude Sonnet (Anthropic) | Formal medical Arabic, structured PDF via fpdf2                   |

---

## 🏗️ System Architecture

```
User Browser
     ↓
Netlify (Frontend — app.html + landing.html)
     ↓ HTTPS API calls
Railway (Backend — FastAPI + uvicorn)
     ↓
Supabase (PostgreSQL + pgvector + Auth)
     ↓
Groq / OpenAI / Anthropic APIs
```

---

## 📁 Project Structure

```
capstone-project-vault-1/
├── backend/
│   ├── app/
│   │   ├── features/               ← Route handlers
│   │   │   ├── auth_routes.py
│   │   │   ├── records_routes.py
│   │   │   ├── medications_routes.py
│   │   │   ├── symptoms_routes.py
│   │   │   ├── family_routes.py
│   │   │   ├── insights_routes.py
│   │   │   ├── chat_routes.py
│   │   │   ├── context_routes.py
│   │   │   └── model4_routes.py
│   │   ├── services/
│   │   │   ├── model1_extraction/  ← VLM pipeline
│   │   │   │   ├── vlm_engine.py
│   │   │   │   ├── pdf_redaction.py
│   │   │   │   ├── parser.py
│   │   │   │   └── validator.py
│   │   │   ├── model2_rag/         ← Chat + RAG
│   │   │   │   ├── llm_engine.py
│   │   │   │   ├── retriever.py
│   │   │   │   ├── context_builder.py
│   │   │   │   └── output_validator.py
│   │   │   ├── model3_insights/    ← Insights engine
│   │   │   │   ├── reasoning_engine.py
│   │   │   │   ├── deduplicator.py
│   │   │   │   └── validator.py
│   │   │   └── model4_doc_report/  ← Doctor PDF
│   │   ├── pipeline/
│   │   │   └── chat_pipeline.py    ← RAG orchestration
│   │   ├── repositories/
│   │   │   └── data_repo.py        ← Supabase queries
│   │   ├── domain/
│   │   │   └── schemas.py          ← Pydantic models
│   │   └── prompts/                ← System prompts
│   │       ├── chat_prompt.txt
│   │       └── chat_prompt_general.txt
│   └── tests/
├── frontend/
│   ├── app.html                    ← Full SPA (8 screens)
│   ├── landing.html                ← Marketing page
│   └── api-config.js               ← API base URL
├── .env
├── .env.example
├── railway.toml
└── netlify.toml
```

---

## 🗄️ Database Schema

| Table                  | Purpose                                 |
| ---------------------- | --------------------------------------- |
| `users`                | User profiles (name, age, gender)       |
| `lab_records`          | Lab reports with results (JSONB)        |
| `medications`          | Medications with dose and frequency     |
| `medication_adherence` | Daily taken/skipped log                 |
| `symptoms`             | Symptom log with severity               |
| `family_conditions`    | Hereditary conditions per family member |
| `insights`             | AI-generated health patterns            |
| `chat_messages`        | Conversation history                    |
| `record_embeddings`    | pgvector embeddings for semantic search |

---

## 🔌 API Reference

### Authentication

```http
POST   /auth/signup
POST   /auth/signin
POST   /auth/refresh
GET    /auth/me
POST   /auth/password-reset/request
POST   /auth/password-reset/confirm
```

### Lab Records

```http
GET    /records/{user_id}
POST   /records/{user_id}/extract        # Upload lab report (VLM)
GET    /records/{user_id}/{record_id}
```

### Medications

```http
GET    /medications/{user_id}
POST   /medications/{user_id}
GET    /medications/{user_id}/adherence/today
POST   /medications/{med_id}/adherence
PATCH  /medications/{med_id}/refill
DELETE /medications/{med_id}
```

### Symptoms & Family

```http
GET  /symptoms/{user_id}
POST /symptoms/{user_id}
GET  /family/{user_id}
POST /family/{user_id}
```

### Insights

```http
GET   /insights/{user_id}
PATCH /insights/{ins_id}/dismiss
POST  /insights/run/{user_id}
```

### AI & Reports

```http
POST /ai/chat/{user_id}                  # Chat with Gene
POST /ai/embeddings/index/{user_id}      # Rebuild embeddings
GET  /ai/chat/suggestions/{user_id}
GET  /ai/chat/history/{user_id}
GET  /context/{user_id}
GET  /reports/doctor/{user_id}/preview
GET  /reports/doctor/{user_id}/pdf
```

---

## ⚙️ Local Development

### Prerequisites

- Python 3.12+
- Supabase project (PostgreSQL + pgvector extension enabled)
- API keys: OpenAI, Anthropic, Groq

### 1 — Clone & Install

```bash
git clone https://github.com/your-org/capstone-project-vault-1.git
cd capstone-project-vault-1/backend
pip install -r requirements.txt
```

### 2 — Configure Environment

Copy `.env.example` to `.env` and fill in:

```env
# Database
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_KEY=eyJ...

# Chat & Embeddings (OpenAI)
OPENAI_API_KEY=sk-...
OPENAI_CHAT_BASE_URL=https://api.openai.com/v1
OPENAI_CHAT_MODEL=gpt-4o
CHAT_ROUTER_MODEL=gpt-4o-mini

# Insights & Doctor Report (Anthropic)
CLAUDE_API_KEY=sk-ant-...

# VLM — Lab Extraction (Groq)
GROQ_API_KEY=gsk_...
VLM_MODEL=meta-llama/llama-4-scout-17b-16e-instruct
OPENAI_BASE_URL=https://api.groq.com/openai/v1
```

### 3 — Run Backend

```bash
uvicorn app.main:app --reload
# API at http://localhost:8000
# Docs at http://localhost:8000/docs
```

### 4 — Run Frontend

```bash
cd frontend
python -m http.server 3000
# Open http://localhost:3000/app.html
```

### 5 — Build Embeddings (first run)

```bash
curl -X POST "http://localhost:8000/ai/embeddings/index/{your_user_id}" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

---

## 🚀 Deployment

### Backend — Railway

```toml
# railway.toml
[build]
builder = "nixpacks"

[deploy]
startCommand = "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
```

Set all `.env` variables in Railway Dashboard → Variables.

### Frontend — Netlify

```toml
# netlify.toml
[build]
  publish = "frontend"
```

> **Critical:** `frontend/api-config.js` must be:
>
> ```js
> window.GENE_API_BASE = "https://lessgenegreater-production.up.railway.app";
> // No trailing slash. Must include https://
> ```

---

## 👥 Team

| Member                | Role            | Focus Areas                                                                                                                        |
| --------------------- | --------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| **Alanoud Alqahtani** | AI & Backend    | Model 2 (RAG Chat), Model 3 (Insights Engine), Backend development, system architecture, AI models modifications, and file updates |
| **Asma Alarfaj**      | AI & Deployment | Model 1 (VLM extraction), Model 4 (Doctor Report), deployment setup                                                                |
| **Faisal Balkhair**   | AI & Database   | Model 2 (RAG Chat), Model 3 (Insights Engine), database design & integration                                                       |

---

<div align="center">

**Gene · جين — Personal Health Vault**

Tuwaiq Academy — Capstone 2026 · Alanoud · Asma · Faisal

</div>
