using System.Text.Json;

namespace StrongholdAssistant.BadgeNight;

/// <summary>Converts one MAA schema-v2 shop observation into the UI decision function input.</summary>
public static class ShopObservationBridge
{
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private static readonly HashSet<string> NoSecondLevel = new(StringComparer.Ordinal) { "独行", "调和", "协防干员" };
    private static readonly HashSet<string> PeopleSecondLevel = new(StringComparer.Ordinal) { "精准", "坚守", "助力", "不屈", "聚合", "奥术" };

    /// <summary>
    /// Accepts the callback's <c>details</c> object (not the outer callback envelope).
    /// Returns false with actionable missing items whenever a required fact or catalog entry is absent.
    /// </summary>
    public static bool TryBuild(JsonElement observation, string dataDirectory, out string inputJson, out string[] missing,
        JsonElement? openingRecognition = null, int? confirmedRoundRefreshes = null)
    {
        inputJson = "";
        var gaps = new List<string>();
        try
        {
            if (observation.ValueKind != JsonValueKind.Object || !Int(observation, "schemaVersion", out var schema) || schema != 2)
                gaps.Add("需要 schemaVersion=2 的 StrongholdShopObservation.details。");

            if (!Directory.Exists(dataDirectory)) gaps.Add("安装包 data 目录不可用。");
            var operatorsPath = Path.Combine(dataDirectory, "operators.json");
            var covenantsPath = Path.Combine(dataDirectory, "covenants.json");
            var idsPath = Path.Combine(dataDirectory, "covenant_ids.json");
            var extraPath = Path.Combine(dataDirectory, "codex_extra.json");
            var profilesPath = Path.Combine(dataDirectory, "operator_profiles.json");
            var strategiesPath = Path.Combine(dataDirectory, "strategies.json");
            foreach (var path in new[] { operatorsPath, covenantsPath, idsPath, extraPath, profilesPath, strategiesPath })
                if (!File.Exists(path)) gaps.Add($"缺少安装数据 {Path.GetFileName(path)}。");
            if (gaps.Count > 0) { missing = gaps.Distinct().ToArray(); return false; }

            using var opsDoc = JsonDocument.Parse(File.ReadAllText(operatorsPath));
            using var bondsDoc = JsonDocument.Parse(File.ReadAllText(covenantsPath));
            using var idsDoc = JsonDocument.Parse(File.ReadAllText(idsPath));
            using var extraDoc = JsonDocument.Parse(File.ReadAllText(extraPath));
            using var strategiesDoc = JsonDocument.Parse(File.ReadAllText(strategiesPath));
            using var profilesDoc = JsonDocument.Parse(File.ReadAllText(profilesPath));
            var opRows = opsDoc.RootElement.GetProperty("operators").EnumerateArray().ToArray();
            var extraOps = extraDoc.RootElement.GetProperty("operators");
            var profiles = profilesDoc.RootElement.GetProperty("operators");
            var ids = idsDoc.RootElement;
            var catalog = opRows.Select(row =>
            {
                var name = S(row, "name") ?? "";
                var extra = extraOps.TryGetProperty(name, out var ex) ? ex : default;
                var core = CovenantIds(row, "coreCovenants", ids, gaps);
                var additional = CovenantIds(row, "additionalCovenants", ids, gaps);
                var charId = extra.ValueKind == JsonValueKind.Object ? S(extra, "charId") : null;
                var profile = profiles.TryGetProperty(name, out var found) ? found : default;
                return new { name, tier = Int(row, "tier", out var tier) ? tier : 0,
                    core, extra = additional, charId, obtain = S(row, "obtain"),
                    position = S(profile, "position"), blockCount = Int(profile, "blockCount", out var block) ? block : (int?)null,
                    normal = Array.Empty<object>(), elite = Array.Empty<object>() };
            }).ToArray();
            var catalogNames = catalog.Select(x => x.name).ToHashSet(StringComparer.Ordinal);

            RequireInt(observation, "round", "本回合编号", gaps, out var round);
            RequireInt(observation, "money", "当前资金", gaps, out var money);
            RequireInt(observation, "level", "调度中心等级", gaps, out var level);
            if (round < 1 || money < 0) gaps.Add("需要有效的回合与非负资金读数。");
            var upgradeCost = Int(observation, "upgradeCost", out var up) ? up : (int?)null;
            var maxed = Bool(observation, "maxed", out var maxedValue) && maxedValue;
            if (level < 1 || level > 6) gaps.Add("需要有效的调度中心等级。");
            if (level < 6 && upgradeCost is null) gaps.Add("需要当前升级费用。");
            var complete = Bool(observation, "completeShelf", out var shelfComplete) && shelfComplete;
            if (!complete) gaps.Add("需要 completeShelf=true 的完整稳定货架。");
            var speedy = S(observation, "shopMode") == "speedy";
            if (!speedy) gaps.Add("当前不是已核验的极速模拟货架；规程和其他难度需单独验证。");
            var expectedCards = speedy ? level switch { 1 => 4, 3 or 4 or 5 => 5, 6 => 6, _ => 0 } : 0;
            if (expectedCards == 0 || maxed != (level == 6))
                gaps.Add("需要已核验模式和等级对应的完整货架；极速模拟二级仍待实图核对。");

            var cards = observation.TryGetProperty("observedCards", out var cardArray) && cardArray.ValueKind == JsonValueKind.Array
                ? cardArray.EnumerateArray().ToArray() : Array.Empty<JsonElement>();
            var confirmedOpeningVacancy = S(observation, "stage") == "opening" && round == 1 && level == 1 &&
                Bool(observation, "confirmedOpeningVacancy", out var vacant) && vacant &&
                S(observation, "cardSource") == "frameWithConfirmedVacancy" &&
                S(observation, "moneySource") == "postActionFrame";
            var confirmedAfterUpgradeVacancies = S(observation, "stage") == "afterUpgrade" &&
                level is >= 3 and <= 5 && Bool(observation, "confirmedAfterUpgradeVacancies", out var bought) && bought &&
                S(observation, "cardSource") == "frameWithConfirmedVacancy" &&
                S(observation, "moneySource") == "postActionFrame";
            var vacantCards = cards.Where(c => S(c, "status") == "empty").ToArray();
            var openingVacancyValid = confirmedOpeningVacancy && vacantCards.Length == 1 &&
                Int(vacantCards[0], "shopSlot", out var vacantSlot) && vacantSlot is >= 1 and <= 3 &&
                cards.Count(c => S(c, "status") == "namedOperator") == 2;
            var afterUpgradeVacanciesValid = confirmedAfterUpgradeVacancies && vacantCards.Length is >= 1 and <= 4 &&
                vacantCards.All(c => Int(c, "shopSlot", out var slot) && slot is >= 1 and <= 4) &&
                cards.Count(c => S(c, "status") == "namedOperator") == 4 - vacantCards.Length;
            if (vacantCards.Length > 0 && !openingVacancyValid && !afterUpgradeVacanciesValid)
                gaps.Add("买后空位需要同一回合的新货架和资金确认。");
            if (cards.Length != expectedCards || cards.Any(c => !Int(c, "shopSlot", out var slot) || slot < 0 || slot >= expectedCards) ||
                cards.Select(c => Int(c, "shopSlot", out var slot) ? slot : -1).Distinct().Count() != expectedCards ||
                cards.Count(c => S(c, "status") == "namedEquipment" && Int(c, "shopSlot", out var slot) && slot == 0) != 1)
                gaps.Add("需要装备第 1 格和其余干员各占一个已确认格位。");
            var offers = new List<object>();
            if (complete && cards.Any(c => S(c, "status") != "namedOperator" && S(c, "status") != "namedEquipment" &&
                !((openingVacancyValid || afterUpgradeVacanciesValid) && S(c, "status") == "empty")))
                gaps.Add("完整货架里仍有未分类商品或未读卡面。");
            foreach (var card in cards.Where(c => S(c, "status") == "namedOperator" || S(c, "operator") != null))
            {
                if (!Int(card, "shopSlot", out var slot) || S(card, "operator") is not { } name || !Int(card, "cost", out var cost))
                { gaps.Add("在售干员缺少 shopSlot、operator 或 cost。"); continue; }
                if (slot == 0 || cost < 0) { gaps.Add("在售干员格位或价格无效。"); continue; }
                if (!catalogNames.Contains(name)) { gaps.Add($"货架干员「{name}」身份不在已知图鉴中。"); continue; }
                if (catalog.First(x => x.name == name).charId is null) { gaps.Add($"货架干员「{name}」缺少 codex_extra.charId。"); continue; }
                offers.Add(new { shopSlot = slot, name, price = cost, affordable = cost <= money });
            }

            var board = observation.TryGetProperty("board", out var b) ? b : default;
            if (!Bool(board, "identitiesComplete", out var idsComplete) || !idsComplete)
                gaps.Add("需要 board.identitiesComplete=true 的完整场上与备战区身份。");
            if (board.ValueKind != JsonValueKind.Object ||
                !board.TryGetProperty("field", out var fieldRows) || fieldRows.ValueKind != JsonValueKind.Array ||
                !board.TryGetProperty("bench", out var benchRows) || benchRows.ValueKind != JsonValueKind.Array)
                gaps.Add("需要场上和备战区的当前名单。");
            var units = new List<object>();
            AddUnits(board, "field", "board", catalogNames, units, gaps);
            AddUnits(board, "bench", "bench", catalogNames, units, gaps);
            if (confirmedOpeningVacancy && units.Count == 0)
                gaps.Add("买后空位需要确认第一张干员已进入场上或备战区。");
            bool? benchFull = Bool(board, "benchFull", out var full) ? full : null;
            if (benchFull is null && board.ValueKind == JsonValueKind.Object && board.TryGetProperty("bench", out var benchSlots) && benchSlots.ValueKind == JsonValueKind.Array)
            {
                var slots = benchSlots.EnumerateArray().ToArray();
                // MAA serializes occupied tracked positions only; never infer spare room from a short list.
                // The project tracker uses ten occupied bench positions as full (HostApi/ShopPolicy).
                benchFull = slots.Length >= 10;
            }
            if (benchFull is null) gaps.Add("MAA 观测未提供备战区是否已满。");

            var operatorByName = catalog.ToDictionary(o => o.name, StringComparer.Ordinal);
            var purchaseRows = board.ValueKind == JsonValueKind.Object && board.TryGetProperty("purchases", out var ps) && ps.ValueKind == JsonValueKind.Array
                ? ps.EnumerateArray().ToArray() : Array.Empty<JsonElement>();
            if (confirmedOpeningVacancy && (units.Count != 1 || purchaseRows.Length != 1 ||
                S(purchaseRows[0], "operator") != JsonSerializer.SerializeToElement(units[0]).GetProperty("operator").GetString() ||
                !Int(purchaseRows[0], "total", out var total) || total != 1 ||
                !Int(purchaseRows[0], "unmerged", out var unmerged) || unmerged != 1))
                gaps.Add("买后空位需要与第一张的持有记录一致。");
            var thirds = new List<object>(); var seconds = new List<object>();
            var identifiedUnits = units.Select(u => JsonSerializer.SerializeToElement(u)).ToArray();
            var unknownRanks = identifiedUnits.Where(u => u.GetProperty("elite").ValueKind == JsonValueKind.Null)
                .Select(u => u.GetProperty("operator").GetString()!).ToHashSet(StringComparer.Ordinal);
            // PurchaseCount.unmerged tracks normal copies only. An existing elite
            // of the same name must not hide a valid second/third-copy route.
            var copiesByName = identifiedUnits.Where(u => u.GetProperty("elite").ValueKind == JsonValueKind.False)
                .Select(u => u.GetProperty("operator").GetString()!)
                .GroupBy(name => name).ToDictionary(g => g.Key, g => g.Count());
            foreach (var offer in offers)
            {
                var p = JsonSerializer.SerializeToElement(offer);
                var name = S(p, "name")!; var slot = p.GetProperty("shopSlot").GetInt32(); var price = p.GetProperty("price").GetInt32();
                var copies = copiesByName.GetValueOrDefault(name);
                var held = purchaseRows.FirstOrDefault(x => S(x, "operator") == name);
                var countConsistent = held.ValueKind != JsonValueKind.Object || !Int(held, "unmerged", out var tracked) || tracked == copies;
                if (!countConsistent)
                    gaps.Add($"「{name}」持有数与 MAA 购买记录不一致，本次不使用同名晋升线索。");
                var id = operatorByName[name].charId;
                if (id is null) continue;
                if (countConsistent && !unknownRanks.Contains(name) && copies == 2 && name != "星极")
                    thirds.Add(new { shopSlot = slot, targetId = id, name, price, normalCopies = 2 });
                else if (countConsistent && !unknownRanks.Contains(name) && copies == 1)
                    seconds.Add(new { shopSlot = slot, targetId = id, name, price, normalCopies = 1 });
            }

            var covenants = new List<object>();
            foreach (var bond in bondsDoc.RootElement.GetProperty("covenants").EnumerateArray())
            {
                var name = S(bond, "name") ?? "";
                if (!ids.TryGetProperty(name, out var bondId) || bondId.ValueKind != JsonValueKind.String)
                { gaps.Add($"盟约「{name}」缺少 covenant_ids 映射。"); continue; }
                var count = Int(bond, "activateCount", out var threshold) ? threshold : (S(bond, "bondType") == "SEASON" ? 3 : 2);
                var thresholds = new List<int> { count };
                if (!NoSecondLevel.Contains(name))
                {
                    if (S(bond, "bondType") == "SEASON") thresholds.Add(6);
                    else if (PeopleSecondLevel.Contains(name)) thresholds.Add(3);
                }
                covenants.Add(new { id = bondId.GetString(), name,
                    kind = S(bond, "bondType") == "SEASON" ? "core" : "extra", thresholds = thresholds.ToArray() });
            }
            // MAA does not read the opening covenant panel. Only a complete result from
            // the Host's existing BanScreenAnalyzer may replace the unknown-ban caveat.
            var blockedBonds = ReadOpeningBans(openingRecognition, bondsDoc.RootElement, ids, gaps);

            if (gaps.Any(x => x.Contains("缺少", StringComparison.Ordinal) || x.Contains("需要", StringComparison.Ordinal) ||
                x.Contains("不在已知图鉴", StringComparison.Ordinal) || x.Contains("身份", StringComparison.Ordinal) ||
                x.Contains("无效", StringComparison.Ordinal) || x.Contains("未分类", StringComparison.Ordinal)))
            { missing = gaps.Distinct().ToArray(); return false; }

            var refreshCost = Int(observation, "refreshCost", out var refresh) ? refresh : (int?)null;
            var rule = (string?)null;
            var strategyName = S(observation, "strategy");
            var strategy = strategiesDoc.RootElement.GetProperty("strategies").EnumerateArray()
                .FirstOrDefault(row => S(row, "name") == strategyName);
            var inactiveInSpeedy = strategy.ValueKind == JsonValueKind.Object &&
                strategy.TryGetProperty("inactiveModes", out var inactiveModes) &&
                inactiveModes.ValueKind == JsonValueKind.Array &&
                inactiveModes.EnumerateArray().Any(mode => mode.ValueKind == JsonValueKind.String &&
                    mode.GetString() == "mode_single_funny");
            // Only reviewed shop rules may execute a purchase or hold. Match the
            // shipped description so a future data refresh cannot silently reuse
            // an old strategy assumption.
            var neutralStrategy = strategyName == "坚不可摧" && strategy.ValueKind == JsonValueKind.Object &&
                S(strategy, "id") == "band_sarkazb" &&
                S(strategy, "description") == "被动效果：初始目标生命值为40点";
            var carryStrategy = strategyName == "利滚利" && strategy.ValueKind == JsonValueKind.Object &&
                S(strategy, "id") == "band_cannot" &&
                S(strategy, "description") == "被动效果：每回合剩余的资金可以继承，剩余至少5资金时，每回合额外获得1资金";
            var kjeragStrategy = strategyName == "雪域礼赠" && strategy.ValueKind == JsonValueKind.Object &&
                S(strategy, "id") == "band_kjerag" &&
                S(strategy, "description") == "被动效果：每回合首次购买的【谢拉格】干员消耗资金为1";
            // This known PRTS effect may be compared in logs, but reward delivery
            // and the fourth refresh still need game confirmation before handoff.
            var bondDiagnostic = strategyName == "团伙行动" && strategy.ValueKind == JsonValueKind.Object &&
                S(strategy, "id") == "band_bond" &&
                S(strategy, "description") == "被动效果：每回合内主动刷新4次调度中心后，获得1名【叙拉古】干员（等阶不高于当前调度中心），每回合至多触发1次";
            if (carryStrategy && !inactiveInSpeedy) rule = "carry";
            if (inactiveInSpeedy)
                gaps.Add($"策略「{strategyName}」不属于极速模拟，需核对当前模式与策略识别。");
            else if (!neutralStrategy && !carryStrategy && !kjeragStrategy)
                gaps.Add(strategyName is null ? "当前策略未识别，自动买牌等待策略确认。"
                    : $"策略「{strategyName}」尚未核验自动买牌，继续使用 MAA 原流程。");
            var input = new
            {
                economy = new { round, money, startMoney = (int?)null, level, upgradeCost,
                    readAt = DateTimeOffset.UtcNow.ToString("O"), next = (int?)null, extra = 0, incomes = Array.Empty<object>(), rule },
                facts = new { shelfComplete = true, visibleOffers = offers, money, round, rosterFresh = true,
                    benchFull, refreshCost, freeRefresh = refreshCost == 0, confirmedRoundRefreshes,
                    thirdCopies = thirds, secondCopies = seconds,
                    confirmedOpeningSecond = openingVacancyValid,
                    targetLineupId = (string?)null },
                field = new { round, units }, operators = catalog, covenants, blockedBonds,
                strategyId = !inactiveInSpeedy && (neutralStrategy || carryStrategy || kjeragStrategy || bondDiagnostic)
                    ? S(strategy, "id") : null
            };
            inputJson = JsonSerializer.Serialize(input, JsonOptions);
            missing = gaps.Distinct().ToArray();
            return true;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException or ArgumentException or KeyNotFoundException)
        {
            gaps.Add($"观测或安装数据格式不可用：{ex.Message}");
            missing = gaps.Distinct().ToArray();
            inputJson = "";
            return false;
        }
    }

    private static string[] ReadOpeningBans(JsonElement? opening, JsonElement catalog, JsonElement ids, List<string> gaps)
    {
        if (opening is not { ValueKind: JsonValueKind.Object } root ||
            (root.TryGetProperty("failure", out var failure) && failure.ValueKind is not (JsonValueKind.Null or JsonValueKind.Undefined)) ||
            !root.TryGetProperty("result", out var result) || result.ValueKind != JsonValueKind.Object ||
            !result.TryGetProperty("CoreCovenants", out var core) || core.ValueKind != JsonValueKind.Array ||
            !result.TryGetProperty("AdditionalCovenants", out var additional) || additional.ValueKind != JsonValueKind.Array)
        {
            gaps.Add("禁用盟约未知；同一局完整的开局识别结果尚未提供。");
            return [];
        }
        var rows = catalog.GetProperty("covenants").EnumerateArray().ToArray();
        var expectedCore = rows.Where(x => S(x, "bondType") == "SEASON").Select(x => S(x, "name")!).ToHashSet(StringComparer.Ordinal);
        var expectedAdditional = rows.Where(x => S(x, "bondType") != "SEASON").Select(x => S(x, "name")!).ToHashSet(StringComparer.Ordinal);
        var standardCore = new HashSet<string>(["炎", "萨尔贡", "维多利亚", "谢拉格", "叙拉古", "乌萨斯", "伊比利亚", "莱塔尼亚"], StringComparer.Ordinal);
        var standardAdditional = new HashSet<string>(["精准", "坚守", "助力", "远见", "调和", "协防干员", "聚合", "奥术", "迅捷", "不屈"], StringComparer.Ordinal);
        var coreRows = core.EnumerateArray().ToArray();
        var additionalRows = additional.EnumerateArray().ToArray();
        static HashSet<string>? Names(JsonElement[] items)
        {
            var names = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in items)
            {
                if (!item.TryGetProperty("Name", out var name) || name.ValueKind != JsonValueKind.String ||
                    !item.TryGetProperty("IsBanned", out var banned) || banned.ValueKind is not (JsonValueKind.True or JsonValueKind.False) ||
                    !names.Add(name.GetString()!)) return null;
            }
            return names;
        }
        var coreNames = Names(coreRows);
        var additionalNames = Names(additionalRows);
        var fullPool = coreNames != null && additionalNames != null &&
            coreNames.SetEquals(expectedCore) && additionalNames.SetEquals(expectedAdditional);
        var standardPool = coreNames != null && additionalNames != null &&
            coreNames.SetEquals(standardCore) && additionalNames.SetEquals(standardAdditional);
        if (!fullPool && !standardPool)
        {
            gaps.Add("禁用盟约未知；开局识别的盟约名单不完整或与当前图鉴不符。");
            return [];
        }
        // A standard opening displays only 8 core and 10 additional bonds.
        // Catalog-only bonds are unavailable this run even though they are not
        // explicitly gray on screen. The decision engine accepts one blocked
        // set, so include both absent and gray bonds in it.
        var availableNames = coreRows.Concat(additionalRows)
            .Where(x => !x.GetProperty("IsBanned").GetBoolean())
            .Select(x => x.GetProperty("Name").GetString()!)
            .ToHashSet(StringComparer.Ordinal);
        return rows.Where(x => !availableNames.Contains(S(x, "name")!))
            .Select(x => ids.GetProperty(S(x, "name")!).GetString()!).ToArray();
    }

    private static string[] CovenantIds(JsonElement row, string key, JsonElement ids, List<string> missing)
    {
        if (!row.TryGetProperty(key, out var names) || names.ValueKind != JsonValueKind.Array) return Array.Empty<string>();
        var result = new List<string>();
        foreach (var item in names.EnumerateArray())
        {
            var name = item.GetString() ?? "";
            if (ids.TryGetProperty(name, out var id) && id.ValueKind == JsonValueKind.String) result.Add(id.GetString()!);
            else missing.Add($"干员盟约「{name}」缺少 covenant_ids 映射。");
        }
        return result.ToArray();
    }

    private static void AddUnits(JsonElement board, string key, string zone, HashSet<string> known, List<object> units, List<string> gaps)
    {
        if (board.ValueKind != JsonValueKind.Object || !board.TryGetProperty(key, out var list) || list.ValueKind != JsonValueKind.Array) return;
        foreach (var row in list.EnumerateArray())
        {
            var name = S(row, "operator");
            if (name is null) continue; // An unoccupied bench slot is represented by coordinates only.
            if (!known.Contains(name)) { gaps.Add($"{zone}区有未知干员身份。"); continue; }
            var elite = Bool(row, "elite", out var e) ? e : (bool?)null;
            units.Add(new Dictionary<string, object?> { ["operator"] = name, ["zone"] = zone, ["elite"] = elite });
        }
    }

    private static string? S(JsonElement e, string key) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
    private static bool Int(JsonElement e, string key, out int value) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out value) || SetZero(out value);
    private static bool Bool(JsonElement e, string key, out bool value) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(key, out var v) && (v.ValueKind == JsonValueKind.True || v.ValueKind == JsonValueKind.False) ? Set(v.GetBoolean(), out value) : MissingBool(out value);
    private static bool Set(int v, out int value) { value = v; return true; }
    private static bool SetZero(out int value) { value = 0; return false; }
    private static bool Set(bool v, out bool value) { value = v; return true; }
    private static bool MissingBool(out bool value) { value = false; return false; }
    private static void RequireInt(JsonElement e, string key, string label, List<string> gaps, out int value) { if (!Int(e, key, out value)) gaps.Add($"需要可确认的{label}。"); }
}
