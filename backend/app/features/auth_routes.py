"""
File: auth_routes.py
Purpose: Auth and profile endpoints (signup/signin/session/password reset/user profile).
Used by: `backend/app/api/routes.py` router aggregation and frontend auth screens.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.auth_dependencies import get_current_user_id, require_same_user
from app.features.common import supabase_auth_request
from app.repositories.data_repo import get_supabase

router = APIRouter()


class CreateUserRequest(BaseModel):
    name: str
    age: int
    gender: str


class AuthSignupRequest(BaseModel):
    email: str
    password: str
    name: str
    age: int
    gender: str


class AuthSigninRequest(BaseModel):
    email: str
    password: str


class AuthRefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequest(BaseModel):
    email: str
    redirect_to: Optional[str] = None


class PasswordResetConfirmRequest(BaseModel):
    access_token: str
    new_password: str


@router.post("/auth/signup")
def signup(body: AuthSignupRequest):
    sb = get_supabase()
    email = (body.email or "").strip()
    try:
        auth_res = sb.auth.sign_up({"email": email, "password": body.password})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Signup failed: {exc}") from exc

    auth_user = getattr(auth_res, "user", None)
    if not auth_user or not getattr(auth_user, "id", None):
        raise HTTPException(status_code=400, detail="Signup failed: no auth user returned")

    user_id = auth_user.id
    existing = sb.table("users").select("id").eq("id", user_id).limit(1).execute()
    if not existing.data:
        res = sb.table("users").insert(
            {
                "id": user_id,
                "name": body.name,
                "age": body.age,
                "gender": body.gender,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Account created but profile creation failed")

    session = getattr(auth_res, "session", None)
    return {
        "user_id": user_id,
        "access_token": getattr(session, "access_token", None),
        "refresh_token": getattr(session, "refresh_token", None),
        "token_type": "bearer",
        "message": "Signup successful",
    }


@router.post("/auth/signin")
def signin(body: AuthSigninRequest):
    """
    Use the same Auth REST path as /auth/refresh (supabase_auth_request).
    The Python client's sign_in_with_password can return user without session
    (e.g. email confirmation edge cases / parsing), which produced false 401s
    while refresh_token still worked.
    """
    email = (body.email or "").strip()
    try:
        data = supabase_auth_request(
            endpoint="token",
            payload={"email": email, "password": body.password},
            query={"grant_type": "password"},
        )
    except HTTPException as exc:
        # Supabase returns 400 for bad password / unknown user
        if exc.status_code in (400, 401):
            raise HTTPException(
                status_code=401,
                detail=getattr(exc, "detail", None) or "Invalid email or password",
            ) from exc
        raise

    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    user = data.get("user") or {}
    user_id = user.get("id")
    if not access_token or not user_id:
        raise HTTPException(
            status_code=401,
            detail="Signin failed: no session (check email confirmation in Supabase)",
        )

    sb = get_supabase()
    profile = sb.table("users").select("id").eq("id", user_id).limit(1).execute()
    return {
        "user_id": user_id,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "profile_exists": bool(profile.data),
        "message": "Signin successful",
    }


@router.post("/auth/refresh")
def refresh_session(body: AuthRefreshRequest):
    if not body.refresh_token:
        raise HTTPException(status_code=400, detail="refresh_token is required")

    refreshed = supabase_auth_request(
        endpoint="token",
        payload={"refresh_token": body.refresh_token},
        query={"grant_type": "refresh_token"},
    )

    access_token = refreshed.get("access_token")
    refresh_token = refreshed.get("refresh_token")
    user = refreshed.get("user") or {}
    user_id = user.get("id")

    if not access_token or not user_id:
        raise HTTPException(status_code=401, detail="Failed to refresh session")

    return {
        "user_id": user_id,
        "access_token": access_token,
        "refresh_token": refresh_token or body.refresh_token,
        "token_type": "bearer",
        "message": "Session refreshed",
    }


@router.post("/auth/password-reset/request")
def request_password_reset(body: PasswordResetRequest):
    if not body.email:
        raise HTTPException(status_code=400, detail="email is required")
    payload = {"email": body.email}
    if body.redirect_to:
        payload["redirect_to"] = body.redirect_to
    supabase_auth_request(endpoint="recover", payload=payload)
    return {"message": "If the account exists, a password reset email has been sent"}


@router.post("/auth/password-reset/confirm")
def confirm_password_reset(body: PasswordResetConfirmRequest):
    if not body.access_token:
        raise HTTPException(status_code=400, detail="access_token is required")
    if not body.new_password or len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="new_password must be at least 8 characters")

    supabase_auth_request(
        endpoint="user",
        payload={"password": body.new_password},
        method="PUT",
        bearer_token=body.access_token,
    )
    return {"message": "Password updated successfully"}


@router.get("/auth/me")
def auth_me(current_user_id: str = Depends(get_current_user_id)):
    sb = get_supabase()
    profile = sb.table("users").select("*").eq("id", current_user_id).limit(1).execute()
    return {"user_id": current_user_id, "profile": profile.data[0] if profile.data else None}


@router.post("/users")
def create_user(body: CreateUserRequest, current_user_id: str = Depends(get_current_user_id)):
    sb = get_supabase()
    upsert_payload = {
        "id": current_user_id,
        "name": body.name,
        "age": body.age,
        "gender": body.gender,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    res = sb.table("users").upsert(upsert_payload, on_conflict="id").execute()
    if not res.data:
        raise HTTPException(status_code=500, detail="فشل إنشاء المستخدم")
    return {"user_id": current_user_id, "message": "تم إنشاء/تحديث المستخدم"}


@router.get("/users/{user_id}")
def get_user(user_id: str, current_user_id: str = Depends(get_current_user_id)):
    require_same_user(user_id, current_user_id)
    sb = get_supabase()
    res = sb.table("users").select("*").eq("id", user_id).single().execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    return res.data
