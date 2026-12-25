"""One signed-in photo question. No image is written to the gallery or chat history."""
import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.api import require_login
from .pc import _hub

router = APIRouter(dependencies=[Depends(require_login)])


class PhotoQuestion(BaseModel):
    image: str = Field(min_length=4, max_length=2_000_000)
    question: str = Field(min_length=1, max_length=500)


@router.post("/api/photos/ask")
async def ask_photo(payload: PhotoQuestion, request: Request):
    try:
        image = base64.b64decode(payload.image, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "Invalid JPEG data") from None
    if not image.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "Choose a JPEG picture")
    hub = _hub(request)
    if hub.online and hub.info.get("photos"):
        try:
            reply = await hub.ask({"chat": {"photo": payload.image, "question": payload.question}}, timeout=150)
            if not reply.get("failed") and reply.get("say"):
                return {"answer": reply["say"]}
        except HTTPException as exc:
            if exc.status_code not in (503, 504):
                raise
    raise HTTPException(503, "Open Deskmate on the PC, then try the photo again.")
