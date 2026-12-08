using ASPAssistant.Core.Interop;
using ASPAssistant.Core.Services;
using StrongholdAssistant.Host;
using System.Runtime.ExceptionServices;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Threading;

namespace StrongholdAssistant.Tests.Services;

public sealed class CaptureVisibilityTests
{
    [Theory]
    [InlineData(1800, false, true)]
    [InlineData(1920, false, false)]
    [InlineData(1800, true, false)]
    [InlineData(1920, true, false)]
    public void HideOnlyExpandedOverlappingSidebar(int left, bool collapsed, bool expected)
    {
        var client = new RECT { Left = 0, Top = 0, Right = 1920, Bottom = 1080 };
        var sidebar = new RECT { Left = left, Top = 100, Right = left + 380, Bottom = 900 };
        Assert.Equal(expected, WindowGeometry.ShouldHideForCapture(sidebar, client, collapsed));
    }

    [Theory]
    [InlineData(WindowState.Normal, false)]
    [InlineData(WindowState.Maximized, false)]
    [InlineData(WindowState.Maximized, true)]
    public void CaptureReleasesCloakWithoutActivatingOrResizing(WindowState state, bool fail)
    {
        Exception? failure = null;
        var thread = new Thread(() =>
        {
            var window = new Window { ShowActivated = false, ShowInTaskbar = false,
                Left = -32000, Top = -32000, Width = 32, Height = 32 };
            try
            {
                // 普通窗口显示在屏幕外，最大化窗口仅创建句柄，均不占用前台。
                var hwnd = new WindowInteropHelper(window).EnsureHandle();
                window.WindowState = state;
                if (state == WindowState.Normal) window.Show();
                bool showActivated = state == WindowState.Maximized && !fail;
                window.ShowActivated = showActivated;
                var cloak = new CaptureWindowCloak();
                byte[] frame = [1, 2, 3];
                Task<byte[]?> Capture()
                {
                    Assert.True(IsCloakedByApp(hwnd));
                    return fail ? Task.FromException<byte[]?>(new IOException()) : Task.FromResult<byte[]?>(frame);
                }
                var result = cloak.CaptureAsync(hwnd, Capture);
                if (fail) Assert.Throws<IOException>(() => result.GetAwaiter().GetResult());
                else Assert.Same(frame, result.GetAwaiter().GetResult());
                Assert.False(IsCloakedByApp(hwnd));
                Assert.Equal(state, window.WindowState);
                Assert.Equal(state == WindowState.Normal, window.IsVisible);
                Assert.Equal(showActivated, window.ShowActivated);
                Assert.False(window.IsActive);
            }
            catch (Exception ex) { failure = ex; }
            finally
            {
                window.Close();
                Dispatcher.CurrentDispatcher.InvokeShutdown();
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();
        if (failure is not null) ExceptionDispatchInfo.Capture(failure).Throw();
    }

    private static bool IsCloakedByApp(IntPtr hwnd)
    {
        const int DWMWA_CLOAKED = 14, DWM_CLOAKED_APP = 1;
        DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, out int flags, sizeof(int));
        return (flags & DWM_CLOAKED_APP) != 0;
    }

    [DllImport("dwmapi.dll", PreserveSig = false)]
    private static extern void DwmGetWindowAttribute(IntPtr hwnd, int attribute, out int value, int size);
}
