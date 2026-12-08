using System.Net;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using Tyr.Api;
using Xunit;

namespace Tyr.Api.Tests;

public sealed class HarnessClientTests
{
    private sealed class FakeTimeProvider(DateTimeOffset start) : TimeProvider
    {
        private DateTimeOffset now = start;
        public override DateTimeOffset GetUtcNow() => now;
        public void Advance(TimeSpan delta) => now = now.Add(delta);
    }

    private sealed class CountingHandler(Func<HttpRequestMessage, HttpResponseMessage> respond)
        : HttpMessageHandler
    {
        public int Calls { get; private set; }

        protected override Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request,
            CancellationToken cancellationToken)
        {
            Calls++;
            return Task.FromResult(respond(request));
        }
    }

    private static (DefaultHttpContext Context, MemoryStream Body) CreateHttpContext(
        IServiceProvider services)
    {
        var body = new MemoryStream();
        var context = new DefaultHttpContext
        {
            RequestServices = services,
        };
        context.Response.Body = body;
        context.Items["requestId"] = Guid.CreateVersion7().ToString("D");
        return (context, body);
    }

    [Fact]
    public async Task CircuitBreaker_SharesStateAcrossSeparateRequestResolutions_AndNeverRetriesTurns()
    {
        var clock = new FakeTimeProvider(new DateTimeOffset(2026, 12, 8, 0, 0, 0, TimeSpan.Zero));
        var statusToReturn = HttpStatusCode.InternalServerError;
        var handler = new CountingHandler(_ => new HttpResponseMessage(statusToReturn)
        {
            Content = new StringContent("{\"code\":\"upstream_fail\"}", Encoding.UTF8, "application/json")
        });

        var services = new ServiceCollection();
        services.AddLogging();
        services.AddSingleton<TimeProvider>(clock);
        services.AddSingleton(sp => new HarnessCircuitBreaker(sp.GetRequiredService<TimeProvider>()));
        services.AddHttpClient<HarnessClient>(client =>
        {
            client.BaseAddress = new Uri("http://127.0.0.1:8000");
        }).ConfigurePrimaryHttpMessageHandler(() => handler);

        using var provider = services.BuildServiceProvider();

        // Five failures across five separate request scopes open the singleton breaker,
        // with exactly one upstream call per incoming turn request (no automatic retries).
        for (var i = 0; i < 5; i++)
        {
            using var scope = provider.CreateScope();
            var client = scope.ServiceProvider.GetRequiredService<HarnessClient>();
            var (context, _) = CreateHttpContext(scope.ServiceProvider);
            var payload = new JsonObject
            {
                ["turnId"] = Guid.CreateVersion7().ToString("D"),
                ["expectedRevision"] = i,
                ["message"] = "Find a cat toy under $20"
            };
            var result = await client.Send(context, HttpMethod.Post, "/internal/v1/sessions/test/turns", payload);
            await result.ExecuteAsync(context);
            Assert.Equal(500, context.Response.StatusCode);
            Assert.Equal("5", context.Response.Headers.RetryAfter.ToString());
        }

        Assert.Equal(5, handler.Calls);

        // Sixth separate request resolution must short-circuit with 503 without calling upstream.
        {
            using var scope = provider.CreateScope();
            var client = scope.ServiceProvider.GetRequiredService<HarnessClient>();
            var (context, body) = CreateHttpContext(scope.ServiceProvider);
            var result = await client.Send(context, HttpMethod.Post, "/internal/v1/sessions/test/turns", new JsonObject());
            await result.ExecuteAsync(context);

            Assert.Equal(503, context.Response.StatusCode);
            Assert.Equal("5", context.Response.Headers.RetryAfter.ToString());
            body.Position = 0;
            using var doc = await JsonDocument.ParseAsync(body);
            Assert.Equal("harness_unavailable", doc.RootElement.GetProperty("code").GetString());
        }

        Assert.Equal(5, handler.Calls);

        // Advancing past the 20s cooldown closes the circuit and a 200 resets failure count.
        clock.Advance(TimeSpan.FromSeconds(21));
        statusToReturn = HttpStatusCode.OK;
        {
            using var scope = provider.CreateScope();
            var client = scope.ServiceProvider.GetRequiredService<HarnessClient>();
            var (context, _) = CreateHttpContext(scope.ServiceProvider);
            var result = await client.Send(context, HttpMethod.Get, "/internal/v1/skills");
            await result.ExecuteAsync(context);
            Assert.Equal(200, context.Response.StatusCode);
        }

        Assert.Equal(6, handler.Calls);
    }
}
