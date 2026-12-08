using System.Runtime.InteropServices;

namespace StrongholdAssistant.Host;

// 截屏时仅让桌面合成器藏起主窗口。解除遮蔽无需激活或还原最大化窗口，
// 截屏期间用户主动最小化、隐藏或关闭窗口也不会被 Show() 撤销。
internal sealed class CaptureWindowCloak
{
    private const int DWMWA_CLOAK = 13;
    private int _captures;

    // 由窗口的 Dispatcher 调用。场上识别和盟约识别可以同时等待截图。
    internal async Task<byte[]?> CaptureAsync(IntPtr window, Func<Task<byte[]?>> capture)
    {
        if (_captures == 0) SetCloaked(window, true);
        _captures++;
        try { return await capture(); }
        finally
        {
            if (--_captures == 0) SetCloaked(window, false);
        }
    }

    private static void SetCloaked(IntPtr window, bool cloaked)
    {
        int value = cloaked ? 1 : 0;
        DwmSetWindowAttribute(window, DWMWA_CLOAK, ref value, sizeof(int));
    }

    [DllImport("dwmapi.dll", PreserveSig = false)]
    private static extern void DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
}
