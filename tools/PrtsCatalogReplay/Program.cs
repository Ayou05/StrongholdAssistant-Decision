using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using StrongholdAssistant.Host;

var liveSource = args.Contains("--live-source", StringComparer.Ordinal);
var text = File.ReadAllText(args.Where(arg => arg != "--live-source").Single());
var parsed = HostApi.ParsePrtsReference(text)
    ?? throw new Exception("当前 PRTS 图鉴未通过客户端完整性检查");
var rotated = parsed with { Operators = parsed.Operators.Select((op, index) =>
    index == 0 ? op with { ReviewStatus = "pending-rotation" } : op).ToArray() };
var rotationReadback = HostApi.ParsePrtsReference(HostApi.ReplayJson(rotated));
if (rotationReadback?.Operators[0].ReviewStatus != "pending-rotation")
    throw new Exception("客户端未保留轮替待审标记或图鉴摘要校验失败");
var tampered = text.Replace(parsed.Operators[0].Name, parsed.Operators[0].Name + "改", StringComparison.Ordinal);
if (HostApi.ParsePrtsReference(tampered) is not null)
    throw new Exception("客户端接受了内容改动但摘要未更新的图鉴");
var shortened = parsed with { FetchedAt = "2099-01-01T00:00:00Z",
    Operators = parsed.Operators.Take(parsed.Operators.Length - 20).ToArray() };
if (!ReferenceEquals(parsed, HostApi.PreferredPrtsReference(parsed, shortened)))
    throw new Exception("客户端用骤减的名册覆盖了现有图鉴");

var temporary = Directory.CreateTempSubdirectory("stronghold-prts-replay-");
try
{
    var install = Directory.CreateDirectory(Path.Combine(temporary.FullName, "install"));
    var user = Directory.CreateDirectory(Path.Combine(temporary.FullName, "user"));
    var previous = parsed with { ReleaseId = "previous", FetchedAt = "2026-01-01T00:00:00Z",
        Operators = parsed.Operators[..^1] };
    File.WriteAllText(Path.Combine(install.FullName, "prts_operator_reference.json"), HostApi.ReplayJson(previous));
    var api = HostApi.ForReplay(install.FullName, user.FullName);
    if ((await api.PrtsOperatorReferenceAsync(false))?.Operators.Length != parsed.Operators.Length - 1)
        throw new Exception("客户端未读到旧的随包图鉴");
    var updated = await FetchOnce(api, text);
    if (updated?.UpdateCheck != "updated" || updated.Operators.Length != parsed.Operators.Length)
        throw new Exception("客户端下载新图鉴失败");
    var cached = Path.Combine(user.FullName, "prts_operator_reference.json");
    var accepted = File.ReadAllText(cached);
    if (HostApi.ParsePrtsReference(accepted)?.Operators.Length != parsed.Operators.Length)
        throw new Exception("客户端未保存有效图鉴");
    if ((await FetchOnce(api, text))?.UpdateCheck != "current" || File.ReadAllText(cached) != accepted)
        throw new Exception("重复检查时不应重写同一份图鉴");
    if ((await FetchOnce(api, tampered))?.UpdateCheck != "invalid" || File.ReadAllText(cached) != accepted)
        throw new Exception("损坏图鉴覆盖了旧版");
    if ((await FetchOnce(api, HostApi.ReplayJson(shortened)))?.UpdateCheck != "held" || File.ReadAllText(cached) != accepted)
        throw new Exception("骤减图鉴覆盖了旧版");
    using var unavailable = new TcpListener(IPAddress.Loopback, 0);
    unavailable.Start();
    var unusedPort = ((IPEndPoint)unavailable.LocalEndpoint).Port;
    unavailable.Stop();
    var offline = await api.PrtsOperatorReferenceAsync(true, new Uri($"http://127.0.0.1:{unusedPort}/operators.json"));
    if (offline?.UpdateCheck != "unavailable" || File.ReadAllText(cached) != accepted)
        throw new Exception("离线时未保留旧版图鉴");
    if (liveSource)
    {
        var publicUser = Directory.CreateDirectory(Path.Combine(temporary.FullName, "public-user"));
        var publicApi = HostApi.ForReplay(install.FullName, publicUser.FullName);
        var publicResult = await publicApi.PrtsOperatorReferenceAsync(true);
        if (publicResult?.UpdateCheck != "updated" || publicResult.OperatorsSha256 != parsed.OperatorsSha256)
            throw new Exception("公开图鉴地址未被客户端成功读取并通过摘要校验");
        if (HostApi.ParsePrtsReference(File.ReadAllText(Path.Combine(publicUser.FullName, "prts_operator_reference.json"))) is null)
            throw new Exception("公开图鉴未被客户端正确缓存");
        Console.WriteLine("公开图鉴：客户端匿名下载、摘要校验及本机缓存通过");
    }
}
finally { temporary.Delete(true); }
Console.WriteLine($"{parsed.ReleaseId}: {parsed.Operators.Length} 名干员；更新、重复检查、损坏拒绝、人数骤减拒绝和离线回退均通过");

static async Task<PrtsReferenceDocument?> FetchOnce(HostApi api, string payload)
{
    using var listener = new TcpListener(IPAddress.Loopback, 0);
    listener.Start();
    var port = ((IPEndPoint)listener.LocalEndpoint).Port;
    using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
    var server = Task.Run(async () =>
    {
        using var client = await listener.AcceptTcpClientAsync(timeout.Token);
        using var stream = client.GetStream();
        var request = new byte[4096];
        await stream.ReadAsync(request);
        var body = Encoding.UTF8.GetBytes(payload);
        var header = Encoding.ASCII.GetBytes($"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {body.Length}\r\nConnection: close\r\n\r\n");
        await stream.WriteAsync(header);
        await stream.WriteAsync(body);
    });
    var result = await api.PrtsOperatorReferenceAsync(true, new Uri($"http://127.0.0.1:{port}/operators.json"));
    await server;
    return result;
}

namespace ASPAssistant.Core.Data
{
    internal static class UserJsonFile
    {
        public static void Write(string path, string content) => File.WriteAllText(path, content);
    }
}

namespace StrongholdAssistant.Host
{
    public sealed partial class HostApi
    {
        private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
        internal string DataDirectory { get; private set; } = "";
        internal static HostApi ForReplay(string install, string user) => new()
        {
            _installDataDirectory = install,
            DataDirectory = user,
        };
        internal static string ReplayJson(PrtsReferenceDocument document)
        {
            using var source = JsonDocument.Parse(JsonSerializer.Serialize(document, JsonOptions));
            using var canonical = new MemoryStream();
            using (var writer = new Utf8JsonWriter(canonical,
                       new JsonWriterOptions { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }))
                WriteCanonical(writer, source.RootElement.GetProperty("operators"));
            var digest = Convert.ToHexString(SHA256.HashData(canonical.ToArray()));
            return JsonSerializer.Serialize(document with { OperatorsSha256 = digest, UpdateCheck = null }, JsonOptions);
        }
    }
}
