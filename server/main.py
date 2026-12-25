"""Chat, memory, reminders and the phone's door to this PC. Deskmate.pyw starts it: python -m server.main"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.alarms import router as alarms_router
from .api.chat import router as chat_router
from .api.companion import router as companion_router
from .api.health import router as health_router
from .api.listening import router as listening_router
from .api.memory import router as memory_router
from .api.pc import Hub, router as pc_router
from .api.photo import router as photo_router
from .api.reminders import notifications_router, router as reminders_router
from .auth.api import create_auth_router
from .auth.pairing import create_pairing_router
from .auth.sessions import SessionStore
from .brain.brain import Brain
from .brain.llm import LocalProvider, MockProvider
from .config import Settings, load_settings
from .memory.conversation import ConversationMemory
from .memory.store import MemoryStore
from .schedule.google_calendar import GoogleCalendar, router as google_router
from .schedule.routines import Calendar, router as routines_router
from .schedule.scheduler import ReminderScheduler, reminder_message_builder
from .schedule.store import ReminderStore

log = logging.getLogger("deskmate")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S",
                        handlers=[logging.StreamHandler(sys.stdout)], force=True)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def create_app(settings: Settings | None = None, brain: Brain | None = None) -> FastAPI:
    """`brain` is for tests, which never touch a real model."""
    settings = settings or load_settings()
    data = Path(settings.data_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.started_at = time.monotonic()
        scheduler, calendar = app.state.scheduler, None
        if scheduler is not None:
            await scheduler.start()
            if settings.ui_auth_enabled:
                calendar = Calendar(app)
        app.state.brain.schedule_context = calendar.context if calendar else None
        ticking = asyncio.gather(calendar.run(), app.state.google_calendar.run()) if calendar else None
        log.info("ready on http://%s:%s", settings.host, settings.port)
        try:
            yield
        finally:
            if ticking:
                ticking.cancel()
                await asyncio.gather(ticking, return_exceptions=True)
            if scheduler is not None:
                await scheduler.stop()
            for store in (app.state.memory_store, app.state.reminder_store):
                if store is not None:
                    store.close()

    app = FastAPI(title="Deskmate", version="1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.pc_hub = Hub()
    app.state.brain = brain or Brain(
        provider=MockProvider() if settings.mock else LocalProvider(app.state.pc_hub),
        memory=ConversationMemory(max_turns=settings.max_history_messages, path=data / "conversation.json"),
        max_message_chars=settings.max_message_chars)

    # a broken file must not take the chat with it
    app.state.memory_store = app.state.reminder_store = app.state.scheduler = None
    try:
        app.state.memory_store = MemoryStore(data / "memory.db")
    except Exception:  # noqa: BLE001
        log.warning("could not open the memories", exc_info=True)
    try:
        app.state.reminder_store = ReminderStore(data / "reminders.db")
        app.state.scheduler = ReminderScheduler(app.state.reminder_store, tick_seconds=settings.scheduler_tick_seconds,
                                                build_message=reminder_message_builder(app.state.brain.provider))
    except Exception:  # noqa: BLE001
        log.warning("could not open the reminders", exc_info=True)

    app.state.google_calendar = GoogleCalendar(data / "google")
    app.state.sessions = SessionStore(ttl_seconds=settings.ui_session_hours * 3600, path=data / "sessions.json")
    for router in (health_router, create_auth_router(), create_pairing_router(), chat_router, companion_router, memory_router, pc_router, reminders_router, alarms_router, listening_router,
                   routines_router, google_router, photo_router, notifications_router):
        app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request, exc: RequestValidationError):
        """Malformed bodies get a readable error instead of a stack trace."""
        first = exc.errors()[0] if exc.errors() else {}
        return JSONResponse(status_code=422, content=jsonable_encoder({"detail": first.get("msg", "invalid request")}))

    @app.exception_handler(Exception)
    async def _catch_all(request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal error"})

    return app


def main() -> None:
    import uvicorn

    setup_logging()
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
