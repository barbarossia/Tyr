from uuid import UUID, uuid4

import pytest

from app.db.store import ensure_visitor
from app.memory import InMemoryStore, MemoryStore, PostgresMemory


async def _run_memory_protocol_suite(mem: MemoryStore, visitor_a: UUID, visitor_b: UUID) -> None:
    assert await mem.read(visitor_a) == {}
    assert await mem.read(visitor_b) == {}

    await mem.upsert(visitor_a, "preferredSpecies", "cat")
    await mem.upsert(visitor_a, "preferredCategory", "toy")
    await mem.upsert(visitor_a, "preferredBudgetCents", 2000)

    prefs_a = await mem.read(visitor_a)
    assert prefs_a == {
        "preferredSpecies": "cat",
        "preferredCategory": "toy",
        "preferredBudgetCents": 2000,
    }
    assert await mem.read(visitor_b) == {}

    # Mutating the returned dict must not leak into store internals.
    prefs_a["preferredSpecies"] = "dog"
    assert (await mem.read(visitor_a))["preferredSpecies"] == "cat"

    # Upsert overwrites one key cleanly and isolates visitors.
    await mem.upsert(visitor_a, "preferredBudgetCents", 3000)
    await mem.upsert(visitor_b, "preferredSpecies", "dog")
    assert (await mem.read(visitor_a))["preferredBudgetCents"] == 3000
    assert await mem.read(visitor_b) == {"preferredSpecies": "dog"}

    # Deleting visitor A's key does not affect visitor B; deleting absent valid key is a no-op.
    await mem.delete(visitor_a, "preferredSpecies")
    await mem.delete(visitor_a, "preferredSpecies")
    assert await mem.read(visitor_a) == {
        "preferredCategory": "toy",
        "preferredBudgetCents": 3000,
    }
    assert await mem.read(visitor_b) == {"preferredSpecies": "dog"}

    for bad_key, bad_val in (
        ("unknownKey", "cat"),
        ("preferredSpecies", "dragon"),
        ("preferredSpecies", None),
        ("preferredSpecies", 123),
        ("preferredCategory", "furniture"),
        ("preferredCategory", None),
        ("preferredBudgetCents", 99),
        ("preferredBudgetCents", 50001),
        ("preferredBudgetCents", "2000"),
        ("preferredBudgetCents", True),
        ("preferredBudgetCents", None),
    ):
        with pytest.raises(ValueError):
            await mem.upsert(visitor_a, bad_key, bad_val)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        await mem.delete(visitor_a, "unknownKey")


async def test_in_memory_store_satisfies_memory_protocol():
    await _run_memory_protocol_suite(InMemoryStore(), uuid4(), uuid4())


async def test_postgres_memory_satisfies_memory_protocol(seeded_pg_pool):
    visitor_a = uuid4()
    visitor_b = uuid4()
    async with seeded_pg_pool.acquire() as conn:
        await ensure_visitor(conn, visitor_a)
        await ensure_visitor(conn, visitor_b)
    await _run_memory_protocol_suite(PostgresMemory(seeded_pg_pool), visitor_a, visitor_b)
