# Health chat routing (selective RAG)

The chat pipeline classifies each user message before calling retrieval:

1. **emergency_or_high_risk** — Rule-based keywords (EN/AR). Returns a short urgent-care message. No LLM answer, no vector search.
2. **non_health** — Rule-based off-topic signals or router LLM. Short refusal (rotated phrasing). No retrieval.
3. **general_health** — Educational answer via OpenAI using `chat_prompt_general.txt`. No personal context is sent; **no retrieval**.
4. **patient_specific_health** — If the user has labs or medications, runs `retrieve()` then OpenAI with `chat_prompt.txt` (RAG). If they have no labs and no meds, returns an **insufficient records** message (no retrieval).

## Environment

See `.env.example`:

- `OPENAI_API_KEY` — required for embeddings, router, and chat completions.
- `OPENAI_CHAT_BASE_URL` — chat + router base URL (default `https://api.openai.com/v1`). **Not** the same as `OPENAI_BASE_URL` when the latter points at Groq (or another host) for the VLM: chat always uses this setting or the OpenAI default, never the VLM base URL.
- `OPENAI_EMBED_BASE_URL` — optional; defaults to `https://api.openai.com/v1` for `text-embedding-3-small` (RAG indexing and retrieval).
- `OPENAI_CHAT_MODEL` — default `gpt-4o`.
- `CHAT_ROUTER_MODEL` — default `gpt-4o-mini` (JSON route classification when rules do not decide).
- `RAG_MIN_SIMILARITY` — minimum cosine similarity to keep a retrieved chunk (records without a score are kept).
- `CHAT_ROUTE_DEBUG` — `1` / `true` to add a `debug` object with route metadata on chat responses.

## API response fields

Successful chat responses include:

- `route` — one of the four labels above.
- `retrieval_used` — `true` only for patient RAG path with retrieval invoked.
- `classifier_source` — `rules`, `llm`, or `fallback`.
- `response_type` — e.g. `emergency_escalation`, `non_health_refusal`, `general_health`, `patient_rag`, `insufficient_records_for_patient`.

## Example queries

| Query | Expected route | Retrieval |
|-------|----------------|-----------|
| Chest pain and I cannot breathe | emergency_or_high_risk | No |
| Write me a poem | non_health | No |
| What is vitamin D? | general_health | No |
| Summarize my lab results | patient_specific_health | Yes (if labs/meds exist) |

## Run locally

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
pytest -q
```

Structured logs: logger name `health_chat.routing`, event field `chat_route`.

## Further reading

- Implementation checklist: [health-chat-routing-implementation.md](health-chat-routing-implementation.md)
