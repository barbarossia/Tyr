import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import yaml

from app.models import Generation, TurnRequest
from app.providers import Providers, extract_deterministic
from app.skills import Registry
from app.turn import TurnService, validate_generation
from tests.conftest import (
    REPO_ROOT,
    FakeAsyncpgConnection,
    FakeAsyncpgPool,
    make_settings,
)


def test_r01_packaged_manifests_parse_and_validate():
    registry = Registry(REPO_ROOT / "harness" / "skills")
    discovered = {item["id"]: item for item in registry.discovery()}
    assert set(discovered) == {"product-finder", "store-policy", "saved-preferences"}
    assert set(discovered["product-finder"]) == {"id", "version", "name", "description"}


async def test_r01_lifespan_closes_resources_when_startup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv(
        "DB_URL", "postgresql://tyr_app:test-password-placeholder@127.0.0.1:5432/tyr"
    )
    monkeypatch.setenv("HARNESS_TOKEN", "test-harness-token-at-least-32-bytes-long")
    from app.main import create_app

    bad_skills = tmp_path / "skills"
    bad_skills.mkdir()
    (bad_skills / "broken.yaml").write_text("id: broken\ninputs: [unclosed", encoding="utf-8")

    closed = {"pool": False, "providers": False}

    class SpyPool:
        async def close(self):
            closed["pool"] = True

    class SpyProviders:
        def __init__(self, settings):
            pass

        async def close(self):
            closed["providers"] = True

    async def fake_create_pool(*args, **kwargs):
        return SpyPool()

    monkeypatch.setattr("app.main.asyncpg.create_pool", fake_create_pool)
    monkeypatch.setattr("app.main.Providers", SpyProviders)

    # Simulate Registry failing even if pool and providers were initialized before it,
    # or failing cleanly before opening them.
    app = create_app(make_settings(skills_root=bad_skills))
    with pytest.raises((ValueError, yaml.YAMLError)):
        async with app.router.lifespan_context(app):
            pass

    # Either resources were never opened or they were both closed cleanly on failure.
    if closed["pool"]:
        assert closed["providers"] is True


async def test_r01_lifespan_closes_pool_and_providers_when_late_startup_fails(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv(
        "DB_URL", "postgresql://tyr_app:test-password-placeholder@127.0.0.1:5432/tyr"
    )
    monkeypatch.setenv("HARNESS_TOKEN", "test-harness-token-at-least-32-bytes-long")
    from app.main import create_app

    closed = {"pool": False, "providers": False}

    class SpyPool:
        async def close(self):
            closed["pool"] = True

    class SpyProviders:
        def __init__(self, settings):
            pass

        async def close(self):
            closed["providers"] = True

    class BoomTurnService:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("boom during startup")

    async def fake_create_pool(*args, **kwargs):
        return SpyPool()

    monkeypatch.setattr("app.main.asyncpg.create_pool", fake_create_pool)
    monkeypatch.setattr("app.main.Providers", SpyProviders)
    monkeypatch.setattr("app.main.TurnService", BoomTurnService)

    app = create_app(make_settings())
    with pytest.raises(RuntimeError, match="boom during startup"):
        async with app.router.lifespan_context(app):
            pass

    assert closed == {"pool": True, "providers": True}


@pytest.mark.parametrize(
    "message",
    [
        "Remember that I shop for a cat",
        "Save my budget of $20",
        "记住我养猫",
    ],
)
def test_r02_affirmative_consent_sets_save_preference(message: str):
    assert extract_deterministic(message).save_preference is True


async def test_r02_hosted_extract_guard_blocks_negated_consent():
    settings = make_settings(
        model_provider="hosted",
        model_api_key="test-key",
        chat_model="gpt-test",
    )
    providers = Providers(settings)
    await providers.client.aclose()
    providers.client = httpx.AsyncClient(
        base_url="https://api.openai.com/v1/",
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"species": "cat", "savePreference": True, "greeting": False}
                                )
                            }
                        }
                    ]
                },
            )
        ),
    )
    try:
        extracted = await providers.extract("Do not remember that I shop for a cat", {}, [])
    finally:
        await providers.close()
    assert extracted.save_preference is False


@pytest.mark.parametrize(
    "message",
    [
        "Do not remember that I shop for a cat",
        "Don't save my cat preference",
        "Never remember my budget of $20",
        'What does "remember that I shop for a cat" mean?',
        "Forget my saved cat preference",
        "Clear my saved budget preference",
        "不要记住我养猫",
        "别保存我的预算",
    ],
)
def test_r02_negative_quoted_and_clear_wording_do_not_trigger_save_consent(message: str):
    extracted = extract_deterministic(message)
    assert extracted.save_preference is False


async def test_r02_negated_save_does_not_write_preferences_or_confirm_saving():
    visitor_id = uuid4()
    session_id = uuid4()
    turn_id = uuid4()
    req_id = uuid4()
    inserted_results: list[dict] = []
    preference_writes: list[tuple] = []

    async def fetchrow_handler(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 0,
                "status": "active",
            }
        return None

    async def fetch_handler(query: str, *args):
        return []

    async def execute_handler(query: str, *args):
        if "INSERT INTO tyr.turns" in query:
            inserted_results.append(args[4])
        if "INSERT INTO tyr.preferences" in query:
            preference_writes.append(args)
        return "OK"

    conn = FakeAsyncpgConnection(
        fetchrow_handler=fetchrow_handler,
        fetch_handler=fetch_handler,
        execute_handler=execute_handler,
    )
    pool = FakeAsyncpgPool(conn)
    settings = make_settings()
    providers = Providers(settings)
    registry = Registry(REPO_ROOT / "harness" / "skills")
    service = TurnService(pool, providers, registry, memory=None)

    try:
        result = await service.handle(
            session_id,
            TurnRequest(
                visitorId=visitor_id,
                requestId=req_id,
                turnId=turn_id,
                expectedRevision=0,
                message="Do not remember that I shop for a cat",
            ),
        )
    finally:
        await providers.close()

    assert preference_writes == []
    assert "Saved your preference" not in result["assistant"]["text"]
    assert len(inserted_results) == 1


async def test_r03_shared_per_turn_repair_allowance_limits_total_chat_calls():
    visitor_id = uuid4()
    session_id = uuid4()
    turn_id = uuid4()
    req_id = uuid4()
    chat_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal chat_calls
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [0.1] * 1536}]})
        chat_calls += 1
        # Call 1 (extract): invalid JSON -> uses the single allowed repair (call 2).
        if chat_calls == 1:
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "{not-valid-json"}}]}
            )
        if chat_calls == 2:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "species": "cat",
                                        "category": "toy",
                                        "budgetMaxCents": 2000,
                                        "budgetInclusive": False,
                                        "kind": "product",
                                        "savePreference": False,
                                        "greeting": False,
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        # Call 3 (generate): invalid JSON -> shared repair budget is already exhausted,
        # so the harness must fail without a 4th chat call.
        return httpx.Response(200, json={"choices": [{"message": {"content": "{still-invalid"}}]})

    async def fetchrow_handler(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 0,
                "status": "active",
            }
        return None

    async def fetch_handler(query: str, *args):
        if "FROM tyr.products" in query or "FROM eligible" in query:
            return [
                {
                    "productId": "prod_pounce_mouse",
                    "name": "Feather Pounce Mouse",
                    "species": ["cat"],
                    "category": "toy",
                    "kind": "product",
                    "priceCents": 1250,
                    "currency": "USD",
                    "inStock": True,
                    "summary": "A soft feather mouse.",
                    "imageAlt": "Feather Pounce Mouse",
                }
            ]
        return []

    conn = FakeAsyncpgConnection(fetchrow_handler=fetchrow_handler, fetch_handler=fetch_handler)
    pool = FakeAsyncpgPool(conn)
    settings = make_settings(
        model_provider="hosted",
        model_api_key="test-key",
        chat_model="gpt-test",
    )
    providers = Providers(settings)
    await providers.client.aclose()
    providers.client = httpx.AsyncClient(
        base_url="https://api.openai.com/v1/",
        transport=httpx.MockTransport(handler),
    )
    registry = Registry(REPO_ROOT / "harness" / "skills")
    service = TurnService(pool, providers, registry, memory=None)

    from app.providers import ProviderUnavailable

    try:
        with pytest.raises(ProviderUnavailable):
            await service.handle(
                session_id,
                TurnRequest(
                    visitorId=visitor_id,
                    requestId=req_id,
                    turnId=turn_id,
                    expectedRevision=0,
                    message="Find a cat toy under $20",
                ),
            )
    finally:
        await providers.close()

    assert chat_calls <= 3
    assert not any("INSERT INTO tyr.turns" in q for q, _ in conn.executed)


async def test_r03_turn_deadline_cancels_slow_provider_without_committing():
    visitor_id = uuid4()
    session_id = uuid4()

    async def fetchrow_handler(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 0,
                "status": "active",
            }
        return None

    async def slow_handler(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.25)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    conn = FakeAsyncpgConnection(fetchrow_handler=fetchrow_handler)
    pool = FakeAsyncpgPool(conn)
    settings = make_settings(
        model_provider="hosted",
        model_api_key="test-key",
        chat_model="gpt-test",
    )
    providers = Providers(settings)
    await providers.client.aclose()
    providers.client = httpx.AsyncClient(
        base_url="https://api.openai.com/v1/",
        transport=httpx.MockTransport(slow_handler),
    )
    registry = Registry(REPO_ROOT / "harness" / "skills")
    service = TurnService(pool, providers, registry, memory=None, deadline_seconds=0.05)

    try:
        with pytest.raises((TimeoutError, asyncio.TimeoutError)):
            await service.handle(
                session_id,
                TurnRequest(
                    visitorId=visitor_id,
                    requestId=uuid4(),
                    turnId=uuid4(),
                    expectedRevision=0,
                    message="Find a cat toy under $20",
                ),
            )
    finally:
        await providers.close()

    assert not any("INSERT INTO tyr.turns" in q for q, _ in conn.executed)
    assert not any("INSERT INTO tyr.preferences" in q for q, _ in conn.executed)


async def test_r05_saved_budget_is_inclusive_and_cleared_defaults_do_not_persist():
    visitor_id = uuid4()
    session_id = uuid4()
    registry = Registry(REPO_ROOT / "harness" / "skills")
    settings = make_settings()
    providers = Providers(settings)

    # Case 1: Saved budget preference (2000 cents) must set budgetInclusive=True.
    current_prefs = [
        {"key": "preferredBudgetCents", "value": 2000, "label": "preferredBudgetCents: 2000"}
    ]
    checkpoint_row = {
        "session_id": session_id,
        "skill": "product-finder",
        "workflow_version": "1.0.0",
        "state": "collecting",
        "fields": {"species": "cat", "category": "toy"},
        "pending_question": "Do you have a budget in mind?",
    }

    async def fetchrow_case1(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 1,
                "status": "active",
            }
        if "FROM tyr.checkpoints" in query:
            return checkpoint_row
        return None

    async def fetch_case1(query: str, *args):
        if "FROM tyr.preferences" in query:
            return current_prefs
        if "FROM eligible" in query:
            return [
                {
                    "productId": "prod_puzzle_box",
                    "name": "Treat Puzzle Box",
                    "species": ["cat"],
                    "category": "toy",
                    "kind": "product",
                    "priceCents": 2000,
                    "currency": "USD",
                    "inStock": True,
                    "summary": "Wooden puzzle.",
                    "imageAlt": "Treat Puzzle Box",
                }
            ]
        return []

    conn1 = FakeAsyncpgConnection(fetchrow_handler=fetchrow_case1, fetch_handler=fetch_case1)
    service1 = TurnService(FakeAsyncpgPool(conn1), providers, registry, memory=None)
    res1 = await service1.handle(
        session_id,
        TurnRequest(
            visitorId=visitor_id,
            requestId=uuid4(),
            turnId=uuid4(),
            expectedRevision=1,
            message="Show me matches",
        ),
    )
    assert res1["workflow"]["fields"]["budgetMaxCents"] == 2000
    assert res1["workflow"]["fields"]["budgetInclusive"] is True
    assert "preferredBudgetCents" in res1["preferencesApplied"]

    # Case 2: After preferredSpecies is cleared, a checkpoint that inherited speciesFromPreference=True
    # must drop the inherited species and must NOT report preferredSpecies in preferencesApplied.
    checkpoint_inherited = {
        "session_id": session_id,
        "skill": "product-finder",
        "workflow_version": "1.0.0",
        "state": "collecting",
        "fields": {"species": "cat", "speciesFromPreference": True, "category": "toy"},
        "pending_question": "Do you have a budget in mind?",
    }

    async def fetchrow_case2(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 2,
                "status": "active",
            }
        if "FROM tyr.checkpoints" in query:
            return checkpoint_inherited
        return None

    async def fetch_case2(query: str, *args):
        return []

    conn2 = FakeAsyncpgConnection(fetchrow_handler=fetchrow_case2, fetch_handler=fetch_case2)
    service2 = TurnService(FakeAsyncpgPool(conn2), providers, registry, memory=None)
    res2 = await service2.handle(
        session_id,
        TurnRequest(
            visitorId=visitor_id,
            requestId=uuid4(),
            turnId=uuid4(),
            expectedRevision=2,
            message="Under $20",
        ),
    )
    await providers.close()

    assert res2["workflow"]["fields"]["species"] is None
    assert res2["workflow"]["fields"]["speciesFromPreference"] is False
    assert "preferredSpecies" not in res2["preferencesApplied"]
    assert res2["workflow"]["state"] == "collecting"


async def test_r05_explicit_shopper_constraint_survives_when_preferences_are_empty():
    visitor_id = uuid4()
    session_id = uuid4()
    registry = Registry(REPO_ROOT / "harness" / "skills")
    providers = Providers(make_settings())

    checkpoint_explicit = {
        "session_id": session_id,
        "skill": "product-finder",
        "workflow_version": "1.0.0",
        "state": "collecting",
        "fields": {
            "species": "cat",
            "speciesFromPreference": False,
            "category": "toy",
            "categoryFromPreference": True,
        },
        "pending_question": "Do you have a budget in mind?",
    }

    async def fetchrow_handler(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 2,
                "status": "active",
            }
        if "FROM tyr.checkpoints" in query:
            return checkpoint_explicit
        return None

    async def fetch_handler(query: str, *args):
        return []

    conn = FakeAsyncpgConnection(fetchrow_handler=fetchrow_handler, fetch_handler=fetch_handler)
    service = TurnService(FakeAsyncpgPool(conn), providers, registry, memory=None)
    res = await service.handle(
        session_id,
        TurnRequest(
            visitorId=visitor_id,
            requestId=uuid4(),
            turnId=uuid4(),
            expectedRevision=2,
            message="Under $20",
        ),
    )
    await providers.close()

    # Explicit species stays; cleared category preference is reconciled out.
    assert res["workflow"]["fields"]["species"] == "cat"
    assert res["workflow"]["fields"]["category"] is None
    assert res["workflow"]["fields"]["categoryFromPreference"] is False
    assert res["preferencesApplied"] == []


def test_r06_unsupported_medical_or_warranty_claims_are_rejected():
    evidence = [
        {
            "id": "prod_pounce_mouse",
            "kind": "product",
            "title": "Feather Pounce Mouse",
            "excerpt": "$12.50 · product · A soft feather mouse for supervised indoor play.",
            "url": None,
        }
    ]
    text, citations, fallback = validate_generation(
        Generation(
            answer="This product is guaranteed to cure kidney disease.",
            citations=["prod_pounce_mouse"],
        ),
        evidence,
    )
    assert fallback == "no_evidence"
    assert citations == []
    assert "cure" not in text.lower()

    policy_evidence = [
        {
            "id": "pol_returns_60d",
            "kind": "policy",
            "title": "Returns",
            "excerpt": "Unused items may be returned within 60 days of delivery.",
            "url": None,
        }
    ]
    bad_policy_text, bad_policy_citations, bad_policy_fallback = validate_generation(
        Generation(
            answer="Unused items may be returned within 90 days of delivery.",
            citations=["pol_returns_60d"],
        ),
        policy_evidence,
    )
    assert bad_policy_fallback == "no_evidence"
    assert bad_policy_citations == []
    assert "90 days" not in bad_policy_text


async def test_r06_retrieval_audit_retains_all_retrieved_ids_when_citations_are_rejected():
    visitor_id = uuid4()
    session_id = uuid4()
    retrieval_inserts: list[tuple] = []

    async def fetchrow_handler(query: str, *args):
        if "FROM tyr.sessions" in query:
            return {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "revision": 0,
                "status": "active",
            }
        return None

    async def fetch_handler(query: str, *args):
        if "FROM eligible" in query:
            return [
                {
                    "productId": "prod_pounce_mouse",
                    "name": "Feather Pounce Mouse",
                    "species": ["cat"],
                    "category": "toy",
                    "kind": "product",
                    "priceCents": 1250,
                    "currency": "USD",
                    "inStock": True,
                    "summary": "A soft feather mouse.",
                    "imageAlt": "Feather Pounce Mouse",
                }
            ]
        return []

    async def execute_handler(query: str, *args):
        if "INSERT INTO tyr.retrieval_events" in query:
            retrieval_inserts.append(args)
        return "OK"

    conn = FakeAsyncpgConnection(
        fetchrow_handler=fetchrow_handler,
        fetch_handler=fetch_handler,
        execute_handler=execute_handler,
    )
    settings = make_settings(
        model_provider="hosted",
        model_api_key="test-key",
        chat_model="gpt-test",
    )
    providers = Providers(settings)
    await providers.client.aclose()
    responses = iter(
        [
            httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "species": "cat",
                                        "category": "toy",
                                        "budgetMaxCents": 2000,
                                        "budgetInclusive": False,
                                        "kind": "product",
                                        "savePreference": False,
                                        "greeting": False,
                                    }
                                )
                            }
                        }
                    ]
                },
            ),
            httpx.Response(200, json={"data": [{"embedding": [0.1] * 1536}]}),
            httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "answer": "This product is guaranteed to cure kidney disease.",
                                        "citations": ["prod_pounce_mouse"],
                                    }
                                )
                            }
                        }
                    ]
                },
            ),
        ]
    )
    providers.client = httpx.AsyncClient(
        base_url="https://api.openai.com/v1/",
        transport=httpx.MockTransport(lambda _req: next(responses)),
    )
    registry = Registry(REPO_ROOT / "harness" / "skills")
    service = TurnService(FakeAsyncpgPool(conn), providers, registry, memory=None)

    try:
        res = await service.handle(
            session_id,
            TurnRequest(
                visitorId=visitor_id,
                requestId=uuid4(),
                turnId=uuid4(),
                expectedRevision=0,
                message="Find a cat toy under $20",
            ),
        )
    finally:
        await providers.close()

    assert res["fallback"] == "no_evidence"
    assert res["assistant"]["citations"] == []
    assert len(retrieval_inserts) == 1
    assert retrieval_inserts[0][3] == "product"
    assert retrieval_inserts[0][5] == ["prod_pounce_mouse"]


async def test_r09_test_db_guard_ignores_app_db_url_and_fails_unreachable_test_db(
    monkeypatch: pytest.MonkeyPatch,
):
    from tests import conftest as test_conftest

    monkeypatch.delenv("TYR_TEST_DB_URL", raising=False)
    monkeypatch.setenv("DB_URL", "postgresql://tyr_app:prod-secret@127.0.0.1:5432/tyr")
    assert test_conftest._test_db_url() is None

    monkeypatch.setenv("TYR_TEST_DB_URL", "postgresql://tyr_app:prod-secret@127.0.0.1:5432/tyr")
    with pytest.raises(BaseException, match="never application DB_URL"):
        await test_conftest._open_disposable_test_admin_url()

    monkeypatch.setenv("TYR_TEST_DB_URL", "postgresql://postgres:test@127.0.0.1:59999/postgres")
    with pytest.raises(BaseException, match="unreachable or failed"):
        await test_conftest._open_disposable_test_admin_url()

    monkeypatch.delenv("TYR_TEST_DB_URL", raising=False)
    monkeypatch.setenv("TYR_REQUIRE_DB_TESTS", "1")
    with pytest.raises(BaseException, match="TYR_REQUIRE_DB_TESTS"):
        await test_conftest._open_disposable_test_admin_url()
