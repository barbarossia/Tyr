import asyncio
import hashlib
import json

import asyncpg

from app.config import Settings
from app.db.store import init_connection
from app.providers import Providers


async def seed(settings: Settings):
    products_text = (settings.data_root / "seed" / "products.json").read_text(encoding="utf-8")
    policies_text = (settings.data_root / "seed" / "policies.json").read_text(encoding="utf-8")
    checksum = hashlib.sha256(
        (products_text + policies_text + settings.model_id).encode()
    ).hexdigest()
    conn = await asyncpg.connect(settings.db_url.get_secret_value())
    await init_connection(conn)
    providers = Providers(settings)
    try:
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(827002)")
            if await conn.fetchval("SELECT checksum FROM tyr.seed_versions WHERE id=1") == checksum:
                return {"changed": False, "checksum": checksum}
            await conn.execute(
                "INSERT INTO tyr.embedding_models(model_id,provider,dimension) VALUES($1,$2,1536) ON CONFLICT DO NOTHING",
                settings.model_id,
                settings.model_provider,
            )
            for p in json.loads(products_text):
                await conn.execute(
                    """INSERT INTO tyr.products(product_id,name,species,category,kind,price_cents,in_stock,summary,image_alt)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT(product_id) DO UPDATE SET
                    name=EXCLUDED.name,species=EXCLUDED.species,category=EXCLUDED.category,kind=EXCLUDED.kind,
                    price_cents=EXCLUDED.price_cents,in_stock=EXCLUDED.in_stock,summary=EXCLUDED.summary,image_alt=EXCLUDED.image_alt""",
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
                    settings.model_id,
                    json.dumps(vector),
                )
            for doc in json.loads(policies_text):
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
                        ON CONFLICT(passage_id) DO UPDATE SET body=EXCLUDED.body,heading=EXCLUDED.heading""",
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
                        settings.model_id,
                        json.dumps(vector),
                    )
            # Exact catalog ranking is intentional; indexes support policy ranking and later growth.
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS product_embeddings_hnsw ON tyr.product_embeddings USING hnsw(embedding vector_cosine_ops)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS policy_embeddings_hnsw ON tyr.policy_passage_embeddings USING hnsw(embedding vector_cosine_ops)"
            )
            await conn.execute(
                """INSERT INTO tyr.seed_versions(id,checksum) VALUES(1,$1)
                ON CONFLICT(id) DO UPDATE SET checksum=EXCLUDED.checksum,applied_at=now()""",
                checksum,
            )
            return {"changed": True, "checksum": checksum}
    finally:
        await providers.close()
        await conn.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(seed(Settings()))))
