using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Interop;
using ASPAssistant.Core.Interop;
using Microsoft.Win32;

namespace StrongholdAssistant.Host;

public sealed partial class HostApi
{
    private readonly AdviceDiagnostics _adviceDiagnostics = new();

    private DiagnosticsStore _diagnostics = null!;

    internal void RecordAdvicePost(string name, object? value)
    {
        if (name == "shopAdvice" && value is ShopAdvice a)
        {
            var f = a.Facts;
            var state = f is null && a.Action is null && a.MissingInputs.Length == 0 ? "撤回"
                : $"动作={a.Action?.Kind ?? "无"} 缺项={string.Join(",", a.MissingInputs)} 货架完整={f?.ShelfComplete} 名单有效={f?.RosterFresh} 有追踪目标={f?.TargetLineupId != null} 目标牌数={f?.RouteCards.Length}";
            _adviceDiagnostics.Record("商店已送WebView", f?.Round ?? Match.Economy?.Round, state);
        }
        else if (name == "placement")
        {
            var plan = value as ASPAssistant.Core.Placement.PlacementResult;
            _adviceDiagnostics.Record("摆位已送WebView", Match.Economy?.Round,
                plan is null ? "撤回" : $"移动数={plan.Moves.Length} 待确认格数={plan.Skipped.Length}");
        }
    }

    public string ReportRecognitionFailure(byte[]? screenshot, string reason, double? scale, string[] steps)
    {
        try { return _diagnostics.SaveFailure(screenshot, reason, Connection.Source, scale, steps); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or System.Runtime.InteropServices.ExternalException)
        {
            ASPAssistant.Core.AppLogger.Error("Diagnostics", "保存失败现场失败", ex);
            return DiagnosticsStore.Redact(reason + "\n诊断保存失败: " + ex.Message + "\n" + string.Join('\n', steps));
        }
    }

    public async Task<string?> ExportDiagnosticsAsync()
    {
        var dialog = new SaveFileDialog
        {
            Filter = "ZIP (*.zip)|*.zip", DefaultExt = ".zip",
            InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
            FileName = $"高效雅雅-诊断-{DateTime.Now:yyyyMMdd-HHmmss}.zip"
        };
        if (dialog.ShowDialog(DialogOwner) != true) return null;
        var system = ReadDiagnosticSystem();
        var boardFrame = GetDiagnosticBoardFrame();
        await Task.Run(() => _diagnostics.Export(dialog.FileName, Settings, Connection, system, boardFrame));
        return dialog.FileName;
    }

    private async Task<object> DiagnosePcFrameAsync(CancellationToken token)
    {
        var windows = User32.EnumerateArknightsWindows().Select(w => new
        {
            handle = w.Handle.ToInt64(), w.Visible, w.ClientWidth, w.ClientHeight
        }).ToArray();
        var connection = _controlCapture?.Connection;
        var state = connection?.State;
        var bound = state?.Window.ToInt64() ?? 0;
        var binding = new { source = state?.Source, handle = bound, problem = state?.Problem };
        object Report(string stage, string? reason = null, object? frame = null, object? menu = null)
            => new { windows, binding, stage, reason, frame, menu };

        if (windows.Length == 0) return Report("discovery", "没有检测到游戏窗口");
        if (connection == null || state?.Source != "pc" || state.Problem != null ||
            bound == 0 || !windows.Any(w => w.handle == bound))
            return Report("binding", "候选窗口与当前 PC 连接未对应");
        token.ThrowIfCancellationRequested();
        // Sample the selected handle only. No desktop capture, focus change or input.
        using var bitmap = connection.WindowCapture.Capture(state.Window);
        if (connection.State.Source != "pc" || connection.State.Window != state.Window)
            return Report("binding", "采集期间目标变化");
        if (bitmap == null)
            return Report("capture", connection.WindowCapture.LastFallbackReason ?? "窗口截图未返回可用帧");
        var frame = new { bitmap.Width, bitmap.Height, receivedAt = DateTimeOffset.UtcNow };
        if (RecognitionError is { } failure) return Report("recognition", failure, frame);
        using var stream = new MemoryStream();
        bitmap.Save(stream, System.Drawing.Imaging.ImageFormat.Png);
        token.ThrowIfCancellationRequested();
        try
        {
            using var ocr = new ASPAssistant.Core.Services.MaaOcrEngine(Path.Combine(ASPAssistant.Core.PackageLayout.Root, "data"));
            var page = await ASPAssistant.Core.Control.MenuPages.IdentifyAsync(ocr, stream.ToArray());
            return Report(page.Page == "unknown" ? "recognition" : "recognized", frame: frame, menu: page);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            return Report("recognition", ex.GetType().Name, frame);
        }
    }

    internal object ReadDiagnosticSystem()
    {
        var hwnd = DialogOwner is null ? nint.Zero : new WindowInteropHelper(DialogOwner).Handle;
        using var host = System.Diagnostics.Process.GetCurrentProcess();
        return new
        {
            version = typeof(HostApi).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion,
            windows = RuntimeInformation.OSDescription,
            adviceTransitions = _adviceDiagnostics.Snapshot(),
            detectedTheme = _detectedTheme,
            configuredTheme = Settings.GameTheme,
            dpi = hwnd == 0 ? 96 : User32.GetWindowDpiScale(hwnd) * 96,
            monitors = DiagnosticMonitors.Read(),
            dpiAwareness = User32.DescribeDpiAwareness(User32.GetDpiAwarenessContextForProcess(host.Handle)),
            memory = DiagnosticMemory.Read(host),
            windowSnapshot = (DialogOwner as MainWindow)?.ReadDiagnosticWindows(),
            roundEnemyPanel = EnemyPanelStats,
            capture = (DialogOwner as MainWindow)?.ReadDiagnosticCapture(),
            gameWindows = User32.EnumerateArknightsWindows().Select(window => new
            {
                handle = window.Handle.ToInt64(),
                className = User32.GetWindowClass(window.Handle),
                visible = window.Visible,
                minimized = User32.IsIconic(window.Handle),
                clientWidth = window.ClientWidth,
                clientHeight = window.ClientHeight,
                processName = ReadWindowProcessName(window.Handle)
            }).ToArray()
        };
    }

    private static string? ReadWindowProcessName(nint hwnd)
    {
        User32.GetWindowThreadProcessId(hwnd, out var processId);
        if (processId == 0) return null;
        try
        {
            using var process = System.Diagnostics.Process.GetProcessById((int)processId);
            return process.ProcessName;
        }
        // 枚举后进程可能退出，或系统拒绝访问；保留其余窗口信息。
        catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            return null;
        }
    }
}

internal static class DiagnosticMonitors
{
    private delegate bool MonitorCallback(nint monitor, nint dc, ref RECT rect, nint data);
    [DllImport("user32.dll")] private static extern bool EnumDisplayMonitors(nint dc, nint clip, MonitorCallback callback, nint data);
    [DllImport("shcore.dll")] private static extern int GetDpiForMonitor(nint monitor, int type, out uint x, out uint y);
    public static object[] Read()
    {
        var monitors = new List<object>();
        EnumDisplayMonitors(0, 0, (nint monitor, nint dc, ref RECT rect, nint data) =>
        {
            var info = new User32.MONITORINFO { cbSize = Marshal.SizeOf<User32.MONITORINFO>() };
            if (!User32.GetMonitorInfo(monitor, ref info))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            Marshal.ThrowExceptionForHR(GetDpiForMonitor(monitor, 0, out var x, out var y));
            monitors.Add(new { left = rect.Left, top = rect.Top, width = rect.Width, height = rect.Height,
                dpiX = x, dpiY = y, primary = (info.dwFlags & 1) != 0 });
            return true;
        }, 0);
        return monitors.ToArray();
    }
}
