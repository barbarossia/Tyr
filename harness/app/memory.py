from typing import Protocol
from uuid import UUID

from app.db.store import upsert_preference
from app.models import validate_preference


class MemoryStore(Protocol):
    async def read(self, visitor_id: UUID) -> dict: ...
    async def upsert(self, visitor_id: UUID, key: str, value: str | int) -> None: ...
    async def delete(self, visitor_id: UUID, key: str) -> None: ...


class PostgresMemory:
    def __init__(self, pool):
        self.pool = pool

    async def read(self, visitor_id):
        async with self.pool.acquire() as conn:
            return {
                r["key"]: r["value"]
                for r in await conn.fetch(
                    "SELECT key,value FROM tyr.preferences WHERE visitor_id=$1", visitor_id
                )
            }

    async def upsert(self, visitor_id, key, value):
        value = validate_preference(key, value)
        async with self.pool.acquire() as conn:
            await upsert_preference(conn, visitor_id, key, value)

    async def delete(self, visitor_id, key):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM tyr.preferences WHERE visitor_id=$1 AND key=$2", visitor_id, key
            )


class InMemoryStore:
    def __init__(self):
        self.values = {}

    async def read(self, visitor_id):
        return dict(self.values.get(visitor_id, {}))

    async def upsert(self, visitor_id, key, value):
        self.values.setdefault(visitor_id, {})[key] = validate_preference(key, value)

    async def delete(self, visitor_id, key):
        self.values.get(visitor_id, {}).pop(key, None)
