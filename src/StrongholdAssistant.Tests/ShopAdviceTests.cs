using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;
using Microsoft.ML.OnnxRuntime.Tensors;
using StrongholdAssistant.Host;
using Xunit.Abstractions;

namespace StrongholdAssistant.Tests;

public sealed class ShopAdviceTests(ITestOutputHelper output)
{
    private static string Data => Path.Combine(AppContext.BaseDirectory, "data");
    private sealed record Example(MatchState State, ShopContext Context, Dictionary<string, string> Hashes, int Top);

    [Fact]
    public async Task ShopSnapshotStaysStableUntilAChoiceInputChanges()
    {
        var dir = Directory.CreateTempSubdirectory();
        var api = await HostApi.CreateAsync(Data, dir.FullName);
        try
        {
            var state = new MatchState { Round = MatchFact<int?>.Of(1), Money = MatchFact<int?>.Of(8),
                StrategyId = MatchFact<string?>.Of("band_fund") };
            string before = api.CurrentShopAdviceKey(state);
            Assert.Equal(before, api.CurrentShopAdviceKey(state));
            Assert.NotEqual(before, api.CurrentShopAdviceKey(state with
            { StrategyId = MatchFact<string?>.Of("band_protect") }));
            Assert.NotEqual(before, api.CurrentShopAdviceKey(state with { Money = MatchFact<int?>.Of(7) }));
        }
        finally { api.CloseShopAdvice(); dir.Delete(true); }
    }

    [Fact]
    public async Task DisplayedShopActionCannotRunAfterStrategyChanges()
    {
        var dir = Directory.CreateTempSubdirectory();
        var api = await HostApi.CreateAsync(Data, dir.FullName);
        try
        {
            api.ApplyRecognizedMatch(api.Match with { Mode = new("mode_single_12", "规程12") }, [], opening: true);
            for (int i = 0; i < 3; i++) api.ObserveEconomy(new(1, 8, 1, 5, true));
            api.SaveSettings(api.Settings with { ShopAdvice = true });
            var state = api.GetMatchState();
            Assert.Equal(1, state.Round.Value);
            void Set(string field, object value) => typeof(HostApi).GetField(field,
                System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.SetValue(api, value);
            Set("_phase", "rest");
            Set("_shopAdviceKey", api.CurrentShopAdviceKey(state));
            Set("_currentAdviceState", JsonSerializer.Serialize(state, HostApi.JsonOptions));
            Set("_currentAdvice", new ShopAdvice(7, ShopPolicy.ModelId, "ready", [], new("refresh"), null));
            Assert.IsType<ASPAssistant.Core.Control.RefreshAction>(api.RecommendedShopAction(7));

            api.SetMatchStrategy("band_fund");
            Assert.Throws<InvalidOperationException>(() => api.RecommendedShopAction(7));
        }
        finally { api.CloseShopAdvice(); dir.Delete(true); }
    }

    [Fact]
    public void OpeningSecondRequiresOneFreshConfirmedReserveAndCompleteShelf()
    {
        var operatorCard = new MatchEntity { Id = MatchFact<string?>.Of("char_ranged"),
            Name = MatchFact<string?>.Of("远程首牌") };
        var reserve = new MatchUnit { Zone = MatchFact<string?>.Of("bench"),
            Operator = MatchFact<MatchEntity?>.Of(operatorCard) };
        var state = new MatchState { Round = MatchFact<int?>.Of(1),
            Units = MatchFact<MatchUnit[]?>.Of([reserve]) };
        Assert.True(HostApi.OpeningSecondConfirmed(state, true, true));
        Assert.False(HostApi.OpeningSecondConfirmed(state, false, true));
        Assert.False(HostApi.OpeningSecondConfirmed(state, true, false));
        Assert.False(HostApi.OpeningSecondConfirmed(state with { Round = MatchFact<int?>.Of(2) }, true, true));
        Assert.False(HostApi.OpeningSecondConfirmed(state with { Units = MatchFact<MatchUnit[]?>.Of([reserve, reserve]) }, true, true));
        Assert.False(HostApi.OpeningSecondConfirmed(state with { Units = MatchFact<MatchUnit[]?>.Of([
            reserve with { Zone = MatchFact<string?>.Of("board") }]) }, true, true));
    }

    [Fact]
    public void TradeoffUsesObservedPriceMoneyAndHeldCopies()
    {
        var same = new MatchEntity { Id = MatchFact<string?>.Of("char_same"), Name = MatchFact<string?>.Of("同名") };
        var state = new MatchState
        {
            Money = MatchFact<int?>.Of(9), UpgradeCost = MatchFact<int?>.Of(7), RefreshCost = MatchFact<int?>.Of(1),
            Shop = [new MatchCard { Price = MatchFact<int?>.Of(4) }],
            Units = MatchFact<MatchUnit[]?>.Of([
                new MatchUnit { Operator = MatchFact<MatchEntity?>.Of(same) },
                new MatchUnit { Operator = MatchFact<MatchEntity?>.Of(same) }
            ])
        };
        Assert.Equal(new ShopTradeoff(9, 4, 5, 7, 2), ShopPolicy.DescribeTradeoff(state, new("buy", 0, "char_same")));
        Assert.Equal(new ShopTradeoff(9, 1, 8, 7, null), ShopPolicy.DescribeTradeoff(state, new("refresh")));
        Assert.Equal(new ShopTradeoff(9, 7, 2, 7, null), ShopPolicy.DescribeTradeoff(state, new("upgrade")));
        Assert.Null(ShopPolicy.DescribeTradeoff(state with { Money = MatchFact<int?>.Unknown }, new("buy", 0, "char_same")));
    }

    [Fact]
    public void ObservableShopFactsRemainAvailableWithoutAModelRecommendation()
    {
        var same = new MatchEntity { Id = MatchFact<string?>.Of("char_same"), Name = MatchFact<string?>.Of("同名") };
        var state = new MatchState
        {
            Money = MatchFact<int?>.Of(9), RefreshCost = MatchFact<int?>.Of(0),
            Units = MatchFact<MatchUnit[]?>.Of([
                new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) },
                new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) },
                new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(true) }
            ]),
            Shop = [new MatchCard { Kind = MatchFact<string?>.Of("operator"), Card = MatchFact<MatchEntity?>.Of(same),
                Price = MatchFact<int?>.Of(4), Bought = MatchFact<bool?>.Of(false) }]
        };
        var facts = ShopPolicy.DescribeFacts(state);
        Assert.True(facts.FreeRefresh);
        Assert.Null(facts.Frozen);
        Assert.False(facts.ShelfComplete);
        Assert.Equal(new ShopThirdCopy(0, "char_same", 4, 2) { Name = same.Name.Value }, Assert.Single(facts.ThirdCopies));
        Assert.Empty(facts.SecondCopies);
        var oneNormal = state with { Units = MatchFact<MatchUnit[]?>.Of([
            state.Units.Value![0], state.Units.Value[2]]) };
        Assert.Equal(new ShopThirdCopy(0, "char_same", 4, 1) { Name = same.Name.Value }, Assert.Single(ShopPolicy.DescribeFacts(oneNormal).SecondCopies));
        Assert.Empty(ShopPolicy.DescribeFacts(oneNormal with { Money = MatchFact<int?>.Of(3) }).SecondCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(oneNormal with { Units = MatchFact<MatchUnit[]?>.Unknown }).SecondCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(oneNormal with { Units = MatchFact<MatchUnit[]?>.Of([
            new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Unknown },
            state.Units.Value[2]
        ]) }).SecondCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(state with { Money = MatchFact<int?>.Of(3) }).ThirdCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(state with { Units = MatchFact<MatchUnit[]?>.Unknown }).ThirdCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(state with { Units = MatchFact<MatchUnit[]?>.Of([
            ..state.Units.Value!, new MatchUnit { Operator = MatchFact<MatchEntity?>.Unknown }
        ]) }).ThirdCopies);
        Assert.Empty(ShopPolicy.DescribeFacts(state with { Units = MatchFact<MatchUnit[]?>.Of([
            new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Unknown },
            new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) },
            new() { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) }
        ]) }).ThirdCopies);
        var fullBench = state with {
            Frozen = MatchFact<bool?>.Of(true),
            Units = MatchFact<MatchUnit[]?>.Of(Enumerable.Range(0, 10).Select(_ =>
                new MatchUnit { Zone = MatchFact<string?>.Of("bench"),
                    Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) }).ToArray())
        };
        Assert.True(ShopPolicy.DescribeFacts(fullBench).BenchFull);
        Assert.True(ShopPolicy.DescribeFacts(fullBench).Frozen);
        Assert.Null(ShopPolicy.DescribeFacts(fullBench with { Units = MatchFact<MatchUnit[]?>.Unknown }).BenchFull);
        var named = new MatchEntity { Id = MatchFact<string?>.Of("char_named"),
            Name = MatchFact<string?>.Of("完整卡名") };
        var completeShop = state with { Shop = Enumerable.Range(0, 6).Select(_ =>
            new MatchCard { Kind = MatchFact<string?>.Of("operator"),
                Card = MatchFact<MatchEntity?>.Of(named), Price = MatchFact<int?>.Of(3),
                Bought = MatchFact<bool?>.Of(false) }).ToArray() };
        Assert.True(ShopPolicy.DescribeFacts(completeShop).ShelfComplete);
        Assert.False(ShopPolicy.DescribeFacts(completeShop with { Shop = [
            ..completeShop.Shop.Take(5), new MatchCard { Kind = MatchFact<string?>.Of("operator"),
                Card = MatchFact<MatchEntity?>.Of(named), Bought = MatchFact<bool?>.Of(false) }
        ] }).ShelfComplete);
    }

    [Fact]
    public void IdenticalOffersKeepTheirOwnSlotsAndPromotionHints()
    {
        var same = new MatchEntity { Id = MatchFact<string?>.Of("char_same"), Name = MatchFact<string?>.Of("同名") };
        var held = new MatchUnit { Operator = MatchFact<MatchEntity?>.Of(same), Elite = MatchFact<bool?>.Of(false) };
        var state = new MatchState
        {
            Money = MatchFact<int?>.Of(9),
            Units = MatchFact<MatchUnit[]?>.Of([held, held]),
            Shop = [
                new MatchCard { Kind = MatchFact<string?>.Of("operator"), Card = MatchFact<MatchEntity?>.Of(same),
                    Price = MatchFact<int?>.Of(4), Bought = MatchFact<bool?>.Of(false) },
                new MatchCard { Kind = MatchFact<string?>.Of("operator"), Card = MatchFact<MatchEntity?>.Of(same),
                    Price = MatchFact<int?>.Of(4), Bought = MatchFact<bool?>.Of(false) }
            ]
        };
        var facts = ShopPolicy.DescribeFacts(state, tracked: ["同名"]);
        Assert.Equal([0, 1], facts.VisibleOffers.Select(offer => offer.ShopSlot));
        Assert.Equal([0, 1], facts.RouteCards.Select(card => card.ShopSlot));
        Assert.Equal([0, 1], facts.ThirdCopies.Select(copy => copy.ShopSlot));
        Assert.All(facts.ThirdCopies, copy => Assert.Equal(2, copy.NormalCopies));
    }

    [Fact]
    public void EarlyShopRouteFactsUseOnlyAffordableVisibleAndUnbannedCards()
    {
        static MatchEntity Named(string name) => new() { Id = MatchFact<string?>.Of("char_" + name),
            Name = MatchFact<string?>.Of(name) };
        static MatchCard Card(string name, int price, bool bought = false) => new() {
            Kind = MatchFact<string?>.Of("operator"), Card = MatchFact<MatchEntity?>.Of(Named(name)),
            Price = MatchFact<int?>.Of(price), Bought = MatchFact<bool?>.Of(bought) };
        var state = new MatchState {
            Money = MatchFact<int?>.Of(5),
            BannedOperators = MatchFact<MatchEntity[]?>.Of([Named("禁用卡")]),
            Shop = [Card("主线关键", 4), Card("禁用卡", 2), Card("相关卡", 5), Card("买不起", 6), Card("已买", 1, true)]
        };
        var facts = ShopPolicy.DescribeFacts(state, ["主线关键", "禁用卡", "已买"], ["相关卡", "买不起"], ["主线关键"]);
        Assert.Equal([new ShopRouteCard(0, "主线关键", 4, "key"),
            new ShopRouteCard(2, "相关卡", 5, "covenant")], facts.RouteCards);
        Assert.Equal([new ShopVisibleOffer(0, "主线关键", 4, true),
            new ShopVisibleOffer(2, "相关卡", 5, true),
            new ShopVisibleOffer(3, "买不起", 6, false)], facts.VisibleOffers);
        Assert.Empty(ShopPolicy.DescribeFacts(state).RouteCards);
    }

    [Fact]
    public void ShopChangesInvalidateOldRosterButNotARefreshOnlyFrame()
    {
        var at = DateTimeOffset.UtcNow;
        HostApi.RestReading Frame(int money, string first, int[] empty) =>
            new(new EconomyReading(4, money, 2, 6, true) { RefreshCost = 1 },
                new[] { (Slot: 0, Name: first, Price: 3), (Slot: 1, Name: "另一张", Price: 2) }
                    .Where(card => !empty.Contains(card.Slot)).ToArray(), empty) { At = at };
        var before = Frame(8, "甲", []);
        Assert.False(HostApi.ShopMayHaveChangedRoster(before, Frame(7, "乙", [])));
        Assert.True(HostApi.ShopMayHaveChangedRoster(before, Frame(8, "甲", [0])));
        Assert.True(HostApi.ShopMayHaveChangedRoster(before, Frame(9, "甲", [])));
        Assert.True(HostApi.ShopMayHaveChangedRoster(before, Frame(4, "乙", [])));
        Assert.False(HostApi.ShopMayHaveChangedRoster(before, Frame(7, "乙", []), true));
        var oneFundOffer = before with { Cards = [(0, "甲", 1), (1, "另一张", 2)] };
        Assert.False(HostApi.ShopMayHaveChangedRoster(oneFundOffer, Frame(8, "乙", []), true));
        Assert.False(HostApi.ShopMayHaveChangedRoster(oneFundOffer, Frame(7, "乙", [])));
        Assert.True(HostApi.ShopMayHaveChangedRoster(oneFundOffer, Frame(7, "乙", []), true));
        var freeOffer = before with { Cards = [(0, "甲", 0), (1, "另一张", 2)] };
        Assert.True(HostApi.ShopMayHaveChangedRoster(freeOffer, Frame(7, "乙", [])));
        var oldField = new FieldState(null, 4, at.AddSeconds(-1).ToString("O"), [], []);
        var newField = oldField with { UpdatedAt = at.AddSeconds(1).ToString("O") };
        Assert.False(HostApi.ShopRosterFresh(oldField, at));
        Assert.True(HostApi.ShopRosterFresh(newField, at));
        Assert.True(HostApi.ShopRosterFresh(oldField, null));
        var identified = newField with { Units = [new FieldUnit("board", 2, 1, 3, "甲", "sprite") { Status = "auto" }] };
        Assert.True(HostApi.ShopRosterReliable(identified, 4, at));
        Assert.False(HostApi.ShopRosterReliable(identified, 5, at));
        Assert.False(HostApi.ShopRosterReliable(identified with { Units = [identified.Units[0] with { Status = "pending" }] }, 4, at));
        Assert.False(HostApi.ShopRosterReliable(identified with { Units = [identified.Units[0] with { Operator = null, Status = "unknown" }] }, 4, at));
        Assert.False(HostApi.ShopRosterReliable(identified, 4, at.AddSeconds(2)));
    }

    [Fact]
    public void MatchesPythonTensorsAndTopAction()
    {
        var path = Environment.GetEnvironmentVariable("SHOP_PARITY_FIXTURE")
            ?? Path.Combine(AppContext.BaseDirectory, "TestData", "shop-policy.json");
        var cases = JsonSerializer.Deserialize<Example[]>(File.ReadAllText(path), HostApi.JsonOptions)!;
        using var policy = new ShopPolicy(Path.Combine(Data, "models", "garrison-sp3"));
        var times = new List<double>();
        foreach (var example in cases)
        {
            var obs = policy.Encoder.Encode(example.State, example.Context);
            Assert.True(obs.Available, string.Join(",", obs.Missing));
            Assert.Equal(example.Hashes.Keys.Order(), obs.Inputs.Select(t => t.Name).Order());
            foreach (var t in obs.Inputs)
            {
                byte[] bytes = t.Value switch
                {
                    Tensor<float> floats => MemoryMarshal.AsBytes(floats.ToArray().AsSpan()).ToArray(),
                    Tensor<long> longs => MemoryMarshal.AsBytes(longs.ToArray().AsSpan()).ToArray(),
                    _ => MemoryMarshal.AsBytes(t.AsTensor<bool>().ToArray().AsSpan()).ToArray()
                };
                Assert.True(Convert.ToHexString(SHA256.HashData(bytes)).Equals(example.Hashes[t.Name], StringComparison.OrdinalIgnoreCase),
                    $"规程 {example.State.ModeId.Value} 回合 {example.State.Round.Value} 张量 {t.Name}");
            }
            var start = Stopwatch.GetTimestamp();
            var logits = policy.Logits(obs);
            times.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
            Assert.Equal(example.Top, Array.IndexOf(logits, logits.Max()));
            Assert.Contains("hand", obs.Missing);
            if (example.Context.RoundActionsComplete)
                foreach (string known in new[] { "preview", "disabledCovenants", "secondaryCovenant", "battleHpHistory", "roundActionHistory" })
                    Assert.DoesNotContain(known, obs.Missing);
        }
        var sorted = times.Skip(1).Order().ToArray();
        output.WriteLine($"{cases.Length} 帧逐项一致，首选一致。去首帧 C# ORT 中位 {sorted[sorted.Length / 2]:F2} ms，P95 {sorted[(int)Math.Ceiling(sorted.Length * .95) - 1]:F2} ms。");
        var first = cases[0];
        var unavailable = policy.Predict(1, first.State with { Units = MatchFact<MatchUnit[]?>.Unknown }, first.Context);
        Assert.Equal("unavailable", unavailable.Status);
        Assert.Contains("units", unavailable.MissingInputs);
        Assert.Null(unavailable.Action);
        var ready = cases.Select((example, i) => policy.Predict(i + 2, example.State, example.Context))
            .FirstOrDefault(advice => advice.Status == "ready");
        Assert.NotNull(ready);
        Assert.Contains(ShopPolicy.RuleReviewPending, ready.MissingInputs);
        Assert.InRange(ready.Alternatives.Length, 0, 2);
        Assert.All(ready.Alternatives, option =>
        {
            Assert.Contains(option.Action.Kind, new[] { "buy", "refresh", "upgrade" });
            Assert.InRange(option.PreferenceShare, 0, ready.Preference!.TopShare);
        });
    }

    [Fact]
    public void IncompleteOpeningAndAmbiguousWaveKeepMissingFlags()
    {
        var examples = JsonSerializer.Deserialize<Example[]>(
            File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "TestData", "shop-policy.json")), HostApi.JsonOptions)!;
        var e = examples.First(x => x.Context.RoundActionsComplete);
        var encoder = new ShopEncoder(Path.Combine(Data, "models", "garrison-sp3"));
        var secondary = e.State.Covenants.Value!.Single(c => c.Id.Value == e.Context.Second);
        var partial = e.State with
        {
            Covenants = MatchFact<MatchCovenant[]?>.Of([secondary with { Incomplete = MatchFact<bool?>.Of(true),
                Count = MatchFact<int?>.Of(5), Level = MatchFact<int?>.Unknown }]),
            Enemies = MatchFact<MatchEntity[]?>.Of([new()])
        };
        var obs = encoder.Encode(partial, e.Context with { RoundActionsComplete = false });
        foreach (string missing in new[] { "preview", "disabledCovenants", "secondaryCovenant", "roundActionHistory" })
            Assert.Contains(missing, obs.Missing);
        Assert.All(obs.Inputs.Single(t => t.Name == "preview").AsTensor<float>(), x => Assert.Equal(0, x));
        Assert.DoesNotContain(0.5f, obs.Inputs.Single(t => t.Name == "plan_cov").AsTensor<float>());
        int index = Array.IndexOf(encoder.Encode(e.State, e.Context).Inputs.Single(t => t.Name == "plan_cov").AsTensor<float>().ToArray(), 0.5f);
        var cov = obs.Inputs.Single(t => t.Name == "cov").AsTensor<float>();
        Assert.Equal(1f, cov[0, index, 4]);
        Assert.Equal(1f, cov[0, index, 2]);
        // 低规程第 4 波，这两个敌人也可能属于更长的名单。
        var ambiguous = e.State with
        {
            ModeId = MatchFact<string?>.Of("mode_single_6"), Round = MatchFact<int?>.Of(4),
            Enemies = MatchFact<MatchEntity[]?>.Of(new[] { "enemy_1195_sfyin", "enemy_1197_sfshu" }.Select(
                id => new MatchEntity { Id = MatchFact<string?>.Of(id) }).ToArray())
        };
        Assert.Contains("preview", encoder.Encode(ambiguous, e.Context).Missing);
    }

    [Fact]
    public void UntrainedOrUnreadStrategyNeverPublishesExecutableShopAction()
    {
        var example = JsonSerializer.Deserialize<Example[]>(File.ReadAllText(
            Path.Combine(AppContext.BaseDirectory, "TestData", "shop-policy.json")), HostApi.JsonOptions)![0];
        using var policy = new ShopPolicy(Path.Combine(Data, "models", "garrison-sp3"));
        using var catalog = JsonDocument.Parse(File.ReadAllText(Path.Combine(Data, "models", "garrison-sp3", "catalog.json")));
        var trained = catalog.RootElement.GetProperty("trainedStrategies").EnumerateArray()
            .Select(x => x.GetString()!).ToHashSet();
        Assert.Equal(3, trained.Count);
        var untrained = catalog.RootElement.GetProperty("enemyTypes").EnumerateArray()
            .Select(x => x.GetString()!).First(x => !trained.Contains(x));
        var other = policy.Predict(1, example.State with { StrategyId = MatchFact<string?>.Of(untrained) }, example.Context);
        Assert.Equal("unavailable", other.Status);
        Assert.Contains("strategyOutsideTrainingPool", other.MissingInputs);
        Assert.Null(other.Action);
        Assert.NotNull(other.Facts);
        var unread = policy.Predict(2, example.State with { StrategyId = MatchFact<string?>.Unknown }, example.Context);
        Assert.Equal("unavailable", unread.Status);
        Assert.Contains("strategy", unread.MissingInputs);
        Assert.Null(unread.Action);
    }

    [Fact]
    public async Task OnlyRecordedOpeningAndExplicitTrackedGoalsReachPolicy()
    {
        var dir = Directory.CreateTempSubdirectory();
        var api = await HostApi.CreateAsync(Data, dir.FullName);
        try
        {
            var state = JsonSerializer.Deserialize<Example[]>(File.ReadAllText(
                Path.Combine(AppContext.BaseDirectory, "TestData", "shop-policy.json")), HostApi.JsonOptions)![^1].State;
            api.SetOperatorBanned("折光", true);
            Assert.Null(api.GetMatchState().Covenants.Value);
            api.SetCovenantIncomplete("yan", true);
            var selected = Assert.Single(api.GetMatchState().Covenants.Value!);
            Assert.Equal("confirmed", selected.Incomplete.Source);
            Assert.True(selected.Incomplete.Value);
            api.ApplyRecognizedMatch(api.Match with { Covenants = [new("arcane", false)] }, []);
            var read = api.GetMatchState().Covenants.Value!;
            Assert.Equal(2, read.Length);
            Assert.Equal("read", read.Single(c => c.Id.Value == "arcane").Incomplete.Source);

            var old = new Lineup { Id = "legacy", Name = "旧阵容", Goals = null,
                Slots = new[] { "折光", "车尔尼", "黑键", "卡涅利安" }.Select(n => new LineupSlot { OperatorName = n }).ToList(),
                Stages = [new("中期", 3, 7, [new("lethania", 1), new("arcane", 1)], [], [])] };
            await new ASPAssistant.Core.Data.LineupStore(Path.Combine(dir.FullName, "lineups")).SaveAsync(old);
            Assert.NotEmpty((await api.LineupsAsync()).Single(l => l.Id == old.Id).Goals);
            var session = new SessionDto(old.Id, [], []) { Stage = 1 };
            await api.SaveSessionAsync(session);
            Assert.Null(api.ShopInputs(state).Main);
            Assert.Null(api.ShopInputs(state).Second);
            await api.SaveSessionAsync(session with { Stage = 0 });
            Assert.Equal("lethania", api.ShopInputs(state).Main);
            Assert.Equal("arcane", api.ShopInputs(state).Second);
            api.SetCovenantIncomplete("arcane", true);
            Assert.Null(api.ShopInputs(state).Second);
        }
        finally { api.CloseShopAdvice(); dir.Delete(true); }
    }

    [Fact]
    public async Task HistoryPreservesKnownEventsAcrossGapsAndOnlyCountsAdjacentRounds()
    {
        var dir = Directory.CreateTempSubdirectory();
        var api = await HostApi.CreateAsync(Data, dir.FullName);
        try
        {
            var samples = JsonSerializer.Deserialize<Example[]>(File.ReadAllText(
                Path.Combine(AppContext.BaseDirectory, "TestData", "shop-policy.json")), HostApi.JsonOptions)!;
            var start = samples[0].State with { Round = MatchFact<int?>.Of(2) };
            api.RecordAdviceHp(1, 27);
            api.RecordAdviceHp(2, 23);
            var first = api.ShopInputs(start);
            Assert.Equal(27, first.InitialHp);
            Assert.Equal(4, first.Losses![0]);
            Assert.False(first.RoundActionsComplete);
            int slot = Array.FindIndex(start.Shop, c => c.Kind.Value == "operator");
            var cards = start.Shop.ToArray();
            cards[slot] = new() { Bought = MatchFact<bool?>.Of(true) };
            var bought = start with { Shop = cards };
            Assert.Equal(1, api.ShopInputs(bought).Buys);
            Assert.Equal(1, api.ShopInputs(bought).Actions);
            api.LeaveAdviceShop();
            var resumed = api.ShopInputs(start);
            Assert.Equal(1, resumed.Actions);
            Assert.Equal(0, resumed.Refreshes);
            Assert.False(resumed.RoundActionsComplete);
            api.RecordAdviceHp(4, 17);
            var next = api.ShopInputs(start with { Round = MatchFact<int?>.Of(4) });
            Assert.Equal(0, next.Actions);
            Assert.Equal(new int?[] { null, null, 4 }, next.Losses);

            api.SaveSettings(api.Settings with { ShopAdvice = true });
            api.ApplyRecognizedMatch(api.Match with { Mode = new("mode_single_12", "规程12") }, []);
            var economy = new EconomyReading(5, 8, 4, 4, true) { RefreshCost = 1, Frozen = false };
            var visibleCards = Enumerable.Range(0, 6).Select(i => new ShopItem
                { SlotIndex = i, Id = i.ToString(), Name = $"卡{i}", Price = 2 }).ToArray();
            await api.ObserveBoardTurn([], DateTimeOffset.UtcNow, economy with { Round = 4, IsRest = false }, true, false, []);
            await api.ObserveBoardTurn([], DateTimeOffset.UtcNow, economy, true, true, visibleCards);
            await api.ObserveBoardTurn([], DateTimeOffset.UtcNow, economy, true, true, visibleCards);
            var fullRack = start.Shop.Select(c => c with { Bought = MatchFact<bool?>.Of(false) }).ToArray();
            Assert.True(api.ShopInputs(start with { Round = MatchFact<int?>.Of(5), Shop = fullRack }).RoundActionsComplete);
        }
        finally { api.CloseShopAdvice(); dir.Delete(true); }
    }

    [Fact]
    public async Task UnsupportedModesPublishFactsButNeverAnExecutableAction()
    {
        var dir = Directory.CreateTempSubdirectory();
        var api = await HostApi.CreateAsync(Data, dir.FullName);
        try
        {
            Assert.False(api.Settings.ShopAdvice);
            List<ShopAdvice> messages = [];
            api.Changed += (name, value) => { if (name == "shopAdvice") messages.Add((ShopAdvice)value); };
            void Mode(string id) => api.ApplyRecognizedMatch(api.Match with { Mode = new(id, id) }, []);
            var cards = new[] { "维式重锤", "杰克", "卡达", "烈夏", "慕斯", "霜叶" }.Select((s, i) =>
                new ShopItem { SlotIndex = i, Id = $"{i}:{s}", Name = s, Price = 2 }).ToArray();
            async Task Frame(bool rest = true, bool visible = true)
            {
                await api.ObserveBoardTurn([], DateTimeOffset.UtcNow, new EconomyReading(4, 8, 4, 4, rest) { RefreshCost = 1, Frozen = false }, true, visible, cards);
                await api.UpdateShopAdviceAsync();
            }
            Mode("mode_single_12");
            for (int i = 0; i < 4 && messages.Count == 0; i++) await Frame();
            var defaultFacts = Assert.Single(messages);
            Assert.Equal("unavailable", defaultFacts.Status);
            Assert.Contains("modelDisabled", defaultFacts.MissingInputs);
            Assert.NotNull(defaultFacts.Facts);
            Assert.Null(defaultFacts.Action);
            api.SaveSettings(api.Settings with { ShopAdvice = true });
            Assert.True(api.SettingsStore.LoadSettings().ShopAdvice);
            Mode("mode_multi_hard");
            messages.Clear();
            for (int i = 0; i < 4 && messages.Count == 0; i++) await Frame();
            var multi = Assert.Single(messages);
            Assert.Equal("unavailable", multi.Status);
            Assert.Contains("mode", multi.MissingInputs);
            Assert.NotNull(multi.Facts);
            Assert.Null(multi.Action);
            Assert.Throws<InvalidOperationException>(() => api.RunRecommendedShopAction(multi.StateRevision, null));
            messages.Clear();
            Mode("mode_single_12");
            await Frame(false);
            messages.Clear();
            await Frame();
            Assert.Empty(messages);
            await Frame();
            Assert.Contains("targetCovenant", Assert.Single(messages).MissingInputs);
            Assert.Throws<InvalidOperationException>(() => api.RunRecommendedShopAction(messages[0].StateRevision, null));
            await Frame();
            Assert.Single(messages);
            await Frame(visible: false);
            Assert.Equal(2, messages.Count);
            Assert.True(messages[1].StateRevision > messages[0].StateRevision);
            Assert.Null(messages[1].Action);
            Assert.Throws<InvalidOperationException>(() => api.RunRecommendedShopAction(messages[0].StateRevision, null));
            await Frame(); await Frame();
            api.CoverMatchHud();
            Assert.Empty(messages[^1].MissingInputs);
            await Frame(); await Frame();
            api.SaveSettings(api.Settings with { ShopAdvice = false });
            for (int i = 0; i < 4 && !messages[^1].MissingInputs.Contains("modelDisabled"); i++) await Frame();
            Assert.Null(messages[^1].Action);
            Assert.Contains("modelDisabled", messages[^1].MissingInputs);
            Assert.NotNull(messages[^1].Facts);
            int count = messages.Count;
            await Frame();
            Assert.Equal(count, messages.Count);
        }
        finally { api.CloseShopAdvice(); dir.Delete(true); }
    }
}

