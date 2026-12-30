import os
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool, PoolTimeout

from .. import config
from . import account, public
from .limits import Store


def create_app(database_url, redis_url, origins=(), secure_cookie=True):
    @asynccontextmanager
    async def lifespan(app):
        # Autocommit: FastAPI may close the request's connection only after the answer is sent.
        with ConnectionPool(database_url, kwargs={"autocommit": True}, min_size=1, max_size=10, timeout=5, open=True,
                            check=ConnectionPool.check_connection) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="Ireland Bus Delays API", version="1.0.0", lifespan=lifespan, description=(
        "How late buses run in Ireland. Delays are estimates by the National Transport Authority (CC BY 4.0). "
        "60 requests per minute without a key, 300 with the `X-API-Key` header."))
    app.state.store = Store(redis_url)
    app.state.origins = set(origins)
    app.state.secure_cookie = secure_cookie
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.include_router(public.router)
    app.include_router(account.router)

    @app.get("/api/health", tags=["status"])
    def health(request: Request):
        with request.app.state.pool.connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok"}

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(PoolTimeout)
    def unavailable(_request, _error):
        return JSONResponse({"detail": "Database unavailable. Try again soon"}, 503, {"Retry-After": "10"})

    @app.exception_handler(psycopg.DataError)
    def invalid(_request, _error):  # for example a NUL character or a number that is too large
        return JSONResponse({"detail": "Invalid value"}, 422)

    return app


def from_settings():
    """Used by uvicorn --factory."""
    return create_app(config.database_url(), config.required("REDIS_URL"),
                      [o.strip() for o in os.environ.get("SITE_ORIGINS", "").split(",") if o.strip()],
                      os.environ.get("SECURE_COOKIE", "true").lower() != "false")
