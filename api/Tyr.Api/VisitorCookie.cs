using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.WebUtilities;

namespace Tyr.Api;

public sealed class VisitorCookie
{
    private readonly byte[] key;
    public VisitorCookie(string secret)
    {
        if (Encoding.UTF8.GetByteCount(secret) < 32)
            throw new InvalidOperationException("VISITOR_COOKIE_KEY must contain at least 32 bytes");
        key = Encoding.UTF8.GetBytes(secret);
    }

    public string Sign(Guid visitorId, long issuedAt)
    {
        var payload = WebEncoders.Base64UrlEncode(Encoding.UTF8.GetBytes($"{visitorId:D}|{issuedAt}"));
        var signature = HMACSHA256.HashData(key, Encoding.UTF8.GetBytes("v1." + payload));
        return "v1." + payload + "." + WebEncoders.Base64UrlEncode(signature);
    }

    public Guid? Verify(string? value, long now)
    {
        if (string.IsNullOrEmpty(value) || value.Length > 256) return null;
        var parts = value.Split('.');
        if (parts.Length != 3 || parts[0] != "v1") return null;
        try
        {
            var expected = HMACSHA256.HashData(key, Encoding.UTF8.GetBytes("v1." + parts[1]));
            if (!CryptographicOperations.FixedTimeEquals(expected, WebEncoders.Base64UrlDecode(parts[2]))) return null;
            var fields = Encoding.UTF8.GetString(WebEncoders.Base64UrlDecode(parts[1])).Split('|');
            if (fields.Length != 2 || !Guid.TryParseExact(fields[0], "D", out var id) || id == Guid.Empty ||
                !long.TryParse(fields[1], NumberStyles.None, CultureInfo.InvariantCulture, out var issued) ||
                issued > now + 60 || now - issued > 15552000) return null;
            return id;
        }
        catch (FormatException) { return null; }
    }
}
