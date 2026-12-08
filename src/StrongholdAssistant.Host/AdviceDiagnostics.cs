namespace StrongholdAssistant.Host;

// Each stage retains its own recent transitions so a noisy input cannot evict a result.
internal sealed class AdviceDiagnostics
{
    internal sealed record Entry(DateTimeOffset At, int? Round, string Stage, string State);
    private readonly Dictionary<string, List<Entry>> _stages = new();
    private readonly object _gate = new();

    public void Record(string stage, int? round, string state)
    {
        lock (_gate)
        {
            if (!_stages.TryGetValue(stage, out var entries)) _stages[stage] = entries = [];
            var last = entries.LastOrDefault();
            if (last?.Round == round && last?.State == state) return;
            var now = DateTimeOffset.UtcNow;
            var next = new Entry(now, round, stage, state);
            // Retain the latest state within each two-second window.
            if (last?.Round == round && last is not null && last.At.ToUnixTimeSeconds() / 2 == now.ToUnixTimeSeconds() / 2)
                entries[^1] = next;
            else
            {
                if (entries.Count == 32) entries.RemoveAt(0);
                entries.Add(next);
            }
        }
    }

    public Entry[] Snapshot()
    {
        lock (_gate) return _stages.Values.SelectMany(entries => entries).OrderBy(e => e.At).ToArray();
    }
}
