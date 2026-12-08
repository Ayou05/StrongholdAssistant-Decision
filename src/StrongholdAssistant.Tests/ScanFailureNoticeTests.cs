using StrongholdAssistant.Host;

namespace StrongholdAssistant.Tests;

public class ScanFailureNoticeTests
{
    [Fact]
    public void BackgroundRepeatsStayQuietThroughDismissalUntilNewOpening()
    {
        var notices = new ScanFailureNotices();
        Assert.True(notices.ShouldShow("information", "本次信息未完整读出（核心 5）", true));
        Assert.False(notices.ShouldShow("information", "本次信息未完整读出（核心 6）", true));
        Assert.True(notices.ShouldShow("shop", "商店识别失败。\n第一帧", true));
        Assert.False(notices.ShouldShow("shop", "商店识别失败。\n另一帧", true));
        Assert.True(notices.ShouldShow("information", "本次信息未完整读出（核心 6）", false));
        Assert.False(notices.ShouldShow("information", "本次信息未完整读出（核心 6）", true));
        Assert.True(notices.ShouldShow("information", "未获取到可用的游戏画面", true));
        notices.StartMatch();
        Assert.True(notices.ShouldShow("shop", "商店识别失败。", true));
    }
}
