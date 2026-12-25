"""Pairing a phone. The PC shows a picture to scan. It opens the page below on the phone, and from there the app signs in with the code in the link."""
from __future__ import annotations

import secrets
import threading
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

from .api import let_in, require_login

APP = "https://github.com/naygam1/Deskmate/raw/main/android/Deskmate.apk"
LASTS = 600  # seconds
EASY = "abcdefghjkmnpqrstuvwxyz23456789"  # nothing that looks like something else, for whoever types the link

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Pair with Deskmate</title><style>
:root { color-scheme: light dark; }
body { margin: 0 auto; max-width: 30rem; padding: 2rem 1.4rem; font: 1.1rem/1.5 system-ui, sans-serif; color: light-dark(#1d1b26, #f1eff7); background: light-dark(#f5f3fa, #17151e); }
h1 { font-size: 1.7rem; line-height: 1.25; }
ol { padding-left: 1.4rem; }
li { margin: 1.6rem 0; }
a { display: block; padding: .9rem; border-radius: 1rem; text-align: center; text-decoration: none; font-weight: 600; color: #fff; background: #6a4bd8; }
</style></head><body><h1>Pair this phone with Deskmate</h1>%s</body></html>"""
STEPS = """%s<ol>
<li><p>Get the app. When it is here, open it and tap <b>Install</b>. Android asks once whether your browser may install apps: allow it.</p><a href="%s">Get the app</a></li>
<li><p>Come back to this page and connect. Got the app already? Then only this.</p><a href="%s">Connect</a></li></ol>"""
NOT_THERE = "<p><b>The app isn't on this phone yet, or it is an old one. Get it first.</b></p>"
ENDED = {"done": "<p>That worked. Open the Deskmate app on your phone.</p>",
         "over": "<p>This code is used up. On your PC, open \u201cPair a phone\u201d again and scan the new one.</p>"}


class Codes:
    """One at a time. It signs in one phone, once, within ten minutes."""

    def __init__(self) -> None:
        self._lock, self._code, self._until, self._used = threading.Lock(), "", 0.0, False

    def new(self) -> str:
        with self._lock:
            self._code, self._until, self._used = "".join(secrets.choice(EASY) for _ in range(10)), time.monotonic() + LASTS, False
            return self._code

    def state(self, code: str) -> str:
        if not secrets.compare_digest(code.encode(), self._code.encode()):
            return "over"
        return "done" if self._used else "waiting" if time.monotonic() < self._until else "over"

    def use(self, code: str) -> bool:
        with self._lock:
            fits = self.state(code) == "waiting"
            self._used = self._used or fits
            return fits


def create_pairing_router() -> APIRouter:
    router, codes = APIRouter(tags=["auth"]), Codes()

    @router.post("/api/auth/pair", dependencies=[Depends(require_login)])
    def new_code() -> dict:
        return {"code": codes.new()}

    @router.get("/api/auth/pair/{code}", dependencies=[Depends(require_login)])
    def state(code: str) -> dict:
        return {"state": codes.state(code)}

    @router.post("/api/auth/pair/{code}", summary="Start a session with a one-time code")
    def connect(code: str, request: Request, response: Response) -> dict:
        if not codes.use(code):
            raise HTTPException(401, "That code is used up. On your PC, open \u201cPair a phone\u201d again and scan the new one.")
        return let_in(request, response)

    @router.get("/pair/{code}", response_class=HTMLResponse)
    def page(code: str, request: Request, app: str = "") -> HTMLResponse:
        """Looking at it doesn't use the code up: a camera or a browser may look ahead."""
        body = ENDED.get(codes.state(code))
        if not body:
            pc = str(request.base_url).rstrip("/")  # the address that this phone gets through on
            other = quote(f"{pc}/pair/{code}?app=missing", safe="")
            body = STEPS % (NOT_THERE if app else "", APP, f"intent://pair?pc={quote(pc, safe='')}&amp;code={code}"
                            f"#Intent;scheme=deskmate;package=deskmate.phone;S.browser_fallback_url={other};end")
        return HTMLResponse(PAGE % body, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",  # the code is in the address
                                                  "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})

    return router
