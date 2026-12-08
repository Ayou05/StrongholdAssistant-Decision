using System.Text.Json;

namespace StrongholdAssistant.BadgeNight;

/// <summary>Pairs a local decision response with MAA's later action result.</summary>
internal sealed class ShopExecutionLedger
{
    private readonly Dictionary<int, string> _responses = new();
    private readonly HashSet<int> _reported = new();
    private readonly Dictionary<string, int> _counts = new(StringComparer.Ordinal);

    public void RecordResponse(int requestId, string action)
    {
        if (requestId > 0) _responses[requestId] = action;
    }

    public object Observe(JsonElement details)
    {
        var requestId = Number(details, "decisionRequestId");
        var expected = requestId > 0 && _responses.TryGetValue(requestId, out var value) ? value : null;
        var action = String(details, "action");
        var result = String(details, "result");
        var status = requestId < 1 || expected == null ? "orphan" :
            !_reported.Add(requestId) ? "duplicate" :
            action == "none" && result is "fallback" or "changed" ? expected == "none" ? "fallback" : "declined" :
            action != expected ? "mismatch" :
            result is "executed" or "failed" or "unconfirmed" ? result : "mismatch";
        _counts[status] = _counts.GetValueOrDefault(status) + 1;
        return new
        {
            at = DateTimeOffset.UtcNow,
            attempt = Number(details, "attempt"), round = Number(details, "round"),
            stage = String(details, "stage"), decisionRequestId = requestId,
            expectedAction = expected, actualAction = action, nativeResult = result, status
        };
    }

    public object ToReport() => new
    {
        source = "paired local response and MAA StrongholdShopDecisionOutcome event",
        responses = _responses.Count,
        outcomes = _reported.Count,
        executed = _counts.GetValueOrDefault("executed"),
        fallback = _counts.GetValueOrDefault("fallback"),
        declined = _counts.GetValueOrDefault("declined"),
        failed = _counts.GetValueOrDefault("failed"),
        unconfirmed = _counts.GetValueOrDefault("unconfirmed"),
        mismatch = _counts.GetValueOrDefault("mismatch"),
        orphan = _counts.GetValueOrDefault("orphan"),
        duplicate = _counts.GetValueOrDefault("duplicate"),
        pending = _responses.Keys.Count(id => !_reported.Contains(id)),
        requiresReview = RequiresReview
    };

    public bool RequiresReview => _responses.Keys.Any(id => !_reported.Contains(id)) ||
        new[] { "failed", "unconfirmed", "mismatch", "orphan", "duplicate" }
            .Any(status => _counts.GetValueOrDefault(status) > 0);

    private static int Number(JsonElement details, string key) =>
        details.ValueKind == JsonValueKind.Object && details.TryGetProperty(key, out var value) &&
        value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var number) ? number : -1;

    private static string? String(JsonElement details, string key) =>
        details.ValueKind == JsonValueKind.Object && details.TryGetProperty(key, out var value) &&
        value.ValueKind == JsonValueKind.String ? value.GetString() : null;
}
