"""
File: auth_dependencies.py
Purpose: Shared authentication helpers and dependency guards for protected routes.
Used by: feature route modules in `backend/app/features/*_routes.py`.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.repositories.data_repo import get_supabase

auth_scheme = HTTPBearer()


def extract_auth_user_id(jwt_token: str) -> str:
    """
    Validate bearer token with Supabase Auth and return user id.
    """
    sb = get_supabase()
    try:
        auth_user = sb.auth.get_user(jwt_token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        ) from exc

    user = getattr(auth_user, "user", None)
    user_id = getattr(user, "id", None)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to resolve authenticated user",
        )
    return user_id


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(auth_scheme),
) -> str:
    return extract_auth_user_id(credentials.credentials)


def require_same_user(path_user_id: str, current_user_id: str) -> None:
    if path_user_id != current_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access another user's data",
        )


def row_belongs_to_user(table_name: str, row_id: str, user_id: str) -> bool:
    sb = get_supabase()
    res = (
        sb.table(table_name)
        .select("id")
        .eq("id", row_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    return bool(res.data)
