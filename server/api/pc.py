"""Relay between the phone (or the server's own Brain) and the window on this PC.

The window's agent waits here for work (long polling: one open request at a
time, no busy polling). Requests are plain
sentences such as "open discord" or "volume 30"; the PC decides what they mean
with its own fixed list of actions, asks for confirmation where needed, and
returns what it did. Nothing here can run a command on the PC by itself.
"""

from __future__ import annotations

import asyncio
import base64
import secrets
import time
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..auth.api import require_login, require_session
from ..brain.brain import Brain
from .deps import get_brain

WAIT = 25.0          # how long the agent's request is held open
ONLINE = WAIT + 15   # no contact for longer than this: the PC is offline
ANSWER = 30.0        # how long a phone waits for the PC


class Hub:
    def __init__(self) -> None:
        self.queue: asyncio.Queue | None = None
        self.waiting: dict[str, asyncio.Future] = {}
        self.seen = 0.0
        self.info: dict = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    def _queue(self) -> asyncio.Queue:
        if self.queue is None:
            self.queue = asyncio.Queue(maxsize=20)
        return self.queue

    @property
    def online(self) -> bool:
        return time.monotonic() - self.seen < ONLINE

    async def ask(self, job: dict, timeout: float = ANSWER) -> dict:
        """Queue a job for the PC and wait for its answer.

        Raises HTTPException 503 (offline), 429 (busy) or 504 (no answer)."""
        if not self.online:
            raise HTTPException(status_code=503, detail="the PC is offline")
        key = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.waiting[key] = future
        try:
            self._queue().put_nowait({"id": key, **job})
        except asyncio.QueueFull:
            self.waiting.pop(key, None)
            raise HTTPException(status_code=429, detail="the PC is busy") from None
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail="the PC did not answer") from None
        finally:
            self.waiting.pop(key, None)


class Command(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


class Answer(BaseModel):
    id: str = Field(..., max_length=64)
    say: str = Field("", max_length=4000)
    confirm: bool = False
    failed: bool = False
    image: str = Field("", max_length=8_000_000)  # base64: a screen frame, or a spoken line


def _hub(request: Request) -> Hub:
    hub = getattr(request.app.state, "pc_hub", None)
    if hub is None:
        hub = request.app.state.pc_hub = Hub()
    return hub


def _agent(request: Request) -> None:
    token, given = request.app.state.settings.device_token, request.headers.get("authorization", "").removeprefix("Bearer ")
    if not token or not secrets.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="device token required")


router = APIRouter(tags=["pc"])


@router.get("/api/agent/next", dependencies=[Depends(_agent)])
async def agent_next(request: Request, kind: str = "", app: str = "", music: str = "",
                     brain: str = "", model: str = "", photos: bool = False, voice: bool = False):
    """The PC waits here for the next request. 204 means nothing came."""
    hub = _hub(request)
    hub.loop = asyncio.get_running_loop()
    hub.seen = time.monotonic()
    hub.info = {"activity": kind[:60], "app": app[:80], "music": music[:120],
                "photos": photos, "voice": voice, "brain": brain == "1", "model": model[:60] or "pc"}
    try:
        while True:
            item = await asyncio.wait_for(hub._queue().get(), timeout=WAIT)
            if item["id"] in hub.waiting:
                break  # nobody waits for the rest (timed out): never act on them late
    except asyncio.TimeoutError:
        hub.seen = time.monotonic()
        return Response(status_code=204)
    hub.seen = time.monotonic()
    return item


@router.post("/api/agent/result", dependencies=[Depends(_agent)])
async def agent_result(answer: Answer, request: Request) -> dict:
    hub = _hub(request)
    hub.seen = time.monotonic()
    future = hub.waiting.pop(answer.id, None)
    if future and not future.done():
        future.set_result({"say": answer.say, "confirm": answer.confirm,
                           "failed": answer.failed, "image": answer.image})
    return {"status": "ok"}


@router.get("/api/pc/status", dependencies=[Depends(require_session)])
async def pc_status(request: Request) -> dict:
    hub = _hub(request)
    seen = round(time.monotonic() - hub.seen) if hub.seen else None
    return {"online": hub.online, "seconds_since_contact": seen,
            **(hub.info if hub.online else {})}


@router.get("/api/pc/screen", dependencies=[Depends(require_login)])
async def pc_screen(request: Request, width: int = 1280, quality: int = 55) -> Response:
    """One JPEG frame of the PC's screen (view only). The PC can refuse in its settings."""
    answer = await _hub(request).ask(
        {"screen": {"width": max(320, min(width, 2560)), "quality": max(20, min(quality, 90))}},
        timeout=15)
    if answer.get("failed") or not answer.get("image"):
        raise HTTPException(status_code=403, detail=answer.get("say") or "the PC did not share its screen")
    try:
        frame = base64.b64decode(answer["image"], validate=True)
    except ValueError:
        raise HTTPException(status_code=502, detail="the PC sent a broken picture") from None
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


class PointerInput(BaseModel):
    """One touch from the phone's screen viewer, in 0..1 screen coordinates.

    tap/double/right: click at (x, y). down/move/up: a drag in steps.
    scroll: wheel notches at (x, y), positive = up. key: one named key. text: typing."""
    kind: Literal["tap", "double", "right", "down", "move", "up", "scroll", "key", "text"]
    x: float = Field(0.5, ge=0.0, le=1.0)
    y: float = Field(0.5, ge=0.0, le=1.0)
    amount: int = Field(0, ge=-20, le=20)
    key: Literal["", "enter", "backspace", "escape", "tab", "space", "up", "down", "left", "right",
                 "home", "end", "pageup", "pagedown", "delete", "win", "alt_tab", "copy", "paste",
                 "undo", "select_all"] = ""
    text: str = Field("", max_length=500)


@router.post("/api/pc/input", dependencies=[Depends(require_login)])
async def pc_input(event: PointerInput, request: Request) -> dict:
    """Touch control of the PC from the phone. The PC can refuse in its settings."""
    answer = await _hub(request).ask({"input": event.model_dump()}, timeout=10)
    if answer.get("failed"):
        raise HTTPException(status_code=403, detail=answer.get("say") or "the PC refused")
    return {"status": "ok"}


@router.post("/api/pc/command", dependencies=[Depends(require_login)])
async def pc_command(command: Command, request: Request, brain: Brain = Depends(get_brain)) -> dict:
    """Ask the PC to do something; returns what it said (and if it wants a yes)."""
    said = command.text.strip()
    answer = await _hub(request).ask({"text": await asyncio.to_thread(brain.english, said), "said": said})
    return {"say": answer["say"], "confirm": answer["confirm"]}
