using System.Diagnostics;
using ASPAssistant.Core.Control;
using ASPAssistant.Core.Services;

internal static class SoloNavigationReplay
{
    internal static async Task Run(string data)
    {
        using var compiler = new ActionCompiler(new Labels(), data);
        foreach (var scenario in new[] { "fresh", "window-changed", "stale", "ambiguous", "overlay", "wrong-page", "old-after", "window-after" })
        {
            var folder = Directory.CreateTempSubdirectory("solo-navigation-");
            try
            {
                var runner = new ControlRunner(folder.FullName, compiler, (_, _) => [1]);
                var input = new Input();
                var session = Guid.NewGuid();
                int frames = 0;
                var first = Stopwatch.GetTimestamp();
                Task<ControlFrame> Capture(GameAction action, CancellationToken token)
                {
                    frames++;
                    bool after = input.Count > 0;
                    byte labels = after ? scenario == "wrong-page" ? (byte)1 : (byte)2 :
                        scenario == "ambiguous" ? (byte)3 : scenario == "overlay" ? (byte)4 : (byte)1;
                    return Task.FromResult(new ControlFrame([labels], 1000, 1000, null, null, true)
                    {
                        CaptureSession = (scenario == "window-changed" && frames == 2 || scenario == "window-after" && after) ? Guid.NewGuid() : session,
                        CaptureStarted = scenario == "stale" ? first - Stopwatch.Frequency * 4 :
                            scenario == "old-after" && after ? first : Stopwatch.GetTimestamp()
                    });
                }
                runner.Changed += job => { if (job.State == "waitingConfirm") runner.Confirm(job.Id, "run"); };
                runner.Start("ui", "confirm", "confirm", [new EnterSoloDifficultyAction()], Capture, () => input);
                await runner.Completion;
                var job = runner.Current!;
                int expected = scenario is "fresh" or "wrong-page" or "old-after" or "window-after" ? 1 : 0;
                if (input.Count != expected || (job.State == "done") != (scenario == "fresh") ||
                    (expected == 1 && (frames != 3 || job.Steps.Single().Verified != (scenario == "fresh"))))
                    throw new Exception($"{scenario}: {job.State} {job.Message}, inputs={input.Count}, frames={frames}");
                Console.WriteLine($"solo/{scenario}: {job.State}, inputs={input.Count}, frames={frames}");
            }
            finally { folder.Delete(true); }
        }
    }

    private sealed class Labels : IOcrEngine
    {
        public Task<IReadOnlyList<OcrTextResult>> RecognizeRegionAsync(byte[] image, int x, int y, int w, int h)
        {
            List<OcrTextResult> lines = image[0] == 2
                ? [new("请选择模拟难度", (650, 40, 200, 40)), new("规程等级1", (730, 450, 130, 40)), new("开始模拟", (750, 900, 100, 40))]
                : [new("独立模拟", (600, 900, 100, 40)), new("极速模拟", (820, 900, 100, 40))];
            if (image[0] == 3) lines.Add(new("独立模拟", (590, 850, 100, 40)));
            if (image[0] == 4) lines.Add(new("确认放弃", (440, 500, 120, 50)));
            return Task.FromResult<IReadOnlyList<OcrTextResult>>(lines);
        }
        public Task<IReadOnlyList<OcrTextResult>> RecognizeLineAsync(byte[] image, int x, int y, int w, int h) => throw new NotSupportedException();
        public Task<string?> FindCandidateInRegionAsync(byte[] image, int x, int y, int w, int h, IReadOnlyList<string> candidates) => throw new NotSupportedException();
    }
}
