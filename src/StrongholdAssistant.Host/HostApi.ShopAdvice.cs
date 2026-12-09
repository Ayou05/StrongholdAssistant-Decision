using System.Text.Json;
using ASPAssistant.Core.Control;
using ASPAssistant.Core.Models;
using Microsoft.ML.OnnxRuntime;

namespace StrongholdAssistant.Host;

public sealed partial class HostApi
{
    private Lazy<ShopPolicy> _shopPolicy = null!;
    private readonly object _shopModelGate = new();
    private string? _shopAdviceKey;
    private string? _currentAdviceState;
    private ShopAdvice? _currentAdvice;
    private long _shopRevision;
    private bool _shopClosed;
    private bool _shopEconomyStable;
    private RestReading? _priorAdviceRest;
    private string? _priorAdviceMode;
    private int? _equipmentSlot;
    private int? _shopInitialHp;
    private MatchState? _countedShop;
    private int? _countedRound;
    private RestReading? _openingShopFrame, _pendingShopFrame;
    private bool _roundActionsComplete;
    private RestHpHistory _restHpHistory = new();
    private (int Round, int Hp)? _adviceHp;
    private int _shopActions, _shopBuys, _shopRefreshes;
    private readonly Dictionary<int, (int? Loss, int? Leaks)> _shopHistory = [];
    private bool ShopModeSupported => Match.Mode?.Id is string id
        && id.StartsWith("mode_single_", StringComparison.Ordinal) && int.TryParse(id.AsSpan(12), out int n) && n is >= 1 and <= 20;
    private bool AdviceMode => Settings.ShopAdvice && ShopModeSupported;

    // 清除也是带版本的消息，订阅端能忽略排队中的旧建议。
    internal void LeaveAdviceShop(bool interrupted = true)
    {
        lock (_fieldGate)
        {
            if (interrupted)
            {
                _countedShop = null;
                _equipmentSlot = null;
                _openingShopFrame = _pendingShopFrame = null;
                _roundActionsComplete = false;
            }
            _priorAdviceRest = null;
            _shopEconomyStable = false;
            ClearShopAdvice();
        }
    }

    internal void ClearShopAdvice()
    {
        lock (_fieldGate)
        {
            _currentAdvice = null;
            _currentAdviceState = null;
            if (_shopAdviceKey == null) return;
            _shopAdviceKey = null;
            var cleared = new ShopAdvice(++_shopRevision, ShopPolicy.ModelId, "unavailable", [], null, null);
            Changed?.Invoke("shopAdvice", cleared);
            CollectShopAdvice(cleared);
        }
    }

    private void ResetShopHistory()
    {
        _lastConfirmedShop = null;
        _rosterInvalidatedAt = null;
        _countedRound = _shopInitialHp = null;
        _matchHp = null;
        _battleRound = null;
        _adviceHp = null;
        _restHpHistory = new();
        _priorAdviceMode = null;
        _shopHistory.Clear();
        LeaveAdviceShop();
    }

    private static bool SameShopFrame(RestReading a, RestReading b) =>
        a.Economy.Round == b.Economy.Round && a.Economy.Money == b.Economy.Money && a.Economy.Level == b.Economy.Level
        && a.Economy.UpgradeCost == b.Economy.UpgradeCost && a.Economy.RefreshCost == b.Economy.RefreshCost
        && a.Economy.Frozen == b.Economy.Frozen && a.Cards.SequenceEqual(b.Cards) && a.Empty.SequenceEqual(b.Empty);

    internal static bool ShopMayHaveChangedRoster(RestReading before, RestReading after,
        bool firstRefreshMayRefund = false)
    {
        if (before.Cards.Any(card => after.Empty.Contains(card.Slot))
            || after.Economy.Money > before.Economy.Money
            // A purchase followed immediately by a refresh can refill its empty slot between two scans.
            || before.Economy.Money - after.Economy.Money > before.Economy.RefreshCost)
            return true;

        if (before.Cards.SequenceEqual(after.Cards) && before.Empty.SequenceEqual(after.Empty)
            || before.Economy.Money is not int oldMoney || after.Economy.Money is not int newMoney
            || before.Economy.RefreshCost is not int refreshCost)
            return false;

        var netSpend = oldMoney - newMoney;
        // A free offer, or a one-fund offer plus the first 量体裁衣 refund, can be bought
        // before a refresh without spending more than the refresh cost. Recheck the roster
        // only in these ambiguous shelf transitions; a normal refresh needs no field scan.
        return netSpend >= 0 && (before.Cards.Any(card => card.Price == 0) && netSpend <= refreshCost
            || firstRefreshMayRefund && netSpend == refreshCost && before.Cards.Any(card => card.Price == 1));
    }

    internal static bool ShopRosterFresh(FieldState? field, DateTimeOffset? invalidatedAt) =>
        invalidatedAt is null || field is not null
            && DateTimeOffset.TryParse(field.UpdatedAt, out var readAt) && readAt >= invalidatedAt;

    internal static bool ShopRosterReliable(FieldState? field, int? round, DateTimeOffset? invalidatedAt) =>
        round is not null && field?.Round == round && ShopRosterFresh(field, invalidatedAt)
            && FieldIdentitiesKnown(field);

    internal static bool OpeningSecondConfirmed(MatchState state, bool rosterFresh, bool shelfComplete) =>
        rosterFresh && shelfComplete && state.Round.Value == 1
            && state.Units.Value is [ { Zone.Value: "bench", Operator.Value: { Id.Value: not null } } ];

    private MatchState CurrentShopState()
    {
        var state = GetMatchState();
        if (state.Units.Value != null && !ShopRosterFresh(_fieldTracker.State, _rosterInvalidatedAt))
            return state with { Units = MatchFact<MatchUnit[]?>.Unknown };
        return state;
    }

    internal void RecordAdviceHp(int round, int hp)
    {
        if (round == 1 && hp > 0) _shopInitialHp ??= hp;
        if (_adviceHp is { } previous && round == previous.Round + 1)
            _shopHistory[previous.Round] = (Math.Max(0, previous.Hp - hp), _shopHistory.GetValueOrDefault(previous.Round).Leaks);
        _adviceHp = (round, hp);
    }

    private void CountShop(MatchState state)
    {
        int round = state.Round.Value!.Value;
        if (_countedRound != round)
        {
            _countedShop = null;
            _countedRound = round;
            _equipmentSlot = null;
            _shopBuys = _shopActions = _shopRefreshes = 0;
            // 切自上一战，首个完整货架经复读且未售出过商品。中途打开助手不能确证起点。
            int first = Array.FindIndex(state.Shop, c => c.Kind.Value == "equipment");
            _roundActionsComplete = _openingShopFrame != null && first >= 0
                && state.Shop.Skip(first).All(c => c.Bought.Value == false) && Holdings(state) != null;
        }
        _openingShopFrame = _pendingShopFrame = null;
        if (_countedShop is { } prev)
        {
            var pairs = prev.Shop.Zip(state.Shop).ToArray();
            var purchases = pairs.Where(p => p.First.Bought.Value == false && p.Second.Bought.Value == true).ToArray();
            int upgrades = Math.Max(0, (state.Level.Value - prev.Level.Value) ?? 0);
            bool refreshed = upgrades == 0 && pairs.Any(p => p.Second.Bought.Value == false
                && p.Second.Card.Value?.Id.Value is string current && (p.First.Bought.Value == true
                    || p.First.Card.Value?.Id.Value is string prior && prior != current));
            int bought = refreshed ? 0 : purchases.Length;
            _shopBuys += bought; _shopActions += bought + upgrades;
            if (refreshed) { _shopRefreshes++; _shopActions++; _equipmentSlot = null; }
            if (prev.Frozen.Value == false && state.Frozen.Value == true) _shopActions++;
            int? spent = prev.Money.Value - state.Money.Value;
            int? expected = (refreshed ? prev.RefreshCost.Value : 0) + (upgrades > 0 ? prev.UpgradeCost.Value : 0);
            foreach (var p in purchases) expected += p.First.Price.Value;
            var before = Holdings(prev);
            var after = Holdings(state);
            bool sold = bought == 0 && !refreshed && upgrades == 0 && spent < 0 && before != null && after != null
                && before.Count == after.Count + 1 && after.All(before.Remove);
            if (sold) _shopActions++;
            // 合成、奖励、跨帧复合动作可能改变库存或费用。保留可证明的计数，撤销完整标记。
            else
            {
                foreach (var p in purchases.Where(p => p.First.Kind.Value == "operator"))
                    before?.Add((p.First.Card.Value?.Id.Value, false));
                if (before == null || after == null || before.Count != after.Count || !after.All(before.Remove)
                    || !expected.HasValue || spent != expected || upgrades > 1 || refreshed && purchases.Length > 0)
                    _roundActionsComplete = false;
            }
        }
        _countedShop = state;
        int equipmentSlot = Array.FindIndex(state.Shop, c => c.Kind.Value == "equipment");
        if (equipmentSlot >= 0) _equipmentSlot = equipmentSlot;
    }

    private static List<(string?, bool?)>? Holdings(MatchState state)
    {
        if (state.Units.Value is not { } units || units.Any(u => u.Operator.Value?.Id.Value == null || u.Elite.Value == null)) return null;
        return units.Select(u => (u.Operator.Value!.Id.Value, u.Elite.Value)).ToList();
    }

    internal ShopContext ShopInputs(MatchState state)
    {
        int round = state.Round.Value!.Value;
        CountShop(state);
        // 只接受正在追踪的阵容。多个核心目标没有主次标注时，不按数组顺序替玩家决定。
        var goals = _trackingStage is { GoalsInferred: false } stage
            ? stage.Goals.Where(g => g.Level > 0).Select(g => g.Id).Distinct().ToArray() : [];
        var core = goals.Where(id => _covenants.Any(c => c.BondType == "SEASON" && _ids[c.Name] == id)).ToArray();
        var secondary = goals.Where(id => _covenants.Any(c => c.BondType != "SEASON" && _ids[c.Name] == id)
            && !Match.Covenants.Any(c => c.Id == id && c.Incomplete)).ToArray();
        int? cap = state.Units.Value?.Count(u => u.Zone.Value == "board") + _matchRest?.Economy.RemainingDeploy;
        var history = Enumerable.Range(1, 3).Select(k => _shopHistory.GetValueOrDefault(round - k)).ToArray();
        return new(_shopInitialHp, core.Length == 1 ? core[0] : null, secondary.Length == 1 ? secondary[0] : null,
            _shopActions, _shopBuys, _shopRefreshes, cap, history.Select(h => h.Loss).ToArray(), history.Select(h => h.Leaks).ToArray(),
            _equipmentSlot, _roundActionsComplete);
    }

    internal string CurrentShopAdviceKey(MatchState state) => JsonSerializer.Serialize(new
    {
        state,
        context = ShopInputs(state),
        shopFacts = ReadShopFacts(state)
    }, JsonOptions);

    private ShopFacts ReadShopFacts(MatchState state)
    {
        var keys = _trackingStage?.Members.Where(m => m.Key == true).Select(m => m.Name).ToArray() ?? [];
        var field = _fieldTracker.State;
        var rosterFresh = ShopRosterReliable(field, state.Round.Value, _rosterInvalidatedAt);
        var facts = ShopPolicy.DescribeFacts(state, TrackedNames, SecondaryNames, keys);
        return facts with
        {
            PreviousHp = state.Round.Value is int round && _restHpHistory.Confirmed(round) ? _restHpHistory.Previous : null,
            RosterFresh = rosterFresh,
            // The current round-one board has exactly one confirmed reserve
            // operator. This remains true after a refresh, when bought-slot
            // history alone can no longer identify the first purchase.
            ConfirmedOpeningSecond = OpeningSecondConfirmed(state, rosterFresh, facts.ShelfComplete),
            TargetLineupId = _trackingTarget?.Id,
            ConfirmedRoundRefreshes = _roundActionsComplete && _countedRound == state.Round.Value
                ? _shopRefreshes : null,
            ObservedRoundRefreshes = _countedRound == state.Round.Value ? _shopRefreshes : null
        };
    }

    internal Task UpdateShopAdviceAsync()
    {
        lock (_fieldGate)
        {
            var reason = _shopClosed ? "已停止" : _priorAdviceMode != Match.Mode?.Id ? "模式变化"
                : _phase != "rest" ? "非休整阶段" : !_shopEconomyStable ? "资金待稳定"
                : _matchRest?.Economy.Round == null ? "缺回合" : null;
            _adviceDiagnostics.Record("商店计算条件", _matchRest?.Economy.Round, reason ?? (AdviceMode ? "计算模型建议" : "只计算货架线索"));
            if (reason != null)
            { ClearShopAdvice(); return Task.CompletedTask; }
            var state = CurrentShopState();
            if (state.Round.Value is int) CountShop(state);
            var shopFacts = ReadShopFacts(state);
            if (!AdviceMode)
            {
                var factsKey = JsonSerializer.Serialize(new { state, shopFacts }, JsonOptions);
                if (_shopAdviceKey == factsKey) return Task.CompletedTask;
                ClearShopAdvice();
                _shopAdviceKey = factsKey;
                var factsAdvice = new ShopAdvice(++_shopRevision, ShopPolicy.ModelId, "unavailable",
                    ShopModeSupported ? ["modelDisabled"] : ["mode"], null, null)
                    { Facts = shopFacts };
                _currentAdvice = factsAdvice;
                _currentAdviceState = factsKey;
                _adviceDiagnostics.Record("商店计算结果", shopFacts?.Round, ShopModeSupported ? "仅货架线索：模型关闭" : "仅货架线索：模式未覆盖");
                Changed?.Invoke("shopAdvice", factsAdvice);
                CollectShopAdvice(factsAdvice, state);
                return Task.CompletedTask;
            }
            var context = ShopInputs(state);
            shopFacts = ReadShopFacts(state);
            var key = JsonSerializer.Serialize(new { state, context, shopFacts }, JsonOptions);
            if (_shopAdviceKey == key) return Task.CompletedTask;
            ClearShopAdvice();
            _shopAdviceKey = key;
            long revision = ++_shopRevision;
            return Task.Run(() =>
            {
                ShopAdvice advice;
                lock (_shopModelGate)
                {
                    lock (_fieldGate) if (revision != _shopRevision || _shopClosed) return;
                    try { advice = _shopPolicy.Value.Predict(revision, state, context) with { Facts = shopFacts }; }
                    catch (Exception ex) when (ex is IOException or JsonException or OnnxRuntimeException)
                    { advice = new(revision, ShopPolicy.ModelId, "unavailable", ["model"], null, null); }
                }
                lock (_fieldGate)
                    if (revision == _shopRevision && !_shopClosed && _shopAdviceKey == key)
                    {
                        if (CurrentShopAdviceKey(CurrentShopState()) != key)
                        {
                            ClearShopAdvice();
                            return;
                        }
                        _currentAdvice = advice;
                        _currentAdviceState = JsonSerializer.Serialize(state, JsonOptions);
                        _adviceDiagnostics.Record("商店计算结果", shopFacts?.Round, advice.Action?.Kind ?? string.Join(",", advice.MissingInputs));
                        Changed?.Invoke("shopAdvice", advice);
                        CollectShopAdvice(advice, state);
                    }
            });
        }
    }

    internal GameAction RecommendedShopAction(long revision)
    {
        lock (_fieldGate)
        {
            if (!AdviceMode || _phase != "rest" || _currentAdvice is not { Status: "ready", Action: { } choice } advice
                || advice.StateRevision != revision || _currentAdviceState != JsonSerializer.Serialize(CurrentShopState(), JsonOptions)
                || _shopAdviceKey != CurrentShopAdviceKey(CurrentShopState()))
                throw new InvalidOperationException("商店情况变了，请等新建议出来再操作。");
            if (advice.MissingInputs.Contains(ShopPolicy.RuleReviewPending))
                throw new InvalidOperationException("商店模型尚未按 12 月 2 日规则复核；可以参考建议，暂不能自动操作。");
            return choice.Kind switch
            {
                "buy" when choice.ShopSlot is >= 0 and <= 5 && choice.TargetId is { } target
                    && GetMatchState().Shop[choice.ShopSlot.Value].Card.Value is { } card && card.Id.Value == target
                    && card.Name.Value is { } name => new BuyAction(choice.ShopSlot.Value, name),
                "refresh" => new RefreshAction(),
                "upgrade" => new UpgradeAction(),
                _ => throw new InvalidOperationException("这条建议暂时不能自动执行。")
            };
        }
    }

    internal ControlJob RunRecommendedShopAction(long revision, string? mode) =>
        RunActions([RecommendedShopAction(revision)], mode);

    internal void CloseShopAdvice()
    {
        lock (_fieldGate) { _shopClosed = true; _shopRevision++; }
        lock (_shopModelGate) if (_shopPolicy.IsValueCreated) _shopPolicy.Value.Dispose();
    }
}

