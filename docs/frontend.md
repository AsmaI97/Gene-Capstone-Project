# Frontend Onboarding Guide

## Purpose

This guide helps a frontend developer start contributing quickly by explaining the current frontend architecture, where code lives, and how to make safe changes.

## Current Frontend Architecture

- The frontend is a single-page app in one file: `frontend/app.html`.
- It uses plain HTML, CSS, and JavaScript (no React/Vite/Webpack in this repo).
- The app is RTL-first with Arabic-focused UI copy.
- The frontend talks to FastAPI; base URL is `window.SEHHATI_API_BASE` in `frontend/api-config.js` (default `http://localhost:8000`).

## File Map: `frontend/app.html`

- **`<style>` block**: design tokens, layout system, reusable component styles.
- **HTML structure**: auth screen, app shell, navigation sidebar, page containers, modals.
- **`<script>` block**: app state, API helpers, auth logic, page loaders, event handlers.

## Runtime Flow (Frontend)

1. Page loads and initializes app state.
2. If token exists in local storage, app attempts authenticated flow.
3. Navigation triggers view loading functions.
4. Data is fetched via API helpers and rendered into sections.
5. Some long-running operations (like extraction) show progress checklist updates.

## State and Auth Model

- `localStorage` stores:
  - `user_id`
  - `access_token`
  - `refresh_token`
- API helper includes bearer token when available.
- On `401`, refresh flow is attempted, then the request retries.
- Many backend endpoints are user-scoped; URL `user_id` must match token owner.

## Where To Implement Changes

- **Visual/UI changes**: style and HTML sections in `frontend/app.html`.
- **Data integrations**: API helper calls and per-feature loaders in script section.
- **New views**: add route entry, topbar mapping, render function, and navigation item.
- **Error/empty states**: update feature renderers for no-data and failed-request behavior.

## Backend Modules Frontend Developers Should Know

- `main.py` — app entrypoint and router mounting.
- `backend/app/features/` — all HTTP endpoints grouped by feature.
- `backend/app/api/auth_dependencies.py` — bearer token validation behavior.
- `backend/app/domain/schemas.py` — canonical typed payloads used by pipelines.

## Contribution Workflow

1. Run backend and frontend locally (see `docs/local-dev.md`).
2. Confirm baseline behavior before changing UI.
3. Implement small, scoped changes and validate each affected feature.
4. Test auth, loading, success, empty, and error states.
5. Keep integration paths aligned with `docs/frontend-api.md`.

## Common Pitfalls

- Assuming a frontend framework exists: this codebase is currently single-file SPA.
- Forgetting token refresh handling when adding custom fetch logic.
- Sending wrong `user_id` in endpoint paths.
- Treating PDF response as JSON instead of blob.
- Ignoring CORS or wrong backend port during local run.
