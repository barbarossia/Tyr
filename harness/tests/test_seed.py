import inspect
import math

import pytest

from app.db import seed as seed_module
from app.db.seed import (
    build_hnsw_index_sql,
    compute_seed_checksum,
    index_name_for_model,
    load_seed_corpus,
    seed_connection,
    validate_model_id,
)
from app.providers import Providers, deterministic_embedding
from tests.conftest import (
    DB_DIR,
    FakeAsyncpgConnection,
    load_policies_json,
    load_products_json,
    make_settings,
)


def test_seed_corpus_counts_ids_and_cat_toy_boundary_set():
    products = load_products_json()
    policies = load_policies_json()

    assert len(products) == 24
    assert len({p["productId"] for p in products}) == 24

    by_id = {p["productId"]: p for p in products}
    for required_id in (
        "prod_pounce_mouse",
        "prod_crinkle_tunnel",
        "prod_felt_ball",
        "prod_puzzle_box",
        "prod_cat_wand",
        "prod_cat_tree",
        "prod_sold_out_mouse",
        "prod_nail_trim",
        "prod_bath_visit",
    ):
        assert required_id in by_id

    cat_toys = [p for p in products if "cat" in p["species"] and p["category"] == "toy"]
    in_stock_prices = sorted(p["priceCents"] for p in cat_toys if p["inStock"])
    out_of_stock = [p for p in cat_toys if not p["inStock"]]

    assert any(price < 2000 for price in in_stock_prices)
    assert 1999 in in_stock_prices
    assert 2000 in in_stock_prices
    assert any(price > 2000 for price in in_stock_prices)
    assert len(out_of_stock) >= 1
    assert by_id["prod_sold_out_mouse"]["inStock"] is False

    services = [p for p in products if p["kind"] == "service"]
    assert len(services) == 2
    assert {s["productId"] for s in services} == {"prod_nail_trim", "prod_bath_visit"}

    valid_species = {"cat", "dog", "bird", "fish", "small-pet"}
    valid_categories = {"toy", "food", "bed", "litter", "grooming", "travel"}
    for p in products:
        assert p["species"] and set(p["species"]).issubset(valid_species)
        assert p["category"] in valid_categories
        assert p["kind"] in {"product", "service"}
        assert type(p["priceCents"]) is int and p["priceCents"] > 0
        assert isinstance(p["inStock"], bool)

    assert len(policies) == 4
    assert [d["topic"] for d in policies] == ["returns", "shipping", "food", "grooming"]
    passages = [psg for doc in policies for psg in doc["passages"]]
    assert len(passages) == 11
    assert len({psg["id"] for psg in passages}) == 11
    assert any(psg["id"] == "pol_returns_60d" for psg in passages)


def test_deterministic_embeddings_are_1536_dim_unit_vectors_and_reproducible():
    v1 = deterministic_embedding("Feather Pounce Mouse cat toy product")
    v2 = deterministic_embedding("Feather Pounce Mouse cat toy product")
    assert v1 == v2
    assert len(v1) == 1536
    assert all(isinstance(x, float) and math.isfinite(x) for x in v1)
    assert math.isclose(sum(x * x for x in v1), 1.0, rel_tol=1e-6)


def test_seed_checksum_determinism_and_partial_hnsw_index_builders():
    _, _, products_text, policies_text = load_seed_corpus(DB_DIR)
    c1 = compute_seed_checksum(products_text, policies_text, "deterministic-v1")
    c2 = compute_seed_checksum(products_text, policies_text, "deterministic-v1")
    c3 = compute_seed_checksum(products_text, policies_text, "text-embedding-3-small")

    assert c1 == c2
    assert c1 != c3

    assert validate_model_id("deterministic-v1") == "deterministic-v1"
    with pytest.raises(ValueError, match="Invalid embedding model_id"):
        validate_model_id("bad'; DROP TABLE tyr.products;--")

    assert (
        index_name_for_model("product_embeddings_hnsw", "text-embedding-3-small")
        == "product_embeddings_hnsw_text_embedding_3_small"
    )
    sql = build_hnsw_index_sql(
        "tyr.policy_passage_embeddings", "policy_embeddings_hnsw", "deterministic-v1"
    )
    assert "CREATE INDEX IF NOT EXISTS policy_embeddings_hnsw_deterministic_v1" in sql
    assert "WITH (m = 16, ef_construction = 64)" in sql
    assert "WHERE model_id = 'deterministic-v1'" in sql


def test_seed_source_never_mutates_shopper_conversation_tables():
    source = inspect.getsource(seed_module)
    for forbidden in (
        "tyr.visitors",
        "tyr.sessions",
        "tyr.turns",
        "tyr.checkpoints",
        "tyr.preferences",
        "tyr.retrieval_events",
    ):
        assert forbidden not in source


async def test_unit_seed_connection_is_idempotent_on_matching_checksum():
    settings = make_settings()
    providers = Providers(settings)
    _, _, products_text, policies_text = load_seed_corpus(DB_DIR)
    expected_checksum = compute_seed_checksum(products_text, policies_text, settings.model_id)

    stored_checksum = {"value": None}

    async def fake_fetchval(query: str, *args):
        if "SELECT checksum FROM tyr.seed_versions" in query:
            return stored_checksum["value"]
        return None

    async def fake_execute(query: str, *args):
        if "INSERT INTO tyr.seed_versions" in query:
            stored_checksum["value"] = args[0]
        return "OK"

    conn = FakeAsyncpgConnection(fetchval_handler=fake_fetchval, execute_handler=fake_execute)
    try:
        first = await seed_connection(conn, settings, providers)
        assert first == {"changed": True, "checksum": expected_checksum}
        product_inserts = [q for q, _ in conn.executed if "INSERT INTO tyr.products" in q]
        passage_inserts = [q for q, _ in conn.executed if "INSERT INTO tyr.policy_passages" in q]
        index_creates = [q for q, _ in conn.executed if "CREATE INDEX IF NOT EXISTS" in q]
        assert len(product_inserts) == 24
        assert len(passage_inserts) == 11
        assert len(index_creates) == 2

        conn.executed.clear()
        second = await seed_connection(conn, settings, providers)
        assert second == {"changed": False, "checksum": expected_checksum}
        assert not any("INSERT INTO tyr.products" in q for q, _ in conn.executed)
    finally:
        await providers.close()
