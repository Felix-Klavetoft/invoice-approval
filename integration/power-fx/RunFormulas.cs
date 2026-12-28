using System.Globalization;
using System.Net;
using System.Text.Json;
using Microsoft.OpenApi.Readers;
using Microsoft.PowerFx;
using Microsoft.PowerFx.Connectors;
using Microsoft.PowerFx.Types;

if (args.Length != 2 || Environment.GetEnvironmentVariable("CORE_TOKEN") is not { Length: > 0 } token)
{
    Console.Error.WriteLine("usage: CORE_TOKEN=<token> RunFormulas <connector definition> <address of the core service>");
    return 64;
}
CultureInfo.CurrentCulture = CultureInfo.CurrentUICulture = CultureInfo.InvariantCulture;

using var definition = File.OpenRead(args[0]);
var document = new OpenApiStreamReader().Read(definition, out var diagnostic);
var config = new PowerFxConfig();
config.EnableSetFunction();
config.EnableJsonFunctions();
config.SymbolTable.EnableMutationFunctions();
var functions = config.AddActionConnector(new ConnectorSettings("Work"), document);
var problems = diagnostic.Errors.Select(error => error.ToString())
    .Concat(diagnostic.Warnings.Select(warning => warning.ToString()))
    .Concat(functions.Where(function => !function.IsSupported)
        .Select(function => $"{function.OriginalName}: {function.NotSupportedReason}"))
    .ToList();
if (problems.Count > 0)
{
    problems.ForEach(Console.Error.WriteLine);
    return 1;
}

var hostCalls = new List<string>();
config.AddFunction(new HostFunction("Navigate", hostCalls));
config.AddFunction(new HostFunction("Select", hostCalls));

var gateway = new Gateway();
using var client = new HttpClient(gateway) { BaseAddress = new Uri(args[1]) };
client.DefaultRequestHeaders.Authorization = new("Bearer", token);
var runtime = new RuntimeConfig().AddRuntimeContext(new CoreContext(client));
var engine = new RecalcEngine(config);
var options = new ParserOptions(new CultureInfo("en-US")) { AllowsSideEffects = true, NumberIsFloat = true };

object Define(string name, string formula, bool isVariable)
{
    var check = engine.Check(formula, options);
    if (!check.IsSuccess)
    {
        return new { error = string.Join("; ", check.Errors.Select(item => item.Message)) };
    }
    if (isVariable)
    {
        engine.UpdateVariable(name, check.ReturnType is TableType table
            ? FormulaValue.NewTable(table.ToRecord())
            : FormulaValue.NewBlank(check.ReturnType));
    }
    else
    {
        engine.SetFormula(name, formula, (_, _) => { }, options);
    }
    return new { value = name };
}

async Task<object> Run(string formula)
{
    try
    {
        var result = await engine.EvalAsync(formula, CancellationToken.None, options, null, runtime);
        return result is ErrorValue error
            ? new { error = string.Join("; ", error.Errors.Select(item => item.Message)), host = hostCalls }
            : new { value = result is VoidValue ? null : result.ToObject(), host = hostCalls };
    }
    catch (Exception problem) when (problem is PowerFxConnectorException or InvalidOperationException)
    {
        return new { error = problem.Message };
    }
}

Task<object>? late = null;

async Task<object> RunUntilHeld(string formula)
{
    hostCalls.Clear();
    var run = Run(formula);
    if (late is not null || await Task.WhenAny(run, gateway.Holds) == run)
    {
        return await run;
    }
    late = run;
    return new { value = "held", host = hostCalls };
}

async Task<object> Release()
{
    hostCalls.Clear();
    var held = late!;
    late = null;
    gateway.Release();
    return await held;
}

Console.WriteLine(JsonSerializer.Serialize(functions.Select(function => function.OriginalName)));
while (Console.ReadLine() is { } line)
{
    var asked = JsonSerializer.Deserialize<JsonElement>(line);
    var answer = asked.ValueKind == JsonValueKind.String ? await RunUntilHeld(asked.GetString()!)
        : asked.TryGetProperty("hold", out var path) ? gateway.Hold(path.GetString()!)
        : asked.TryGetProperty("release", out _) ? await Release()
        : asked.TryGetProperty("like", out var like) ? Define(asked.GetProperty("name").GetString()!, like.GetString()!, true)
        : Define(asked.GetProperty("name").GetString()!, asked.GetProperty("formula").GetString()!, false);
    Console.WriteLine(JsonSerializer.Serialize(answer));
}
return 0;

class CoreContext(HttpClient client) : BaseRuntimeConnectorContext
{
    public override TimeZoneInfo TimeZoneInfo => TimeZoneInfo.Utc;

    public override HttpMessageInvoker GetInvoker(string @namespace) => client;
}

class HostFunction(string name, List<string> calls) : ReflectionFunction(name, FormulaType.Boolean, FormulaType.String)
{
    private readonly string label = name;

    public BooleanValue Execute(StringValue target)
    {
        calls.Add($"{label} {target.Value}");
        return FormulaValue.New(true);
    }
}

class Gateway() : DelegatingHandler(new HttpClientHandler())
{
    private string? held;
    private TaskCompletionSource holds = new();
    private TaskCompletionSource released = new();

    public Task Holds => holds.Task;

    public object Hold(string path)
    {
        held = path;
        return new { value = path };
    }

    public void Release()
    {
        holds = new();
        released.SetResult();
    }

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellation)
    {
        try
        {
            var response = await base.SendAsync(request, cancellation);
            if (held is not null && request.RequestUri!.AbsolutePath.EndsWith(held, StringComparison.Ordinal))
            {
                held = null;
                released = new(TaskCreationOptions.RunContinuationsAsynchronously);
                holds.SetResult();
                await released.Task;
            }
            return response;
        }
        catch (HttpRequestException)
        {
            return new HttpResponseMessage(HttpStatusCode.BadGateway);
        }
    }
}
