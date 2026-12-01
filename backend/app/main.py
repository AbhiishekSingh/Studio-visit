import logging
import os
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from app.api.routers import admin, auth, catalogue, customers, dd, misc, visits
from app.core.config import get_settings
from app.core.db import session
from app.core.errors import AppError

log = logging.getLogger("fcv")


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="FC Group – Customer Visit API", version="0.1.0",
                  docs_url=None if s.is_production else "/api/docs", openapi_url=None if s.is_production else "/api/openapi.json")

    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        resp = await call_next(request)
        resp.headers["X-Request-ID"] = request.state.request_id
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def err(status: int, code: str, messages: list[str], **extra):
        return JSONResponse(status_code=status, content={"error": {"code": code, "messages": messages, **extra}})

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError):
        return err(e.status, e.code, e.messages, **e.extra)

    @app.exception_handler(StaleDataError)
    async def stale(_: Request, e: StaleDataError):
        return err(409, "conflict", ["This record was changed by someone else. Reload it and try again."])

    @app.exception_handler(IntegrityError)
    async def integrity(_: Request, e: IntegrityError):
        log.warning("integrity error: %s", e.orig)
        return err(409, "conflict", ["This change clashes with another record (for example a duplicate number). Reload and try again."])

    @app.exception_handler(OperationalError)
    async def db_down(_: Request, e: OperationalError):
        log.error("database error: %s", e)
        return err(503, "unavailable", ["The service is temporarily unavailable. Nothing was saved. Try again."])

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, e: RequestValidationError):
        msgs = []
        for x in e.errors():
            field = ".".join(str(p) for p in x["loc"][1:]) or "request"
            msgs.append(f"{field}: {x['msg']}")
        return err(422, "invalid", msgs)

    for r in (auth.router, admin.router, catalogue.router, customers.router, visits.router, dd.router, misc.router, misc.public):
        app.include_router(r, prefix="/api")

    @app.get("/api/health", tags=["ops"])
    def health():
        with session() as db:
            db.execute(text("select 1"))
        return {"status": "ok"}

    os.makedirs(s.media_dir, exist_ok=True)
    app.mount("/media", StaticFiles(directory=s.media_dir), name="media")
    return app


app = create_app()
