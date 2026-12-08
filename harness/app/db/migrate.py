import asyncio
import hashlib

import asyncpg

from app.config import Settings


async def migrate(settings: Settings):
    conn = await asyncpg.connect(settings.db_url.get_secret_value())
    try:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(827001)")
            await conn.execute("CREATE SCHEMA IF NOT EXISTS tyr")
            await conn.execute("""CREATE TABLE IF NOT EXISTS tyr.schema_migrations (
                version integer PRIMARY KEY, name text NOT NULL, checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now())""")
            for path in sorted((settings.data_root / "migrations").glob("*.sql")):
                version = int(path.stem.split("_")[0])
                source = path.read_text(encoding="utf-8")
                digest = hashlib.sha256(source.encode()).hexdigest()
                prior = await conn.fetchval(
                    "SELECT checksum FROM tyr.schema_migrations WHERE version=$1", version
                )
                if prior is not None:
                    if prior != digest:
                        raise RuntimeError(f"Applied migration changed: {path.name}")
                    continue
                await conn.execute(source)
                await conn.execute(
                    "INSERT INTO tyr.schema_migrations(version,name,checksum) VALUES($1,$2,$3)",
                    version,
                    path.name,
                    digest,
                )
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(migrate(Settings()))
