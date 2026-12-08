using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace StrongholdAssistant.Host;

internal static class DiagnosticMemory
{
    public static object Read(Process host) => new { host = ReadHost(host), webView2 = ReadWebView2(host.Id) };

    private static object? ReadHost(Process host)
    {
        try
        {
            var gc = GC.GetGCMemoryInfo();
            return new
            {
                processId = host.Id,
                workingSetBytes = host.WorkingSet64,
                privateBytes = host.PrivateMemorySize64,
                managedHeapBytes = GC.GetTotalMemory(false),
                gcCommittedBytes = gc.TotalCommittedBytes,
                pinnedObjectsAtLastGc = gc.PinnedObjectsCount,
                handleCount = host.HandleCount,
                gdiObjects = GetGuiResources(host.Handle, 0),
                userObjects = GetGuiResources(host.Handle, 1)
            };
        }
        catch (Exception ex) when (ex is Win32Exception or InvalidOperationException)
        {
            return null;
        }
    }

    internal static IEnumerable<int> WebView2Descendants(int hostId, IEnumerable<(int Id, int ParentId)> webViews)
    {
        // 宿主也能启动另一个助手配置，只沿本宿主直接启动的 WebView2 进程树向下走。
        var children = webViews.ToLookup(p => p.ParentId);
        var pending = new Stack<int>();
        pending.Push(hostId);
        while (pending.TryPop(out int parent))
            foreach (var child in children[parent])
            {
                pending.Push(child.Id);
                yield return child.Id;
            }
    }

    private sealed record ProcessMemory(int ProcessId, long? WorkingSetBytes, long? PrivateBytes);

    private static object? ReadWebView2(int hostId)
    {
        // 一次进程树快照包含主界面、登录窗口等不同 WebView2 环境，仅查询本宿主后代的内存。
        using var snapshot = CreateToolhelp32Snapshot(2, 0);
        var entry = new ProcessEntry32 { Size = (uint)Marshal.SizeOf<ProcessEntry32>() };
        if (snapshot.IsInvalid || !Process32FirstW(snapshot, ref entry)) return null;
        List<(int Id, int ParentId)> webViews = [];
        do
        {
            if (string.Equals(entry.ExeFile, "msedgewebview2.exe", StringComparison.OrdinalIgnoreCase))
                webViews.Add((entry.ProcessId, entry.ParentId));
        } while (Process32NextW(snapshot, ref entry));
        if (Marshal.GetLastWin32Error() != 18) return null; // ERROR_NO_MORE_FILES

        List<ProcessMemory> processes = [];
        foreach (int id in WebView2Descendants(hostId, webViews))
        {
            try
            {
                using var child = Process.GetProcessById(id);
                processes.Add(new(id, child.WorkingSet64, child.PrivateMemorySize64));
            }
            catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or Win32Exception)
            {
                // 进程可能已退出或拒绝访问，保留快照数量和其余可读进程。
                processes.Add(new(id, null, null));
            }
        }
        return new
        {
            processCount = processes.Count,
            measuredCount = processes.Count(p => p.PrivateBytes.HasValue),
            workingSetBytes = processes.Sum(p => p.WorkingSetBytes),
            privateBytes = processes.Sum(p => p.PrivateBytes),
            processes
        };
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct ProcessEntry32
    {
        public uint Size, Usage;
        public int ProcessId;
        public nuint DefaultHeapId;
        public uint ModuleId, Threads;
        public int ParentId, Priority;
        public uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string ExeFile;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeFileHandle CreateToolhelp32Snapshot(uint flags, uint processId);
    [DllImport("kernel32.dll", SetLastError = true, ExactSpelling = true)]
    private static extern bool Process32FirstW(SafeFileHandle snapshot, ref ProcessEntry32 entry);
    [DllImport("kernel32.dll", SetLastError = true, ExactSpelling = true)]
    private static extern bool Process32NextW(SafeFileHandle snapshot, ref ProcessEntry32 entry);
    [DllImport("user32.dll")]
    private static extern uint GetGuiResources(nint process, uint flags);
}
