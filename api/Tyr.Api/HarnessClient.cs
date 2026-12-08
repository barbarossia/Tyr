using System.Net;
using System.Text;
using System.Text.Json.Nodes;

namespace Tyr.Api;

public sealed class HarnessCircuitBreaker(TimeProvider? timeProvider = null)
{
    private readonly TimeProvider clock = timeProvider ?? TimeProvider.System;
    private readonly object gate = new();
    private int failures;
    private DateTimeOffset blockedUntil;

    public bool IsOpen()
    {
        lock (gate)
        {
            return blockedUntil > clock.GetUtcNow();
        }
    }

    public void RecordSuccess()
    {
        lock (gate)
        {
            failures = 0;
            blockedUntil = default;
        }
    }

    public void RecordFailure()
    {
        lock (gate)
        {
            if (++failures >= 5)
            {
                blockedUntil = clock.GetUtcNow().AddSeconds(20);
            }
        }
    }
}

public sealed class HarnessClient(HttpClient client, HarnessCircuitBreaker breaker)
{
    public async Task<IResult> Send(HttpContext context, HttpMethod method, string path, JsonObject? body = null)
    {
        if (breaker.IsOpen())
        {
            context.Response.Headers.RetryAfter = "5";
            return Errors.Problem(context, 503, "harness_unavailable");
        }
        using var request = new HttpRequestMessage(method, path);
        request.Headers.Add(
            "X-Request-Id",
            context.Items["requestId"]?.ToString() ?? Guid.CreateVersion7().ToString("D"));
        if (body is not null) request.Content = new StringContent(body.ToJsonString(), Encoding.UTF8, "application/json");
        try
        {
            using var response = await client.SendAsync(request, context.RequestAborted);
            var content = await response.Content.ReadAsStringAsync(context.RequestAborted);
            if ((int)response.StatusCode >= 500)
            {
                breaker.RecordFailure();
                context.Response.Headers.RetryAfter = "5";
            }
            else
            {
                breaker.RecordSuccess();
            }
            if (response.StatusCode == HttpStatusCode.NoContent) return Results.NoContent();
            return Results.Content(content, response.Content.Headers.ContentType?.MediaType ?? "application/json", statusCode: (int)response.StatusCode);
        }
        catch (HttpRequestException)
        {
            breaker.RecordFailure();
            context.Response.Headers.RetryAfter = "5";
            return Errors.Problem(context, 503, "harness_unavailable");
        }
        catch (TaskCanceledException) when (!context.RequestAborted.IsCancellationRequested)
        {
            breaker.RecordFailure();
            context.Response.Headers.RetryAfter = "5";
            return Errors.Problem(context, 503, "harness_unavailable");
        }
    }
}
