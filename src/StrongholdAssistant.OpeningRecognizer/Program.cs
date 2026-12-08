using System.Text.Json;
using ASPAssistant.Core.Data;
using ASPAssistant.Core.GameModes.GarrisonProtocol;
using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;

if (args.Length != 3)
{
    Console.Error.WriteLine("用法：OpeningRecognizer.exe 开局信息截图.png 结果.json 数据目录");
    return 2;
}

var output = Path.GetFullPath(args[1]);
try
{
    var image = await File.ReadAllBytesAsync(args[0]);
    var data = Path.GetFullPath(args[2]);
    var store = new JsonDataStore(data);
    var (covenants, _) = await store.LoadCovenantsAsync();
    var bosses = new BossDataService();
    await bosses.LoadAsync(data);
    using var ocr = new MaaOcrEngine(data);
    var strategy = new GarrisonOcrStrategy();
    var analyzer = new BanScreenAnalyzer(() => Task.FromResult<byte[]?>(image), ocr, strategy,
        new EnemyRecognizer(ocr, strategy, bosses), await store.LoadOperatorsAsync(),
        covenants.Where(c => c.BondType == "SEASON").Select(c => c.Name).ToArray(),
        covenants.Where(c => c.BondType != "SEASON").Select(c => c.Name).ToArray());
    BanScreenResult? result = null;
    EnemyResult? enemy = null;
    string? failure = null;
    analyzer.AnalysisCompleted += value => result = value;
    analyzer.EnemyDetected += value => enemy = value;
    analyzer.AnalysisFailed += value => failure = value;
    await analyzer.RunAnalysisAsync();
    await File.WriteAllTextAsync(output, JsonSerializer.Serialize(new { result, enemy, failure }));
    // The covenant panel may be complete while the optional enemy panel is not.
    return result is not null && failure is null ? 0 : 1;
}
catch (Exception ex)
{
    await File.WriteAllTextAsync(output, JsonSerializer.Serialize(new { result = (object?)null, failure = ex.Message }));
    return 1;
}
