namespace Tyr.Api;

public static class Errors
{
    public static IResult Problem(HttpContext context, int statusCode, string code)
    {
        var requestId = context.Items["requestId"]?.ToString() ?? Guid.CreateVersion7().ToString("D");
        return Results.Problem(
            type: $"https://tyr.demo/errors/{code.Replace('_', '-')}",
            title: "The request could not be completed.",
            statusCode: statusCode,
            extensions: new Dictionary<string, object?>
            {
                ["code"] = code,
                ["requestId"] = requestId
            });
    }
}
