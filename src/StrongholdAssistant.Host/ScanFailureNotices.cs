namespace StrongholdAssistant.Host;

internal sealed class ScanFailureNotices
{
    private readonly HashSet<(string Source, string Reason)> _shown = [];

    public void StartMatch()
    {
        lock (_shown) _shown.Clear();
    }

    public bool ShouldShow(string source, string reason, bool automatic)
    {
        // Exclude per-frame counts, OCR traces and diagnostic filenames from the identity.
        var firstLine = reason.Split('\n', 2)[0].Trim();
        if (firstLine.StartsWith("本次信息未完整读出", StringComparison.Ordinal))
            firstLine = "本次信息未完整读出";
        lock (_shown) return _shown.Add((source, firstLine)) || !automatic;
    }
}
