using System.IO.Compression;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Channels;

namespace StrongholdAssistant.BadgeNight;

// 独立进程运行 MAA 官方 StrongholdProtocol；崩溃不会带走侧栏助手。
internal static class Program
{
    // MAA waits 1,500 ms for a response. Leave room for the JS decision and
    // atomic response file after joining an opening OCR that is nearly done.
    private const int OpeningJoinWaitMs = 900;
    private const string MaaVersion = "v6.23.2";
    private const string MaaFile = "MAA-v6.23.2-win-x64.zip";
    private const string MaaSha256 = "a368dea09acca7c4ea2ad85cab0ba7c196c0b15b4bf2f5e023cf1552e42df6b3";
    private static readonly Uri MaaUrl = new($"https://github.com/MaaAssistantArknights/MaaAssistantArknights/releases/download/{MaaVersion}/{MaaFile}");
    private static string? _nativePath;
    private static readonly object EventGate = new();
    private static StreamWriter? _events;
    private static int _errors;
    private static int _clears;
    private static int _attempts;
    private static bool _allTasksCompleted;
    private static bool _allBadgesConfirmed;
    private static bool _runStarted;
    private static string? _lastStrategy;
    private static readonly StrategyLedger StrategyProgress = new();
    private static readonly ModeEvidence ModeProgress = new();
    private static readonly ShopExecutionLedger ShopExecution = new();
    private static readonly Native.Callback Callback = OnMessage;
    private static Channel<(string Kind, string Details)>? _shopObservations;
    private static Task? _decisionLogTask;

    private static int ExpectedQuickFinalRound()
    {
        using var stream = typeof(Program).Assembly.GetManifestResourceStream("BadgeNight.garrison_routes.json")
            ?? throw new InvalidDataException("便携包缺少模式回合表。");
        using var document = JsonDocument.Parse(stream);
        return document.RootElement.GetProperty("battles").GetProperty("mode_single_funny")
            .EnumerateObject().Max(round => int.Parse(round.Name));
    }

    private static async Task<int> Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        if (args.Length == 2 && args[0] == "--replay-decision")
        {
            using var runtime = new DecisionJsRuntime();
            Console.WriteLine(runtime.Evaluate(await File.ReadAllTextAsync(args[1])));
            return 0;
        }
        if (args.Length == 3 && args[0] == "--replay-strategy-events")
        {
            var replayLedger = new StrategyLedger();
            var completed = false;
            foreach (var line in File.ReadLines(args[1]))
            {
                using var document = JsonDocument.Parse(line);
                var root = document.RootElement;
                // Saved callback lines wrap the MAA message in {at,id,details}.
                // A bare {what,details} line is also accepted for a short replay.
                var message = !root.TryGetProperty("what", out _) &&
                    root.TryGetProperty("details", out var wrapped) && wrapped.ValueKind == JsonValueKind.Object
                    ? wrapped : root;
                var what = message.TryGetProperty("what", out var value) ? value.GetString() : null;
                var details = message.TryGetProperty("details", out var info) ? info : message;
                if (what == "StrongholdStrategiesCompleted") completed = true;
                replayLedger.Observe(what, details);
            }
            Directory.CreateDirectory(args[2]);
            File.WriteAllText(Path.Combine(args[2], "strategy-progress.json"), JsonSerializer.Serialize(replayLedger.ToReport(completed), new JsonSerializerOptions { WriteIndented = true }));
            return 0;
        }
        if ((args.Length == 3 || args.Length == 4) && args[0] == "--replay-shop-observation")
        {
            using var document = JsonDocument.Parse(await File.ReadAllTextAsync(args[1]));
            using var opening = args.Length == 4 ? JsonDocument.Parse(await File.ReadAllTextAsync(args[3])) : null;
            if (!ShopObservationBridge.TryBuild(document.RootElement, args[2], out var input, out var missing, opening?.RootElement))
            {
                Console.WriteLine(JsonSerializer.Serialize(new { status = "needs_read", missing }));
                return 2;
            }
            using var runtime = new DecisionJsRuntime();
            Console.WriteLine(JsonSerializer.Serialize(new { status = missing.Length == 0 ? "ready" : "provisional",
                missing, decision = JsonNode.Parse(runtime.Evaluate(input)) }));
            return 0;
        }
        if (args.Length == 6 && args[0] == "--replay-observation-events")
        {
            Directory.CreateDirectory(args[3]);
            var events = Channel.CreateUnbounded<(string Kind, string Details)>();
            var replayTask = RecordShopDecisionsAsync(args[3], args[2], args[4], events.Reader, args[5]);
            foreach (var line in File.ReadLines(args[1]))
            {
                using var document = JsonDocument.Parse(line);
                var message = document.RootElement.TryGetProperty("what", out _) ? document.RootElement
                    : document.RootElement.GetProperty("details");
                var kind = message.TryGetProperty("what", out var what) ? what.GetString() : null;
                if (kind is "StrongholdOpeningFrame" or "StrongholdShopObservation" or "StrongholdShopDecisionOutcome" or "StrongholdRefreshAction")
                    events.Writer.TryWrite((kind, message.GetProperty("details").GetRawText()));
                if (document.RootElement.TryGetProperty("replayDelayMs", out var delay) &&
                    delay.TryGetInt32(out var milliseconds) && milliseconds is > 0 and <= 5000)
                    await Task.Delay(milliseconds);
            }
            events.Writer.TryComplete();
            await replayTask;
            return 0;
        }
        if (args.Contains("--help"))
        {
            Console.WriteLine("BadgeNight.exe [--prepare-only] [--work-dir 路径] [--maa-dir 路径] [--runs 60] [--attempts 0] [--target 6] [--external-shop]");
            Console.WriteLine("开发回放：BadgeNight.exe --replay-decision 已规范化的商店输入.json");
            Console.WriteLine("策略记账回放：BadgeNight.exe --replay-strategy-events events.jsonl 报告目录");
            Console.WriteLine("MAA 观测回放：BadgeNight.exe --replay-shop-observation 商店详情.json 安装包data目录");
            Console.WriteLine("带开局禁盟约回放：在上一命令后追加同一局开局识别结果.json");
            Console.WriteLine("整段事件回放：BadgeNight.exe --replay-observation-events events.jsonl MAA用户目录 报告目录 安装包data目录 OpeningRecognizer.exe");
            Console.WriteLine("请停在卫戍第 3 期「规程」活动首页，并先放弃旧存档；程序将进入极速模拟。规程等级 1～20 不在本入口的测试范围。按 Ctrl+C 停止。");
            return 0;
        }
        if (!OperatingSystem.IsWindows()) return Fail("夜测只支持 Windows PC 客户端。");
        string? reportPath = null;
        try
        {
            var options = Options.Parse(args);
            // 安装器可能把 EXE 放在 Program Files；下载、截图和报告只写用户目录。
            var workDir = Path.GetFullPath(options.WorkDir ?? Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "StrongholdAssistant", "BadgeNight"));
            Directory.CreateDirectory(workDir);
            if (!options.PrepareOnly)
            {
                var nextReport = Path.Combine(workDir, "nightly-runs", DateTime.Now.ToString("yyyyMMdd-HHmmss-fff"));
                Directory.CreateDirectory(nextReport);
                reportPath = nextReport;
            }
            var bundledMaa = Path.Combine(AppContext.BaseDirectory, "maa-patched");
            var maaRoot = await PrepareMaaAsync(options.MaaDir ??
                (FindMaaRoot(bundledMaa) != null ? bundledMaa : Path.Combine(workDir, "maa-v6.23.2")));
            Console.WriteLine($"MAA {MaaVersion} 已就绪：{maaRoot}");
            if (options.PrepareOnly) return 0;
            var runDir = reportPath!;
            if (options.ExternalShop && !File.Exists(Path.Combine(maaRoot, "STRONGHOLD-EXTERNAL-SHOP-V1")))
                return Fail("这份 MAA 尚未标记支持本地商店决策交接，不能开启 --external-shop。", runDir);
            var hwnd = FindArknightsWindow();
            if (hwnd == IntPtr.Zero) return Fail("没有找到已打开的“明日方舟”PC 游戏窗口。先打开 B 服 PC 客户端并停在卫戍活动首页。", runDir);
            _events = new StreamWriter(Path.Combine(runDir, "events.jsonl"), false, new UTF8Encoding(false)) { AutoFlush = true };
            Console.WriteLine($"本次报告：{runDir}");
            Console.WriteLine("本入口请求进入极速模拟；报告不会把它算作规程难度通关。请在游戏画面核对实际模式。");
            Console.WriteLine($"目标：未满 {options.Target} 次的策略；本次最多通关 {options.Runs} 局、{(options.Attempts == 0 ? "尝试局数不限" : $"最多尝试 {options.Attempts} 局")}。");

            _nativePath = Path.Combine(maaRoot, "MaaCore.dll");
            // MaaCore 的依赖 DLL 与它放在同一目录；便携包可解压到任意位置。
            if (!Native.SetDllDirectory(maaRoot)) return Fail("无法读取 MAA 便携包的 DLL 目录。", runDir);
            NativeLibrary.SetDllImportResolver(typeof(Native).Assembly, (name, _, _) =>
                name == "MaaCore" ? NativeLibrary.Load(_nativePath) : IntPtr.Zero);
            var maaUserDir = Path.Combine(runDir, "maa-user");
            Directory.CreateDirectory(maaUserDir);
            if (Native.AsstSetUserDir(maaUserDir) == 0)
                return Fail("MAA 无法建立本地数据目录。", runDir);
            PatchMaaLayout(maaRoot);
            if (Native.AsstLoadResource(maaRoot) == 0)
                return Fail("MAA 资源加载失败，请检查便携包。", runDir);
            var version = Marshal.PtrToStringUTF8(Native.AsstGetVersion()) ?? "未知";
            Console.WriteLine($"MaaCore：{version}");
            var handle = Native.AsstCreateEx(Callback, IntPtr.Zero);
            if (handle == IntPtr.Zero) return Fail("MaaCore 创建失败。", runDir);
            _shopObservations = Channel.CreateUnbounded<(string Kind, string Details)>(new UnboundedChannelOptions
            {
                SingleReader = true, SingleWriter = false
            });
            _decisionLogTask = RecordShopDecisionsAsync(runDir, maaUserDir, FindDataDirectory(), _shopObservations.Reader);

            var startedAt = DateTimeOffset.Now;
            string? shopGuardReason = null;
            try
            {
                Console.CancelKeyPress += (_, e) => { e.Cancel = true; Native.AsstStop(handle); };
                // MAA Windows 图形界面的默认 PC 连接参数：PrintWindow / PostMessageWithWindowPos / SendMessage。
                if (Native.AsstAsyncAttachWindow(handle, hwnd, 16, 256, 2, 1) == 0 || Native.AsstConnected(handle) == 0)
                    return Fail("MAA 无法连接游戏窗口。请保持窗口可见，检查游戏与夜测程序的管理员权限是否一致。", runDir);
                var parameters = JsonSerializer.Serialize(new { mode = "badge", theme = "Regulation", target = options.Target,
                    runs = options.Runs, attempts = options.Attempts, externalShopDecisions = options.ExternalShop });
                if (Native.AsstAppendTask(handle, "StrongholdProtocol", parameters) == 0)
                    return Fail("MAA 未接受刷角标任务，请检查版本。", runDir);
                if (Native.AsstStart(handle) == 0) return Fail("MAA 刷角标任务未能启动。", runDir);
                _runStarted = true;
                Console.WriteLine("夜测运行中。MAA 会自动挑未达标策略；不要同时让另一个程序操作游戏。按 Ctrl+C 可停止。");
                var shopGuard = new FirstRoundShopGuard(Path.Combine(maaUserDir, "debug", "asst.log"));
                do
                {
                    await Task.Delay(500);
                    shopGuardReason = shopGuard.Check();
                    if (shopGuardReason != null)
                    {
                        Console.Error.WriteLine($"已停止空场推进：{shopGuardReason}。请检查游戏界面主题和本机报告。");
                        Native.AsstStop(handle);
                        break;
                    }
                } while (Native.AsstRunning(handle) != 0);
                await Task.Delay(300);
            }
            finally
            {
                Native.AsstStop(handle);
                Native.AsstDestroy(handle);
                _shopObservations?.Writer.TryComplete();
                if (_decisionLogTask != null) await _decisionLogTask;
                _shopObservations = null;
                _decisionLogTask = null;
                _events?.Dispose();
                _events = null;
            }
            var modeReadback = ModeProgress.ReadbackStatus(_attempts);
            var modeConfirmed = ModeProgress.CoversAllSettledAttempts(_attempts);
            var summary = new
            {
                startedAt, endedAt = DateTimeOffset.Now, maaVersion = version,
                requestedModeId = "mode_single_funny", requestedModeName = "极速模拟",
                modeReadback,
                modeReadbackSource = "MAA SimulationHud OCR event", observedQuickAttempts = ModeProgress.QuickAttempts,
                expectedFinalRound = ExpectedQuickFinalRound(),
                options.Target, options.Runs, options.Attempts,
                externalShopEnabled = options.ExternalShop,
                clears = _clears, attemptsObserved = _attempts, lastStrategy = _lastStrategy, errors = _errors,
                shopGuardReason,
                shopExecution = ShopExecution.ToReport(),
                allTasksCompleted = _allTasksCompleted, allBadgesConfirmed = _allBadgesConfirmed,
                allBadgesConfirmedSource = "external MAA StrongholdStrategiesCompleted signal",
                independentStrategyGridReadback = "unverified",
                result = shopGuardReason != null ? "shop_recognition_failed" :
                    !modeConfirmed ? "mode_readback_incomplete" :
                    options.ExternalShop && ShopExecution.RequiresReview ? "shop_execution_needs_review" :
                    _allBadgesConfirmed ? _errors == 0 ? "maa_reports_all_badges_complete" : "maa_reports_all_badges_complete_with_warnings" :
                    _allTasksCompleted && _clears >= options.Runs ? _errors == 0 ? "run_target_reached_goal_unconfirmed" : "run_target_reached_with_warnings" :
                    "needs_review"
            };
            File.WriteAllText(Path.Combine(runDir, "summary.json"), JsonSerializer.Serialize(summary, new JsonSerializerOptions { WriteIndented = true }));
            File.WriteAllText(Path.Combine(runDir, "strategy-progress.json"), JsonSerializer.Serialize(StrategyProgress.ToReport(_allBadgesConfirmed), new JsonSerializerOptions { WriteIndented = true }));
            Console.WriteLine(!modeConfirmed ? "已结算局的极速模拟画面未全部读回，不能确认本次角标进度。" :
                _allBadgesConfirmed ? "MAA 报告所有策略达到角标目标；尚未从游戏策略页逐项读回。" :
                "任务已结束，但尚不能确认所有角标达标；请看报告和游戏策略页。" );
            if (options.ExternalShop && ShopExecution.RequiresReview)
                Console.WriteLine("有买牌交接未确认或回执异常；请先看本次报告，暂不按成功验收。");
            Console.WriteLine($"已观察通关 {_clears} 局／结算 {_attempts} 局，错误事件 {_errors} 条。报告：{runDir}");
            return shopGuardReason == null && modeConfirmed && _allBadgesConfirmed && _errors == 0 &&
                (!options.ExternalShop || !ShopExecution.RequiresReview) ? 0 : 2;
        }
        catch (Exception ex)
        {
            return Fail($"夜测{(_runStarted ? "中断" : "未能启动")}：{ex.Message}", reportPath);
        }
    }

    private static int Fail(string message, string? path = null)
    {
        Console.Error.WriteLine(message);
        if (path != null)
        {
            File.WriteAllText(Path.Combine(path, "summary.json"), JsonSerializer.Serialize(new
            {
                endedAt = DateTimeOffset.Now, result = _runStarted ? "run_interrupted" : "startup_failed", message,
                clears = _clears, attemptsObserved = _attempts, errors = _errors
            }, new JsonSerializerOptions { WriteIndented = true }));
            Console.Error.WriteLine($"现场资料：{path}");
        }
        return 1;
    }

    private static void PatchMaaLayout(string maaRoot)
    {
        // 当前游戏将三选一决策标题放在左上角，并新增了“战术决策”页面；局内 HUD 显示规程等级。
        var path = Path.Combine(maaRoot, "resource", "tasks", "StrongholdProtocol", "StrongholdProtocol.json");
        var root = JsonNode.Parse(File.ReadAllText(path)) ?? throw new InvalidDataException("MAA 卫戍任务资源无效。");
        var title = root["StrongholdProtocol@BountyTitle"] ?? throw new InvalidDataException("MAA 缺少悬赏识别任务。");
        var roi = title["roi"]?.AsArray();
        if (roi == null || roi.Count != 4) throw new InvalidDataException("MAA 悬赏识别区域无效。");
        var values = roi.Select(value => value?.GetValue<int>()).ToArray();
        if (!values.SequenceEqual(new int?[] { 450, 100, 380, 110 }) &&
            !values.SequenceEqual(new int?[] { 100, 0, 300, 100 }))
            return; // 新版 MAA 保留自己的识别区。
        title["roi"] = JsonSerializer.SerializeToNode(new[] { 100, 0, 300, 100 });
        title["text"] = JsonSerializer.SerializeToNode(new[] { "悬赏决策", "战术决策" });
        root["StrongholdProtocol@BountyMiddleCard"]?.AsObject().Remove("text");
        root["StrongholdProtocol@BountyConfirmBtn"]?.AsObject().Remove("fullMatch");
        var hud = root["StrongholdProtocol@SimulationHud"]?["text"]?.AsArray();
        if (hud?.Count == 1 && hud[0]?.GetValue<string>() == "极速模拟")
            root["StrongholdProtocol@SimulationHud"]!["text"] = JsonSerializer.SerializeToNode(new[] { "极速模拟", "规程等级" });
        File.WriteAllText(path, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }) + "\n");
    }

    // MAA 在首轮空场时应读商店并买人。主题不兼容时会直接跳过买卡；在第一波开打前停下。
    private sealed class FirstRoundShopGuard(string logPath)
    {
        private long _bytesRead;
        private byte[] _partialLine = [];
        private DateTimeOffset? _firstRoundAt;
        private bool _sawCard;
        private bool _bought;
        private bool _deployed;

        public string? Check()
        {
            if (_deployed) return null;
            try
            {
                if (File.Exists(logPath))
                {
                    using var file = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
                    if (file.Length < _bytesRead)
                    {
                        _bytesRead = 0;
                        _partialLine = [];
                    }
                    file.Position = _bytesRead;
                    using var unread = new MemoryStream();
                    file.CopyTo(unread);
                    _bytesRead = file.Position;
                    if (unread.Length > 0)
                    {
                        var bytes = unread.ToArray();
                        var start = 0;
                        for (var i = 0; i < bytes.Length; i++)
                        {
                            if (bytes[i] != (byte)'\n') continue;
                            var length = i - start;
                            var lineBytes = new byte[_partialLine.Length + length];
                            _partialLine.CopyTo(lineBytes, 0);
                            Array.Copy(bytes, start, lineBytes, _partialLine.Length, length);
                            InspectLine(Encoding.UTF8.GetString(lineBytes));
                            _partialLine = [];
                            start = i + 1;
                        }
                        if (start < bytes.Length)
                        {
                            var tail = new byte[_partialLine.Length + bytes.Length - start];
                            _partialLine.CopyTo(tail, 0);
                            Array.Copy(bytes, start, tail, _partialLine.Length, bytes.Length - start);
                            _partialLine = tail;
                        }
                    }
                }
            }
            catch (IOException) { return null; } // 写入中的日志下次再读。
            if (_firstRoundAt == null || _deployed) return null;
            var elapsed = DateTimeOffset.UtcNow - _firstRoundAt.Value;
            if (elapsed >= TimeSpan.FromSeconds(8) && !_sawCard) return "首轮未识别商店卡";
            if (elapsed >= TimeSpan.FromSeconds(25) && !_bought) return "首轮没有确认买入干员";
            if (elapsed >= TimeSpan.FromSeconds(45)) return "首轮买入后没有确认部署干员";
            return null;
        }

        private void InspectLine(string line)
        {
            if (_firstRoundAt == null && line.Contains("round 1 gold ", StringComparison.Ordinal))
                _firstRoundAt = DateTimeOffset.UtcNow;
            if (line.Contains("shop card x ", StringComparison.Ordinal)) _sawCard = true;
            if (line.Contains("bought: ", StringComparison.Ordinal)) _bought = true;
            if (line.Contains("deployed ", StringComparison.Ordinal)) _deployed = true;
        }
    }

    private static async Task<string> PrepareMaaAsync(string requested)
    {
        var root = Path.GetFullPath(requested);
        var existing = FindMaaRoot(root);
        if (existing != null) return existing;
        if (Directory.Exists(root) && Directory.EnumerateFileSystemEntries(root).Any())
            throw new InvalidDataException("MAA 目录存在但缺少 MaaCore.dll 或 resource，请换空目录或完整解压官方包。");
        var archive = root + ".zip";
        var temp = archive + ".downloading";
        Directory.CreateDirectory(Path.GetDirectoryName(root)!);
        Console.WriteLine($"从 MAA 官方发布页下载 {MaaVersion} 便携包（约 295 MB）…");
        using (var http = new HttpClient { Timeout = TimeSpan.FromMinutes(30) })
        using (var response = await http.GetAsync(MaaUrl, HttpCompletionOption.ResponseHeadersRead))
        {
            response.EnsureSuccessStatusCode();
            await using var source = await response.Content.ReadAsStreamAsync();
            await using var target = File.Create(temp);
            var bytes = new byte[1024 * 1024];
            long total = 0;
            int read;
            while ((read = await source.ReadAsync(bytes)) > 0)
            {
                await target.WriteAsync(bytes.AsMemory(0, read));
                total += read;
                if (total / (20 * 1024 * 1024) != (total - read) / (20 * 1024 * 1024))
                    Console.WriteLine($"已下载 {total / 1024 / 1024} MB");
            }
        }
        using var checksumStream = File.OpenRead(temp);
        var digest = Convert.ToHexString(SHA256.HashData(checksumStream)).ToLowerInvariant();
        if (digest != MaaSha256) throw new InvalidDataException("MAA 官方包校验不一致，下载中断或文件被替换；不会运行。");
        File.Move(temp, archive, true);
        ZipFile.ExtractToDirectory(archive, root);
        return FindMaaRoot(root) ?? throw new InvalidDataException("MAA 包解压后缺少 MaaCore.dll 或 resource。");
    }

    private static string? FindMaaRoot(string root)
    {
        if (!Directory.Exists(root)) return null;
        return Directory.EnumerateFiles(root, "MaaCore.dll", SearchOption.AllDirectories)
            .Select(Path.GetDirectoryName).FirstOrDefault(dir => dir != null && Directory.Exists(Path.Combine(dir, "resource")))!;
    }

    private static void OnMessage(int id, IntPtr details, IntPtr _)
    {
        try
        {
            var json = Marshal.PtrToStringUTF8(details) ?? "{}";
            using var doc = JsonDocument.Parse(json);
            var root = doc.RootElement;
            var what = root.TryGetProperty("what", out var value) ? value.GetString() : null;
            lock (EventGate)
            {
                _events?.WriteLine(JsonSerializer.Serialize(new { at = DateTimeOffset.Now, id, details = root }));
                if (id is 0 or 1 or 10000 or 20000) _errors++;
                if (id == 3) _allTasksCompleted = true;
                if (id == 20003 && root.TryGetProperty("details", out var info))
                {
                    if (what is "StrongholdShopObservation" or "StrongholdOpeningFrame" or "StrongholdShopDecisionOutcome" or "StrongholdRefreshAction")
                        _shopObservations?.Writer.TryWrite((what, info.GetRawText()));
                    if (what == "StrongholdStrategiesCompleted") _allBadgesConfirmed = true;
                    ModeProgress.Observe(what, info);
                    StrategyProgress.Observe(what, info);
                    if (what == "StrongholdSettlement")
                    {
                        _lastStrategy = StrategyProgress.LastSettlementStrategy;
                        _attempts++;
                        if (info.TryGetProperty("cleared", out var cleared) && cleared.ValueKind == JsonValueKind.True) _clears++;
                        Console.WriteLine($"结算 {_attempts} 局：{_lastStrategy ?? "未知策略"}，累计通关 {_clears} 局");
                    }
                }
            }
        }
        catch { /* 原生回调不能抛异常；原始日志仍在 MAA 用户目录。 */ }
    }

    private static string FindDataDirectory()
    {
        var besideExe = Path.Combine(AppContext.BaseDirectory, "data");
        if (Directory.Exists(besideExe)) return besideExe;
        return Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "data"));
    }

    private static async Task RecordShopDecisionsAsync(string runDir, string maaUserDir, string dataDirectory,
        ChannelReader<(string Kind, string Details)> reader, string? recognizerPath = null)
    {
        await using var writer = new StreamWriter(Path.Combine(runDir, "shop-decisions.jsonl"), false, new UTF8Encoding(false)) { AutoFlush = true };
        await using var openingWriter = new StreamWriter(Path.Combine(runDir, "opening-recognition.jsonl"), false,
            new UTF8Encoding(false)) { AutoFlush = true };
        await using var executionWriter = new StreamWriter(Path.Combine(runDir, "shop-execution.jsonl"), false,
            new UTF8Encoding(false)) { AutoFlush = true };
        await using var refreshWriter = new StreamWriter(Path.Combine(runDir, "refresh-actions.jsonl"), false,
            new UTF8Encoding(false)) { AutoFlush = true };
        var openingByAttempt = new Dictionary<int, Task<OpeningRecognitionResult>>();
        var openingAgeByAttempt = new Dictionary<int, Stopwatch>();
        var refreshCounts = new Dictionary<(int Attempt, int Round), (int Count, bool Exact)>();
        using var runtime = new DecisionJsRuntime();
        await foreach (var item in reader.ReadAllAsync())
        {
            var responseClock = Stopwatch.StartNew();
            var failedRequestId = -1;
            var failedMoney = -1;
            try
            {
                using var observation = JsonDocument.Parse(item.Details);
                var details = observation.RootElement;
                if (item.Kind == "StrongholdShopDecisionOutcome")
                {
                    await executionWriter.WriteLineAsync(JsonSerializer.Serialize(ShopExecution.Observe(details)));
                    continue;
                }
                if (item.Kind == "StrongholdRefreshAction")
                {
                    var refreshAttempt = 0;
                    var refreshRound = 0;
                    var refreshResult = "invalid_event";
                    var valid = details.TryGetProperty("schemaVersion", out var schema) && schema.TryGetInt32(out var version) && version == 1 &&
                        details.TryGetProperty("attempt", out var refreshAttemptField) && refreshAttemptField.TryGetInt32(out refreshAttempt) && refreshAttempt > 0 &&
                        details.TryGetProperty("round", out var refreshRoundField) && refreshRoundField.TryGetInt32(out refreshRound) && refreshRound > 0 &&
                        details.TryGetProperty("result", out var refreshResultField) && refreshResultField.ValueKind == JsonValueKind.String &&
                        (refreshResult = refreshResultField.GetString() ?? "invalid_event") is "executed" or "failed" or "unconfirmed";
                    int? count = null;
                    if (valid)
                    {
                        var key = (refreshAttempt, refreshRound);
                        var previous = refreshCounts.GetValueOrDefault(key, (0, true));
                        var next = (previous.Item1 + (refreshResult == "executed" ? 1 : 0),
                            previous.Item2 && refreshResult == "executed");
                        refreshCounts[key] = next;
                        if (next.Item2) count = next.Item1;
                    }
                    await refreshWriter.WriteLineAsync(JsonSerializer.Serialize(new { at = DateTimeOffset.UtcNow,
                        status = valid ? refreshResult : "invalid_event", confirmedRoundRefreshes = count,
                        observation = details }));
                    continue;
                }
                if (item.Kind == "StrongholdOpeningFrame")
                {
                    var attemptNo = details.GetProperty("attempt").GetInt32();
                    var relative = details.GetProperty("relativePath").GetString() ?? "";
                    var expected = $"debug/stronghold/opening-{attemptNo}.png";
                    if (!openingByAttempt.TryGetValue(attemptNo, out var previous) ||
                        previous.IsCompleted && (!previous.IsCompletedSuccessfully || previous.Result.Status != "recognized"))
                    {
                        openingAgeByAttempt[attemptNo] = Stopwatch.StartNew();
                        openingByAttempt[attemptNo] = ReadOpeningFrameAsync(attemptNo, relative == expected,
                            Path.Combine(maaUserDir, relative.Replace('/', Path.DirectorySeparatorChar)), runDir,
                            dataDirectory, recognizerPath);
                    }
                    continue;
                }
                var attempt = details.TryGetProperty("attempt", out var attemptValue) ? attemptValue.GetRawText() : "null";
                var round = details.TryGetProperty("round", out var roundValue) ? roundValue.GetRawText() : "null";
                var attemptNumber = details.TryGetProperty("attempt", out var attemptField) && attemptField.TryGetInt32(out var number)
                    ? number : -1;
                var roundNumber = details.TryGetProperty("round", out var roundField) && roundField.TryGetInt32(out var currentRound)
                    ? currentRound : -1;
                var confirmedRoundRefreshes = attemptNumber > 0 && roundNumber > 0 &&
                    refreshCounts.TryGetValue((attemptNumber, roundNumber), out var refreshState) && refreshState.Exact
                    ? refreshState.Count : (int?)null;
                var requestId = -1;
                var hasRequest = details.TryGetProperty("decisionRequestId", out var requestValue) &&
                    requestValue.TryGetInt32(out requestId) && requestId > 0;
                if (hasRequest)
                {
                    failedRequestId = requestId;
                    if (details.TryGetProperty("money", out var moneyValue) && moneyValue.ValueKind == JsonValueKind.Number &&
                        moneyValue.TryGetInt32(out var money)) failedMoney = money;
                }
                var stage = details.TryGetProperty("stage", out var stageValue) ? stageValue.GetString() : null;
                var openingStatus = "frame_not_reported";
                var openingWaitMs = 0L;
                var openingFrameAgeMs = openingAgeByAttempt.TryGetValue(attemptNumber, out var openingAge)
                    ? (long?)openingAge.ElapsedMilliseconds : null;
                if (openingByAttempt.TryGetValue(attemptNumber, out var openingTask))
                {
                    if (hasRequest && !openingTask.IsCompleted)
                    {
                        var wait = Stopwatch.StartNew();
                        await Task.WhenAny(openingTask, Task.Delay(OpeningJoinWaitMs));
                        openingWaitMs = wait.ElapsedMilliseconds;
                    }
                    openingStatus = openingTask.IsCompletedSuccessfully ? openingTask.Result.Status
                        : openingTask.IsCompleted ? "recognizer_error"
                        : hasRequest ? "opening_pending_timeout" : "opening_pending";
                }
                using var opening = openingTask is { IsCompletedSuccessfully: true } &&
                    openingTask.Result.Json is { } openingJson
                        ? JsonDocument.Parse(openingJson) : null;
                var canCompare = ShopObservationBridge.TryBuild(details, dataDirectory, out var input, out var missing,
                    opening?.RootElement, confirmedRoundRefreshes);
                if (openingStatus == "opening_pending_timeout")
                {
                    missing = ["开局识别还没完成，本次买牌退回 MAA 原流程。", ..missing];
                    canCompare = false;
                }
                var decision = canCompare ? JsonNode.Parse(runtime.Evaluate(input)) : null;
                string? handoff = null;
                if (hasRequest)
                {
                    handoff = await WriteShopDecisionAsync(maaUserDir, requestId, details, decision, missing);
                    ShopExecution.RecordResponse(requestId, handoff);
                }
                await writer.WriteLineAsync(JsonSerializer.Serialize(new
                {
                    at = DateTimeOffset.UtcNow, attempt, round, stage, openingStatus, openingWaitMs, openingFrameAgeMs,
                    confirmedRoundRefreshes,
                    responseMs = responseClock.ElapsedMilliseconds,
                    status = handoff is null ? canCompare ? "diagnostic_only" : "needs_read"
                        : handoff == "none" ? "fallback" : $"handoff_{handoff}",
                    missing, observation = details, decision
                }));
            }
            catch (Exception ex)
            {
                var fallbackWritten = false;
                if (failedRequestId > 0)
                {
                    try
                    {
                        await WriteShopDecisionFileAsync(maaUserDir, failedRequestId, "none", failedMoney,
                            null, null, null, "本地商店决策出错，已交给 MAA 原流程");
                        ShopExecution.RecordResponse(failedRequestId, "none");
                        fallbackWritten = true;
                    }
                    catch (Exception writeError)
                    {
                        await writer.WriteLineAsync(JsonSerializer.Serialize(new { at = DateTimeOffset.UtcNow,
                            status = "fallback_write_error", decisionRequestId = failedRequestId,
                            responseMs = responseClock.ElapsedMilliseconds, error = writeError.Message }));
                    }
                }
                await writer.WriteLineAsync(JsonSerializer.Serialize(new { at = DateTimeOffset.UtcNow,
                    status = "replay_error", decisionRequestId = failedRequestId, fallbackWritten,
                    responseMs = responseClock.ElapsedMilliseconds, error = ex.Message }));
            }
        }
        foreach (var (attempt, openingTask) in openingByAttempt)
        {
            OpeningRecognitionResult result;
            try { result = await openingTask; }
            catch (Exception ex)
            {
                result = new(attempt, "recognizer_error:" + ex.GetType().Name, "", null, null,
                    DateTimeOffset.UtcNow, -1);
            }
            await openingWriter.WriteLineAsync(JsonSerializer.Serialize(new { at = result.FinishedAt,
                attempt = result.Attempt, status = result.Status, recognitionMs = result.RecognitionMs,
                frame = result.Frame, result = result.ResultPath }));
        }
        File.WriteAllText(Path.Combine(runDir, "shop-execution-summary.json"),
            JsonSerializer.Serialize(ShopExecution.ToReport(), new JsonSerializerOptions { WriteIndented = true }));
    }

    private sealed record OpeningRecognitionResult(int Attempt, string Status, string Frame, string? ResultPath,
        string? Json, DateTimeOffset FinishedAt, long RecognitionMs);

    private static async Task<OpeningRecognitionResult> ReadOpeningFrameAsync(int attempt, bool expectedPath,
        string imagePath, string runDir, string dataDirectory, string? recognizerPath)
    {
        var clock = Stopwatch.StartNew();
        string? resultPath = null;
        string? json = null;
        var status = "invalid_frame_path";
        if (attempt > 0 && expectedPath)
        {
            var outputPath = Path.Combine(runDir, $"opening-recognition-{attempt}.json");
            var recognizer = recognizerPath ?? Path.Combine(AppContext.BaseDirectory, "recognizer", "OpeningRecognizer.exe");
            status = await RecognizeOpeningAsync(recognizer, imagePath, outputPath, dataDirectory);
            if (status == "recognized")
            {
                try
                {
                    json = await File.ReadAllTextAsync(outputPath);
                    using var checkedResult = JsonDocument.Parse(json);
                    resultPath = outputPath;
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
                { status = "recognition_result_invalid"; json = null; }
            }
        }
        return new(attempt, status, imagePath, resultPath, json, DateTimeOffset.UtcNow, clock.ElapsedMilliseconds);
    }

    private static async Task<string> WriteShopDecisionAsync(string maaUserDir, int requestId, JsonElement observation,
        JsonNode? decision, string[] missing)
    {
        var kind = "none";
        int? slot = null;
        string? name = null;
        int? cost = null;
        var money = observation.TryGetProperty("money", out var balance) && balance.TryGetInt32(out var funds)
            ? funds : -1;
        var stageName = observation.TryGetProperty("stage", out var stage) ? stage.GetString() : null;
        var carryStrategy = observation.TryGetProperty("strategy", out var strategy) &&
            strategy.ValueKind == JsonValueKind.String && strategy.GetString() == "利滚利";
        if (missing.Length == 0 && (stageName is "maxed" or "opening" or "beforePromotion" or "beforeUpgrade" or "afterUpgrade") &&
            decision?["choices"] is JsonArray { Count: > 0 } choices)
        {
            // Opening must fill the field. Other phases honor the top-ranked
            // operation; an unsupported action falls back instead of quietly
            // executing a lower-ranked buy.
            var first = stageName == "opening"
                ? choices.OfType<JsonObject>().FirstOrDefault(choice => choice["kind"]?.GetValue<string>() == "buy")
                : choices[0] as JsonObject;
            if (first is not null)
            {
                var chosen = first["kind"]?.GetValue<string>();
                var decisionHasMissing = decision?["missing"] is JsonArray decisionGaps && decisionGaps.Count > 0;
                // Opening must always put a unit on the field. A settled
                // after-upgrade hold also stops native extra purchases.
                if (!decisionHasMissing &&
                    (stageName is "maxed" or "afterUpgrade" || carryStrategy && stageName == "beforeUpgrade") && chosen == "hold")
                    kind = "hold";
                if (stageName == "beforeUpgrade" && carryStrategy && chosen == "upgrade") kind = "upgrade";
                if ((stageName is "maxed" or "afterUpgrade") && chosen == "refresh" &&
                    !choices.OfType<JsonObject>().Any(choice => choice["kind"]?.GetValue<string>() is "buy" or "upgrade") &&
                    first["cost"] is JsonValue refreshCostValue && refreshCostValue.TryGetValue<int>(out var chosenRefreshCost) &&
                    observation.TryGetProperty("refreshCost", out var observedRefreshCost) &&
                    observedRefreshCost.TryGetInt32(out var currentRefreshCost) &&
                    currentRefreshCost == chosenRefreshCost && chosenRefreshCost >= 0 && chosenRefreshCost <= money)
                {
                    kind = "refresh";
                    cost = chosenRefreshCost;
                }
                if (stageName != "beforeUpgrade" && chosen == "buy" && first["shopSlot"] is JsonValue slotValue &&
                    slotValue.TryGetValue<int>(out var chosenSlot) && first["cost"] is JsonValue costValue &&
                    costValue.TryGetValue<int>(out var chosenCost) &&
                    observation.TryGetProperty("observedCards", out var cards) && cards.ValueKind == JsonValueKind.Array)
                {
                    var card = cards.EnumerateArray().FirstOrDefault(item =>
                        item.TryGetProperty("shopSlot", out var cardSlot) && cardSlot.GetInt32() == chosenSlot);
                    var cardName = card.ValueKind == JsonValueKind.Object &&
                        card.TryGetProperty("operator", out var candidateName) && candidateName.ValueKind == JsonValueKind.String
                            ? candidateName.GetString() : null;
                    var eligibleThird = stageName != "beforePromotion" || cardName is not null &&
                        observation.TryGetProperty("level", out var levelValue) && levelValue.TryGetInt32(out var observedLevel) && observedLevel == 5 &&
                        observation.TryGetProperty("upgradeCost", out var upgradeValue) && upgradeValue.TryGetInt32(out _) &&
                        observation.TryGetProperty("board", out var boardValue) &&
                        boardValue.ValueKind == JsonValueKind.Object &&
                        boardValue.TryGetProperty("purchases", out var purchaseValue) && purchaseValue.ValueKind == JsonValueKind.Array &&
                        purchaseValue.EnumerateArray().Any(row => row.TryGetProperty("operator", out var heldName) &&
                            heldName.ValueKind == JsonValueKind.String && heldName.GetString() == cardName &&
                            row.TryGetProperty("unmerged", out var heldCount) && heldCount.TryGetInt32(out var count) &&
                            count == (cardName == "星极" ? 1 : 2));
                    if (eligibleThird && card.ValueKind == JsonValueKind.Object &&
                        card.TryGetProperty("operator", out var operatorName) &&
                        card.TryGetProperty("cost", out var cardCost) && cardCost.GetInt32() == chosenCost &&
                        card.GetProperty("status").GetString() == "namedOperator" &&
                        (stageName == "maxed" || chosenCost > 0))
                    {
                        kind = "buy";
                        slot = chosenSlot;
                        name = operatorName.GetString();
                        cost = chosenCost;
                    }
                }
            }
        }
        await WriteShopDecisionFileAsync(maaUserDir, requestId, kind, money, slot, name, cost,
            kind == "none" ? missing.FirstOrDefault() ?? "当前建议不适合自动执行" : null);
        return kind;
    }

    private static async Task WriteShopDecisionFileAsync(string maaUserDir, int requestId, string kind, int money,
        int? slot, string? name, int? cost, string? reason)
    {
        var directory = Path.Combine(maaUserDir, "debug", "stronghold", "decisions");
        Directory.CreateDirectory(directory);
        var target = Path.Combine(directory, $"{requestId}.json");
        var temp = target + ".writing";
        await File.WriteAllTextAsync(temp, JsonSerializer.Serialize(new
        {
            schemaVersion = 1, decisionRequestId = requestId, kind, money,
            shopSlot = slot, @operator = name, cost,
            reason
        }));
        File.Move(temp, target, true);
    }

    private static async Task<string> RecognizeOpeningAsync(string recognizer, string imagePath, string outputPath,
        string dataDirectory)
    {
        if (!File.Exists(imagePath)) return "frame_missing";
        if (!File.Exists(recognizer)) return "recognizer_missing";
        if (!Directory.Exists(Path.Combine(dataDirectory, "model", "ocr"))) return "ocr_model_missing";
        using var process = new Process { StartInfo = new ProcessStartInfo(recognizer)
        {
            UseShellExecute = false, CreateNoWindow = true
        } };
        process.StartInfo.ArgumentList.Add(imagePath);
        process.StartInfo.ArgumentList.Add(outputPath);
        process.StartInfo.ArgumentList.Add(dataDirectory);
        try
        {
            if (!process.Start()) return "recognizer_start_failed";
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(45));
            try { await process.WaitForExitAsync(timeout.Token); }
            catch (OperationCanceledException)
            {
                process.Kill(entireProcessTree: true);
                return "recognizer_timeout";
            }
            if (!File.Exists(outputPath)) return "recognition_result_missing";
            return process.ExitCode == 0 ? "recognized" : "recognition_incomplete";
        }
        catch (Exception ex) when (ex is IOException or InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            return "recognizer_error:" + ex.GetType().Name;
        }
    }

    private static IntPtr FindArknightsWindow()
    {
        IntPtr selected = IntPtr.Zero;
        long area = 0;
        Native.EnumWindows((window, _) =>
        {
            if (!Native.IsWindowVisible(window)) return true;
            var title = new StringBuilder(256);
            Native.GetWindowText(window, title, title.Capacity);
            if (title.ToString() != "明日方舟" || !Native.GetClientRect(window, out var rect)) return true;
            var size = (long)(rect.Right - rect.Left) * (rect.Bottom - rect.Top);
            if (size > area) { selected = window; area = size; }
            return true;
        }, IntPtr.Zero);
        return selected;
    }

    private sealed record Options(bool PrepareOnly, bool ExternalShop, string? WorkDir, string? MaaDir,
        int Runs, int Attempts, int Target)
    {
        public static Options Parse(string[] args)
        {
            var prepare = false;
            var externalShop = false;
            string? workDir = null;
            string? maaDir = null;
            var runs = 60;
            var attempts = 0;
            var target = 6;
            for (var i = 0; i < args.Length; i++)
            {
                if (args[i] == "--prepare-only") { prepare = true; continue; }
                if (args[i] == "--external-shop") { externalShop = true; continue; }
                if (i + 1 >= args.Length) throw new ArgumentException($"参数 {args[i]} 缺少值。");
                var next = args[++i];
                switch (args[i - 1])
                {
                    case "--work-dir": workDir = next; break;
                    case "--maa-dir": maaDir = next; break;
                    case "--runs": runs = int.Parse(next); break;
                    case "--attempts": attempts = int.Parse(next); break;
                    case "--target": target = int.Parse(next); break;
                    default: throw new ArgumentException($"未知参数：{args[i - 1]}");
                }
            }
            if (runs is < 1 or > 200 || attempts is < 0 or > 500 || target is not (3 or 6))
                throw new ArgumentException("局数或角标目标超出范围。");
            return new(prepare, externalShop, workDir, maaDir, runs, attempts, target);
        }
    }

    private static class Native
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        public delegate void Callback(int id, IntPtr details, IntPtr custom);
        [UnmanagedFunctionPointer(CallingConvention.Winapi)]
        public delegate bool EnumWindowsProc(IntPtr window, IntPtr param);
        [StructLayout(LayoutKind.Sequential)]
        public struct Rect { public int Left, Top, Right, Bottom; }
        [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc callback, IntPtr param);
        [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr window, StringBuilder text, int size);
        [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr window, out Rect rect);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern bool SetDllDirectory(string path);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstSetUserDir([MarshalAs(UnmanagedType.LPUTF8Str)] string path);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstLoadResource([MarshalAs(UnmanagedType.LPUTF8Str)] string path);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern IntPtr AsstGetVersion();
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern IntPtr AsstCreateEx(Callback callback, IntPtr custom);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern void AsstDestroy(IntPtr handle);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern int AsstAsyncAttachWindow(IntPtr handle, IntPtr window, ulong screenshot, ulong mouse, ulong keyboard, byte block);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstConnected(IntPtr handle);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern int AsstAppendTask(IntPtr handle, [MarshalAs(UnmanagedType.LPUTF8Str)] string type, [MarshalAs(UnmanagedType.LPUTF8Str)] string parameters);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstStart(IntPtr handle);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstStop(IntPtr handle);
        [DllImport("MaaCore", CallingConvention = CallingConvention.StdCall)] public static extern byte AsstRunning(IntPtr handle);
    }
}
