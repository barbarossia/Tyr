using System.Text.Json;
using Microsoft.AspNetCore.Http.Json;
using Npgsql;
using Tyr.Api;

var builder = WebApplication.CreateBuilder(args);
var settings = ApiSettings.Load(builder.Configuration);

builder.Services.AddSingleton(settings);
builder.Services.AddSingleton(_ => NpgsqlDataSource.Create(settings.DatabaseConnectionString));
builder.Services.AddSingleton<ReadModel>();
builder.Services.AddSingleton(_ => new VisitorCookie(settings.VisitorCookieKey));
builder.Services.AddSingleton<HarnessCircuitBreaker>();
builder.Services.AddHttpClient<HarnessClient>(client =>
{
    client.BaseAddress = settings.HarnessBaseAddress;
    client.Timeout = TimeSpan.FromSeconds(23);
    client.DefaultRequestHeaders.Add("X-Harness-Token", settings.HarnessToken);
});
builder.Services.AddHttpClient("harness-readiness", client =>
{
    client.BaseAddress = settings.HarnessBaseAddress;
    client.Timeout = TimeSpan.FromSeconds(2);
    client.DefaultRequestHeaders.Add("X-Harness-Token", settings.HarnessToken);
});
builder.Services.Configure<JsonOptions>(options =>
{
    options.SerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.CamelCase;
});
builder.Services.AddOpenApi("v1");

var app = builder.Build();

app.Use(async (context, next) =>
{
    var headerValue = context.Request.Headers["X-Request-Id"].ToString();
    var requestId = Guid.CreateVersion7();
    if (headerValue.Length > 0 &&
        (!Guid.TryParse(headerValue, out var parsed) || parsed == Guid.Empty))
    {
        context.Items["requestId"] = requestId.ToString("D");
        context.Response.StatusCode = StatusCodes.Status400BadRequest;
        context.Response.ContentType = "application/problem+json";
        context.Response.Headers["X-Request-Id"] = requestId.ToString("D");
        await JsonSerializer.SerializeAsync(
            context.Response.Body,
            new
            {
                type = "https://tyr.demo/errors/invalid-request-id",
                title = "Invalid request ID",
                status = StatusCodes.Status400BadRequest,
                code = "invalid_request_id",
                requestId
            },
            cancellationToken: context.RequestAborted);
        return;
    }

    if (headerValue.Length > 0)
    {
        Guid.TryParse(headerValue, out requestId);
    }

    var requestIdText = requestId.ToString("D");
    context.Items["requestId"] = requestIdText;
    context.Response.OnStarting(() =>
    {
        context.Response.Headers["X-Request-Id"] = requestIdText;
        return Task.CompletedTask;
    });

    using var scope = app.Logger.BeginScope(new Dictionary<string, object>
    {
        ["requestId"] = requestIdText
    });
    await next(context);
});

app.MapGet("/api/healthz", () => Results.Ok(new { status = "ok" }));
app.MapGet(
    "/api/readyz",
    async (
        NpgsqlDataSource dataSource,
        IHttpClientFactory httpClientFactory,
        HttpContext context,
        ILogger<Program> logger) =>
    {
        var databaseStatus = "down";
        try
        {
            await using var connection = await dataSource.OpenConnectionAsync(context.RequestAborted);
            await using var command = connection.CreateCommand();
            command.CommandText = "SELECT 1";
            await command.ExecuteScalarAsync(context.RequestAborted);
            databaseStatus = "ok";
        }
        catch (NpgsqlException)
        {
            logger.LogWarning("Readiness check could not reach the database");
        }
        catch (TimeoutException)
        {
            logger.LogWarning("Readiness database check timed out");
        }

        var harnessStatus = "down";
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, "/internal/v1/readyz");
            request.Headers.Add(
                "X-Request-Id",
                context.Items["requestId"]?.ToString() ?? Guid.CreateVersion7().ToString("D"));
            using var response = await httpClientFactory
                .CreateClient("harness-readiness")
                .SendAsync(request, context.RequestAborted);
            if (response.IsSuccessStatusCode)
            {
                harnessStatus = "ok";
            }
        }
        catch (HttpRequestException)
        {
            logger.LogWarning("Readiness check could not reach the harness");
        }
        catch (TaskCanceledException) when (!context.RequestAborted.IsCancellationRequested)
        {
            logger.LogWarning("Readiness harness check timed out");
        }

        var ready = databaseStatus == "ok" && harnessStatus == "ok";
        return Results.Json(
            new
            {
                status = ready ? "ok" : "not_ready",
                db = databaseStatus,
                harness = harnessStatus
            },
            statusCode: ready ? StatusCodes.Status200OK : StatusCodes.Status503ServiceUnavailable);
    });
app.MapOpenApi("/api/openapi/{documentName}.json");

await app.RunAsync();

public partial class Program { }
