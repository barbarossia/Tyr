using Tyr.Api;
using Xunit;

namespace Tyr.Api.Tests;

public sealed class ReadModelTests
{
    [Fact]
    public void PreferencesSql_ParenthesizesJsonExtractionBeforeConcatenation()
    {
        Assert.Contains("key||': '||(value#>>'{}')", ReadModel.PreferencesSql, StringComparison.Ordinal);
        Assert.DoesNotContain("||value#>>'{}'", ReadModel.PreferencesSql, StringComparison.Ordinal);
        Assert.Contains("COALESCE(jsonb_agg(", ReadModel.PreferencesSql, StringComparison.Ordinal);
        Assert.Contains("ORDER BY key),'[]'::jsonb)::text", ReadModel.PreferencesSql, StringComparison.Ordinal);
    }
}
