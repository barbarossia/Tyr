import json
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest

from app.db import store
from app.db.migrate import apply_migrations
from app.db.roles import provision_roles_connection
from app.db.seed import seed_connection
from app.models import Constraints
from app.providers import Providers, deterministic_embedding
from tests.conftest import MIGRATIONS_DIR, make_settings, replace_db_credentials


async def test_postgres_migrations_repeat_and_tamper_rejection(pg_db_url: str, tmp_path: Path):
    for p in sorted(MIGRATIONS_DIR.glob("*.sql")):
        (tmp_path / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")

    conn = await asyncpg.connect(pg_db_url)
    try:
        first = await apply_migrations(conn, tmp_path)
        assert first["applied"] == ["0001_init.sql", "0002_roles_and_indexes.sql"]

        second = await apply_migrations(conn, tmp_path)
        assert second == {"applied": [], "skipped": ["0001_init.sql", "0002_roles_and_indexes.sql"]}

        (tmp_path / "0001_init.sql").write_text("-- tampered", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Applied migration changed: 0001_init.sql"):
            await apply_migrations(conn, tmp_path)
    finally:
        await conn.close()


async def test_postgres_seed_idempotency_and_conversation_preservation(pg_db_url: str):
    settings = make_settings(db_url=pg_db_url)
    conn = await asyncpg.connect(pg_db_url)
    providers = Providers(settings)
    try:
        await store.init_connection(conn)
        await apply_migrations(conn, MIGRATIONS_DIR)

        first = await seed_connection(conn, settings, providers)
        assert first["changed"] is True

        visitor_id = uuid4()
        await store.ensure_visitor(conn, visitor_id)
        snap = await store.create_session(conn, visitor_id)
        await store.upsert_preference(conn, visitor_id, "preferredSpecies", "cat")

        second = await seed_connection(conn, settings, providers)
        assert second == {"changed": False, "checksum": first["checksum"]}

        reloaded = await store.snapshot(conn, UUID(snap["sessionId"]), visitor_id)
        assert reloaded["preferences"][0]["value"] == "cat"
        assert await conn.fetchval("SELECT count(*) FROM tyr.products") == 24
        assert await conn.fetchval("SELECT count(*) FROM tyr.policy_passages") == 11
    finally:
        await providers.close()
        await conn.close()


async def test_postgres_catalog_boundaries_exact_ranking_policy_and_readiness(
    seeded_pg_pool: asyncpg.Pool,
):
    settings = make_settings()
    async with seeded_pg_pool.acquire() as conn:
        exclusive = await store.catalog(
            conn, species="cat", category="toy", max_price=2000, inclusive=False, in_stock=True
        )
        assert [p["productId"] for p in exclusive] == [
            "prod_pounce_mouse",
            "prod_crinkle_tunnel",
            "prod_felt_ball",
        ]

        inclusive = await store.catalog(
            conn, species="cat", category="toy", max_price=2000, inclusive=True, in_stock=True
        )
        assert [p["productId"] for p in inclusive] == [
            "prod_pounce_mouse",
            "prod_crinkle_tunnel",
            "prod_felt_ball",
            "prod_puzzle_box",
        ]

        with_oos = await store.catalog(
            conn, species="cat", category="toy", max_price=2000, inclusive=False, in_stock=None
        )
        assert "prod_sold_out_mouse" in [p["productId"] for p in with_oos]

        services = await store.catalog(conn, kind="service", in_stock=True)
        assert {p["productId"] for p in services} == {"prod_nail_trim", "prod_bath_visit"}

        detail = await store.get_product(conn, "prod_nail_trim")
        assert detail is not None and detail["kind"] == "service"
        assert await store.get_product(conn, "prod_missing") is None

        emb = deterministic_embedding("cat toy play")
        ranked_20 = await store.ranked_products(
            conn,
            Constraints(
                species="cat",
                category="toy",
                budget_max_cents=2000,
                budget_inclusive=False,
                kind="product",
            ),
            emb,
            settings.model_id,
        )
        ranked_30 = await store.ranked_products(
            conn,
            Constraints(
                species="cat",
                category="toy",
                budget_max_cents=3000,
                budget_inclusive=True,
                kind="product",
            ),
            emb,
            settings.model_id,
        )
        ids_20 = [p["productId"] for p in ranked_20]
        ids_30 = [p["productId"] for p in ranked_30]
        assert "prod_puzzle_box" not in ids_20
        assert "prod_sold_out_mouse" not in ids_30
        # Exact ranking over eligible survivors keeps relative order unchanged when budget widens.
        survivors_in_30 = [pid for pid in ids_30 if pid in set(ids_20)]
        assert survivors_in_30 == [pid for pid in ids_20 if pid in set(survivors_in_30)]

        policy = await store.policy_evidence(
            conn,
            "returns",
            deterministic_embedding("returns returns policy"),
            settings.model_id,
        )
        assert any(p["id"] == "pol_returns_60d" for p in policy)

    ready = await store.readiness(seeded_pg_pool, settings.model_id)
    assert ready["status"] == "ok"
    assert ready["schemaVersion"] >= 2


async def test_postgres_runtime_role_privileges(pg_db_url: str):
    app_pw = f"app-{uuid4().hex}"
    api_pw = f"api-{uuid4().hex}"
    admin = await asyncpg.connect(pg_db_url)
    try:
        await apply_migrations(admin, MIGRATIONS_DIR)
        await provision_roles_connection(admin, app_password=app_pw, api_password=api_pw)
    finally:
        await admin.close()

    visitor_id = uuid4()
    api_conn = await asyncpg.connect(replace_db_credentials(pg_db_url, "tyr_api", api_pw))
    try:
        await store.ensure_visitor(api_conn, visitor_id)
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await api_conn.execute(
                "INSERT INTO tyr.sessions(session_id, visitor_id) VALUES($1, $2)",
                uuid4(),
                visitor_id,
            )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await api_conn.execute(
                "INSERT INTO tyr.preferences(visitor_id, key, value) "
                "VALUES($1, 'preferredSpecies', '\"cat\"'::jsonb)",
                visitor_id,
            )
    finally:
        await api_conn.close()

    app_conn = await asyncpg.connect(replace_db_credentials(pg_db_url, "tyr_app", app_pw))
    try:
        await store.init_connection(app_conn)
        snap = await store.create_session(app_conn, visitor_id)
        assert snap["revision"] == 0
        await store.upsert_preference(app_conn, visitor_id, "preferredSpecies", "cat")
        assert (await store.preferences(app_conn, visitor_id))[0]["value"] == "cat"
    finally:
        await app_conn.close()

    # Verify the exact ReadModel.PreferencesSql expression from api/Tyr.Api/ReadModel.cs
    # against PostgreSQL using the restricted tyr_api role (empty and populated rows).
    api_read_conn = await asyncpg.connect(replace_db_credentials(pg_db_url, "tyr_api", api_pw))
    try:
        read_model_cs = (
            Path(__file__).resolve().parents[2] / "api" / "Tyr.Api" / "ReadModel.cs"
        ).read_text(encoding="utf-8")
        marker = 'PreferencesSql = """'
        start = read_model_cs.index(marker) + len(marker)
        end = read_model_cs.index('""";', start)
        pref_sql = read_model_cs[start:end].replace("@visitorId", "$1")

        assert json.loads(await api_read_conn.fetchval(pref_sql, uuid4())) == []
        assert json.loads(await api_read_conn.fetchval(pref_sql, visitor_id)) == [
            {
                "key": "preferredSpecies",
                "value": "cat",
                "label": "preferredSpecies: cat",
            }
        ]
    finally:
        await api_read_conn.close()
