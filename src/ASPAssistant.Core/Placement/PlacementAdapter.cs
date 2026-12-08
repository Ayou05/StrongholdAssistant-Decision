// 转职判定改编自 CarlosDJY d3dc2f9 的 LineupEquipmentService（Apache-2.0）；改为读取本局各副本装备。
using System.Text.Json;
using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;

namespace ASPAssistant.Core.Placement;

// 计算边界快照与宿主识别模型分开，允许尚未合入的可选协议字段缺省。
public sealed record PlacementUnit(string Zone, int Col, int Row, string? Operator,
    string? Status = null, bool? Elite = null, FieldEquipment[]? Equipment = null)
{
    public FieldCell Cell => new(Zone, Col, Row);
}
public sealed record PlacementField(string? MapId, string UpdatedAt, PlacementUnit[] Units)
{
    public FieldSummon[]? Summons { get; init; }
}
public sealed record PlacementLayers(string Id, int? Layers);
public sealed record PlacementInput(PlacementField Field, int? Round, string? Mode, bool Solo,
    string? BossId, string[] EnemyTypes, string[]? RoundEnemyNames, PlacementLayers[]? CovenantBar,
    string? StrategyId, Roster? Roster, IReadOnlyDictionary<string, string?> Skills, string Goal)
{
    public IReadOnlyDictionary<string, string?> Modules { get; init; } = new Dictionary<string, string?>();
}
public sealed record PlacementMove(string Operator, FieldCell From, FieldCell To, string? Facing);
public sealed record PlacementStream(string Label, double Chance, double Enemies, double Leaked);
public sealed record PlacementLayer(string Covenant, double Layers);
public sealed record PlacementOutcome(double Enemies, double Leaked, PlacementStream[] Streams, PlacementLayer[] Layers);
public sealed record PlacementStep(PlacementMove Move, string MapId, int Round, string Mode, string? BossId,
    bool Solo, double BeforeLeaks, double AfterLeaks, string BasedOn, string[] EnemyTypes, string[] RoundEnemyNames);
public sealed record PlacementResult(string BasedOn, string ComputedAt, string Goal, PlacementMove[] Moves,
    int Guessed, FieldCell[] Skipped, PlacementOutcome? Recommended, PlacementOutcome? Current, string[] Assumptions)
{
    public PlacementStep? Step { get; init; }
    public string? StepReason { get; init; }
}

public sealed class PlacementAdapter
{
    public static PlacementOptions ProductBudget => new()
    {
        Iterations = 5000, Restarts = 1, SimulationIterations = 1000, MaxStreams = 6, Simulate = true
    };
    private readonly Dictionary<string, Operator> _operators;
    private readonly Dictionary<string, string> _ids;
    private readonly Dictionary<string, string> _transforms;
    private readonly CombatEffectStore _effects;
    private readonly GarrisonBoardData _board;
    private readonly EnemyRouteStore _routes;
    private readonly GarrisonSpawnStore _spawns;
    private readonly PlacementPlanner _planner;
    private SummonDefinition[] _summons = [];
    private HashSet<string> _prototypePicks = [];

    public string[] PossibleEnemies(int round, string mode, string[] types, string[] bosses, string? selectedBoss)
        => _spawns.PossibleEnemies(round, mode, types, bosses, selectedBoss);

    public string[]? GetCells(string mapId) => _board.Find(mapId)?.CellRows;

    public IReadOnlyList<RoundStream> RoundStreams(int round, string? mode, bool solo, string[] enemyTypes, string? bossId)
        => solo ? SoloRoundStreams(_spawns, round, enemyTypes, bossId) : _spawns.Streams(round, mode, enemyTypes, bossId);

    public static IReadOnlyList<RoundStream> SoloRoundStreams(GarrisonSpawnStore spawns, int round, string[] enemyTypes, string? bossId)
        => spawns.Streams(round, "mode_multi_funny", enemyTypes, bossId);

    public CombatEffect? SelectEquipmentEffect(FieldEquipment item)
    {
        if (!_effects.Equipment.TryGetValue(item.Name, out var versions)) return null;
        return item.Elite == true && versions.Elite.Status == "simulated" ? versions.Elite : versions.Normal;
    }

    private PlacementAdapter(Dictionary<string, Operator> operators, Dictionary<string, string> ids,
        Dictionary<string, string> transforms, CombatEffectStore effects,
        GarrisonBoardData board, EnemyRouteStore routes, GarrisonSpawnStore spawns, PlacementPlanner planner)
        => (_operators, _ids, _transforms, _effects, _board, _routes, _spawns, _planner)
            = (operators, ids, transforms, effects, board, routes, spawns, planner);

    public static async Task<PlacementAdapter> LoadAsync(string directory)
    {
        var store = new JsonDataStore(directory);
        var operators = (await store.LoadOperatorsAsync()).ToDictionary(o => o.Name);
        var (covenants, transforms) = await store.LoadCovenantsAsync();
        var ids = JsonSerializer.Deserialize<Dictionary<string, string>>(
            await File.ReadAllTextAsync(Path.Combine(directory, "covenant_ids.json")))!;
        using var codex = JsonDocument.Parse(await File.ReadAllTextAsync(Path.Combine(directory, "codex_extra.json")));
        var entries = codex.RootElement.GetProperty("operators");
        // 自选原型按角色 ID 匹配，避免把同名的自选 Pith 当成补位原型。
        var prototypePicks = new PrototypeCatalog(directory).Prototypes
            .Where(p => entries.TryGetProperty(p.Name, out var op) && op.GetProperty("charId").GetString() == p.CharId)
            .Select(p => p.Name).ToHashSet();
        return new(operators, ids, transforms, await CombatEffectStore.LoadAsync(directory), (await GarrisonBoardStore.LoadAsync(directory))!,
            EnemyRouteStore.Load(directory), GarrisonSpawnStore.Load(directory)!, new(operators, covenants))
            { _summons = SummonCatalog.Load(directory), _prototypePicks = prototypePicks };
    }

    public PlacementResult? Compute(PlacementInput input, CancellationToken cancel = default)
    {
        var field = input.Field;
        int count = field.Units.Count(u => u.Zone == "board");
        if (field.MapId is null || _board.Find(field.MapId) is not { } map || input.Round is not > 0 || count == 0) return null;
        var pool = new List<PlacementCandidate>();
        var origins = new Dictionary<string, PlacementUnit>();
        var potentials = new Dictionary<string, int>();
        var skipped = new List<FieldCell>();
        var assumptions = new List<string>();
        int guessed = 0, missingPotential = 0, defaultSkill = 0;
        var ignoredEquipment = new List<string>();
        bool missingElite = false, missingEquipment = false, missingEquipmentQuality = false;
        // 同一盘的枚举顺序不参与副本编号、候选顺序和固定种子搜索。
        foreach (var unit in field.Units.OrderBy(u => u.Zone, StringComparer.Ordinal).ThenBy(u => u.Row).ThenBy(u => u.Col))
        {
            if (unit.Status == "unknown" || unit.Operator is not { } name || !_planner.CanPlace(name))
            {
                skipped.Add(unit.Cell);
                continue;
            }
            var equipment = unit.Equipment?.OrderBy(e => e.Name, StringComparer.Ordinal).ThenBy(e => e.Elite).ToArray() ?? [];
            // TODO(design): 现有模拟器没有元素损伤累计、爆发和对应选敌，按既有假设列表说明。
            if (name == PithIdentity.Gift && !assumptions.Any(a => a.StartsWith(PithIdentity.Gift, StringComparison.Ordinal)))
                assumptions.Add("Pith（优等生）的神经、灼燃、凋亡损伤及优先攻击未爆发目标没算");
            var equipmentNames = equipment.Select(e => e.Name).ToArray();
            var transforms = equipmentNames.Contains("变形同构体")
                ? equipmentNames.Where(_transforms.ContainsKey).Select(e => _transforms[e]).Distinct().ToArray() : [];
            var roster = input.Roster?.Operators.FirstOrDefault(o => o.Name == name);
            var profile = _operators[name].Profile!;
            string? skill = roster?.Skill ?? input.Skills.GetValueOrDefault(name);
            string? module = roster?.Module ?? input.Modules.GetValueOrDefault(name);
            if (skill is null) defaultSkill++;
            else if (!profile.Skills.ContainsKey(skill))
            {
                assumptions.Add($"{name}所选技能没有计算资料，按默认算");
                skill = null;
            }
            if (module is not null && !profile.Modules.ContainsKey(module))
            {
                assumptions.Add($"{name}所选模组没有计算资料，按默认算");
                module = null;
            }
            var effects = new List<CombatEffect>();
            if (name == PithIdentity.Gift)
            {
                var variant = unit.Elite == true ? _operators[name].Elite : _operators[name].Normal;
                var trait = string.Join(" ", variant.Traits.Select(t => t.TraitDescription));
                var bonus = System.Text.RegularExpressions.Regex.Match(trait, @"攻击力和生命上限\+(\d+)%");
                double amount = double.Parse(bonus.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture) / 100;
                effects.Add(new() { Status = "simulated", Atk = amount, Hp = amount });
            }
            foreach (var item in equipment)
            {
                var effect = SelectEquipmentEffect(item);
                if (effect is null || effect.Status == "unsupported")
                    ignoredEquipment.Add(item.Name);
                else if (effect.Status == "simulated")
                {
                    effects.Add(effect);
                    missingEquipmentQuality |= item.Elite is null;
                }
            }
            var candidate = new PlacementCandidate(name, unit.Elite ?? false, pool.Count(c => c.Name == name))
            {
                Transforms = transforms, Profile = profile.Select(skill, module), Equipment = effects,
                Cultivation = roster?.Prototype is null && !_prototypePicks.Contains(name) ? 3 : 0,
            };
            pool.Add(candidate);
            origins[candidate.Key] = unit;
            if (unit.Status == "pending") guessed++;
            missingElite |= unit.Elite is null;
            missingEquipment |= unit.Equipment is null;
            potentials[candidate.Key] = (roster?.Potential ?? 1) - 1;
            if (roster?.Potential is null) missingPotential++;
        }
        if (pool.Count == 0) return null;
        assumptions.Add("按你的干员都练满估算（助手读不到精英化和等级）");
        if (missingElite) assumptions.Add("精锐按没有算");
        if (missingPotential > 0) assumptions.Add($"{missingPotential} 人潜能按 1 算（没读过我的干员）");
        if (defaultSkill > 0) assumptions.Add($"{defaultSkill} 人的技能按默认算");
        if (missingEquipment) assumptions.Add("没读到的装备按没有算");
        if (missingEquipmentQuality) assumptions.Add("装备品质没读到，按普通算");
        if (ignoredEquipment.Count > 0) assumptions.Add($"{ignoredEquipment.Count} 件装备的效果没算：{string.Join("、", ignoredEquipment.Distinct())}");
        var strategy = input.StrategyId is { } sid ? _effects.Strategies.GetValueOrDefault(sid) : null;
        if (input.StrategyId is not null && strategy?.Name != "量体裁衣" && (strategy is null || strategy.Status == "unsupported"))
            assumptions.Add($"本局策略「{strategy?.Name ?? input.StrategyId}」的效果没算");
        int Available(string covenant) => pool.Where(c => _operators[c.Name].CoreCovenants.Contains(covenant)
                || _operators[c.Name].AdditionalCovenants.Contains(covenant) || c.Transforms.Contains(covenant))
            .Select(c => c.Name).Distinct().Count();
        if (Available("叙拉古") >= 6)
            assumptions.Add(strategy?.Name == "量体裁衣"
                ? "叙拉古六人异常按新概率和伤害近似算；恐惧、诱导等控制未完整模拟"
                : "叙拉古六人普通攻击的概率真实伤害已近似计算；隐匿和恐惧等效果未完整模拟");
        if (Available("炎") >= 6) assumptions.Add("炎六人元素损伤及恢复速度尚未模拟");
        if (Available("萨尔贡") >= 6) assumptions.Add("萨尔贡六人流沙地面伤害尚未模拟");
        if (Available("谢拉格") >= 6 && strategy?.Name != "不融信念")
            assumptions.Add("谢拉格六人寒风与寒冷尚未模拟");
        if (input.Solo) assumptions.Add("单人模式的敌人加成没有数据，按联机标准算");
        var layers = new Dictionary<string, int>();
        if (input.CovenantBar is not { Length: > 0 }) assumptions.Add("盟约层数按 0 算");
        else
        {
            int unrecognized = 0;
            foreach (var item in input.CovenantBar.Where(c => c.Layers is not null))
            {
                if (_ids.FirstOrDefault(p => p.Value == item.Id).Key is { } name) layers[name] = item.Layers!.Value;
                else unrecognized++;
            }
            int missing = input.CovenantBar.Count(c => c.Layers is null);
            if (missing > 0) assumptions.Add($"{missing} 个盟约层数没读到，按 0 算");
            if (unrecognized > 0) assumptions.Add($"{unrecognized} 个盟约图标未对上当前图鉴，层数没算");
        }
        var streams = RoundStreams(input.Round.Value, input.Mode, input.Solo, input.EnemyTypes, input.BossId);
        bool enemyMismatch = false;
        if (input.RoundEnemyNames is { Length: > 0 } names)
        {
            var available = streams.SelectMany(s => s.Spawns).Select(e => e.Profile.Name).ToHashSet();
            var ignored = names.Where(n => !available.Contains(n)).Distinct().ToArray();
            enemyMismatch = ignored.Length > 0;
            if (ignored.Length > 0) assumptions.Add($"{string.Join("、", ignored)} 不在本回合怪组里，没算进模拟");
            var included = names.Where(available.Contains).ToArray();
            if (included.Length > 0)
            {
                var matching = streams.Where(s => included.All(n => s.Spawns.Any(e => e.Profile.Name == n))).ToArray();
                if (matching.Length > 0) streams = matching;
                else { enemyMismatch = true; assumptions.Add("本回合敌人名单没匹配到怪组，按本局敌人类型算"); }
            }
        }
        // 未识别模式时只使用各难度共用路线；分叉后可以参考摆位，不报告漏怪数字。
        var routeMode = _routes.RouteMode(input.Solo, input.Round.Value, input.Mode);
        bool routeAmbiguous = input.Mode is null && routeMode is null;
        var routes = routeMode is null ? null : _routes.Find(map.Id, input.Round.Value, routeMode, input.BossId);
        if (routeAmbiguous) assumptions.Add("模式尚未识别，本回合路线按难度分叉；摆位仅供参考，漏怪数暂不估算");
        else if (routes is null) assumptions.Add("本回合路线没查到，按地图基础路线算");
        var current = origins.Where(p => p.Value.Zone == "board").ToDictionary(p => p.Key,
            p => (Cell: new BoardCell(p.Value.Col, p.Value.Row), Facing: Facing.Right));
        assumptions.Add("现在的朝向按最好的算");
        // TODO(design): 候选总数不足原上场人数时，先算可用的人；确认是否应整次不推荐。
        if (pool.Count < count) assumptions.Add("有场上干员没认出或缺少计算资料，上场人数按可计算人数算");
        var options = ProductBudget with
        {
            FieldCount = count, Mode = input.Goal switch { "leak" => PlacementMode.Combat, "layers" => PlacementMode.Stacking, _ => PlacementMode.Balanced },
            Round = input.Round, TotalRounds = _routes.RoundCount(routeMode), Routes = routes,
            Streams = streams, CovenantLayers = layers, Potentials = potentials, Potential = 0, Start = current,
            Strategy = strategy,
            OccupiedCells = (field.Summons ?? []).Where(s => s.Zone == "board")
                .Select(s => new BoardCell(s.Col, s.Row)).ToHashSet(),
            FixedSummonNames = (field.Summons ?? []).Where(s => s.Zone == "board").Select(s => s.Name).ToHashSet(),
            FixedSummons = (field.Summons ?? []).Where(s => s.Zone == "board")
                .OrderBy(s => s.Row).ThenBy(s => s.Col)
                .Select(s => (Summon: s, Definition: _summons.FirstOrDefault(d => d.Name == s.Name)))
                .Where(p => p.Definition is not null).Select(p => {
                    var d = p.Definition!;
                    // TODO(design): 动态阻挡缺少实例状态字段；暂用基础值，狼影数量和流形复制对象需另定协议。
                    return new SimUnit($"summon:{p.Summon.Col},{p.Summon.Row}", new(p.Summon.Col, p.Summon.Row), [],
                        d.BaseBlock > 0, d.BaseBlock, false, 0, 1, false, d.Hp, d.Defense, false) { Res = d.Resistance, FixedSummonName = d.Name };
                }).ToArray(),
        };
        cancel.ThrowIfCancellationRequested();
        var recommended = _planner.Plan(map, pool, options, cancel);
        cancel.ThrowIfCancellationRequested();
        var now = _planner.Evaluate(map, pool, current, options with { StreamFactor = recommended.StreamFactor },
            optimiseFacing: true, cancel: cancel);
        cancel.ThrowIfCancellationRequested();
        var placed = recommended.Placed.ToDictionary(p => p.Key);
        var occupiedBench = field.Units.Where(u => u.Zone == "bench" && !origins.Any(p => p.Value == u && placed.ContainsKey(p.Key)))
            .Select(u => u.Col).ToHashSet();
        occupiedBench.UnionWith((field.Summons ?? []).Where(s => s.Zone == "bench").Select(s => s.Col));
        var moves = pool.Select(c =>
        {
            var from = origins[c.Key].Cell;
            if (placed.TryGetValue(c.Key, out var to))
                return new PlacementMove(c.Name, from, new("board", to.Cell.Col, to.Cell.Row), to.Facing.ToString().ToLowerInvariant());
            if (from.Zone == "bench") return new PlacementMove(c.Name, from, from, null);
            int col = Enumerable.Range(1, 10).First(c => !occupiedBench.Contains(c));
            occupiedBench.Add(col);
            return new PlacementMove(c.Name, from, new("bench", col, 0), null);
        }).ToArray();
        var baseline = routeAmbiguous ? null : Outcome(now);
        PlacementStep? step = null;
        string? reason = input.Mode == null ? "需要确认本局模式与本回合敌路。"
            : _routes.IsSolo(input.Mode) != input.Solo ? "模式与单人标记不一致，请重读对局信息。"
            : routes == null || !routes.Routes.Any(r => r.Count > 0 && r.Segments.Any(s => s.Count >= 2))
                ? "缺少这张地图在本模式、本回合的敌人路线。"
            : !_routes.MatchesSpawnRound(input.Mode, input.Round.Value) ? "本回合敌路与怪组表的关卡编号未对齐。"
            : enemyMismatch || streams.Count == 0 || baseline == null ? "本回合敌人和怪组无法核对。"
            : guessed != 0 || skipped.Count != 0 ? "先确认待定干员和无法计算的占用格。"
            : null;
        if (reason == null)
        {
            // Keep every other unit at the baseline cell AND facing. Whole-plan gains
            // cannot be attributed to the first drag in a multi-unit rearrangement.
            var original = now.Placed.ToDictionary(p => p.Key, p => (p.Cell, p.Facing));
            var occupied = field.Units.Select(u => u.Cell).Concat((field.Summons ?? [])
                .Select(s => new FieldCell(s.Zone, s.Col, s.Row))).ToHashSet();
            foreach (var target in recommended.Placed)
            {
                cancel.ThrowIfCancellationRequested();
                var unit = origins[target.Key];
                var dest = new FieldCell("board", target.Cell.Col, target.Cell.Row);
                if (unit.Zone != "board" || unit.Status is not ("sure" or "auto") || occupied.Contains(dest)) continue;
                var trial = new Dictionary<string, (BoardCell, Facing)>(original) { [target.Key] = (target.Cell, target.Facing) };
                var after = Outcome(_planner.Evaluate(map, pool, trial, options with { StreamFactor = recommended.StreamFactor }, cancel: cancel));
                if (after == null || after.Leaked >= baseline!.Leaked) continue;
                step = new(new(unit.Operator!, unit.Cell, dest, target.Facing.ToString().ToLowerInvariant()),
                    map.Id, input.Round.Value, input.Mode!, input.BossId, input.Solo, baseline.Leaked, after.Leaked, field.UpdatedAt, input.EnemyTypes, input.RoundEnemyNames ?? []);
                break;
            }
            if (step == null) reason = "当前方案没有能单独移到空格且预计减少漏怪的一步。";
        }
        return new(field.UpdatedAt, DateTimeOffset.UtcNow.ToString("O"), input.Goal, moves, guessed,
            skipped.ToArray(), routeAmbiguous ? null : Outcome(recommended), baseline, assumptions.ToArray())
            { Step = step, StepReason = reason };
    }

    private PlacementOutcome? Outcome(PlacementPlan plan)
    {
        if (plan.StreamResults.Count == 0) return null;
        double total = plan.StreamResults.Sum(s => s.Weight);
        var streams = plan.StreamResults.OrderByDescending(s => s.Weight)
            .Select(s => new PlacementStream(s.Label, s.Weight / total, s.Result.Spawned, s.Result.Leaked)).ToArray();
        return new(Math.Round(streams.Sum(s => s.Chance * s.Enemies), 1), Math.Round(streams.Sum(s => s.Chance * s.Leaked), 1),
            streams, plan.LayerGains.Where(p => p.Value != 0 && _ids.ContainsKey(p.Key))
                .Select(p => new PlacementLayer(_ids[p.Key], p.Value)).ToArray());
    }
}
