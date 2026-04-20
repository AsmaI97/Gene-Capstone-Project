# Frontend API Integration Guide

## Purpose

This document maps frontend behavior to backend endpoints, including auth expectations and special response handling.

## Base URL

- Local backend base URL: `http://localhost:8000` (default in `frontend/api-config.js`)
- Production: set `window.SEHHATI_API_BASE` in `frontend/api-config.js` to your deployed API (e.g. Railway HTTPS URL)
- `frontend/app.html` defines `const API` from `window.SEHHATI_API_BASE` after loading `api-config.js`

## Auth Contract

- Protected routes require `Authorization: Bearer <access_token>`.
- Frontend stores `access_token`, `refresh_token`, and `user_id` in local storage.
- On token expiry (`401`), frontend should:
  1. call refresh endpoint,
  2. store new access token,
  3. retry original request.

## Endpoint Map Used By Frontend

### Authentication

- `POST /auth/signup`
- `POST /auth/signin`
- `POST /auth/refresh`
- `POST /auth/password-reset/request`
- `POST /auth/password-reset/confirm`
- `GET /auth/me`

### Medications

- `GET /medications/{user_id}`
- `POST /medications/{user_id}`
- `DELETE /medications/{user_id}/{medication_id}`
- `GET /medications/{user_id}/adherence/today`
- `POST /medications/{user_id}/adherence`
- `PATCH /medications/{user_id}/{medication_id}/refill`

### Symptoms

- `GET /symptoms/{user_id}`
- `POST /symptoms/{user_id}`

### Family History

- `GET /family/{user_id}`
- `POST /family/{user_id}`
- `PATCH /family/{user_id}/{condition_id}`

### Lab Records and Extraction

- `GET /records/{user_id}`
- `POST /records/{user_id}`
- `POST /records/{user_id}/extract` (multipart form-data upload)

### Context and Insights

- `GET /context/{user_id}`
- `GET /insights/{user_id}`
- `POST /insights/run/{user_id}`
- `PATCH /insights/{insight_id}/dismiss`

### AI Chat

- `GET /ai/chat/suggestions/{user_id}`
- `GET /ai/chat/history/{user_id}`
- `POST /ai/chat/{user_id}`

### Doctor Report

- `GET /reports/doctor/{user_id}/pdf`

## Response Handling Notes

- Most endpoints return JSON payloads.
- Doctor report PDF endpoint returns binary bytes:
  - read as blob,
  - preview/download via browser object URL.
- AI/chat and insights responses may include structured evidence references and should be rendered with readable formatting.

## Error Handling Expectations

- Validate `user_id` ownership errors (`403`) and show a session/account mismatch message.
- Handle `401` via refresh-and-retry flow.
- Display friendly fallback text for backend Arabic/English error messages.
- For long-running tasks (extraction, AI operations), always keep progress UI visible.

## Integration Checklist For New Frontend Work

1. Confirm endpoint path and method in this file before coding.
2. Ensure bearer token is included for protected routes.
3. Handle empty states and non-200 responses.
4. For uploads, send multipart form-data (not JSON).
5. For PDF, do blob workflow instead of JSON parsing.
