from pathlib import Path

import pytest

from app.db.migrate import apply_migrations, discover_migrations, migration_checksum
from app.db.roles import (
    ROLE_PRIVILEGE_STATEMENTS,
    build_role_login_sql,
    provision_roles,
    provision_roles_connection,
    quote_pg_literal,
    validate_role_name,
    validate_role_password,
)
from tests.conftest import MIGRATIONS_DIR, FakeAsyncpgConnection

EXPECTED_0001_SHA256 = "2037193bd46b4fec207818da8d653e41ae268d4e58bfb1d38356ba7c3f289ad6"


def test_initial_migration_preserved_and_migrations_ordered():
    migrations = discover_migrations(MIGRATIONS_DIR)
    versions = [v for v, _ in migrations]
    names = [p.name for _, p in migrations]

    assert versions == sorted(versions)
    assert names[0] == "0001_init.sql"
    assert "0002_roles_and_indexes.sql" in names

    init_source = (MIGRATIONS_DIR / "0001_init.sql").read_text(encoding="utf-8")
    assert migration_checksum(init_source) == EXPECTED_0001_SHA256
    for table in (
        "tyr.visitors",
        "tyr.sessions",
        "tyr.turns",
        "tyr.checkpoints",
        "tyr.preferences",
        "tyr.retrieval_events",
        "tyr.products",
        "tyr.policy_documents",
        "tyr.policy_passages",
        "tyr.embedding_models",
        "tyr.product_embeddings",
        "tyr.policy_passage_embeddings",
        "tyr.seed_versions",
    ):
        assert table in init_source


def test_0002_migration_defines_indexes_and_least_privilege_roles():
    sql = (MIGRATIONS_DIR / "0002_roles_and_indexes.sql").read_text(encoding="utf-8")
    assert "turns_by_session_seq" in sql
    assert "retrieval_by_turn" in sql
    assert "CREATE ROLE tyr_app NOLOGIN" in sql
    assert "CREATE ROLE tyr_api NOLOGIN" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA tyr TO tyr_app" in sql
    assert "GRANT SELECT ON ALL TABLES IN SCHEMA tyr TO tyr_api" in sql
    assert "GRANT INSERT, UPDATE ON tyr.visitors TO tyr_api" in sql
    assert "PASSWORD" not in sql.upper()


def test_discover_migrations_orders_numerically_and_rejects_duplicates(tmp_path: Path):
    (tmp_path / "0010_later.sql").write_text("SELECT 10;", encoding="utf-8")
    (tmp_path / "0002_second.sql").write_text("SELECT 2;", encoding="utf-8")
    (tmp_path / "0001_first.sql").write_text("SELECT 1;", encoding="utf-8")

    ordered = discover_migrations(tmp_path)
    assert [v for v, _ in ordered] == [1, 2, 10]

    (tmp_path / "02_conflict.sql").write_text("SELECT 2;", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate migration version 2"):
        discover_migrations(tmp_path)


def test_discover_migrations_rejects_bad_filename_and_missing_dir(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        discover_migrations(tmp_path / "missing")

    (tmp_path / "init.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid migration filename"):
        discover_migrations(tmp_path)


async def test_unit_apply_migrations_tracks_checksums_and_rejects_tampered_file(tmp_path: Path):
    (tmp_path / "0001_init.sql").write_text("CREATE TABLE t1(id int);", encoding="utf-8")
    (tmp_path / "0002_extra.sql").write_text("CREATE TABLE t2(id int);", encoding="utf-8")

    applied_checksums: dict[int, str] = {}

    async def fake_fetchval(query: str, *args):
        if "SELECT checksum FROM tyr.schema_migrations" in query:
            return applied_checksums.get(args[0])
        return None

    async def fake_execute(query: str, *args):
        if "INSERT INTO tyr.schema_migrations" in query:
            applied_checksums[args[0]] = args[2]
        return "OK"

    conn = FakeAsyncpgConnection(fetchval_handler=fake_fetchval, execute_handler=fake_execute)

    first = await apply_migrations(conn, tmp_path)
    assert first == {"applied": ["0001_init.sql", "0002_extra.sql"], "skipped": []}

    second = await apply_migrations(conn, tmp_path)
    assert second == {"applied": [], "skipped": ["0001_init.sql", "0002_extra.sql"]}

    (tmp_path / "0001_init.sql").write_text("CREATE TABLE t1(id bigint);", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Applied migration changed: 0001_init.sql"):
        await apply_migrations(conn, tmp_path)


def test_role_validation_and_safe_sql_generation():
    assert validate_role_name("tyr_app") == "tyr_app"
    assert validate_role_name("tyr_api") == "tyr_api"
    with pytest.raises(ValueError, match="Unsupported runtime role"):
        validate_role_name("postgres")

    with pytest.raises(ValueError):
        validate_role_password("")
    with pytest.raises(ValueError):
        validate_role_password("   ")
    with pytest.raises(ValueError):
        validate_role_password("bad\x00pass")

    assert quote_pg_literal("p'ass") == "'p''ass'"
    sql = build_role_login_sql("tyr_api", "sec'ret")
    assert "tyr_api" in sql
    assert "'sec''ret'" in sql


async def test_unit_provision_roles_uses_parameterized_format_and_grants():
    executed: list[tuple[str, tuple]] = []

    async def fake_fetchval(query: str, *args):
        if "SELECT EXISTS" in query:
            return args[0] == "tyr_app"
        if "SELECT format" in query:
            return f"-- formatted {args[0]}"
        return None

    async def fake_execute(query: str, *args):
        executed.append((query, args))
        return "OK"

    conn = FakeAsyncpgConnection(fetchval_handler=fake_fetchval, execute_handler=fake_execute)
    result = await provision_roles_connection(
        conn, app_password="app-secret-value", api_password="api-secret-value"
    )
    assert result == {"updatedRoles": ["tyr_app", "tyr_api"]}
    executed_sql = [q for q, _ in executed]
    assert "-- formatted tyr_app" in executed_sql
    assert "-- formatted tyr_api" in executed_sql
    for stmt in ROLE_PRIVILEGE_STATEMENTS:
        assert stmt in executed_sql

    with pytest.raises(ValueError, match="Supply at least one"):
        await provision_roles("postgresql://localhost/tyr")
