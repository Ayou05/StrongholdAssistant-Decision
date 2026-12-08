using StrongholdAssistant.Host;

namespace StrongholdAssistant.Tests;

public sealed class PrtsReferenceTests
{
    private static PrtsReferenceDocument Reference(long revision, string fetchedAt, string hash) =>
        new(1, $"test-{revision}", fetchedAt, hash,
            [new PrtsOperatorReference("op-test", null, "测试干员", [], 1, [], "", null, revision)]);

    [Fact]
    public void NewerPrtsPageWinsOverOldCacheEvenWhenItWasFetchedEarlier()
    {
        var staleCache = Reference(10, "2026-12-03T00:00:00Z", "stale");
        var bundled = Reference(11, "2026-12-02T00:00:00Z", "bundled");
        Assert.Same(bundled, HostApi.PreferredPrtsReference(staleCache, bundled));
        Assert.Same(bundled, HostApi.PreferredPrtsReference(bundled, staleCache));
    }

    [Fact]
    public void SamePageRevisionUsesLaterVerifiedCatalog()
    {
        var earlier = Reference(11, "2026-12-02T00:00:00Z", "earlier");
        var later = Reference(11, "2026-12-03T00:00:00Z", "later");
        Assert.Same(later, HostApi.PreferredPrtsReference(earlier, later));
    }

    [Fact]
    public void ANewerRevisionCannotSilentlyDropMostOfTheCatalog()
    {
        var full = Reference(11, "2026-12-02T00:00:00Z", "full") with
        {
            Operators = Enumerable.Range(0, 20).Select(i =>
                new PrtsOperatorReference($"op-{i}", null, $"干员{i}", [], 1, [], "", null, 11)).ToArray()
        };
        var truncated = Reference(12, "2026-12-03T00:00:00Z", "truncated") with
        {
            Operators = full.Operators.Take(17).ToArray()
        };
        Assert.Same(full, HostApi.PreferredPrtsReference(full, truncated));
    }

    [Fact]
    public void CatalogReaderChecksThePublishedContentDigest()
    {
        var path = Path.Combine(AppContext.BaseDirectory, "data", "prts_operator_reference.json");
        var text = File.ReadAllText(path);
        var reference = HostApi.ParsePrtsReference(text);
        Assert.NotNull(reference);
        Assert.Equal(144, reference.Operators.Length);
        Assert.Null(HostApi.ParsePrtsReference(text.Replace("卡达", "卡达改", StringComparison.Ordinal)));
    }

    [Fact]
    public async Task BundledPrtsReferenceIsReadableWithoutChangingRuntimeCatalog()
    {
        var user = Directory.CreateTempSubdirectory();
        try
        {
            var api = await HostApi.CreateAsync(Path.Combine(AppContext.BaseDirectory, "data"), user.FullName);
            var runtimeCount = api.Catalog.GetProperty("operators").GetArrayLength();
            var reference = await api.PrtsOperatorReferenceAsync(false);
            Assert.NotNull(reference);
            Assert.True(reference.Operators.Length >= 143);
            Assert.Contains(reference.Operators, entry => entry.Name == "折桠");
            Assert.Equal(runtimeCount, api.Catalog.GetProperty("operators").GetArrayLength());
        }
        finally { user.Delete(true); }
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task BackupCatalogIsUsedWhenPrimaryCannotSupplyVerifiedContent(bool invalidPrimary)
    {
        var text = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "data", "prts_operator_reference.json"));
        var local = Reference(0, "2026-12-01T00:00:00Z", "old");
        var primary = new Uri("https://primary.example/operators.json");
        var backup = new Uri("https://backup.example/operators.json");
        var called = new List<Uri>();
        var result = await HostApi.FetchPrtsReferenceAsync(local, [primary, backup], uri =>
        {
            called.Add(uri);
            if (uri == backup) return Task.FromResult(text);
            return invalidPrimary ? Task.FromResult("<html>bad response</html>")
                : Task.FromException<string>(new HttpRequestException("primary unavailable"));
        });
        Assert.Equal([primary, backup], called);
        Assert.Equal("updated", result.Reference?.UpdateCheck);
        Assert.Equal(text, result.SourceText);
        Assert.Equal(144, result.Reference?.Operators.Length);
    }

    [Fact]
    public async Task VerifiedPrimaryCatalogDoesNotFetchTheBackup()
    {
        var text = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "data", "prts_operator_reference.json"));
        var called = 0;
        var result = await HostApi.FetchPrtsReferenceAsync(null,
            [new Uri("https://primary.example/operators.json"), new Uri("https://backup.example/operators.json")],
            _ => { called++; return Task.FromResult(text); });
        Assert.Equal(1, called);
        Assert.Equal("updated", result.Reference?.UpdateCheck);
    }

    [Fact]
    public async Task BothSourcesFailWithoutDiscardingTheBundledCatalog()
    {
        var local = Reference(11, "2026-12-03T00:00:00Z", "bundled");
        var result = await HostApi.FetchPrtsReferenceAsync(local,
            [new Uri("https://primary.example/operators.json"), new Uri("https://backup.example/operators.json")],
            _ => Task.FromException<string>(new HttpRequestException("offline")));
        Assert.Same(local.Operators, result.Reference?.Operators);
        Assert.Equal("unavailable", result.Reference?.UpdateCheck);
        Assert.Null(result.SourceText);
    }
}
