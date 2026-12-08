import asyncio
import hashlib
import json
import re
from pathlib import Path

import asyncpg

from app.config import Settings
from app.db.store import init_connection
from app.providers import Providers

MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_model_id(model_id: str) -> str:
    if not MODEL_ID_RE.match(model_id):
        raise ValueError(f"Invalid embedding model_id: {model_id!r}")
    return model_id


def index_name_for_model(prefix: str, model_id: str) -> str:
    validate_model_id(model_id)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", model_id).strip("_").lower()
    return f"{prefix}_{slug}"


def build_hnsw_index_sql(table: str, prefix: str, model_id: str) -> str:
    validate_model_id(model_id)
    index_name = index_name_for_model(prefix, model_id)
    return (
        f"CREATE INDEX IF NOT EXISTS {index_name} "
        f"ON {table} USING hnsw (embedding vector_cosine_ops) "
        f"WITH (m = 16, ef_construction = 64) "
        f"WHERE model_id = '{model_id}'"
    )


def load_seed_corpus(data_root: Path) -> tuple[list[dict], list[dict], str, str]:
    products_text = (data_root / "seed" / "products.json").read_text(encoding="utf-8")
    policies_text = (data_root / "seed" / "policies.json").read_text(encoding="utf-8")
    return json.loads(products_text), json.loads(policies_text), products_text, policies_text


def compute_seed_checksum(products_text: str, policies_text: str, model_id: str) -> str:
    return hashlib.sha256((products_text + policies_text + model_id).encode("utf-8")).hexdigest()


async def seed_connection(conn, settings: Settings, providers: Providers) -> dict[str, bool | str]:
    products, policies, products_text, policies_text = load_seed_corpus(settings.data_root)
    model_id = validate_model_id(settings.model_id)
    checksum = compute_seed_checksum(products_text, policies_text, model_id)
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(827002)")
        if await conn.fetchval("SELECT checksum FROM tyr.seed_versions WHERE id=1") == checksum:
            return {"changed": False, "checksum": checksum}
        await conn.execute(
            "INSERT INTO tyr.embedding_models(model_id,provider,dimension) VALUES($1,$2,1536) "
            "ON CONFLICT DO NOTHING",
            model_id,
            settings.model_provider,
        )
        for p in products:
            await conn.execute(
                """INSERT INTO tyr.products(product_id,name,species,category,kind,price_cents,in_stock,summary,image_alt)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT(product_id) DO UPDATE SET
                name=EXCLUDED.name,species=EXCLUDED.species,category=EXCLUDED.category,kind=EXCLUDED.kind,
                price_cents=EXCLUDED.price_cents,in_stock=EXCLUDED.in_stock,summary=EXCLUDED.summary,
                image_alt=EXCLUDED.image_alt""",
                p["productId"],
                p["name"],
                p["species"],
                p["category"],
                p["kind"],
                p["priceCents"],
                p["inStock"],
                p["summary"],
                p["imageAlt"],
            )
            vector = await providers.embed(
                f"{p['name']} {p['summary']} {' '.join(p['species'])} {p['category']} {p['kind']}"
            )
            await conn.execute(
                """INSERT INTO tyr.product_embeddings VALUES($1,$2,$3::vector)
                ON CONFLICT(product_id,model_id) DO UPDATE SET embedding=EXCLUDED.embedding""",
                p["productId"],
                model_id,
                json.dumps(vector),
            )
        for doc in policies:
            await conn.execute(
                """INSERT INTO tyr.policy_documents VALUES($1,$2,$3,'1.0.0')
                ON CONFLICT(doc_id) DO UPDATE SET title=EXCLUDED.title,topic=EXCLUDED.topic""",
                doc["id"],
                doc["title"],
                doc["topic"],
            )
            for n, passage in enumerate(doc["passages"]):
                await conn.execute(
                    """INSERT INTO tyr.policy_passages VALUES($1,$2,$3,$4,$5)
                    ON CONFLICT(passage_id) DO UPDATE SET
                    doc_id=EXCLUDED.doc_id,ord=EXCLUDED.ord,body=EXCLUDED.body,heading=EXCLUDED.heading""",
                    passage["id"],
                    doc["id"],
                    n,
                    doc["title"],
                    passage["body"],
                )
                vector = await providers.embed(
                    f"{doc['topic']} {doc['topic']} policy {passage['body']}"
                )
                await conn.execute(
                    """INSERT INTO tyr.policy_passage_embeddings VALUES($1,$2,$3::vector)
                    ON CONFLICT(passage_id,model_id) DO UPDATE SET embedding=EXCLUDED.embedding""",
                    passage["id"],
                    model_id,
                    json.dumps(vector),
                )
        # Exact catalog ranking is intentional; partial indexes support policy ranking and later growth.
        await conn.execute(
            build_hnsw_index_sql("tyr.product_embeddings", "product_embeddings_hnsw", model_id)
        )
        await conn.execute(
            build_hnsw_index_sql(
                "tyr.policy_passage_embeddings", "policy_embeddings_hnsw", model_id
            )
        )
        await conn.execute(
            """INSERT INTO tyr.seed_versions(id,checksum) VALUES(1,$1)
            ON CONFLICT(id) DO UPDATE SET checksum=EXCLUDED.checksum,applied_at=now()""",
            checksum,
        )
        return {"changed": True, "checksum": checksum}


async def seed(settings: Settings) -> dict[str, bool | str]:
    providers = Providers(settings)
    conn = None
    try:
        conn = await asyncpg.connect(settings.db_url.get_secret_value())
        await init_connection(conn)
        return await seed_connection(conn, settings, providers)
    finally:
        await providers.close()
        if conn is not None:
            await conn.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(seed(Settings()))))
