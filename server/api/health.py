"""Is the server up, and can the model answer?"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request

from ..brain.brain import Brain
from .deps import get_brain

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "deskmate": "online"}


@router.get("/api/status")
def status(request: Request, brain: Brain = Depends(get_brain)) -> dict:
    info = brain.status()
    return {"status": "ok", "deskmate": "online", "uptime_s": round(time.monotonic() - getattr(request.app.state, "started_at", time.monotonic()), 1),
            "model": info["llm"]["model"], "llm_available": info["llm"]["available"], "memory": info["memory"], "persona": info["persona"],
            "voice_enabled": bool(request.app.state.pc_hub.info.get("voice"))}
