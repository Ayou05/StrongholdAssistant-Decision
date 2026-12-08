using System.Text.Json;

namespace StrongholdAssistant.BadgeNight;

/// <summary>Tracks per-attempt mode OCR reported by the patched MAA core.</summary>
internal sealed class ModeEvidence
{
    private readonly SortedSet<int> _quickAttempts = new();

    public int[] QuickAttempts => _quickAttempts.ToArray();

    public void Observe(string? what, JsonElement details)
    {
        if (what != "StrongholdModeObserved" || details.ValueKind != JsonValueKind.Object ||
            !details.TryGetProperty("attempt", out var attempt) || !attempt.TryGetInt32(out var number) || number < 1 ||
            !details.TryGetProperty("modeId", out var mode) || mode.ValueKind != JsonValueKind.String ||
            mode.GetString() != "mode_single_funny" ||
            !details.TryGetProperty("source", out var source) || source.ValueKind != JsonValueKind.String ||
            source.GetString() != "SimulationHud") return;

        _quickAttempts.Add(number);
    }

    public string ReadbackStatus(int settledAttempts)
    {
        if (_quickAttempts.Count == 0) return "unverified";
        if (settledAttempts > 0 && Enumerable.Range(1, settledAttempts).All(_quickAttempts.Contains))
            return "observed_for_all_settled_attempts";
        return "partial";
    }

    public bool CoversAllSettledAttempts(int settledAttempts) =>
        ReadbackStatus(settledAttempts) == "observed_for_all_settled_attempts";
}
