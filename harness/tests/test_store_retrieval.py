from uuid import uuid4

import pytest

from app.db import store
from app.models import Constraints
from app.providers import deterministic_embedding
from tests.conftest import FakeAsyncpgConnection, FakeAsyncpgPool, load_products_json


def _apply_eligibility_python(
    products: list[dict],
    *,
    species: str | None = None,
    category: str | None = None,
    max_price: int | None = None,
    inclusive: bool = False,
    in_stock: bool | None = True,
    kind: str | None = None,
) -> list[dict]:
    """Reference mirror of store.ELIGIBILITY for offline verification of seed boundary data."""
    result = []
    for p in products:
        if species is not None and species not in p["species"]:
            continue
        if category is not None and p["category"] != category:
            continue
        if max_price is not None:
            if not (p["priceCents"] < max_price or (inclusive and p["priceCents"] == max_price)):
                continue
        if in_stock is True and not p["inStock"]:
            continue
        if kind is not None and p["kind"] != kind:
            continue
        result.append(p)
    return result


def test_eligibility_predicate_sql_structure():
    assert "$1::text IS NULL OR species @> ARRAY[$1]::text[]" in store.ELIGIBILITY
    assert "$2::text IS NULL OR category=$2" in store.ELIGIBILITY
    assert (
        "$3::integer IS NULL OR price_cents < $3 OR ($4::boolean IS TRUE AND price_cents=$3)"
        in store.ELIGIBILITY
    )
    assert "$5::boolean IS NOT TRUE OR in_stock" in store.ELIGIBILITY
    assert "$6::text IS NULL OR kind=$6" in store.ELIGIBILITY


def test_eligibility_price_stock_kind_and_species_boundaries_on_seed_corpus():
    products = load_products_json()

    exclusive_20 = _apply_eligibility_python(
        products, species="cat", category="toy", max_price=2000, inclusive=False, in_stock=True
    )
    assert [p["productId"] for p in exclusive_20] == [
        "prod_pounce_mouse",
        "prod_crinkle_tunnel",
        "prod_felt_ball",
    ]
    assert all(p["priceCents"] < 2000 for p in exclusive_20)

    inclusive_20 = _apply_eligibility_python(
        products, species="cat", category="toy", max_price=2000, inclusive=True, in_stock=True
    )
    assert "prod_puzzle_box" in [p["productId"] for p in inclusive_20]
    assert "prod_cat_wand" not in [p["productId"] for p in inclusive_20]
    assert "prod_sold_out_mouse" not in [p["productId"] for p in inclusive_20]

    all_stock = _apply_eligibility_python(
        products, species="cat", category="toy", max_price=2000, inclusive=False, in_stock=None
    )
    assert "prod_sold_out_mouse" in [p["productId"] for p in all_stock]

    services = _apply_eligibility_python(products, kind="service", in_stock=True)
    assert {p["productId"] for p in services} == {"prod_nail_trim", "prod_bath_visit"}

    cat_grooming_all = _apply_eligibility_python(
        products, species="cat", category="grooming", kind=None, in_stock=True
    )
    assert {p["productId"] for p in cat_grooming_all} == {"prod_brush", "prod_nail_trim"}


def test_clamp_catalog_limit():
    assert store.clamp_catalog_limit(None) == 20
    assert store.clamp_catalog_limit(0) == 1
    assert store.clamp_catalog_limit(-10) == 1
    assert store.clamp_catalog_limit(1) == 1
    assert store.clamp_catalog_limit(25) == 25
    assert store.clamp_catalog_limit(50) == 50
    assert store.clamp_catalog_limit(500) == 50


async def test_unit_catalog_and_get_product_parameter_binding():
    conn = FakeAsyncpgConnection()

    await store.catalog(
        conn,
        species="cat",
        category="toy",
        max_price=2000,
        inclusive=False,
        in_stock=None,
        kind=None,
        limit=999,
    )
    query, args = conn.executed[-1]
    assert store.PRODUCT_SELECT in query
    assert store.ELIGIBILITY in query
    assert "ORDER BY price_cents,product_id LIMIT $7" in query
    assert args == ("cat", "toy", 2000, False, None, None, 50)

    await store.catalog(conn, limit=0)
    assert conn.executed[-1][1][6] == 1
    assert conn.executed[-1][1][4] is True

    await store.get_product(conn, "prod_nail_trim")
    q_prod, a_prod = conn.executed[-1]
    assert q_prod.startswith(store.PRODUCT_SELECT)
    assert "WHERE product_id=$1" in q_prod
    assert a_prod == ("prod_nail_trim",)


async def test_unit_ranked_products_uses_exact_materialized_cte_and_disables_indexscan():
    conn = FakeAsyncpgConnection()
    fields = Constraints(
        species="cat", category="toy", budget_max_cents=2000, budget_inclusive=False, kind="product"
    )
    emb = deterministic_embedding("cat toy under 20")

    await store.ranked_products(conn, fields, emb, "deterministic-v1")

    assert conn.transactions == [{"readonly": True, "closed": True}]
    assert conn.executed[0] == ("SET LOCAL enable_indexscan=off", ())
    query, args = conn.executed[1]
    assert "WITH eligible AS MATERIALIZED (" in query
    assert store.ELIGIBILITY in query
    assert "ORDER BY e.embedding <=> $8::vector,p.product_id LIMIT 5" in query
    assert args[:7] == ("cat", "toy", 2000, False, True, "product", "deterministic-v1")


async def test_unit_policy_evidence_query_shape():
    conn = FakeAsyncpgConnection()
    emb = deterministic_embedding("returns returns policy")

    await store.policy_evidence(conn, "returns", emb, "deterministic-v1")
    query, args = conn.executed[-1]
    assert "WHERE d.topic=$1 AND e.model_id=$2 AND 1-(e.embedding <=> $3::vector)>=0.35" in query
    assert "ORDER BY e.embedding <=> $3::vector,p.passage_id LIMIT 3" in query
    assert args[:2] == ("returns", "deterministic-v1")


async def test_unit_readiness_checks_extension_model_corpus_and_metadata():
    state = {
        "extversion": "0.8.7",
        "model": {"dimension": 1536, "metric": "cosine"},
        "product_count": 24,
        "missing_products": 0,
        "passage_count": 11,
        "missing_passages": 0,
        "schema_version": 2,
        "seed_checksum": "abc123",
    }

    async def fake_fetchval(query: str, *args):
        if "pg_extension" in query:
            return state["extversion"]
        if "count(*) FROM tyr.products p" in query:
            return state["missing_products"]
        if "count(*) FROM tyr.products" in query:
            return state["product_count"]
        if "count(*) FROM tyr.policy_passages p" in query:
            return state["missing_passages"]
        if "count(*) FROM tyr.policy_passages" in query:
            return state["passage_count"]
        if "max(version)" in query:
            return state["schema_version"]
        if "seed_versions" in query:
            return state["seed_checksum"]
        return None

    async def fake_fetchrow(query: str, *args):
        if "tyr.embedding_models" in query:
            return state["model"]
        return None

    pool = FakeAsyncpgPool(
        FakeAsyncpgConnection(fetchval_handler=fake_fetchval, fetchrow_handler=fake_fetchrow)
    )

    ok = await store.readiness(pool, "deterministic-v1")
    assert ok == {
        "status": "ok",
        "db": "ok",
        "schemaVersion": 2,
        "seedChecksum": "abc123",
    }

    for key, bad_val, expected_msg in (
        ("extversion", "0.6.1", "pgvector >= 0.7"),
        ("extversion", None, "pgvector >= 0.7"),
        ("model", None, "Embedding model"),
        ("model", {"dimension": 768, "metric": "cosine"}, "Embedding model"),
        ("product_count", 0, "Catalog products are not seeded"),
        ("missing_products", 3, "Catalog embeddings are incomplete"),
        ("passage_count", 0, "Policy passages are not seeded"),
        ("missing_passages", 1, "Policy embeddings are incomplete"),
        ("schema_version", None, "Schema migrations"),
        ("seed_checksum", None, "Seed checksum"),
    ):
        original = state[key]
        state[key] = bad_val
        try:
            with pytest.raises(RuntimeError, match=expected_msg):
                await store.readiness(pool, "deterministic-v1")
        finally:
            state[key] = original


async def test_unit_snapshot_expands_single_turn_into_two_messages():
    session_id = uuid4()
    visitor_id = uuid4()
    turn_id = uuid4()

    async def fake_fetchrow(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "status": "active",
                "revision": 1,
            }
        if "FROM tyr.checkpoints" in query:
            return {
                "skill": "product-finder",
                "workflow_version": "1.0.0",
                "state": "collecting",
                "fields": {"species": "cat"},
                "pending_question": "What kind of product are you looking for?",
            }
        return None

    async def fake_fetch(query: str, *args):
        if "FROM tyr.turns" in query:
            return [
                {
                    "turn_id": turn_id,
                    "user_text": "I need something for my cat.",
                    "result": {
                        "assistant": {
                            "text": "What kind of product are you looking for?",
                            "citations": [],
                            "products": [],
                            "followUp": None,
                        },
                        "preferencesApplied": ["preferredSpecies"],
                    },
                }
            ]
        if "FROM tyr.preferences" in query:
            return [{"key": "preferredSpecies", "value": "cat"}]
        return []

    conn = FakeAsyncpgConnection(fetchrow_handler=fake_fetchrow, fetch_handler=fake_fetch)
    snap = await store.snapshot(conn, session_id, visitor_id)

    assert snap["sessionId"] == str(session_id)
    assert snap["revision"] == 1
    assert len(snap["messages"]) == 2
    assert snap["messages"][0]["role"] == "user"
    assert snap["messages"][0]["turnId"] == str(turn_id)
    assert snap["messages"][1]["role"] == "assistant"
    assert snap["messages"][1]["turnId"] == str(turn_id)
    assert snap["messages"][1]["preferencesApplied"] == ["preferredSpecies"]
    assert snap["workflow"]["state"] == "collecting"
    assert snap["preferences"] == [
        {"key": "preferredSpecies", "value": "cat", "label": "preferredSpecies: cat"}
    ]

    empty_conn = FakeAsyncpgConnection()
    with pytest.raises(store.Problem) as exc_info:
        await store.require_session(empty_conn, session_id, visitor_id)
    assert exc_info.value.status == 404
    assert exc_info.value.code == "session_not_found"


async def test_unit_ensure_visitor_and_preferences_helpers():
    visitor_id = uuid4()
    conn = FakeAsyncpgConnection()
    await store.ensure_visitor(conn, visitor_id)
    q_vis, a_vis = conn.executed[-1]
    assert "INSERT INTO tyr.visitors(visitor_id)" in q_vis
    assert "ON CONFLICT(visitor_id) DO UPDATE" in q_vis
    assert a_vis == (visitor_id,)

    await store.upsert_preference(conn, visitor_id, "preferredBudgetCents", 2000)
    q_pref, a_pref = conn.executed[-1]
    assert "INSERT INTO tyr.preferences(visitor_id,key,value)" in q_pref
    assert a_pref == (visitor_id, "preferredBudgetCents", 2000)
