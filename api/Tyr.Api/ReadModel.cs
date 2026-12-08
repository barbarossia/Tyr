using Dapper;
using Npgsql;

namespace Tyr.Api;

public sealed class ReadModel(NpgsqlDataSource dataSource)
{
    public async Task TouchVisitor(Guid id) => await dataSource.CreateCommand("SELECT 1").DisposeAsync().AsTask().ContinueWith(async _ =>
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        await conn.ExecuteAsync("INSERT INTO tyr.visitors(visitor_id) VALUES(@id) ON CONFLICT(visitor_id) DO UPDATE SET last_seen_at=now()", new { id });
    }).Unwrap();

    public async Task<bool> Owns(Guid id, Guid visitorId)
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.ExecuteScalarAsync<bool>("SELECT EXISTS(SELECT 1 FROM tyr.sessions WHERE session_id=@id AND visitor_id=@visitorId AND status='active')", new { id, visitorId });
    }

    public async Task<string> Preferences(Guid visitorId)
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.QuerySingleAsync<string>("""
            SELECT COALESCE(jsonb_agg(jsonb_build_object('key',key,'value',value,'label',key||': '||value#>>'{}') ORDER BY key),'[]'::jsonb)::text
            FROM tyr.preferences WHERE visitor_id=@visitorId
            """, new { visitorId });
    }

    public async Task<string?> Snapshot(Guid id, Guid visitorId)
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.QuerySingleOrDefaultAsync<string>("""
            SELECT jsonb_build_object(
                'sessionId',s.session_id,'revision',s.revision,
                'workflow',CASE WHEN c.session_id IS NULL THEN
                    jsonb_build_object('skill',NULL,'version',NULL,'state','idle','fields','{}'::jsonb,'pendingQuestion',NULL)
                    ELSE jsonb_build_object('skill',c.skill,'version',c.workflow_version,'state',c.state,'fields',c.fields,'pendingQuestion',c.pending_question) END,
                'messages',COALESCE((SELECT jsonb_agg(m.message ORDER BY t.seq,m.ordinality)
                    FROM tyr.turns t CROSS JOIN LATERAL jsonb_array_elements(jsonb_build_array(
                        jsonb_build_object('turnId',t.turn_id,'role','user','text',t.user_text,'citations','[]'::jsonb,'products','[]'::jsonb,'followUp',NULL,'preferencesApplied','[]'::jsonb),
                        t.result->'assistant' || jsonb_build_object('turnId',t.turn_id,'role','assistant','preferencesApplied',t.result->'preferencesApplied')
                    )) WITH ORDINALITY AS m(message,ordinality) WHERE t.session_id=s.session_id),'[]'::jsonb),
                'preferences',COALESCE((SELECT jsonb_agg(jsonb_build_object('key',key,'value',value,'label',key||': '||(value#>>'{}')) ORDER BY key)
                    FROM tyr.preferences WHERE visitor_id=s.visitor_id),'[]'::jsonb)
            )::text FROM tyr.sessions s LEFT JOIN tyr.checkpoints c USING(session_id)
            WHERE s.session_id=@id AND s.visitor_id=@visitorId AND s.status='active'
            """, new { id, visitorId });
    }

    public async Task<string> Catalog(string? species, string? category, int? cap, bool inclusive, bool inStock, string? kind, int limit)
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.QuerySingleAsync<string>("""
            SELECT COALESCE(jsonb_agg(p ORDER BY p."priceCents",p."productId"),'[]'::jsonb)::text FROM (
                SELECT product_id AS "productId",name,species,category,kind,price_cents AS "priceCents",
                    currency,in_stock AS "inStock",summary,image_alt AS "imageAlt"
                FROM tyr.products WHERE (CAST(@species AS text) IS NULL OR species @> ARRAY[CAST(@species AS text)])
                AND (CAST(@category AS text) IS NULL OR category=@category)
                AND (CAST(@cap AS integer) IS NULL OR price_cents<@cap OR (@inclusive AND price_cents=@cap))
                AND (NOT @inStock OR in_stock) AND (CAST(@kind AS text) IS NULL OR kind=@kind)
                ORDER BY price_cents,product_id LIMIT @limit) p
            """, new { species, category, cap, inclusive, inStock, kind, limit });
    }

    public async Task<string?> Product(string id)
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.QuerySingleOrDefaultAsync<string>("""
            SELECT jsonb_build_object('productId',product_id,'name',name,'species',species,'category',category,
                'kind',kind,'priceCents',price_cents,'currency',currency,'inStock',in_stock,'summary',summary,'imageAlt',image_alt)::text
            FROM tyr.products WHERE product_id=@id
            """, new { id });
    }

    public async Task<string?> SeedChecksum()
    {
        await using var conn = await dataSource.OpenConnectionAsync();
        return await conn.QuerySingleOrDefaultAsync<string>("SELECT checksum FROM tyr.seed_versions WHERE id=1");
    }
}
