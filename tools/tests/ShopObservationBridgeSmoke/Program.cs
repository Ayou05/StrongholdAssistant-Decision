using System.Text.Json;
using System.Text.Json.Nodes;
using StrongholdAssistant.BadgeNight;

if (args.Length != 1) { Console.Error.WriteLine("Usage: dotnet run --project tools/tests/ShopObservationBridgeSmoke -- <data-directory>"); return 2; }
using var data = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "operators.json")));
using var extra = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "codex_extra.json")));
var names = data.RootElement.GetProperty("operators").EnumerateArray()
    .Select(x => x.GetProperty("name").GetString()!).Where(n => extra.RootElement.GetProperty("operators").TryGetProperty(n, out var row) && row.TryGetProperty("charId", out _)).Take(5).ToArray();
var full = Build(names);
if (!ShopObservationBridge.TryBuild(full.RootElement, args[0], out var json, out var missing))
    throw new Exception("Complete sample rejected: " + string.Join(" | ", missing));
using (var input = JsonDocument.Parse(json))
{
    using var profiles = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "operator_profiles.json")));
    var firstProfile = profiles.RootElement.GetProperty("operators").GetProperty(names[0]);
    var firstCatalog = input.RootElement.GetProperty("operators").EnumerateArray()
        .First(op => op.GetProperty("name").GetString() == names[0]);
    if (firstCatalog.GetProperty("position").GetString() != firstProfile.GetProperty("position").GetString() ||
        firstCatalog.GetProperty("blockCount").GetInt32() != firstProfile.GetProperty("blockCount").GetInt32())
        throw new Exception("The bundled deployment role did not reach the opening decision input.");
    var result = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(json));
    if (!result.RootElement.TryGetProperty("choices", out var choices) || choices.GetArrayLength() == 0)
        throw new Exception("Complete sample produced no choices.");
    Console.WriteLine($"complete: offers={input.RootElement.GetProperty("facts").GetProperty("visibleOffers").GetArrayLength()}, choices={choices.GetArrayLength()}, missing={string.Join("; ", missing)}");
}

// This strategy uses only the visible shelf price; no first-purchase discount
// is assumed when the current card does not actually show one fund.
var kjeragName = data.RootElement.GetProperty("operators").EnumerateArray()
    .First(row => row.GetProperty("coreCovenants").EnumerateArray().Any(id => id.GetString() == "谢拉格")
        && extra.RootElement.GetProperty("operators").TryGetProperty(row.GetProperty("name").GetString()!, out var linked)
        && linked.TryGetProperty("charId", out _)).GetProperty("name").GetString()!;
using (var kjerag = Build(names))
{
    var node = JsonNode.Parse(kjerag.RootElement.GetRawText())!.AsObject();
    node["strategy"] = "雪域礼赠";
    node["observedCards"]![1]!["operator"] = kjeragName;
    node["observedCards"]![1]!["cost"] = 1;
    node["board"]!["field"] = JsonSerializer.SerializeToNode(new[] { new { @operator = names[0], elite = false } });
    using var observation = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observation.RootElement, args[0], out var bridged, out var gaps)
        || gaps.Any(gap => gap.Contains("尚未核验自动买牌")))
        throw new Exception("Reviewed Kjerag strategy was rejected: " + string.Join(" | ", gaps));
    using var input = JsonDocument.Parse(bridged);
    if (input.RootElement.GetProperty("strategyId").GetString() != "band_kjerag")
        throw new Exception("Kjerag strategy ID did not reach the decision input.");
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(bridged));
    if (!decision.RootElement.GetProperty("choices").EnumerateArray().Any(choice =>
        choice.GetProperty("kind").GetString() == "buy" &&
        choice.GetProperty("note").GetString()!.Contains("雪域礼赠：这张谢拉格干员当前标价 1", StringComparison.Ordinal)))
        throw new Exception("Embedded decision bundle lost the observed Kjerag discount.");
}
Console.WriteLine("Kjerag strategy: visible one-fund price reaches the embedded decision");

// The shipped catalog excludes Tailored Fit from speedy mode. An OCR mismatch
// must not quietly promote that strategy into a quick-mode purchase rule.
using (var inactive = Build(names))
{
    var node = JsonNode.Parse(inactive.RootElement.GetRawText())!.AsObject();
    node["strategy"] = "量体裁衣";
    using var observation = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observation.RootElement, args[0], out var bridged, out var gaps) ||
        !gaps.Any(gap => gap.Contains("不属于极速模拟", StringComparison.Ordinal)))
        throw new Exception("Inactive strategy was not flagged in speedy mode.");
    using var input = JsonDocument.Parse(bridged);
    if (input.RootElement.GetProperty("strategyId").ValueKind != JsonValueKind.Null)
        throw new Exception("Inactive strategy reached the quick-mode decision input.");
}
Console.WriteLine("mode boundary: inactive strategy is held for review");

// Refresh can enter the comparison only when the current button price was
// read from the same shop frame. A shelf with no affordable operator then
// selects the observed one-fund refresh rather than inventing a fixed cost.
using (var refresh = Build(names))
{
    var node = JsonNode.Parse(refresh.RootElement.GetRawText())!.AsObject();
    node["strategy"] = "坚不可摧";
    node["refreshCost"] = 1;
    node["money"] = 4;
    foreach (var card in node["observedCards"]!.AsArray().Skip(1)) card!["cost"] = 6;
    using var observed = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observed.RootElement, args[0], out var inputJson, out var gaps))
        throw new Exception("Observed refresh price rejected: " + string.Join(" | ", gaps));
    using var input = JsonDocument.Parse(inputJson);
    if (input.RootElement.GetProperty("facts").GetProperty("refreshCost").GetInt32() != 1)
        throw new Exception("Observed refresh price did not reach the decision input.");
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(inputJson));
    var first = decision.RootElement.GetProperty("choices")[0];
    if (first.GetProperty("kind").GetString() != "refresh" || first.GetProperty("cost").GetInt32() != 1)
        throw new Exception("Known price and unaffordable shelf did not choose refresh.");
    node.Remove("refreshCost");
    using var unread = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(unread.RootElement, args[0], out var unreadInput, out _))
        throw new Exception("Unread refresh price should remain a valid diagnostic observation.");
    using var unreadDecision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(unreadInput));
    if (unreadDecision.RootElement.GetProperty("choices").EnumerateArray().Any(choice =>
        choice.GetProperty("kind").GetString() == "refresh"))
        throw new Exception("Unread refresh price fabricated a refresh action.");
}
Console.WriteLine("refresh: observed price enters the ledger; unread price never fabricates a refresh");

using (var covenantData = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "covenants.json"))))
using (var idData = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "covenant_ids.json"))))
{
    var all = covenantData.RootElement.GetProperty("covenants").EnumerateArray().ToArray();
    var banned = all.First(x => x.GetProperty("bondType").GetString() == "SEASON").GetProperty("name").GetString()!;
    object Row(JsonElement x) => new { Name = x.GetProperty("name").GetString(), IsBanned = x.GetProperty("name").GetString() == banned };
    using var opening = JsonDocument.Parse(JsonSerializer.Serialize(new { result = new
    {
        CoreCovenants = all.Where(x => x.GetProperty("bondType").GetString() == "SEASON").Select(Row).ToArray(),
        AdditionalCovenants = all.Where(x => x.GetProperty("bondType").GetString() != "SEASON").Select(Row).ToArray()
    } }));
    if (!ShopObservationBridge.TryBuild(full.RootElement, args[0], out var withBans, out var banGaps, opening.RootElement) ||
        banGaps.Any(x => x.Contains("禁用盟约未知")))
        throw new Exception("Complete Host opening result did not clear unknown-ban caveat.");
    using var withBansJson = JsonDocument.Parse(withBans);
    if (!withBansJson.RootElement.GetProperty("blockedBonds").EnumerateArray()
        .Any(x => x.GetString() == idData.RootElement.GetProperty(banned).GetString()))
        throw new Exception("A banned covenant was not passed to the decision engine.");
    var standardCore = new HashSet<string>(["炎", "萨尔贡", "维多利亚", "谢拉格", "叙拉古", "乌萨斯", "伊比利亚", "莱塔尼亚"], StringComparer.Ordinal);
    var standardAdditional = new HashSet<string>(["精准", "坚守", "助力", "远见", "调和", "协防干员", "聚合", "奥术", "迅捷", "不屈"], StringComparer.Ordinal);
    const string gray = "不屈";
    using var standardOpening = JsonDocument.Parse(JsonSerializer.Serialize(new { result = new
    {
        CoreCovenants = all.Where(x => standardCore.Contains(x.GetProperty("name").GetString()!))
            .Select(x => new { Name = x.GetProperty("name").GetString(), IsBanned = false }).ToArray(),
        AdditionalCovenants = all.Where(x => standardAdditional.Contains(x.GetProperty("name").GetString()!))
            .Select(x => new { Name = x.GetProperty("name").GetString(), IsBanned = x.GetProperty("name").GetString() == gray }).ToArray()
    } }));
    if (!ShopObservationBridge.TryBuild(full.RootElement, args[0], out var standardInput, out var standardGaps,
        standardOpening.RootElement) || standardGaps.Any(x => x.Contains("禁用盟约未知")))
        throw new Exception("Complete standard opening result was rejected.");
    using var standardJson = JsonDocument.Parse(standardInput);
    var actualBlocked = standardJson.RootElement.GetProperty("blockedBonds").EnumerateArray()
        .Select(x => x.GetString()!).ToHashSet(StringComparer.Ordinal);
    var expectedBlocked = all.Select(x => x.GetProperty("name").GetString()!)
        .Where(name => !standardCore.Contains(name) && !standardAdditional.Contains(name) || name == gray)
        .Select(name => idData.RootElement.GetProperty(name).GetString()!).ToHashSet(StringComparer.Ordinal);
    if (!actualBlocked.SetEquals(expectedBlocked))
        throw new Exception("Standard opening did not block every catalog-only and gray covenant.");
    if (actualBlocked.Contains(idData.RootElement.GetProperty("炎").GetString()!))
        throw new Exception("A confirmed playable standard covenant was blocked.");
    using var partial = JsonDocument.Parse("{\"result\":{\"CoreCovenants\":[],\"AdditionalCovenants\":[]}}");
    if (!ShopObservationBridge.TryBuild(full.RootElement, args[0], out var noBans, out var partialGaps, partial.RootElement) ||
        !partialGaps.Any(x => x.Contains("禁用盟约未知")))
        throw new Exception("Incomplete opening result hid the unknown-ban caveat.");
    using var noBansJson = JsonDocument.Parse(noBans);
    if (noBansJson.RootElement.GetProperty("blockedBonds").GetArrayLength() != 0)
        throw new Exception("Incomplete opening result fabricated banned covenants.");
    using var failed = JsonDocument.Parse(JsonSerializer.Serialize(new { result = opening.RootElement.GetProperty("result"), failure = "OCR failed" }));
    if (!ShopObservationBridge.TryBuild(full.RootElement, args[0], out _, out var failedGaps, failed.RootElement) ||
        !failedGaps.Any(x => x.Contains("禁用盟约未知")))
        throw new Exception("Failed opening recognition was treated as verified bans.");
}
Console.WriteLine("opening ban result: complete pool forwarded, incomplete pool stays unknown");

// A first ranged purchase is held on the bench. On the reread shelf, the
// confirmed second pick must fill the front line even if a ranged card would
// complete a bond. This also checks the same-run opening-ban join.
using (var second = Build(["灰喉", "拜松", "夏栎"], level: 1))
using (var covenantData = JsonDocument.Parse(File.ReadAllText(Path.Combine(args[0], "covenants.json"))))
{
    var node = JsonNode.Parse(second.RootElement.GetRawText())!.AsObject();
    node["stage"] = "opening";
    node["strategy"] = "坚不可摧";
    node["confirmedOpeningVacancy"] = true;
    node["cardSource"] = "frameWithConfirmedVacancy";
    node["moneySource"] = "postActionFrame";
    node["money"] = 4;
    node["observedCards"]![1] = new JsonObject { ["x"] = 600, ["empty"] = true,
        ["shopSlot"] = 1, ["status"] = "empty" };
    node["board"]!["bench"] = JsonSerializer.SerializeToNode(new[] {
        new { @operator = "灰喉", elite = false, x = 0, y = 0 } });
    node["board"]!["purchases"] = JsonSerializer.SerializeToNode(new[] {
        new { @operator = "灰喉", total = 1, unmerged = 1 } });
    var all = covenantData.RootElement.GetProperty("covenants").EnumerateArray().ToArray();
    object Row(JsonElement row) => new { Name = row.GetProperty("name").GetString(), IsBanned = false };
    using var opening = JsonDocument.Parse(JsonSerializer.Serialize(new { result = new {
        CoreCovenants = all.Where(row => row.GetProperty("bondType").GetString() == "SEASON").Select(Row).ToArray(),
        AdditionalCovenants = all.Where(row => row.GetProperty("bondType").GetString() != "SEASON").Select(Row).ToArray()
    } }));
    using var observation = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observation.RootElement, args[0], out var secondInput, out var secondGaps,
        opening.RootElement) || secondGaps.Length != 0)
        throw new Exception("Confirmed second opening read was not eligible: " + string.Join(" | ", secondGaps));
    using var bridged = JsonDocument.Parse(secondInput);
    if (!bridged.RootElement.GetProperty("facts").GetProperty("confirmedOpeningSecond").GetBoolean())
        throw new Exception("Confirmed second-opening status did not reach the decision input.");
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(secondInput));
    var first = decision.RootElement.GetProperty("choices")[0];
    if (first.GetProperty("kind").GetString() != "buy" || first.GetProperty("shopSlot").GetInt32() != 2)
        throw new Exception("Second opening advice did not buy the visible Bison frontline.");
}
Console.WriteLine("second opening pick: reread shelf buys a blocker after a ranged first purchase");

foreach (var (level, operatorCount) in new[] { (1, 3), (3, 4), (4, 4), (5, 4) })
{
    using var lower = Build(names.Take(operatorCount).ToArray(), level: level);
    if (!ShopObservationBridge.TryBuild(lower.RootElement, args[0], out var lowerInput, out var gaps))
        throw new Exception($"Verified speedy level {level} rejected: {string.Join(" | ", gaps)}");
    using var parsed = JsonDocument.Parse(lowerInput);
    if (parsed.RootElement.GetProperty("facts").GetProperty("visibleOffers").GetArrayLength() != operatorCount)
        throw new Exception($"Speedy level {level} lost an observed operator.");
}
Console.WriteLine("speedy levels 1, 3, 4, 5: accepted only with their observed complete rack size");

using (var thirdCopy = Build(names.Take(4).ToArray(), level: 5))
{
    var node = JsonNode.Parse(thirdCopy.RootElement.GetRawText())!.AsObject();
    var bench = node["board"]!["bench"]!.AsArray();
    bench[0] = JsonSerializer.SerializeToNode(new { @operator = names[0], elite = false, x = 0, y = 0 });
    bench[1] = JsonSerializer.SerializeToNode(new { @operator = names[0], elite = false, x = 1, y = 0 });
    node["board"]!["purchases"] = JsonSerializer.SerializeToNode(new[] { new { @operator = names[0], total = 2, unmerged = 2 } });
    using var observed = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observed.RootElement, args[0], out var decisionInput, out var gaps))
        throw new Exception("Level-five third copy rejected: " + string.Join(" | ", gaps));
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(decisionInput));
    var first = decision.RootElement.GetProperty("choices")[0];
    if (first.GetProperty("kind").GetString() != "buy" ||
        !first.GetProperty("note").GetString()!.Contains("三名免费六阶干员", StringComparison.Ordinal))
        throw new Exception("Embedded decision bundle omitted the level-five promotion reward explanation.");
    node["strategy"] = "二重奏";
    using var doubleReward = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(doubleReward.RootElement, args[0], out var duetInput, out var duetGaps) ||
        !duetGaps.Any(gap => gap.Contains("不属于极速模拟", StringComparison.Ordinal)))
        throw new Exception("Duet strategy unexpectedly entered speedy-mode buying.");
    using var duetParsed = JsonDocument.Parse(duetInput);
    if (duetParsed.RootElement.GetProperty("strategyId").ValueKind != JsonValueKind.Null)
        throw new Exception("Duet strategy reached the quick-mode decision input.");
}
Console.WriteLine("level-five third copy: embedded decision bundle recommends buying and mentions the free tier-six reward");

// An existing elite must not be counted as a normal material. PRTS gives
// 星极 a two-copy promotion, so one normal plus the offered second is ready.
using (var asteria = Build(["星极", .. names.Take(3)], level: 5))
{
    var node = JsonNode.Parse(asteria.RootElement.GetRawText())!.AsObject();
    var bench = node["board"]!["bench"]!.AsArray();
    bench[0] = JsonSerializer.SerializeToNode(new { @operator = "星极", elite = false, x = 0, y = 0 });
    bench[1] = JsonSerializer.SerializeToNode(new { @operator = "星极", elite = true, x = 1, y = 0 });
    node["board"]!["purchases"] = JsonSerializer.SerializeToNode(new[] {
        new { @operator = "星极", total = 2, unmerged = 1, promotions = 1 } });
    using var observed = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observed.RootElement, args[0], out var input, out var gaps))
        throw new Exception("Asteria second-copy bridge rejected: " + string.Join(" | ", gaps));
    using var parsed = JsonDocument.Parse(input);
    var second = parsed.RootElement.GetProperty("facts").GetProperty("secondCopies")[0];
    if (second.GetProperty("name").GetString() != "星极" || second.GetProperty("normalCopies").GetInt32() != 1)
        throw new Exception("Existing elite hid Asteria's one normal copy.");
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(input));
    var first = decision.RootElement.GetProperty("choices")[0];
    if (first.GetProperty("kind").GetString() != "buy" || first.GetProperty("shopSlot").GetInt32() != 1 ||
        !first.GetProperty("note").GetString()!.Contains("两张即可合成精锐", StringComparison.Ordinal))
        throw new Exception("Asteria second copy did not reach the embedded promotion decision.");
}
Console.WriteLine("Asteria second copy: one normal plus a prior elite still reaches the promotion decision");

// A completely identified, full bench without two normal copies cannot buy
// another ordinary operator. Verify the MAA bridge reaches this rule too.
using (var fullBench = Build(names, level: 6))
{
    var node = JsonNode.Parse(fullBench.RootElement.GetRawText())!.AsObject();
    var tenNames = data.RootElement.GetProperty("operators").EnumerateArray()
        .Select(row => row.GetProperty("name").GetString()!).Take(10).ToArray();
    node["board"]!["bench"] = JsonSerializer.SerializeToNode(tenNames.Select((name, slot) =>
        new { @operator = name, elite = false, x = slot, y = 0 }).ToArray());
    using var observed = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(observed.RootElement, args[0], out var input, out var gaps))
        throw new Exception("Confirmed full bench rejected: " + string.Join(" | ", gaps));
    using var decision = JsonDocument.Parse(new DecisionJsRuntime().Evaluate(input));
    var first = decision.RootElement.GetProperty("choices")[0];
    if (first.GetProperty("kind").GetString() != "hold" ||
        !first.GetProperty("title").GetString()!.Contains("先安排空位", StringComparison.Ordinal))
        throw new Exception("Embedded decision bundle failed to prioritize full-bench space over refresh: " + decision.RootElement.GetRawText());
}
Console.WriteLine("full bench: arrange space before speculative refresh when no promotion pair exists");

using (var missingIdentity = Build(names))
{
    var node = JsonNode.Parse(missingIdentity.RootElement.GetRawText())!.AsObject();
    node["board"]!.AsObject().Remove("identitiesComplete");
    using var observed = JsonDocument.Parse(node.ToJsonString());
    if (ShopObservationBridge.TryBuild(observed.RootElement, args[0], out _, out var gaps) ||
        !gaps.Any(gap => gap.Contains("identitiesComplete=true", StringComparison.Ordinal)))
        throw new Exception("Missing roster confirmation was treated as a verified false value.");
}
Console.WriteLine("missing board confirmation: rejected before automatic buying");

using (var afterUpgrade = Build(names.Take(4).ToArray(), level: 4))
{
    var node = JsonNode.Parse(afterUpgrade.RootElement.GetRawText())!.AsObject();
    node["stage"] = "afterUpgrade";
    node["cardSource"] = "frameWithConfirmedVacancy";
    node["moneySource"] = "postActionFrame";
    node["confirmedAfterUpgradeVacancies"] = true;
    var cards = node["observedCards"]!.AsArray();
    cards[2] = new JsonObject { ["x"] = 760, ["empty"] = true, ["shopSlot"] = 2, ["status"] = "empty" };
    cards[4] = new JsonObject { ["x"] = 1080, ["empty"] = true, ["shopSlot"] = 4, ["status"] = "empty" };
    using var confirmed = JsonDocument.Parse(node.ToJsonString());
    if (!ShopObservationBridge.TryBuild(confirmed.RootElement, args[0], out var confirmedInput, out var confirmedGaps))
        throw new Exception("Confirmed post-upgrade vacancies rejected: " + string.Join(" | ", confirmedGaps));
    using var parsed = JsonDocument.Parse(confirmedInput);
    if (parsed.RootElement.GetProperty("facts").GetProperty("visibleOffers").GetArrayLength() != 2)
        throw new Exception("Purchased slots were counted as current offers.");
    node.Remove("confirmedAfterUpgradeVacancies");
    using var unconfirmed = JsonDocument.Parse(node.ToJsonString());
    if (ShopObservationBridge.TryBuild(unconfirmed.RootElement, args[0], out _, out _))
        throw new Exception("Unconfirmed post-upgrade vacancies were accepted.");
    node["confirmedAfterUpgradeVacancies"] = true;
    node["moneySource"] = "shopReaderMayRetry";
    using var staleMoney = JsonDocument.Parse(node.ToJsonString());
    if (ShopObservationBridge.TryBuild(staleMoney.RootElement, args[0], out _, out _))
        throw new Exception("Post-upgrade vacancies with stale funds were accepted.");
}
Console.WriteLine("post-upgrade vacancies: confirmed slots accepted; stale or unconfirmed slots rejected");

using (var unsupported = Build(names.Take(3).ToArray(), level: 2))
    if (ShopObservationBridge.TryBuild(unsupported.RootElement, args[0], out _, out _))
        throw new Exception("Unverified speedy level 2 was accepted.");

using (var otherMode = Build(names))
{
    var node = JsonNode.Parse(otherMode.RootElement.GetRawText())!.AsObject();
    foreach (var mode in new[] { "regulation", "unverified" })
    {
        node["shopMode"] = mode;
        using var observed = JsonDocument.Parse(node.ToJsonString());
        if (ShopObservationBridge.TryBuild(observed.RootElement, args[0], out _, out var gaps) ||
            !gaps.Any(x => x.Contains("规程和其他难度需单独验证")))
            throw new Exception($"A {mode} six-slot shelf was accepted as speedy mode.");
    }
}
Console.WriteLine("mode boundary: regulation and unverified shelves cannot receive speedy decisions");

using (var oneSlotMissing = Build(names, omitSlot: 3))
    if (ShopObservationBridge.TryBuild(oneSlotMissing.RootElement, args[0], out _, out var gaps) || !gaps.Any(x => x.Contains("shopSlot")))
        throw new Exception("Missing slot was not rejected.");
Console.WriteLine("missing slot: rejected with field-specific missing input");

using (var oneCardMissing = Build(names, omitCard: 3))
    if (ShopObservationBridge.TryBuild(oneCardMissing.RootElement, args[0], out _, out var gaps) || !gaps.Any(x => x.Contains("装备第 1 格")))
        throw new Exception("A missing card was mistaken for a complete shelf.");
Console.WriteLine("missing card: rejected instead of claiming the target is absent");

using (var unknown = Build(names, unknownAt: 2))
    if (ShopObservationBridge.TryBuild(unknown.RootElement, args[0], out _, out var gaps) || !gaps.Any(x => x.Contains("身份不在已知图鉴")))
        throw new Exception("Unknown operator identity was not rejected.");
Console.WriteLine("unknown identity: rejected with explicit missing input");
return 0;

static JsonDocument Build(string[] names, int? omitSlot = null, int? unknownAt = null, int? omitCard = null, int level = 6)
{
    var cards = new List<object> { new { x = 500, empty = false, shopSlot = 0, cost = 0, equipment = "测试装备", status = "namedEquipment" } };
    for (var i = 0; i < names.Length; i++)
    {
        if (omitCard == i) continue;
        var card = new Dictionary<string, object?> { ["x"] = 600 + i * 160, ["empty"] = false, ["cost"] = 2,
            ["operator"] = unknownAt == i ? "不存在的测试干员" : names[i], ["status"] = "namedOperator" };
        if (omitSlot != i) card["shopSlot"] = i + 1;
        cards.Add(card);
    }
    var json = JsonSerializer.Serialize(new { schemaVersion = 2, shopMode = "speedy", completeShelf = true, round = 1, money = 6,
        level, maxed = level == 6, upgradeCost = level == 6 ? (int?)null : 5, observedCards = cards,
        board = new { identitiesComplete = true, field = Array.Empty<object>(), bench = Enumerable.Range(0, 4).Select(_ => new { x = 0, y = 0 }).ToArray(), purchases = Array.Empty<object>() } });
    return JsonDocument.Parse(json);
}
