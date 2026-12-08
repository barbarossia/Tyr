using System.Text;
using Npgsql;

namespace Tyr.Api;

public sealed record ApiSettings(
    string DatabaseConnectionString,
    Uri HarnessBaseAddress,
    string HarnessToken,
    string VisitorCookieKey,
    Uri PublicOrigin)
{
    public static ApiSettings Load(IConfiguration configuration)
    {
        var databaseValue = Required(configuration["API_DB_URL"], "API_DB_URL");
        string databaseConnectionString;
        try
        {
            var builder = new NpgsqlConnectionStringBuilder(databaseValue);
            if (string.IsNullOrWhiteSpace(builder.Host) ||
                string.IsNullOrWhiteSpace(builder.Database) ||
                string.IsNullOrWhiteSpace(builder.Username))
            {
                throw new ArgumentException();
            }

            databaseConnectionString = builder.ConnectionString;
        }
        catch (ArgumentException)
        {
            throw new InvalidOperationException(
                "API_DB_URL must be a PostgreSQL connection string with host, database, and username.");
        }

        var harnessUrl = Required(configuration["HARNESS_INTERNAL_URL"], "HARNESS_INTERNAL_URL");
        if (!Uri.TryCreate(harnessUrl, UriKind.Absolute, out var harnessBaseAddress) ||
            harnessBaseAddress.Scheme is not ("http" or "https") ||
            !string.IsNullOrEmpty(harnessBaseAddress.UserInfo))
        {
            throw new InvalidOperationException(
                "HARNESS_INTERNAL_URL must be an absolute HTTP or HTTPS URL without user information.");
        }

        var publicOriginValue = Required(configuration["PUBLIC_ORIGIN"], "PUBLIC_ORIGIN");
        if (!Uri.TryCreate(publicOriginValue, UriKind.Absolute, out var publicOrigin) ||
            publicOrigin.Scheme is not ("http" or "https") ||
            !string.IsNullOrEmpty(publicOrigin.UserInfo) ||
            publicOrigin.AbsolutePath != "/" ||
            !string.IsNullOrEmpty(publicOrigin.Query) ||
            !string.IsNullOrEmpty(publicOrigin.Fragment))
        {
            throw new InvalidOperationException("PUBLIC_ORIGIN must be an HTTP or HTTPS origin.");
        }

        var harnessToken = Required(configuration["HARNESS_TOKEN"], "HARNESS_TOKEN");
        var visitorCookieKey = Required(configuration["VISITOR_COOKIE_KEY"], "VISITOR_COOKIE_KEY");
        if (Encoding.UTF8.GetByteCount(harnessToken) < 32)
        {
            throw new InvalidOperationException("HARNESS_TOKEN must contain at least 32 bytes.");
        }

        if (Encoding.UTF8.GetByteCount(visitorCookieKey) < 32)
        {
            throw new InvalidOperationException("VISITOR_COOKIE_KEY must contain at least 32 bytes.");
        }

        return new ApiSettings(
            databaseConnectionString,
            harnessBaseAddress,
            harnessToken,
            visitorCookieKey,
            publicOrigin);
    }

    private static string Required(string? value, string name) =>
        string.IsNullOrWhiteSpace(value)
            ? throw new InvalidOperationException($"{name} is required.")
            : value;
}
