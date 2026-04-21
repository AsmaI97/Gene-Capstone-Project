# Health chat routing + selective RAG — implementation guide

This document contains the full implementation plan for branch `feat/health-chatbot-routing-selective-rag`.

**To apply automatically:** switch Cursor to **Agent** mode and ask: *Implement `docs/health-chat-routing-implementation.md` on branch feat/health-chatbot-routing-selective-rag.*

---

## 1. Git

```powershell
cd C:\Users\96650\Desktop\techprojects\capstone-project-vault-1
git checkout main
git pull
git checkout -b feat/health-chatbot-routing-selective-rag
```

---

## 2. New package `backend/app/services/health_chat/`

Create these files (content to be generated in Agent mode — too large to inline here safely). Structure:

| File | Role |
|------|------|
| `__init__.py` | Re-exports |
| `emergency_detector.py` | Regex EN/AR high-risk |
| `domain_rules.py` | non_health + patient_specific + general hints |
| `classifier.py` | `ChatRoute` enum, `classify_query()` rules-first then OpenAI JSON |
| `messages.py` | Pools for refusals / emergency / insufficient records |
| `routing_log.py` | `log_routing_decision(...)` structured logger |
| `response_format.py` | Post-checks per route (no fake citations in general, etc.) |

### `ChatRoute` values (exact)

- `emergency_or_high_risk`
- `non_health`
- `general_health`
- `patient_specific_health`

### Pipeline rules

1. Emergency detector first → fixed escalation message (pool of variants).
2. Rules: obvious `non_health` → refusal pool (many short EN messages; user asked variety).
3. Rules: `patient_specific` markers → `patient_specific_health`.
4. Rules: general health hints → `general_health`.
5. Else: OpenAI `gpt-4o-mini` JSON `{"route":"...", "confidence":0-1}`; if `confidence < 0.5` prefer `general_health` when message mentions body/health words else `non_health`.
6. **Never** call `retrieve()` unless route is `patient_specific_health`.
7. If `patient_specific_health` and user has no labs AND no meds → no retrieval; return `insufficient_records` policy message (no LLM or optional short LLM general disclaimer).

---

## 3. `llm_engine.py` — OpenAI only

- Replace Anthropic with `OpenAI` + `OPENAI_API_KEY`, `OPENAI_CHAT_BASE_URL` (default `https://api.openai.com/v1`), `OPENAI_CHAT_MODEL` (default `gpt-4o`).
- Two system prompts: `chat_prompt_general.txt`, `chat_prompt.txt` (personal/RAG).
- `ask(..., answer_mode="general_health"|"patient_specific_health")`.
- `json_object` response format.

---

## 4. `output_validator.py`

- `validate_chat_response(..., require_record_citations: bool)`.
- General: no required citations; `findings` must be `[]`.
- Patient: citations required as today.

---

## 5. `chat_pipeline.py`

- `build_context` → if no user: 404.
- **Remove** global gate that requires labs/meds for all chat.
- `classify_query(question)` → log routing.
- Branch: emergency / non_health / general / patient.
- Patient + no records → insufficient message.
- Patient + has records → `retrieve` → optional filter `similarity >= RAG_MIN_SIMILARITY` → `ask(patient)`.
- General → `ask(general)` with `retrieved=[]`.
- Response dict: `route`, `retrieval_used`, `classifier_source` (rules|llm), `debug` optional.

---

## 6. `chat_routes.py`

- Map new errors: `insufficient_records_for_patient`.
- Pass through `route` in JSON.

---

## 7. Environment (`.env.example`)

```
OPENAI_CHAT_BASE_URL=https://api.openai.com/v1
OPENAI_CHAT_MODEL=gpt-4o
CHAT_ROUTER_MODEL=gpt-4o-mini
RAG_MIN_SIMILARITY=0.0
```

Remove `anthropic` from `requirements.txt` if unused.

Add `pytest` for tests.

---

## 8. Tests `backend/tests/test_health_chat_routing.py`

- Emergency: "chest pain" → emergency, retrieval false.
- Non-health: "explain docker" → non_health.
- General: "what is vitamin d" → general_health, retrieval false.
- Patient: "summarize my lab results" → patient_specific (rules), retrieval true only if context mocked with data.

Use mocks for `retrieve` / OpenAI where needed.

---

## 9. README

Add link under Documentation Index to `docs/health-chat-routing.md` with routing table and run commands.

---

## 10. Example routing table

| Query | Route | Retrieval |
|-------|-------|-----------|
| Chest pain and shortness of breath | emergency | No |
| Write a poem | non_health | No |
| What is vitamin D | general_health | No |
| Does dehydration cause headache | general_health | No |
| What changed since my last test | patient_specific | Yes |
| Summarize my labs | patient_specific | Yes (if records exist) |

---

## 11. Local run

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
pytest backend/tests -q
```

---

**Note:** This file is a scaffold because **plan mode prevented writing Python sources**. Complete code should be applied in **Agent mode**.
