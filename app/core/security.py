import secrets
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import HTTPException, Request, status
from passlib.context import CryptContext

from app.core.settings import settings


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_login_attempts: dict[str, Deque[float]] = defaultdict(deque)


def verify_password(password: str) -> bool:
    if not settings.password_hash or "replace.this" in settings.password_hash:
        return settings.env.lower() == "development" and password == "admin"
    return pwd_context.verify(password, settings.password_hash)


def is_login_limited(client_host: str) -> bool:
    now = time.time()
    attempts = _login_attempts[client_host]
    while attempts and now - attempts[0] > 300:
        attempts.popleft()
    return len(attempts) >= 5


def record_login_failure(client_host: str) -> None:
    _login_attempts[client_host].append(time.time())


def clear_login_failures(client_host: str) -> None:
    _login_attempts.pop(client_host, None)


def create_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def require_csrf(request: Request, token: str | None) -> None:
    expected = request.session.get("csrf_token")
    if not expected or not token or not secrets.compare_digest(expected, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token invalid.",
        )


def require_login(request: Request) -> None:
    if not request.session.get("user"):
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
