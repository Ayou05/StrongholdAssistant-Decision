using System.Text.Json;

namespace StrongholdAssistant.BadgeNight;

/// <summary>Attributes settlement outcomes only to an explicitly named or currently reported strategy.</summary>
internal sealed class StrategyLedger
{
    private readonly SortedDictionary<string, StrategyCounts> _strategies = new(StringComparer.Ordinal);
    private string? _currentStrategy;

    public int UnattributedAttempts { get; private set; }
    public int UnattributedClears { get; private set; }
    public int UnknownStrategyEvents { get; private set; }
    public string? LastSettlementStrategy { get; private set; }

    public void Observe(string? what, JsonElement details)
    {
        if (what == "StrongholdStrategy")
        {
            _currentStrategy = ReadName(details, "name");
            if (_currentStrategy == null) UnknownStrategyEvents++;
            else
            {
                if (!_strategies.TryGetValue(_currentStrategy, out var selected))
                    _strategies[_currentStrategy] = selected = new StrategyCounts();
                selected.GamePassedAtLastSelection = ReadCount(details, "passed");
                selected.TargetAtLastSelection = ReadCount(details, "target");
                selected.ClearsSinceLastSelection = 0;
            }
            return;
        }

        if (what != "StrongholdSettlement") return;

        // An explicit settlement name wins. If present but malformed, do not fall back to
        // an earlier strategy: that would silently credit the wrong badge.
        var hasName = details.ValueKind == JsonValueKind.Object && details.TryGetProperty("strategy", out _);
        var strategy = hasName ? ReadName(details, "strategy") : _currentStrategy;
        LastSettlementStrategy = strategy;
        var cleared = details.ValueKind == JsonValueKind.Object &&
            details.TryGetProperty("cleared", out var clearValue) &&
            (clearValue.ValueKind == JsonValueKind.True || clearValue.ValueKind == JsonValueKind.False) && clearValue.GetBoolean();

        if (strategy == null)
        {
            UnattributedAttempts++;
            if (cleared) UnattributedClears++;
            _currentStrategy = null;
            return;
        }

        if (!_strategies.TryGetValue(strategy, out var counts)) _strategies[strategy] = counts = new StrategyCounts();
        counts.Attempts++;
        if (cleared)
        {
            counts.Clears++;
            if (strategy == _currentStrategy && counts.GamePassedAtLastSelection != null)
                counts.ClearsSinceLastSelection++;
        }
        // A strategy event applies to one attempt only. Never carry it across a settlement.
        _currentStrategy = null;
    }

    public object ToReport(bool maaStrategiesCompleted) => new
    {
        source = "StrongholdStrategy and StrongholdSettlement events",
        strategies = _strategies.Select(pair => new
        {
            strategy = pair.Key,
            attempts = pair.Value.Attempts,
            clears = pair.Value.Clears,
            gamePassedAtLastSelection = pair.Value.GamePassedAtLastSelection,
            targetAtLastSelection = pair.Value.TargetAtLastSelection,
            projectedGamePasses = pair.Value.GamePassedAtLastSelection + pair.Value.ClearsSinceLastSelection
        }).ToArray(),
        unattributedAttempts = UnattributedAttempts,
        unattributedClears = UnattributedClears,
        unknownStrategyEvents = UnknownStrategyEvents,
        maaStrongholdStrategiesCompleted = maaStrategiesCompleted,
        maaSignalIsExternalClaim = true,
        projectedGamePassesAreNotGridReadback = true,
        independentStrategyGridReadback = "unverified"
    };

    private static string? ReadName(JsonElement details, string key)
    {
        if (details.ValueKind != JsonValueKind.Object || !details.TryGetProperty(key, out var value) || value.ValueKind != JsonValueKind.String)
            return null;
        var name = value.GetString()?.Trim();
        return string.IsNullOrEmpty(name) ? null : name;
    }

    private static int? ReadCount(JsonElement details, string key) =>
        details.ValueKind == JsonValueKind.Object && details.TryGetProperty(key, out var value) &&
        value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var count) && count is >= 0 and <= 99
            ? count : null;

    private sealed class StrategyCounts
    {
        public int Attempts;
        public int Clears;
        public int? GamePassedAtLastSelection;
        public int? TargetAtLastSelection;
        public int ClearsSinceLastSelection;
    }
}
