using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;

namespace StrongholdAssistant.Host;

public sealed partial class HostApi
{
    private readonly object _fieldGate = new();
    private readonly SemaphoreSlim _fieldScanGate = new(1, 1);
    public Func<Task<FieldState>>? ReadCurrentField { get; set; }

    public async Task<FieldState> RecognizeFieldAsync()
    {
        using var timing = Settings.Collect ? new FieldRecognitionTiming() : null;
        var clock = Settings.Collect ? System.Diagnostics.Stopwatch.StartNew() : null;
        try
        {
            if (Connection.State != "connected" || ReadCurrentField is null) throw new RecognitionException("还没连上游戏");
            _adviceDiagnostics.Record("手动读盘", Match.Economy?.Round, "已请求");
            var result = await ReadCurrentField();
            _adviceDiagnostics.Record("手动读盘", result.Round, $"已读盘 有地图={result.MapId != null} 场上人数={result.Units.Count(u => u.Zone == "board")}");
            timing?.Mark("namesReady");
            if (clock is not null) CollectRecognition(clock.Elapsed.TotalMilliseconds, result, null, timing!);
            return result;
        }
        catch (Exception e)
        {
            _adviceDiagnostics.Record("手动读盘", Match.Economy?.Round, Connection.State != "connected" ? "未连接" : "读盘失败，见识别错误");
            if (clock is not null) CollectRecognition(clock.Elapsed.TotalMilliseconds, null, e.Message, timing!);
            // 保留核心的画面校验提示；采集只旁观，不改变异常处理结果。
            if (e is InvalidOperationException && (e.Message == "还没连上游戏" || e.Message.EndsWith("再点")))
                throw new RecognitionException(e.Message);
            throw;
        }
    }

    public void PublishFieldHotkey() => Changed?.Invoke("fieldHotkey", null!);
    private readonly FieldTracker _fieldTracker = new() { RecognitionLog = line => ASPAssistant.Core.AppLogger.Info("Field", line) };
    private FieldReader? _fieldReader;
    private int _fieldGeneration;
    private int _fieldReaderGeneration;
    private Task _fieldIdentityWork = Task.CompletedTask;
    private int? _fieldRestRound;
    private int? _autoFieldCandidateRound, _autoFieldPublishedRound;
    private int _autoFieldCandidateFrames;
    private int _autoFieldAttempts;
    private DateTimeOffset _autoFieldLastAttempt;

    internal static bool FieldIdentitiesKnown(FieldState? field) => field is not null
        && field.Units.All(unit => unit.Operator is not null && unit.Status is "sure" or "auto");

    private bool AutoFieldDue(EconomyReading? economy, bool mainScreen, out string reason)
    {
        reason = _fieldReader is null ? "读盘器未就绪" : !mainScreen ? "未确认休整主画面"
            : economy?.IsRest != true ? "未确认休整期" : "未读到回合";
        if (_fieldReader is null || !mainScreen || economy is not { IsRest: true, Round: { } round }) return false;
        if (_control?.Current?.State is "running" or "waitingConfirm") { reason = "操作进行中"; return false; }
        lock (_fieldGate)
        {
            if (_phase != "rest") { reason = "非休整阶段"; return false; }
            if (_autoFieldPublishedRound == round) { reason = "本轮已读盘"; return false; }
            if (_autoFieldCandidateRound != round)
            {
                _autoFieldCandidateRound = round;
                _autoFieldCandidateFrames = 0;
                _autoFieldAttempts = 0;
                _autoFieldLastAttempt = default;
            }
            if (++_autoFieldCandidateFrames < 2) { reason = "等待第二帧"; return false; }
            // 识别不全时继续等画面变清晰；多次失败后降频，避免本轮永久依赖手动补读。
            reason = _autoFieldAttempts >= 6 ? "低频等待重新识别" : "等待重试间隔";
            return DateTimeOffset.UtcNow - _autoFieldLastAttempt >= TimeSpan.FromSeconds(_autoFieldAttempts >= 6 ? 10 : 5);
        }
    }

    private void ObserveFieldPhase(EconomyReading? reading)
    {
        if (reading is null) return;
        lock (_collectionGate)
        {
            if (!reading.IsRest || reading.Round is { } round && _fieldRestRound is { } previous && round != previous)
                _confirmedFieldSource = null;
            _fieldRestRound = reading.IsRest ? reading.Round ?? _fieldRestRound : null;
        }
    }
    private SpriteMatcher? _fieldSprites;
    private SpriteModelMatcher? _fieldSpriteModel;
    public event Action<FieldState?, FieldOverlayGeometry?>? FieldOverlayChanged;
    private FieldOverlayGeometry? _fieldOverlayGeometry;

    internal void HideFieldOverlay()
    {
        _fieldOverlayGeometry = null;
        FieldOverlayChanged?.Invoke(Field, null);
    }

    public Func<System.Drawing.RectangleF?> FieldCursorRegion { get; set; } = () => null;

    public FieldState? Field { get { lock (_fieldGate) return _fieldTracker.State; } }

    private static readonly TimeSpan FirstFieldWait = TimeSpan.FromSeconds(4);
    private const string FieldTimeout = "等待场上识别超时，尚未取得本回合的棋盘结果";
    private TaskCompletionSource<FieldState?>? _nextField;
    private int _fieldWaiters;

    private async Task<FieldState?> WaitForFieldAsync(int? round, TimeSpan timeout, CancellationToken token)
    {
        TaskCompletionSource<FieldState?> next;
        lock (_fieldGate)
        {
            if (Field is { } field && (round == null || field.Round == round)) return field;
            next = _nextField ??= new(TaskCreationOptions.RunContinuationsAsynchronously);
            _fieldWaiters++;
        }
        try
        {
            var field = await next.Task.WaitAsync(timeout, token);
            return round == null || field?.Round == round ? field : null;
        }
        catch (TimeoutException) { return null; }
        finally
        {
            lock (_fieldGate)
                if (--_fieldWaiters == 0) _nextField = null;
        }
    }

    public void InitializeField(string directory, IOcrEngine ocr)
    {
        _fieldReader?.Dispose();
        _fieldReader = new(directory, ocr, _operators.Select(o => o.Name));
        _fieldTracker.ConfigureSummons(SummonCatalog.Load(directory));
        using var maps = System.Text.Json.JsonDocument.Parse(File.ReadAllText(Path.Combine(directory, "garrison_maps.json")));
        _fieldTracker.ConfigureMaps(ASPAssistant.Core.Placement.GarrisonBoardStore.Parse(maps.RootElement));
        _fieldSprites?.Dispose();
        _fieldSpriteModel?.Dispose();
        _fieldSpriteModel = new(Path.Combine(directory, "sprite-model.onnx"), Path.Combine(directory, "sprite-model-classes.json"));
        _fieldSprites = new(Path.Combine(directory, "sprite-templates.bin.gz"));
        _fieldTracker.ConfigureIdentity(_operators, (patch, tier, names) =>
        {
            var skins = FieldAppearances();
            return _fieldSprites.MatchCellWidth(patch, tier, names, skins);
        }, _fieldSpriteModel, (patch, foreground) =>
        {
            var skins = FieldAppearances();
            return _fieldSprites.WithOcclusion(patch, foreground, skins);
        }, (patch, tier, names) => _fieldSprites.CropModelInput(patch, tier, names,
            FieldAppearances()));
        InitializeFieldPrototypes(directory);
        _shopReader!.ReadUntracked = true;
    }

    public Task ObserveFieldAsync(byte[] frame, DateTimeOffset at, EconomyReading? economy,
        bool mainScreen, bool shopVisible, IReadOnlyList<ShopItem> shop) =>
        ObserveFieldAsync(frame, at, economy, mainScreen, shopVisible, shop, true);

    internal async Task ObserveFieldAsync(byte[] frame, DateTimeOffset at, EconomyReading? economy,
        bool mainScreen, bool shopVisible, IReadOnlyList<ShopItem> shop, bool adviceSurface)
    {
        if (economy is { IsFinalRound: true, Round: null } && Match.Mode is { } mode)
            economy = economy with { Round = _boardRouteStore.LastRound(Match.Solo, mode.Id) };
        bool advice = AdviceMode && adviceSurface && mainScreen && shopVisible && economy is { IsRest: true };
        shopVisible |= _shopReader?.EmptySlots.Length == 6;
        bool shopFacts = !AdviceMode && adviceSurface && mainScreen
            && shopVisible && economy is { IsRest: true };
        await ObserveBoardTurn(frame, at, economy, mainScreen, shopVisible, shop);
        if (shopFacts) _ = UpdateShopAdviceAsync();
        // 命令等待首份结果时消费下一张正常扫描的休整帧；自动认人设置可以保持关闭。
        bool requested;
        lock (_fieldGate) requested = _fieldReader != null && _nextField != null && economy is { IsRest: true } && mainScreen;
        string fieldWaitReason = "非建议画面";
        bool autoPublish = adviceSurface && AutoFieldDue(economy, mainScreen, out fieldWaitReason);
        var surface = !adviceSurface ? "非建议画面" : !mainScreen ? "未确认休整主画面"
            : economy == null ? "未读到资金与回合" : !economy.IsRest ? "非休整期" : null;
        _adviceDiagnostics.Record("商店画面", economy?.Round, surface ?? (shopVisible ? "货架可见" : "未读到货架"));
        _adviceDiagnostics.Record("摆位读盘", economy?.Round, requested ? "手动请求等到休整帧"
            : autoPublish ? "触发本轮自动读盘" : surface ?? fieldWaitReason);
        if (!advice && !shopFacts) LeaveAdviceShop();
        if (!Settings.FieldAuto && !Settings.Collect && !requested && !advice && !autoPublish) return;
        if (!await _fieldScanGate.WaitAsync(0)) return;
        if (autoPublish) lock (_fieldGate)
        {
            _autoFieldLastAttempt = DateTimeOffset.UtcNow;
            _autoFieldAttempts++;
        }
        try
        {
            await ReadFieldCoreAsync(frame, at, economy, mainScreen, shopVisible, shop, false, requested, autoPublish);
            if (autoPublish && Field?.Round == economy?.Round && FieldIdentitiesKnown(Field))
                lock (_fieldGate) _autoFieldPublishedRound = economy!.Round;
            if (advice || shopFacts) _ = UpdateShopAdviceAsync();
        }
        finally
        {
            if (autoPublish)
                lock (_fieldGate)
                    if (_autoFieldPublishedRound != economy?.Round) _autoFieldCandidateFrames = 0;
            _fieldScanGate.Release();
        }
    }

    public async Task<FieldState> RecognizeFieldFrameAsync(byte[] frame, DateTimeOffset at, EconomyReading? economy,
        bool mainScreen, bool shopVisible, IReadOnlyList<ShopItem> shop)
    {
        if (economy is not { IsRest: true } || !mainScreen)
            throw new RecognitionException("现在不在休整期的棋盘画面，先关掉干员详情等面板、回到棋盘再点");
        using (FieldRecognitionTiming.Measure("fieldWait")) await _fieldScanGate.WaitAsync();
        try
        {
            await ReadFieldCoreAsync(frame, at, economy, mainScreen, shopVisible, shop, true);
            return Field!;
        }
        finally { _fieldScanGate.Release(); }
    }

    private async Task ReadFieldCoreAsync(byte[] frame, DateTimeOffset at, EconomyReading? economy,
        bool mainScreen, bool shopVisible, IReadOnlyList<ShopItem> shop, bool force, bool requested = false, bool autoPublish = false)
    {
        var collectionClock = Settings.Collect ? System.Diagnostics.Stopwatch.StartNew() : null;
        var capturedEconomy = economy;
        ObserveFieldPhase(economy);
        if (economy is { IsRest: true, Round: null })
            economy = economy with { Round = _fieldRestRound };
        int generation;
        lock (_fieldGate) generation = _fieldGeneration;
        if (_fieldReaderGeneration != generation) { _fieldReader!.Reset(); _fieldReaderGeneration = generation; }
        _fieldReader!.Theme = Theme(Settings.GameTheme);
        var fieldMap = Field?.MapId;
        lock (_boardGate) _fieldReader.KnownMap = fieldMap ?? _boardMap;
        _fieldReader.HasPithStrategy = Match.StrategyId is { } strategyId ? strategyId == "band_pith" : null;
        _fieldReader.BossRound = economy?.IsFinalRound == true || economy?.Round is { } round
            && _boardRouteStore?.IsBossRound(round, Match.Solo, Match.Mode?.Id) == true;
        var cursor = FieldCursorRegion();
        var observation = await _fieldReader!.ReadAsync(frame, at, economy, mainScreen, shopVisible, shop, cursor, readShop: !force);
        var match = Match;
        string? strategy = Catalog.GetProperty("strategies").EnumerateArray()
            .FirstOrDefault(s => s.GetProperty("id").GetString() == match.StrategyId) is var selected
            && selected.ValueKind == System.Text.Json.JsonValueKind.Object ? selected.GetProperty("name").GetString() : null;
        var custom = match.CustomPicks?.Values.SelectMany(v => v).ToArray() ?? [];
        // 169：问号和推荐框的锚点用这一帧读到的角标和投影，随定人结果一起推给覆盖层
        var geometry = _fieldReader.OverlayGeometry;
        var rest = !force && Settings.Collect && observation is { IsRest: true, MainScreen: true }
            ? await ReadCollectionRest(frame, capturedEconomy, shopVisible, shop, match) : null;
        _fieldIdentityWork = Task.Run(() =>
        {
            FieldState? changed = null;
            lock (_fieldGate)
            {
                if (generation != _fieldGeneration || at < _actionsAppliedAt) return;
                if (observation.MainScreen && observation.IsRest && (force || requested || Settings.FieldAuto || autoPublish)) _inferredState = null;
                _fieldTracker.ConfigureCandidatePool(match.BannedOperators, match.CustomPicks is null ? null : custom);
                _fieldTracker.SeedRoster(strategy, custom, observation.Round, at);
                var before = Settings.Collect ? _fieldTracker.State : null;
                _comparingObservation = observation;
                _collectionComparisons = Settings.Collect ? [] : null;
                using (FieldRecognitionTiming.Measure("tracker"))
                    if (_fieldTracker.Observe(observation, Settings.FieldAuto || AdviceMode || force || requested || autoPublish,
                        force || requested || autoPublish)) changed = _fieldTracker.State;
                if (observation.MainScreen && observation.IsRest && _fieldTracker.State is { } current && current.Round == observation.Round)
                {
                    _nextField?.TrySetResult(current);
                    _nextField = null;
                }
                if (Settings.Collect) CollectObservation(frame, observation, before, _fieldTracker.State,
                    _collectionComparisons?.ToArray() ?? [], force, collectionClock?.Elapsed.TotalMilliseconds ?? 0, rest);
                _collectionComparisons = null; _comparingObservation = null;
                if (Settings.FieldAuto || force || autoPublish) _fieldOverlayGeometry = geometry;
            }
            if (fieldMap != Field?.MapId) ScheduleStrategyAdvice(mapOnly: true);
            using var publishTiming = FieldRecognitionTiming.Measure("publish");
            if (Settings.FieldAuto || force || autoPublish) FieldOverlayChanged?.Invoke(Field, geometry);
            if (changed is not null && (Settings.FieldAuto || force || autoPublish))
            {
                RecomputeTracking();
                _publishingManualField = force;
                try { Changed?.Invoke("field", changed); }
                finally { _publishingManualField = false; }
            }
            if (force || autoPublish) SchedulePlacementCore(force: true);
        });
        await _fieldIdentityWork;
    }

    public FieldState SetFieldOperator(FieldCell cell, string? name)
    {
        if (!(cell.Zone == "bench" && cell.Col is >= 1 and <= 10 && cell.Row == 0
            || cell.Zone == "board" && cell.Col is >= 0 and <= 6 && cell.Row is >= 0 and <= 4))
            throw new ArgumentException("格坐标无效。");
        if (name is not null && !_operators.Any(o => o.Name == name)) throw new ArgumentException("干员名无效。");
        FieldState state; bool changed;
        lock (_fieldGate)
        {
            var before = _fieldTracker.State?.Units.FirstOrDefault(u => u.Cell == cell)?.Operator;
            changed = _fieldTracker.SetOperator(cell, name, DateTimeOffset.UtcNow);
            CollectAnswer("answer", cell, before, name, _fieldTracker.State);
            state = _fieldTracker.State!;
        }
        if (changed)
        {
            RecomputeTracking();
            FieldOverlayChanged?.Invoke(state, _fieldOverlayGeometry);
            _publishingManualField = true;
            try { Changed?.Invoke("field", state); }
            finally { _publishingManualField = false; }
            SchedulePlacementCore(force: true);
        }
        return state;
    }

    private void ResetField()
    {
        InvalidateCollectionFrame();
        _fieldRestRound = null;
        _autoFieldCandidateRound = _autoFieldPublishedRound = null;
        _autoFieldCandidateFrames = 0;
        _autoFieldAttempts = 0;
        _autoFieldLastAttempt = default;
        ResetPlacement();
        bool hadState;
        lock (_fieldGate)
        {
            _fieldGeneration++;
            _nextField?.TrySetResult(null);
            _nextField = null;
            _inferredState = null;
            _actionsAppliedAt = default;
            _matchRest = null;
            _coveredHud = null;
            _matchHp = null;
            ResetShopHistory();
            _lastRound = null;
            _battleRound = null;
            _turnShop.Reset();
            _decision = null;
            _turnId = null;
            SetPhase("unknown");
            hadState = _fieldTracker.State is not null;
            _fieldTracker.Reset();
        }
        HideFieldOverlay();
        RecomputeTracking();
        // 接口事件不允许 null，用空状态通知清除；field() 仍返回未识别的 null。
        if (hadState) Changed?.Invoke("field", new FieldState(null, null, DateTimeOffset.UtcNow.ToString("O"), [], []));
    }
}
