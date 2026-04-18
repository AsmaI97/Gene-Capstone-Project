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
import asyncio

# يضيف backend/ للـ path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.app.api.routes import router
from backend.app.api.doctor_report import router as doctor_report_router
from backend.app.api.model2_routes import model2_router
from backend.app.services.reminder_engine import dispatch_due_medication_reminders
from backend.app.services.insights_scheduler import run_due_nightly_insights

app = FastAPI(title="Sehhati API", version="1.0")
app.state.reminder_scheduler_task = None
app.state.insights_scheduler_task = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(doctor_report_router)
app.include_router(model2_router)

@app.get("/")
def root():
    return {"status": "ok", "message": "Sehhati API"}


async def _reminder_scheduler_loop():
    while True:
        try:
            dispatch_due_medication_reminders(source="scheduler")
        except Exception as exc:
            print(f"[reminder-scheduler] dispatch failed: {exc}")
        await asyncio.sleep(60)


async def _insights_scheduler_loop():
    while True:
        try:
            result = run_due_nightly_insights()
            if result.get("ran"):
                print(f"[insights-scheduler] nightly run completed: {result.get('result', {})}")
        except Exception as exc:
            print(f"[insights-scheduler] tick failed: {exc}")
        await asyncio.sleep(60)


@app.on_event("startup")
async def start_reminder_scheduler():
    if app.state.reminder_scheduler_task is None:
        app.state.reminder_scheduler_task = asyncio.create_task(_reminder_scheduler_loop())
        print("[reminder-scheduler] started (checks every 60s)")
    if app.state.insights_scheduler_task is None:
        app.state.insights_scheduler_task = asyncio.create_task(_insights_scheduler_loop())
        print("[insights-scheduler] started (daily run around 02:00 local time)")


@app.on_event("shutdown")
async def stop_reminder_scheduler():
    task = app.state.reminder_scheduler_task
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        print("[reminder-scheduler] stopped")
    app.state.reminder_scheduler_task = None
    insights_task = app.state.insights_scheduler_task
    if insights_task:
        insights_task.cancel()
        try:
            await insights_task
        except asyncio.CancelledError:
            pass
        print("[insights-scheduler] stopped")
    app.state.insights_scheduler_task = None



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