# Deploy (Railway + Netlify)

Use this flow when you cannot connect GitHub to Railway or Netlify. You deploy from your laptop with the Railway CLI and Netlify CLI (or Netlify manual upload).

## Prerequisites

- Python 3.10+ locally for sanity checks

### Local preflight (before Railway)

From the repo root:

```bash
python3 -c "from main import app; print('backend_import_ok')"
```

If this fails, fix dependencies (`pip install -r requirements.txt`) before deploying.
- [Railway CLI](https://docs.railway.com/develop/cli) installed
- [Netlify CLI](https://docs.netlify.com/cli/get-started/) installed
- Supabase and AI keys ready (same as `.env.example`)

## 1) Backend on Railway (CLI)

From the **repository root** (where `main.py` and `requirements.txt` live):

1. `railway login`
2. `railway init` — create a new project or link an existing one
3. In the Railway dashboard (or CLI), set **Variables**:
   - `SUPABASE_URL`
   - `SUPABASE_KEY`
   - `OPENAI_API_KEY`
   - `GROQ_API_KEY` (preferred for VLM extraction)
   - `CLAUDE_API_KEY`
   - Optional: copy any extra keys from your local `.env` (VLM / PDF settings, etc.)
4. Start command is defined in [railway.toml](../railway.toml):
   - `python -m uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Deploy: `railway up`

After deploy, open the service **public URL** and verify:

- `GET /` returns `{"status":"ok","message":"Sehhati API"}`

Repeat `railway up` whenever you change backend code.

## 2) Frontend on Netlify

### A) Set API URL

Edit [frontend/api-config.js](../frontend/api-config.js) and set `window.GENE_API_BASE` to your Railway HTTPS base URL (no trailing slash), for example:

```javascript
window.GENE_API_BASE = 'https://your-service.up.railway.app';
```

[frontend/app.html](../frontend/app.html) loads this file before the main script and uses it as `API`.

### B) Deploy with Netlify CLI

From the **repository root**:

1. `netlify login`
2. `netlify init` — create/link a site (you can skip continuous Git integration)
3. Production deploy:

```bash
netlify deploy --dir=frontend --prod
```

[netlify.toml](../netlify.toml) sets `publish = "frontend"` so future CLI deploys can use `netlify deploy --prod` from root if the linked site matches.

### C) Deploy without CLI (drag-and-drop)

1. Set `api-config.js` as above.
2. Zip the `frontend` folder (or its contents).
3. In Netlify: **Sites** → your site → **Deploys** → drag the zip or use manual deploy if available.

## 3) Smoke test

1. Open your Netlify site at `/app.html`.
2. Sign up or sign in.
3. Confirm dashboard loads and one write action works (e.g. medication).
4. If something fails, check **Railway logs** for the backend error first.

## Operational notes

- **Schedulers:** `main.py` starts reminder and insights loops; use a Railway plan that keeps the process running (avoid aggressive sleep/free tiers for production-like behavior).
- **Single replica:** Multiple backend instances can duplicate scheduler work; use one instance unless you redesign scheduling.
- **CORS:** Backend currently allows broad origins; for production, restrict to your Netlify domain in `main.py`.

## Files involved

| File | Role |
|------|------|
| [railway.toml](../railway.toml) | Railway build + uvicorn start command |
| [netlify.toml](../netlify.toml) | Netlify publish directory = `frontend` |
| [frontend/api-config.js](../frontend/api-config.js) | Production backend URL for the SPA |
