import hmac
import logging
from contextlib import asynccontextmanager
from uuid import UUID

import asyncpg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.config import Settings
from app.db import store
from app.memory import PostgresMemory
from app.models import PreferenceRequest, TurnRequest, VisitorRequest, validate_preference
from app.providers import Providers, ProviderUnavailable
from app.skills import Registry
from app.turn import TurnService, event


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        pool = None
        providers = None
        try:
            registry = Registry(settings.skills_root)
            pool = await asyncpg.create_pool(
                settings.db_url.get_secret_value(),
                min_size=1,
                max_size=5,
                command_timeout=5,
                init=store.init_connection,
            )
            providers = Providers(settings)
            app.state.pool = pool
            app.state.registry = registry
            app.state.memory = PostgresMemory(pool)
            app.state.turns = TurnService(pool, providers, app.state.registry, app.state.memory)
            logging.basicConfig(level=logging.INFO, format="%(message)s")
        except Exception:
            if providers is not None:
                await providers.close()
            if pool is not None:
                await pool.close()
            raise
        try:
            yield
        finally:
            await providers.close()
            await pool.close()

    app = FastAPI(
        title="Tyr Harness", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    def problem(status, code, request_id=None, **extra):
        return JSONResponse(
            {
                "type": f"https://tyr.demo/errors/{code.replace('_', '-')}",
                "title": code.replace("_", " "),
                "status": status,
                "code": code,
                "requestId": request_id,
                **extra,
            },
            status_code=status,
            media_type="application/problem+json",
        )

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        if request.url.path == "/internal/v1/healthz":
            return await call_next(request)
        request_id = request.headers.get("X-Request-Id", "")
        try:
            UUID(request_id)
        except ValueError:
            return problem(400, "missing_request_id")
        if not hmac.compare_digest(
            request.headers.get("X-Harness-Token", ""), settings.harness_token.get_secret_value()
        ):
            return problem(401, "harness_auth_rejected", request_id)
        total = 0
        chunks = []
        async for chunk in request.stream():
            total += len(chunk)
            if total > 8192:
                return problem(413, "payload_too_large", request_id)
            chunks.append(chunk)
        request._body = b"".join(chunks)
        try:
            response = await call_next(request)
        except (TimeoutError, ProviderUnavailable, asyncpg.PostgresConnectionError):
            event("provider.unavailable", request_id)
            response = problem(503, "provider_unavailable", request_id)
        response.headers["X-Request-Id"] = request_id
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(store.Problem)
    async def domain_problem(request, exc):
        return problem(exc.status, exc.code, request.headers.get("X-Request-Id"), **exc.details)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return problem(400, "turn_payload_invalid", request.headers.get("X-Request-Id"))

    @app.get("/internal/v1/healthz")
    async def health():
        return {"status": "ok"}

    @app.get("/internal/v1/readyz")
    async def ready():
        try:
            return await store.readiness(app.state.pool, settings.model_id)
        except (asyncpg.PostgresError, RuntimeError, OSError):
            return problem(503, "not_ready")

    @app.get("/internal/v1/skills")
    async def skills():
        return app.state.registry.discovery()

    @app.post("/internal/v1/sessions")
    async def create(body: VisitorRequest):
        async with app.state.pool.acquire() as conn:
            return await store.create_session(conn, body.visitor_id)

    @app.get("/internal/v1/sessions/{session_id}")
    async def get_session(session_id: UUID, visitorId: UUID):
        async with app.state.pool.acquire() as conn:
            return await store.snapshot(conn, session_id, visitorId)

    @app.delete("/internal/v1/sessions/{session_id}", status_code=204)
    async def close_session(session_id: UUID, visitorId: UUID):
        async with app.state.pool.acquire() as conn:
            async with conn.transaction():
                await store.require_session(conn, session_id, visitorId, lock=True)
                await conn.execute(
                    "UPDATE tyr.sessions SET status='closed',updated_at=now() WHERE session_id=$1",
                    session_id,
                )

    @app.post("/internal/v1/sessions/{session_id}/turns")
    async def turn(session_id: UUID, body: TurnRequest, request: Request):
        if str(body.request_id) != request.headers.get("X-Request-Id"):
            raise store.Problem(400, "request_id_mismatch")
        return await app.state.turns.handle(session_id, body)

    @app.get("/internal/v1/preferences")
    async def get_preferences(visitorId: UUID):
        async with app.state.pool.acquire() as conn:
            return await store.preferences(conn, visitorId)

    @app.put("/internal/v1/preferences/{key}")
    async def put_preference(key: str, body: PreferenceRequest):
        try:
            validate_preference(key, body.value)
        except (ValueError, ValidationError):
            raise store.Problem(400, "unsupported_preference") from None
        await app.state.memory.upsert(body.visitor_id, key, body.value)
        async with app.state.pool.acquire() as conn:
            return await store.preferences(conn, body.visitor_id)

    @app.delete("/internal/v1/preferences/{key}", status_code=204)
    async def delete_preference(key: str, visitorId: UUID):
        if key not in ("preferredSpecies", "preferredCategory", "preferredBudgetCents"):
            raise store.Problem(400, "unsupported_preference")
        await app.state.memory.delete(visitorId, key)

    return app


app = create_app()
