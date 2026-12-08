using System.Drawing;
using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;
using ASPAssistant.Tests.Services;
using StrongholdAssistant.Host;

namespace StrongholdAssistant.Tests;

[Collection("Native OCR")]
public sealed class HudTransitionTests(EnemyRecognitionFixture fixture)
{
    [Fact]
    public async Task ShopCombatAndCollapsedBoardUseOnlyVisibleValues()
    {
        var economy = new EconomyReader(fixture.Engine, GameShopTheme.Closure);
        var hud = new CollectionHudReader(fixture.Engine);
        // These consecutive original frames are labeled in live398/truth.tsv.
        (string File, bool IsRest, int Round, int Hp, int? Gold, int? Level)[] frames = [
            ("live398/12.jpg", true, 1, 25, 0, 1),
            ("live398/13.jpg", false, 1, 25, null, null),
            ("live398/14.jpg", true, 2, 24, 5, 1),
            ("live398/15.jpg", true, 2, 24, 1, 2),
            ("live398/17.jpg", false, 2, 24, null, null),
            ("live398/18.jpg", true, 3, 24, 6, null)
        ];
        foreach (var row in frames)
        {
            var file = Path.Combine(AppContext.BaseDirectory, "TestData", row.File);
            using var bitmap = new Bitmap(file);
            var image = File.ReadAllBytes(file);
            var reading = await economy.ReadAsync(image, bitmap.Width, bitmap.Height);
            var vitals = await hud.ReadVitals(image, reading, GameShopTheme.Closure);
            Assert.Equal((row.IsRest, row.Round, row.Hp, row.Gold, row.Level),
                (reading.IsRest, reading.Round, vitals.Hp, vitals.Money, vitals.Level));
        }
    }

    [Theory]
    [InlineData("shop-closure-level12-20261203-first-shop.png", 4)]
    [InlineData("shop-closure-speedy-20261203-first-shop.png", 6)]
    public async Task BServer2801KeepsHpSeparateFromGold(string file, int gold)
    {
        var image = File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory, "TestData", file));
        var reading = await new EconomyReader(fixture.Engine, GameShopTheme.Closure).ReadAsync(image, 1920, 1080);
        var vitals = await new CollectionHudReader(fixture.Engine).ReadVitals(image, reading, GameShopTheme.Closure);
        Assert.Equal((true, 1, 40, gold), (reading.IsRest, reading.Round, vitals.Hp, vitals.Money));
    }
}
