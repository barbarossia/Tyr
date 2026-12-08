using System.Net;
using System.Text;
using System.Text.Json.Nodes;

namespace Tyr.Api;

public sealed class HarnessClient(HttpClient client)
{
    private readonly object gate = new();
    private int failures;
    private DateTimeOffset blockedUntil;

    public async Task<IResult> Send(HttpContext context, HttpMethod method, string path, JsonObject? body = null)
    {
        lock (gate)
        {
            if (blockedUntil > DateTimeOffset.UtcNow) return Errors.Problem(context, 503, "harness_unavailable");
        }
        using var request = new HttpRequestMessage(method, path);
        request.Headers.Add("X-Request-Id", context.Items["requestId"]?.ToString());
        if (body is not null) request.Content = new StringContent(body.ToJsonString(), Encoding.UTF8, "application/json");
        try
        {
            using var response = await client.SendAsync(request, context.RequestAborted);
            var content = await response.Content.ReadAsStringAsync(context.RequestAborted);
            if ((int)response.StatusCode >= 500) RecordFailure();
            else lock (gate) { failures = 0; blockedUntil = default; }
            if (response.StatusCode == HttpStatusCode.NoContent) return Results.NoContent();
            if ((int)response.StatusCode >= 500) context.Response.Headers.RetryAfter = "5";
            return Results.Content(content, response.Content.Headers.ContentType?.MediaType ?? "application/json", statusCode: (int)response.StatusCode);
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
        {
            RecordFailure();
            return Errors.Problem(context, 503, "harness_unavailable");
        }
    }

    private void RecordFailure()
    {
        lock (gate)
        {
            if (++failures >= 5) blockedUntil = DateTimeOffset.UtcNow.AddSeconds(20);
        }
    }
}
