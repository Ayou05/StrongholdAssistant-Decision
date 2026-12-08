using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Encodings.Web;
using System.Text.Json;
using ASPAssistant.Core.Data;

namespace StrongholdAssistant.Host;

public sealed record PrtsOperatorReference(string Id, string? GameId, string Name, string[] Aliases,
    int? Tier, string[] Covenants, string Trait, string? SourceUrl, long? SourceRevision,
    string? ReviewStatus = null);
public sealed record PrtsReferenceDocument(int SchemaVersion, string ReleaseId, string FetchedAt,
    string OperatorsSha256, PrtsOperatorReference[] Operators, string? UpdateCheck = null);
internal sealed record PrtsReferenceFetch(PrtsReferenceDocument? Reference, string? SourceText);

public sealed partial class HostApi
{
    private static readonly HttpClient PrtsReferenceClient = new() { Timeout = TimeSpan.FromSeconds(5) };
    private static readonly Uri[] PrtsReferenceSources =
    [
        new("https://raw.githubusercontent.com/Ayou05/stronghold-prts-catalog/main/operators.json"),
        new("https://cdn.jsdelivr.net/gh/Ayou05/stronghold-prts-catalog@main/operators.json")
    ];
    private string _installDataDirectory = "";

    private static PrtsReferenceDocument? ReadPrtsReference(string path)
    {
        try
        {
            if (!File.Exists(path)) return null;
            return ParsePrtsReference(File.ReadAllText(path));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;
        }
    }

    internal static PrtsReferenceDocument? ParsePrtsReference(string text)
    {
        using var source = JsonDocument.Parse(text);
        var reference = JsonSerializer.Deserialize<PrtsReferenceDocument>(text, JsonOptions);
        if (reference is not { SchemaVersion: 1, Operators.Length: >= 100 } ||
            reference.Operators.Any(op => string.IsNullOrWhiteSpace(op.Id) || string.IsNullOrWhiteSpace(op.Name)) ||
            reference.Operators.Select(op => op.Id).Distinct(StringComparer.Ordinal).Count() != reference.Operators.Length ||
            !source.RootElement.TryGetProperty("operators", out var operators) ||
            operators.ValueKind != JsonValueKind.Array) return null;
        using var canonical = new MemoryStream();
        using (var writer = new Utf8JsonWriter(canonical,
                   new JsonWriterOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }))
            WriteCanonical(writer, operators);
        var digest = Convert.ToHexString(SHA256.HashData(canonical.ToArray()));
        return string.Equals(digest, reference.OperatorsSha256, StringComparison.OrdinalIgnoreCase)
            ? reference : null;
    }

    private static void WriteCanonical(Utf8JsonWriter writer, JsonElement value)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                writer.WriteStartObject();
                foreach (var field in value.EnumerateObject().OrderBy(field => field.Name, StringComparer.Ordinal))
                {
                    writer.WritePropertyName(field.Name);
                    WriteCanonical(writer, field.Value);
                }
                writer.WriteEndObject();
                break;
            case JsonValueKind.Array:
                writer.WriteStartArray();
                foreach (var item in value.EnumerateArray()) WriteCanonical(writer, item);
                writer.WriteEndArray();
                break;
            case JsonValueKind.String:
                writer.WriteStringValue(value.GetString());
                break;
            case JsonValueKind.Number:
                writer.WriteRawValue(value.GetRawText(), skipInputValidation: true);
                break;
            case JsonValueKind.True: writer.WriteBooleanValue(true); break;
            case JsonValueKind.False: writer.WriteBooleanValue(false); break;
            case JsonValueKind.Null: writer.WriteNullValue(); break;
            default: throw new JsonException("PRTS 图鉴包含无效字段。");
        }
    }

    internal static PrtsReferenceDocument? PreferredPrtsReference(PrtsReferenceDocument? current,
        PrtsReferenceDocument? candidate)
    {
        if (current is null) return candidate;
        if (candidate is null) return current;
        // A sudden loss of more than a tenth of the roster is usually a page
        // parser change. Keep the last complete catalog for maintainer review.
        if (candidate.Operators.Length * 10 < current.Operators.Length * 9) return current;
        long currentRevision = current.Operators.Max(op => op.SourceRevision ?? 0);
        long candidateRevision = candidate.Operators.Max(op => op.SourceRevision ?? 0);
        if (currentRevision != candidateRevision) return candidateRevision > currentRevision ? candidate : current;
        if (DateTimeOffset.TryParse(current.FetchedAt, out var currentTime) &&
            DateTimeOffset.TryParse(candidate.FetchedAt, out var candidateTime) && candidateTime > currentTime)
            return candidate;
        return current;
    }

    internal async Task<PrtsReferenceDocument?> PrtsOperatorReferenceAsync(bool refresh, Uri? sourceUri = null)
    {
        var cachePath = Path.Combine(DataDirectory, "prts_operator_reference.json");
        var bundledPath = Path.Combine(_installDataDirectory, "prts_operator_reference.json");
        var local = PreferredPrtsReference(ReadPrtsReference(cachePath), ReadPrtsReference(bundledPath));
        if (!refresh) return local;
        try
        {
            var result = await FetchPrtsReferenceAsync(local,
                sourceUri is null ? PrtsReferenceSources : [sourceUri],
                uri => PrtsReferenceClient.GetStringAsync(uri));
            if (result.Reference?.UpdateCheck == "updated" && result.SourceText is not null)
            {
                UserJsonFile.Write(cachePath, result.SourceText);
            }
            return result.Reference;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return local is null ? null : local with { UpdateCheck = "unavailable" };
        }
    }

    internal static async Task<PrtsReferenceFetch> FetchPrtsReferenceAsync(PrtsReferenceDocument? local,
        IEnumerable<Uri> sources, Func<Uri, Task<string>> fetch)
    {
        var status = "unavailable";
        foreach (var source in sources)
        {
            try
            {
                var text = await fetch(source);
                var latest = ParsePrtsReference(text);
                if (latest is null)
                {
                    if (status != "held") status = "invalid";
                    continue;
                }
                if (latest.OperatorsSha256 == local?.OperatorsSha256)
                    return new(local! with { UpdateCheck = "current" }, null);
                if (ReferenceEquals(PreferredPrtsReference(local, latest), latest))
                    return new(latest with { UpdateCheck = "updated" }, text);
                status = "held";
            }
            catch (Exception e) when (e is HttpRequestException or OperationCanceledException or IOException or JsonException)
            {
                if (e is JsonException && status != "held") status = "invalid";
            }
        }
        return new(local is null ? null : local with { UpdateCheck = status }, null);
    }
}
