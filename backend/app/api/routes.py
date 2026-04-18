"""
File: routes.py
Purpose: Central API router aggregator for feature route modules.
Used by: `main.py` to mount core backend HTTP endpoints.
"""

from fastapi import APIRouter

from app.features.auth_routes import router as auth_router
from app.features.context_routes import router as context_router
from app.features.family_routes import router as family_router
from app.features.insights_routes import router as insights_router
from app.features.medications_routes import router as medications_router
from app.features.records_routes import router as records_router
from app.features.symptoms_routes import router as symptoms_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(records_router)
router.include_router(medications_router)
router.include_router(symptoms_router)
router.include_router(family_router)
router.include_router(insights_router)
router.include_router(context_router)
