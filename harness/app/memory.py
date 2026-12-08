from typing import Protocol
from uuid import UUID

import asyncpg

from app.db.store import upsert_preference
from app.models import validate_preference

SUPPORTED_PREFERENCE_KEYS = (
    "preferredSpecies",
    "preferredCategory",
    "preferredBudgetCents",
)


def _validate_preference_key(key: str) -> str:
    if key not in SUPPORTED_PREFERENCE_KEYS:
        raise ValueError(f"Unsupported preference key: {key}")
    return key


def _validate_preference_kv(key: str, value: str | int) -> str | int:
    _validate_preference_key(key)
    if value is None:
        raise ValueError("Preference value must not be None")
    if key in ("preferredSpecies", "preferredCategory") and not isinstance(value, str):
        raise ValueError("Preference value must be a string")
    return validate_preference(key, value)


class MemoryStore(Protocol):
    async def read(self, visitor_id: UUID) -> dict[str, str | int]: ...
    async def upsert(self, visitor_id: UUID, key: str, value: str | int) -> None: ...
    async def delete(self, visitor_id: UUID, key: str) -> None: ...


class PostgresMemory:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def read(self, visitor_id: UUID) -> dict[str, str | int]:
        async with self.pool.acquire() as conn:
            return {
                r["key"]: r["value"]
                for r in await conn.fetch(
                    "SELECT key,value FROM tyr.preferences WHERE visitor_id=$1 ORDER BY key",
                    visitor_id,
                )
            }

    async def upsert(self, visitor_id: UUID, key: str, value: str | int) -> None:
        validated = _validate_preference_kv(key, value)
        async with self.pool.acquire() as conn:
            await upsert_preference(conn, visitor_id, key, validated)

    async def delete(self, visitor_id: UUID, key: str) -> None:
        _validate_preference_key(key)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM tyr.preferences WHERE visitor_id=$1 AND key=$2", visitor_id, key
            )


class InMemoryStore:
    def __init__(self):
        self.values: dict[UUID, dict[str, str | int]] = {}

    async def read(self, visitor_id: UUID) -> dict[str, str | int]:
        return dict(self.values.get(visitor_id, {}))

    async def upsert(self, visitor_id: UUID, key: str, value: str | int) -> None:
        validated = _validate_preference_kv(key, value)
        self.values.setdefault(visitor_id, {})[key] = validated

    async def delete(self, visitor_id: UUID, key: str) -> None:
        _validate_preference_key(key)
        self.values.get(visitor_id, {}).pop(key, None)
