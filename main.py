# """
# main.py
# =======
# نقطة دخول FastAPI.
# """

# from fastapi import FastAPI
# from fastapi.middleware.cors import CORSMiddleware
# from app.api.routes import router

# app = FastAPI(title="Sehhati API", version="1.0")

# # ── CORS — يسمح للـ Frontend يتصل بالـ Backend ──────────
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],   # في الإنتاج حدّد الـ domain
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

# # ── Routes ───────────────────────────────────────────────
# app.include_router(router)


# @app.get("/")
# def root():
#     return {"status": "ok", "message": "Sehhati API"}


import sys
import os

# يضيف backend/ للـ path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.app.api.routes import router

app = FastAPI(title="Sehhati API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

@app.get("/")
def root():
    return {"status": "ok", "message": "Sehhati API"}



@app.post("/insights/run/{user_id}/debug")
def run_insights_debug(user_id: str):
    from backend.app.repositories.data_repo import get_patient_context
    from backend.app.services.model2_rag.assembler import assemble
    from backend.app.services.model3_insights.reasoning_engine import run_insight_reasoning
    from backend.app.services.model3_insights.validator import validate_findings
    from backend.app.services.model3_insights.deduplicator import deduplicate

    context = get_patient_context(user_id)
    context = assemble(context)
    raw     = run_insight_reasoning(context)
    valid, rejected = validate_findings(raw, context)
    unique, dupes   = deduplicate(valid, context.previous_insights)

    return {
        "raw":      len(raw),
        "valid":    len(valid),
        "rejected": [r["reason"] for r in rejected],
        "unique":   len(unique),
        "dupes":    len(dupes),
        "raw_findings": [f.summary_ar for f in raw],
    }