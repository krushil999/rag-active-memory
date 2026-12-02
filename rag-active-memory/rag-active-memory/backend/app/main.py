"""FastAPI application entry point.

Run with:  uvicorn app.main:app --reload --port 8000   (from the backend folder)
API docs:  http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat, conversations, documents, memories, system
from app.config import Settings, get_settings
from app.database import create_schema, init_engine
from app.state import build_state

logger = logging.getLogger("app")


def _error(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


def create_app(settings: Settings | None = None, *, init_state: bool = True) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if init_state:
            init_engine(settings.resolved_database_url)
            create_schema()
            settings.upload_path.mkdir(parents=True, exist_ok=True)
            build_state(settings)
            _recover_interrupted_indexing()
        yield

    app = FastAPI(
        title="RAG with Active Memory & Dynamic Query Rewriting",
        version="1.0.0",
        description="Local-development API. Profiles are separated by the X-User-Id header, which is not authentication.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-User-Id"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException):
        resp = _error(exc.status_code, f"http_{exc.status_code}", str(exc.detail))
        for k, v in (exc.headers or {}).items():
            resp.headers[k] = v
        return resp

    @app.exception_handler(RequestValidationError)
    async def validation_error(_req: Request, exc: RequestValidationError):
        details = [{"loc": list(e.get("loc", [])), "msg": e.get("msg", "")} for e in exc.errors()]
        first = details[0] if details else {"loc": [], "msg": "Invalid request"}
        where = ".".join(str(x) for x in first["loc"][1:]) or "request"
        return _error(422, "validation_error", f"{where}: {first['msg']}", details)

    @app.exception_handler(Exception)
    async def unhandled(_req: Request, exc: Exception):  # pragma: no cover - safety net
        logger.exception("Unhandled error")
        return _error(500, "internal_error", "An unexpected server error occurred. Check the backend logs.")

    for module in (system, chat, conversations, documents, memories):
        app.include_router(module.router)
    return app


def _recover_interrupted_indexing() -> None:
    """Documents left 'processing' by a crash or restart are marked failed so the user can retry."""
    from sqlalchemy import update

    from app.database import session_factory
    from app.models import Document

    with session_factory() as db:
        db.execute(
            update(Document)
            .where(Document.status.in_(["processing", "pending"]))
            .values(status="failed", error="Indexing was interrupted by a server restart. Click Retry.")
        )
        db.commit()


app = create_app()
