using System.Reflection;
using System.Text.Json;
using Jint;
using Jint.Native;

namespace StrongholdAssistant.BadgeNight;

/// <summary>Runs the UI's observed-shop decision function locally. It has no game-control or MAA hooks.</summary>
public sealed class DecisionJsRuntime : IDisposable
{
    private readonly object gate = new();
    private readonly Engine engine;
    private bool disposed;

    public DecisionJsRuntime()
    {
        engine = new Engine(options => options.TimeoutInterval(TimeSpan.FromSeconds(2)));
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("BadgeNight.DecisionBundle.js")
            ?? throw new InvalidOperationException("Embedded decision bundle is missing.");
        using var reader = new StreamReader(stream);
        engine.Execute(reader.ReadToEnd());
        engine.Execute("globalThis.__decisionInput = JSON.parse; globalThis.__decisionOutput = (value) => JSON.stringify(value); globalThis.__decisionCall = (...args) => StrongholdDecision.openShopDecision(...args);");
    }

    /// <summary>Input JSON has economy, facts, field, operators, covenants, blockedBonds, and optional strategyId.</summary>
    public string Evaluate(string inputJson)
    {
        ArgumentNullException.ThrowIfNull(inputJson);
        lock (gate)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            var input = engine.Invoke("__decisionInput", inputJson);
            engine.SetValue("__decisionInputValue", input);
            engine.Execute("globalThis.__decisionBlocked = new Set(__decisionInputValue.blockedBonds || []);");
            var result = engine.Invoke("__decisionCall",
                input.AsObject().Get("economy"), input.AsObject().Get("facts"), input.AsObject().Get("field"),
                input.AsObject().Get("operators"), input.AsObject().Get("covenants"),
                engine.GetValue("__decisionBlocked"), JsValue.Null, JsValue.Null,
                input.AsObject().Get("strategyId"));
            return engine.Invoke("__decisionOutput", result).AsString();
        }
    }

    public void Dispose()
    {
        lock (gate) disposed = true;
    }
}
