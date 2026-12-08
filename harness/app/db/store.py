import json
import re
from uuid import UUID, uuid4

import asyncpg

from app.models import Constraints

PRODUCT_SELECT = """SELECT product_id AS "productId", name, species, category, kind,
    price_cents AS "priceCents", currency, in_stock AS "inStock",
    summary, image_alt AS "imageAlt" FROM tyr.products"""
ELIGIBILITY = """($1::text IS NULL OR species @> ARRAY[$1]::text[])
    AND ($2::text IS NULL OR category=$2)
    AND ($3::integer IS NULL OR price_cents < $3 OR ($4::boolean IS TRUE AND price_cents=$3))
    AND ($5::boolean IS NOT TRUE OR in_stock)
    AND ($6::text IS NULL OR kind=$6)"""
EXTVERSION_RE = re.compile(r"^(\d+)\.(\d+)")


async def init_connection(conn):
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


class Problem(Exception):
    def __init__(self, status: int, code: str, **details):
        self.status = status
        self.code = code
        self.details = details


async def ensure_visitor(conn, visitor_id: UUID) -> None:
    await conn.execute(
        "INSERT INTO tyr.visitors(visitor_id) VALUES($1) "
        "ON CONFLICT(visitor_id) DO UPDATE SET last_seen_at=now()",
        visitor_id,
    )


async def require_session(conn, session_id: UUID, visitor_id: UUID, lock=False):
    row = await conn.fetchrow(
        "SELECT * FROM tyr.sessions WHERE session_id=$1 AND visitor_id=$2 AND status='active'"
        + (" FOR UPDATE" if lock else ""),
        session_id,
        visitor_id,
    )
    if row is None:
        raise Problem(404, "session_not_found")
    return row


async def preferences(conn, visitor_id):
    rows = await conn.fetch(
        "SELECT key,value FROM tyr.preferences WHERE visitor_id=$1 ORDER BY key", visitor_id
    )
    return [
        {"key": r["key"], "value": r["value"], "label": f"{r['key']}: {r['value']}"} for r in rows
    ]


async def upsert_preference(conn, visitor_id, key, value):
    await conn.execute(
        """INSERT INTO tyr.preferences(visitor_id,key,value) VALUES($1,$2,$3)
        ON CONFLICT(visitor_id,key) DO UPDATE SET value=EXCLUDED.value,updated_at=now()""",
        visitor_id,
        key,
        value,
    )


async def create_session(conn, visitor_id):
    session_id = uuid4()
    await conn.execute(
        "INSERT INTO tyr.sessions(session_id,visitor_id) VALUES($1,$2)", session_id, visitor_id
    )
    return await snapshot(conn, session_id, visitor_id)


async def snapshot(conn, session_id, visitor_id):
    session = await require_session(conn, session_id, visitor_id)
    checkpoint = await conn.fetchrow(
        "SELECT * FROM tyr.checkpoints WHERE session_id=$1", session_id
    )
    rows = await conn.fetch(
        "SELECT turn_id,user_text,result FROM tyr.turns WHERE session_id=$1 ORDER BY seq",
        session_id,
    )
    messages = []
    for row in rows:
        messages.extend(
            [
                {
                    "turnId": str(row["turn_id"]),
                    "role": "user",
                    "text": row["user_text"],
                    "citations": [],
                    "products": [],
                    "followUp": None,
                    "preferencesApplied": [],
                },
                {
                    "turnId": str(row["turn_id"]),
                    "role": "assistant",
                    **row["result"]["assistant"],
                    "preferencesApplied": row["result"]["preferencesApplied"],
                },
            ]
        )
    return {
        "sessionId": str(session_id),
        "revision": session["revision"],
        "messages": messages,
        "workflow": workflow(checkpoint),
        "preferences": await preferences(conn, visitor_id),
    }


def workflow(checkpoint):
    if not checkpoint:
        return {
            "skill": None,
            "version": None,
            "state": "idle",
            "fields": {},
            "pendingQuestion": None,
        }
    return {
        "skill": checkpoint["skill"],
        "version": checkpoint["workflow_version"],
        "state": checkpoint["state"],
        "fields": checkpoint["fields"],
        "pendingQuestion": checkpoint["pending_question"],
    }


def clamp_catalog_limit(limit: int | None) -> int:
    if limit is None:
        return 20
    return max(1, min(int(limit), 50))


async def catalog(
    conn,
    species=None,
    category=None,
    max_price=None,
    inclusive=False,
    in_stock: bool | None = True,
    kind=None,
    limit: int | None = 20,
):
    bounded_limit = clamp_catalog_limit(limit)
    rows = await conn.fetch(
        PRODUCT_SELECT + " WHERE " + ELIGIBILITY + " ORDER BY price_cents,product_id LIMIT $7",
        species,
        category,
        max_price,
        bool(inclusive),
        in_stock,
        kind,
        bounded_limit,
    )
    return [dict(row) for row in rows]


async def get_product(conn, product_id: str) -> dict | None:
    row = await conn.fetchrow(PRODUCT_SELECT + " WHERE product_id=$1", product_id)
    return dict(row) if row is not None else None


async def ranked_products(conn, fields: Constraints, embedding, model_id):
    async with conn.transaction(readonly=True):
        await conn.execute("SET LOCAL enable_indexscan=off")
        rows = await conn.fetch(
            """WITH eligible AS MATERIALIZED (
            SELECT * FROM tyr.products WHERE """
            + ELIGIBILITY
            + """)
            SELECT p.product_id AS "productId",p.name,p.species,p.category,p.kind,
                p.price_cents AS "priceCents",p.currency,p.in_stock AS "inStock",
                p.summary,p.image_alt AS "imageAlt"
            FROM eligible p JOIN tyr.product_embeddings e USING(product_id)
            WHERE e.model_id=$7 ORDER BY e.embedding <=> $8::vector,p.product_id LIMIT 5""",
            fields.species,
            fields.category,
            fields.budget_max_cents,
            fields.budget_inclusive,
            True,
            fields.kind,
            model_id,
            json.dumps(embedding),
        )
        return [dict(row) for row in rows]


async def policy_evidence(conn, topic, embedding, model_id):
    rows = await conn.fetch(
        """SELECT p.passage_id AS id,'policy' AS kind,d.title,
        p.body AS excerpt,NULL::text AS url
        FROM tyr.policy_passages p JOIN tyr.policy_documents d USING(doc_id)
        JOIN tyr.policy_passage_embeddings e USING(passage_id)
        WHERE d.topic=$1 AND e.model_id=$2 AND 1-(e.embedding <=> $3::vector)>=0.35
        ORDER BY e.embedding <=> $3::vector,p.passage_id LIMIT 3""",
        topic,
        model_id,
        json.dumps(embedding),
    )
    return [dict(row) for row in rows]


def _parse_pgvector_version(version: str | None) -> tuple[int, int] | None:
    if not version:
        return None
    match = EXTVERSION_RE.match(version.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


async def readiness(pool: asyncpg.Pool, model_id):
    async with pool.acquire() as conn:
        version = await conn.fetchval("SELECT extversion FROM pg_extension WHERE extname='vector'")
        parsed_version = _parse_pgvector_version(version)
        if not parsed_version or parsed_version < (0, 7):
            raise RuntimeError("pgvector >= 0.7 is required")
        model = await conn.fetchrow(
            "SELECT dimension, metric FROM tyr.embedding_models WHERE model_id=$1", model_id
        )
        if not model or model["dimension"] != 1536 or model["metric"] != "cosine":
            raise RuntimeError("Embedding model is not seeded or has the wrong dimension")
        product_count = await conn.fetchval("SELECT count(*) FROM tyr.products")
        if not product_count:
            raise RuntimeError("Catalog products are not seeded")
        missing_products = await conn.fetchval(
            """SELECT count(*) FROM tyr.products p WHERE NOT EXISTS (
            SELECT 1 FROM tyr.product_embeddings e WHERE e.product_id=p.product_id AND e.model_id=$1)""",
            model_id,
        )
        if missing_products:
            raise RuntimeError("Catalog embeddings are incomplete")
        passage_count = await conn.fetchval("SELECT count(*) FROM tyr.policy_passages")
        if not passage_count:
            raise RuntimeError("Policy passages are not seeded")
        missing_passages = await conn.fetchval(
            """SELECT count(*) FROM tyr.policy_passages p WHERE NOT EXISTS (
            SELECT 1 FROM tyr.policy_passage_embeddings e WHERE e.passage_id=p.passage_id AND e.model_id=$1)""",
            model_id,
        )
        if missing_passages:
            raise RuntimeError("Policy embeddings are incomplete")
        schema_version = await conn.fetchval("SELECT max(version) FROM tyr.schema_migrations")
        if schema_version is None:
            raise RuntimeError("Schema migrations are not recorded")
        seed_checksum = await conn.fetchval("SELECT checksum FROM tyr.seed_versions WHERE id=1")
        if not seed_checksum:
            raise RuntimeError("Seed checksum is not recorded")
        return {
            "status": "ok",
            "db": "ok",
            "schemaVersion": schema_version,
            "seedChecksum": seed_checksum,
        }
