"""
CardWise — FastAPI Authentication Dependency, Cookie Session Helpers & Rate Limiter.
"""

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from .config import (
    ACCESS_TOKEN_EXPIRE_SECONDS,
    COOKIE_NAME,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
)
from .database import get_db
from .models import User
from .security import create_access_token, decode_access_token

# Sliding-window in-memory rate limiter for auth endpoints (10 attempts / 5 min per key)
_AUTH_ATTEMPTS: Dict[str, Deque[float]] = defaultdict(deque)
RATE_LIMIT_MAX_ATTEMPTS = 10
RATE_LIMIT_WINDOW_SECONDS = 300


def reset_rate_limits() -> None:
    """Clear in-memory rate-limit counters (used by automated tests)."""
    _AUTH_ATTEMPTS.clear()


def check_auth_rate_limit(key: str) -> None:
    now = time.monotonic()
    bucket = _AUTH_ATTEMPTS[key]
    while bucket and (now - bucket[0]) > RATE_LIMIT_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please wait a few minutes and try again.",
        )
    bucket.append(now)


def set_session_cookie(response: Response, user: User) -> str:
    token = create_access_token(user_id=user.id, email=user.email)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=ACCESS_TOKEN_EXPIRE_SECONDS,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    return token


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def _extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Resolve and verify the currently authenticated user from httpOnly JWT cookie or Bearer header."""
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in to CardWise.",
        )

    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired or is invalid. Please sign in again.",
        )

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session token.",
        )

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or deactivated.",
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    from . import config as _cfg
    is_admin = bool(getattr(current_user, "is_admin", False)) or (
        (current_user.email or "").strip().lower() in _cfg.ADMIN_EMAILS
    )
    if not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator permission is required.",
        )
    return current_user
