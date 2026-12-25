"""The character that was picked on the PC, for the phone: its name, its pictures and its voice."""

from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import character, language
from ..auth.api import require_session
from .pc import _hub

router = APIRouter(prefix="/api", tags=["companion"], dependencies=[Depends(require_session)])


@router.get("/companion")
def companion() -> dict:
    now = character.current()
    stamps = [int(file.stat().st_mtime) for name in character.PICTURES if (file := now.picture(name))]
    return {"key": now.key, "name": now.name, "stamp": max(stamps, default=0), "language": "vi" if language.vietnamese() else "en"}  # a new stamp: fetch the pictures again


@router.get("/companion/{kind}.png")
def picture(kind: str) -> FileResponse:
    now = character.current()
    file = {"face": now.face, "figure": now.picture("figure.png", "stand.png", "portrait.png"), "sitting": now.picture("sit.png", "figure.png", "stand.png")}.get(kind)
    if not file:
        raise HTTPException(404, "There is no such picture")
    return FileResponse(file, media_type="image/png")


class Line(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/voice/speak")
async def speak(line: Line, request: Request) -> Response:
    """The line as a recording in the character's voice, made by the window on the PC."""
    answer = await _hub(request).ask({"speak": line.text}, timeout=60)
    if answer.get("failed") or not answer.get("image"):
        raise HTTPException(503, answer.get("say") or "The PC has no voice")
    return Response(base64.b64decode(answer["image"]), media_type="audio/wav")
