"""FastAPI app: JSON API (POST /api/answer) plus the static chat frontend."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Settings
from .ingest import run_ingest
from .pipeline import Assistant

log = logging.getLogger("vectra_kb")

DEFAULT_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class AskResponse(BaseModel):
    answer: str
    citations: list[str]
    abstained: bool


class RateLimiter:
    """Tiny in-memory sliding-window limiter per client IP. Use a shared store (Redis) or a
    gateway when running more than one process."""

    def __init__(self, per_minute: int) -> None:
        self._limit = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self._limit:
                return False
            q.append(now)
            return True


def _default_factory() -> tuple[Assistant, Settings]:
    from .factory import build_assistant, build_embedder, build_store, setup_logging

    settings = Settings.from_env()
    setup_logging(settings.log_level)
    store = build_store(settings)
    if store.count() == 0:  # first start: index the KB automatically
        log.info("index is empty, ingesting %s", settings.kb_dir)
        log.info("\n%s", run_ingest(settings, build_embedder(settings), store).render())
    return build_assistant(settings), settings


def create_app(factory: Callable[[], tuple[Assistant, Settings]] | None = None) -> FastAPI:
    build = factory or _default_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        assistant, settings = build()
        app.state.assistant = assistant
        app.state.limiter = RateLimiter(settings.rate_limit_per_min)
        yield

    app = FastAPI(title="Vectra IT KB Assistant", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # Plain `def` (not async): the OpenAI/Chroma calls block, so FastAPI runs this in a threadpool.
    @app.post("/api/answer", response_model=AskResponse)
    def answer(body: AskRequest, request: Request):
        client = request.client.host if request.client else "unknown"
        if not request.app.state.limiter.allow(client):
            raise HTTPException(status_code=429, detail="Too many requests. Please wait a minute.")
        return request.app.state.assistant.answer(body.question)

    frontend = Path(os.environ.get("FRONTEND_DIR", DEFAULT_FRONTEND))
    if (frontend / "index.html").exists():
        app.mount("/static", StaticFiles(directory=frontend), name="static")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(frontend / "index.html")
    else:
        log.warning("frontend directory %s not found; API only", frontend)

        @app.get("/", include_in_schema=False)
        def no_frontend() -> JSONResponse:
            return JSONResponse({"message": "Frontend not found. Use POST /api/answer."})

    return app


app = create_app()
