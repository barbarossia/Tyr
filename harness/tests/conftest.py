import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse
from uuid import uuid4

import asyncpg
import pytest

from app.config import Settings
from app.db.migrate import apply_migrations
from app.db.seed import seed_connection
from app.db.store import init_connection
from app.providers import Providers

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_DIR = REPO_ROOT / "db"
MIGRATIONS_DIR = DB_DIR / "migrations"
SEED_DIR = DB_DIR / "seed"


def make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "db_url": "postgresql://tyr_app:test-password-placeholder@127.0.0.1:5432/tyr",
        "harness_token": "test-harness-token-at-least-32-bytes-long",
        "model_provider": "deterministic",
        "data_root": DB_DIR,
        "skills_root": REPO_ROOT / "harness" / "skills",
    }
    defaults.update(overrides)
    return Settings(**defaults)


class FakeTransaction:
    def __init__(self, conn: "FakeAsyncpgConnection", *, readonly: bool = False):
        self.conn = conn
        self.readonly = readonly

    async def __aenter__(self):
        self.conn.transactions.append({"readonly": self.readonly, "closed": False})
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.conn.transactions[-1]["closed"] = True


class FakeAsyncpgConnection:
    """In-memory fake asyncpg connection for unit tests ONLY (not a Postgres substitute)."""

    def __init__(
        self,
        *,
        fetchval_handler=None,
        fetchrow_handler=None,
        fetch_handler=None,
        execute_handler=None,
    ):
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self.transactions: list[dict[str, Any]] = []
        self.codecs: list[tuple[str, str]] = []
        self._fetchval_handler = fetchval_handler
        self._fetchrow_handler = fetchrow_handler
        self._fetch_handler = fetch_handler
        self._execute_handler = execute_handler

    def transaction(self, *, isolation=None, readonly: bool = False, deferrable: bool = False):
        return FakeTransaction(self, readonly=readonly)

    async def set_type_codec(self, typename: str, *, encoder, decoder, schema: str):
        self.codecs.append((schema, typename))

    async def execute(self, query: str, *args: Any):
        self.executed.append((query, args))
        if self._execute_handler is not None:
            return await self._execute_handler(query, *args)
        return "OK"

    async def fetchval(self, query: str, *args: Any):
        self.executed.append((query, args))
        if self._fetchval_handler is not None:
            return await self._fetchval_handler(query, *args)
        return None

    async def fetchrow(self, query: str, *args: Any):
        self.executed.append((query, args))
        if self._fetchrow_handler is not None:
            return await self._fetchrow_handler(query, *args)
        return None

    async def fetch(self, query: str, *args: Any):
        self.executed.append((query, args))
        if self._fetch_handler is not None:
            return await self._fetch_handler(query, *args)
        return []

    async def close(self):
        return None


class _FakeAcquire:
    def __init__(self, conn: FakeAsyncpgConnection):
        self.conn = conn

    async def __aenter__(self) -> FakeAsyncpgConnection:
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return None


class FakeAsyncpgPool:
    """In-memory fake asyncpg pool for unit tests ONLY (not a Postgres substitute)."""

    def __init__(self, conn: FakeAsyncpgConnection):
        self.conn = conn

    def acquire(self) -> _FakeAcquire:
        return _FakeAcquire(self.conn)


LOCAL_DISPOSABLE_HOSTS = {"127.0.0.1", "localhost", "::1", "db", "postgres", "test-db"}


def _test_db_url() -> str | None:
    value = os.environ.get("TYR_TEST_DB_URL", "").strip()
    return value or None


async def _open_disposable_test_admin_url() -> tuple[str, asyncpg.Connection]:
    admin_url = _test_db_url()
    if not admin_url:
        if os.environ.get("TYR_REQUIRE_DB_TESTS", "").lower() in ("1", "true", "yes"):
            pytest.fail(
                "Postgres integration required (TYR_REQUIRE_DB_TESTS is set), "
                "but TYR_TEST_DB_URL is not configured."
            )
        pytest.skip(
            "Postgres integration blocked: TYR_TEST_DB_URL is not set "
            "(disposable test cluster required; DB_URL is intentionally ignored)"
        )

    app_db_url = os.environ.get("DB_URL", "").strip()
    if app_db_url and admin_url == app_db_url:
        pytest.fail(
            "TYR_TEST_DB_URL must point to a dedicated disposable test cluster, "
            "never application DB_URL."
        )

    parsed = urlparse(admin_url)
    host = (parsed.hostname or "").lower()
    if (
        host not in LOCAL_DISPOSABLE_HOSTS
        and os.environ.get("TYR_ALLOW_DISPOSABLE_TEST_CLUSTER") != "1"
    ):
        pytest.fail(
            f"Refusing to run cluster-global role tests against non-local host {host!r} "
            "without TYR_ALLOW_DISPOSABLE_TEST_CLUSTER=1."
        )

    try:
        admin_conn = await asyncpg.connect(admin_url, timeout=3)
    except (OSError, asyncpg.PostgresError, TimeoutError) as exc:
        pytest.fail(f"Configured TYR_TEST_DB_URL is unreachable or failed: {exc}")
    return admin_url, admin_conn


def replace_db_credentials(db_url: str, username: str, password: str) -> str:
    parsed = urlparse(db_url)
    host = parsed.hostname or "127.0.0.1"
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{username}:{password}@{host}{port}"
    return urlunparse(parsed._replace(netloc=netloc))


@pytest.fixture
async def pg_db_url() -> AsyncIterator[str]:
    admin_url, admin_conn = await _open_disposable_test_admin_url()
    temp_db = f"tyr_test_{uuid4().hex[:12]}"
    try:
        await admin_conn.execute(f'CREATE DATABASE "{temp_db}"')
    finally:
        await admin_conn.close()

    parsed = urlparse(admin_url)
    temp_url = urlunparse(parsed._replace(path=f"/{temp_db}"))
    try:
        yield temp_url
    finally:
        cleanup_conn = await asyncpg.connect(admin_url, timeout=5)
        try:
            await cleanup_conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname=$1 AND pid <> pg_backend_pid()",
                temp_db,
            )
            await cleanup_conn.execute(f'DROP DATABASE IF EXISTS "{temp_db}"')
        finally:
            await cleanup_conn.close()


@pytest.fixture
async def seeded_pg_pool(pg_db_url: str) -> AsyncIterator[asyncpg.Pool]:
    settings = make_settings(db_url=pg_db_url)
    conn = await asyncpg.connect(pg_db_url)
    providers = Providers(settings)
    try:
        await init_connection(conn)
        await apply_migrations(conn, MIGRATIONS_DIR)
        await seed_connection(conn, settings, providers)
    finally:
        await providers.close()
        await conn.close()

    pool = await asyncpg.create_pool(pg_db_url, min_size=1, max_size=4, init=init_connection)
    try:
        yield pool
    finally:
        await pool.close()


def load_products_json() -> list[dict[str, Any]]:
    return json.loads((SEED_DIR / "products.json").read_text(encoding="utf-8"))


def load_policies_json() -> list[dict[str, Any]]:
    return json.loads((SEED_DIR / "policies.json").read_text(encoding="utf-8"))
