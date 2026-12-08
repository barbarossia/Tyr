import asyncio
import hashlib
import re
from pathlib import Path

import asyncpg

from app.config import Settings

MIGRATION_NAME_RE = re.compile(r"^(\d+)_[A-Za-z0-9_]+\.sql$")


def migration_checksum(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def discover_migrations(migrations_dir: Path) -> list[tuple[int, Path]]:
    if not migrations_dir.is_dir():
        raise FileNotFoundError(f"Migrations directory does not exist: {migrations_dir}")
    discovered: list[tuple[int, Path]] = []
    seen_versions: dict[int, str] = {}
    for path in sorted(migrations_dir.glob("*.sql")):
        match = MIGRATION_NAME_RE.match(path.name)
        if not match:
            raise ValueError(f"Invalid migration filename: {path.name}")
        version = int(match.group(1))
        if version in seen_versions:
            raise ValueError(
                f"Duplicate migration version {version}: {seen_versions[version]} and {path.name}"
            )
        seen_versions[version] = path.name
        discovered.append((version, path))
    discovered.sort(key=lambda item: (item[0], item[1].name))
    return discovered


async def apply_migrations(conn, migrations_dir: Path) -> dict[str, list[str]]:
    applied: list[str] = []
    skipped: list[str] = []
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(827001)")
        await conn.execute("CREATE SCHEMA IF NOT EXISTS tyr")
        await conn.execute(
            """CREATE TABLE IF NOT EXISTS tyr.schema_migrations (
                version integer PRIMARY KEY, name text NOT NULL, checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now())"""
        )
        for version, path in discover_migrations(migrations_dir):
            source = path.read_text(encoding="utf-8")
            digest = migration_checksum(source)
            prior = await conn.fetchval(
                "SELECT checksum FROM tyr.schema_migrations WHERE version=$1", version
            )
            if prior is not None:
                if prior != digest:
                    raise RuntimeError(f"Applied migration changed: {path.name}")
                skipped.append(path.name)
                continue
            await conn.execute(source)
            await conn.execute(
                "INSERT INTO tyr.schema_migrations(version,name,checksum) VALUES($1,$2,$3)",
                version,
                path.name,
                digest,
            )
            applied.append(path.name)
    return {"applied": applied, "skipped": skipped}


async def migrate(settings: Settings) -> dict[str, list[str]]:
    conn = await asyncpg.connect(settings.db_url.get_secret_value())
    try:
        return await apply_migrations(conn, settings.data_root / "migrations")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(migrate(Settings()))
