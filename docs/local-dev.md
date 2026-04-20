# Local Development Guide

## Purpose

Step-by-step setup and troubleshooting for running backend and frontend locally.

## Prerequisites

- Python installed
- Virtual environment created (`.venv`)
- Dependencies installed from `requirements.txt`

## Environment Setup

1. Copy `.env.example` to `.env`.
2. Fill required keys:
   - Supabase URL and key
   - LLM/VLM provider keys used by the project
3. Keep `.env` local only (do not commit secrets).

## Run Backend

From repository root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Backend URL: `http://localhost:8000`

## Run Frontend

Open another terminal:

```powershell
cd frontend
python -m http.server 5500
```

Frontend URL: `http://localhost:5500/app.html`

## Quick Verification

1. Open frontend URL.
2. Create/sign in with account.
3. Confirm dashboard loads user data without auth errors.
4. Test one API-backed action (for example add medication).

## Common Issues and Fixes

### 1) `401 Unauthorized` on requests

- Check if `access_token` exists in local storage.
- Verify refresh token flow works and updates token.
- Re-login if tokens are invalid.

### 2) `403` on user-scoped routes

- Ensure URL uses the same `user_id` as logged-in token user.

### 3) Frontend cannot reach backend

- Confirm backend is running on port `8000`.
- Confirm `frontend/api-config.js` sets `window.SEHHATI_API_BASE` to `http://localhost:8000` (or your backend URL).

### 4) CORS errors in browser console

- Ensure frontend served from `http://localhost:5500`.
- Ensure backend CORS settings include your origin for non-default setups.

### 5) PDF report download fails

- Ensure frontend treats response as blob.
- Confirm endpoint is `GET /reports/doctor/{user_id}/pdf`.

### 6) Dependency import errors

- Reactivate venv and reinstall:

```powershell
pip install -r requirements.txt
```

## Recommended Daily Workflow

1. Pull latest changes.
2. Activate venv.
3. Run backend + frontend servers.
4. Develop and test one feature at a time.
5. Validate auth, empty state, success state, and error state before pushing.
