using System.Text.Json;
using System.Text.Json.Serialization;

namespace Tyr.Api;

public sealed record PublicTurnRequest(Guid TurnId, int ExpectedRevision, string Message);
public sealed record PreferenceRequest(JsonElement Value);
public sealed record Citation(string Id, string Kind, string Title, string Excerpt, string? Url);
public sealed record Product(string ProductId, string Name, string[] Species, string Category,
    string Kind, int PriceCents, string Currency, bool InStock, string Summary, string ImageAlt);
public sealed record FollowUp(string Text, string Kind);
public sealed record AssistantMessage(string Text, Citation[] Citations, Product[] Products, FollowUp? FollowUp);
public sealed record Workflow(string? Skill, string? Version, string State,
    Dictionary<string, JsonElement> Fields, string? PendingQuestion);
public sealed record TurnResponse(Guid TurnId, int SessionRevision, bool Replayed,
    AssistantMessage Assistant, Workflow Workflow, string[] PreferencesApplied, string? Fallback);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(PublicTurnRequest))]
[JsonSerializable(typeof(PreferenceRequest))]
[JsonSerializable(typeof(TurnResponse))]
[JsonSerializable(typeof(Product[]))]
[JsonSerializable(typeof(JsonElement))]
[JsonSerializable(typeof(Dictionary<string, object?>))]
public partial class AppJsonContext : JsonSerializerContext;
