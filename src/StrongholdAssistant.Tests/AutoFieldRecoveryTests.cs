using System.Reflection;
using ASPAssistant.Core.Services;
using Moq;
using StrongholdAssistant.Host;

namespace StrongholdAssistant.Tests;

public sealed class AutoFieldRecoveryTests
{
    [Fact]
    public async Task UnresolvedRosterCanRetryAfterInitialAttemptsAreSpent()
    {
        string directory = Directory.CreateTempSubdirectory().FullName;
        try
        {
            string data = Path.Combine(AppContext.BaseDirectory, "data");
            var api = await HostApi.CreateAsync(data, directory);
            var ocr = new Mock<IOcrEngine>().Object;
            api.CreateShopReader(ocr);
            api.InitializeField(data, ocr);
            const BindingFlags flags = BindingFlags.Instance | BindingFlags.NonPublic;
            void Set(string name, object? value) => typeof(HostApi).GetField(name, flags)!.SetValue(api, value);
            Set("_phase", "rest");
            Set("_autoFieldCandidateRound", 1);
            Set("_autoFieldCandidateFrames", 1);
            Set("_autoFieldAttempts", 6);
            Set("_autoFieldLastAttempt", DateTimeOffset.UtcNow - TimeSpan.FromSeconds(11));
            var arguments = new object?[] { new EconomyReading(1, 4, 1, 5, true), true, null };
            var due = (bool)typeof(HostApi).GetMethod("AutoFieldDue", flags)!.Invoke(api, arguments)!;
            Assert.True(due);
            Assert.Equal("低频等待重新识别", arguments[2]);
        }
        finally { Directory.Delete(directory, true); }
    }
}
