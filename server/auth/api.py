"""Login/logout/session endpoints and the `require_session` dependency.

Deskmate.pyw always sets a name and a password. Without them, as in some tests, the interface stays open.
"""

from __future__ import annotations

import threading
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .security import constant_time_eq, verify_password

SESSION_COOKIE = "deskmate_session"


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=200)
    password: str = Field(..., min_length=1, max_length=1000)


def _enabled(request: Request):
    settings = getattr(request.app.state, "settings", None)
    if settings is None or not getattr(settings, "ui_auth_enabled", False):
        return None
    return settings


def _secure_cookie(request: Request, settings) -> bool:
    return bool(settings.ui_cookie_secure) or request.url.scheme == "https"


def require_session(request: Request) -> str | None:
    """FastAPI dependency: reject the request unless a valid session exists.

    No-op when authentication is not configured.
    """
    settings = _enabled(request)
    if settings is None:
        return None
    store = getattr(request.app.state, "sessions", None)
    token = request.cookies.get(SESSION_COOKIE)
    if store is None or not store.validate(token):
        raise HTTPException(status_code=401, detail="authentication required")
    return token


def require_login(request: Request) -> str | None:
    """Like `require_session`, but never open: these routes move real devices
    (PC mouse/keyboard/screen), so no login configured means no access."""
    if _enabled(request) is None:
        raise HTTPException(
            status_code=403,
            detail="no login is set up",
        )
    return require_session(request)


def let_in(request: Request, response: Response) -> dict:
    """Start a session. Its key goes along in the answer's cookie."""
    settings = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        request.app.state.sessions.create(),
        max_age=int(settings.ui_session_hours * 3600),
        httponly=True,
        samesite="lax",
        secure=_secure_cookie(request, settings),
        path="/",
    )
    return {"ok": True, "username": settings.ui_username}


MAX_FAILURES = 5        # wrong logins from one address ...
FAILURE_WINDOW = 60.0  # ... within this many seconds, then it waits out the window


def create_auth_router() -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth"])
    failures: dict[str, list[float]] = {}  # address -> times of recent login attempts
    failures_lock = threading.Lock()

    @router.get("/session", summary="Is a login required / am I logged in?")
    def session_status(request: Request) -> dict:
        settings = _enabled(request)
        if settings is None:
            return {"required": False, "authenticated": True, "username": None}
        store = getattr(request.app.state, "sessions", None)
        authenticated = store is not None and store.validate(
            request.cookies.get(SESSION_COOKIE)
        )
        return {
            "required": True,
            "authenticated": authenticated,
            "username": settings.ui_username if authenticated else None,
        }

    @router.post("/login", summary="Start a session")
    def login(payload: LoginRequest, request: Request, response: Response) -> dict:
        settings = _enabled(request)
        if settings is None:
            raise HTTPException(status_code=400, detail="authentication is not configured")

        address = request.client.host if request.client else ""
        now = time.monotonic()
        # Counted before the slow password check, so guesses sent in parallel count too.
        with failures_lock:
            recent = [t for t in failures.get(address, []) if now - t < FAILURE_WINDOW]
            if len(recent) >= MAX_FAILURES:
                failures[address] = recent
                raise HTTPException(status_code=429, detail="too many wrong logins; wait a minute")
            failures[address] = [*recent, now]

        user_ok = constant_time_eq(payload.username, settings.ui_username or "")
        pass_ok = verify_password(payload.password, settings.ui_password_hash)
        if not (user_ok and pass_ok):
            raise HTTPException(status_code=401, detail="invalid username or password")
        with failures_lock:
            failures.pop(address, None)

        return let_in(request, response)

    @router.post("/logout", summary="End the current session")
    def logout(request: Request, response: Response) -> dict:
        store = getattr(request.app.state, "sessions", None)
        if store is not None:
            store.destroy(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    return router
