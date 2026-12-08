using System.Diagnostics;
using ASPAssistant.Core.Control;

if (args is [var data]) await SoloNavigationReplay.Run(Path.GetFullPath(data));

// Actual runner, synthetic frames and compiler. No connection or native input.
foreach (var scenario in new[] { "fresh", "stale-before", "stale-after", "wrong-page" })
{
    var folder = Directory.CreateTempSubdirectory("open-shop-replay-");
    try
    {
        var session = Guid.NewGuid();
        var input = new Input();
        var first = Stopwatch.GetTimestamp();
        var runner = new ControlRunner(folder.FullName, new Compiler(), (_, _) => [1]);
        Task<ControlFrame> Capture(GameAction action, CancellationToken token)
        {
            bool after = input.Count > 0;
            long timestamp = scenario == "stale-before" ? first - 4 * Stopwatch.Frequency :
                scenario == "stale-after" && after ? first : Stopwatch.GetTimestamp();
            byte scene = after && scenario != "wrong-page" ? (byte)2 : (byte)1;
            return Task.FromResult(new ControlFrame([scene], 1, 1, null, null, false)
                { CaptureSession = session, CaptureStarted = timestamp });
        }
        runner.Start("replay", "auto", "auto", [new OpenShopAction(8)], Capture, () => input);
        await runner.Completion;
        var job = runner.Current!;
        if (input.Count != (scenario == "stale-before" ? 0 : 1) ||
            job.State != (scenario == "fresh" ? "done" : "failed") ||
            (scenario == "fresh" && job.Steps.Single().Verified != true))
            throw new Exception($"{scenario}: {job.State}, inputs={input.Count}");
        Console.WriteLine($"{scenario}: {job.State}, inputs={input.Count}, {job.Message}");
    }
    finally { folder.Delete(true); }
}

sealed class Compiler : IActionCompiler
{
    public CompileResult Compile(GameAction action, ControlFrame frame) =>
        new(new(action, "打开商店", [new KeyStep("A")], 0), null, null);
    public VerifyResult Verify(GameAction action, ControlFrame before, ControlFrame after) =>
        new(after.Image[0] == 2, "未见货架");
}
sealed class Input : IGameInput
{
    public int Count { get; private set; }
    public Task RunAsync(InputStep step, CancellationToken token) { Count++; return Task.CompletedTask; }
}
