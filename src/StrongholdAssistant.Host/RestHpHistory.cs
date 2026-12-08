namespace StrongholdAssistant.Host;

internal sealed record PreviousRestHp(int Round, int Before, int After);

// Two consecutive, separately timestamped observations per round. Match resets
// replace this object. A missing round cannot contribute to a comparison.
internal sealed class RestHpHistory
{
    private (int Round, int? Hp)? _candidate;
    private DateTimeOffset _latest;
    private (int Round, int Hp)? _confirmed;
    public PreviousRestHp? Previous { get; private set; }
    public bool Confirmed(int round) => _confirmed?.Round == round;

    public void Observe(int round, int? hp, DateTimeOffset at)
    {
        if (at <= _latest || Confirmed(round)) return;
        _latest = at;
        if (hp is int value && _candidate == (round, hp))
        {
            Previous = _confirmed is { } old && old.Round == round - 1
                ? new(old.Round, old.Hp, value) : null;
            _confirmed = (round, value);
        }
        _candidate = (round, hp);
    }
}
