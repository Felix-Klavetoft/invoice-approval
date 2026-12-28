using System.Globalization;
using Microsoft.OpenApi.Readers;
using Microsoft.PowerFx;
using Microsoft.PowerFx.Connectors;
using Microsoft.PowerFx.Types;

var failures = 0;
CultureInfo.CurrentCulture = CultureInfo.CurrentUICulture = CultureInfo.InvariantCulture;

void Expect(string what, object? expected, object? actual)
{
    var ok = Equals(expected, actual);
    failures += ok ? 0 : 1;
    Console.WriteLine($"{(ok ? "ok  " : "FAIL")} {what}: {actual}{(ok ? "" : $", expected {expected}")}");
}

var builder = WebApplication.CreateSlimBuilder();
builder.Logging.ClearProviders();
await using var service = builder.Build();
service.Urls.Add("http://127.0.0.1:0");
var requests = new List<string>();
var stored = new Dictionary<string, Invoice>
{
    ["INV-1001"] = new("INV-1001", "Northwind Paper", 480.00m, 1, "waiting"),
    ["INV-1002"] = new("INV-1002", "Harbour Tools", 1249.90m, 3, "waiting"),
};
service.Use(async (context, next) =>
{
    context.Request.EnableBuffering();
    var body = await new StreamReader(context.Request.Body).ReadToEndAsync();
    context.Request.Body.Position = 0;
    requests.Add($"{context.Request.Method} {context.Request.Path} {body}".TrimEnd());
    await next();
});
service.MapGet("/invoices/waiting", () => stored.Values.Where(invoice => invoice.State == "waiting"));
service.MapPost("/invoices/{id}/approval", (string id, Approval approval) =>
{
    if (stored[id].Version != approval.Version)
    {
        return Results.Conflict(new { reason = "The invoice has changed." });
    }
    stored[id] = stored[id] with { Total = approval.Total, State = "approved" };
    return Results.Ok(stored[id]);
});
await service.StartAsync();

using var definition = File.OpenRead(args[0]);
var document = new OpenApiStreamReader().Read(definition, out var diagnostic);
Expect("errors from Microsoft.OpenApi", 0, diagnostic.Errors.Count);

var config = new PowerFxConfig();
config.SymbolTable.EnableMutationFunctions();
var functions = config.AddActionConnector(new ConnectorSettings("Work"), document);
foreach (var function in functions)
{
    var parameters = string.Join(", ", function.RequiredParameters.Select(parameter => parameter.Name));
    Console.WriteLine($"     Work.{function.Name}({parameters})");
    Expect($"{function.Name} is supported", true, function.IsSupported);
}

var builtIn = new RecalcEngine(config).GetAllFunctionNames().ToHashSet();
string[] appFunctions =
[
    "Back", "Clear", "ClearCollect", "Collect", "Concurrent", "Defaults", "Errors", "Exit", "Filter",
    "ForAll", "IfError", "Launch", "LookUp", "Navigate", "Notify", "Patch", "Refresh", "Remove", "RemoveIf", "Reset",
    "Select", "Set", "SetFocus", "Sort", "SortByColumns", "SubmitForm", "Update", "UpdateContext", "UpdateIf", "User",
];
Console.WriteLine($"     has: {string.Join(", ", appFunctions.Where(builtIn.Contains))}");
Console.WriteLine($"     lacks: {string.Join(", ", appFunctions.Where(name => !builtIn.Contains(name)))}");

var hostCalls = new List<string>();
config.AddFunction(new HostFunction("Notify", hostCalls));
config.AddFunction(new HostFunction("Navigate", hostCalls));
var engine = new RecalcEngine(config);
var invoices = (TableType)functions.Single(function => function.Name == "ListWaitingInvoices").ReturnType;
engine.UpdateVariable("Waiting", FormulaValue.NewTable(invoices.ToRecord()));
engine.UpdateVariable("DoneScreen", "DoneScreen");

using var client = new HttpClient { BaseAddress = new Uri(service.Urls.Single()) };
var runtime = new RuntimeConfig().AddRuntimeContext(new ServiceContext(client));
var options = new ParserOptions(new CultureInfo("en-US")) { AllowsSideEffects = true, NumberIsFloat = true };

async Task<object?> Run(string formula)
{
    Console.WriteLine($"  => {formula}");
    var result = await engine.EvalAsync(formula, CancellationToken.None, options, null, runtime);
    return result is ErrorValue error ? string.Join("; ", error.Errors.Select(item => item.Message)) : result.ToObject();
}

await Run("ClearCollect(Waiting, Work.ListWaitingInvoices())");
Expect("rows loaded from the service", 2.0, await Run("CountRows(Waiting)"));
Expect("total as loaded", 1249.90m, await Run("LookUp(Waiting, id = \"INV-1002\").total"));

await Run("Patch(Waiting, LookUp(Waiting, id = \"INV-1002\"), {total: 1250.10})");
Expect("total after the change", 1250.10m, await Run("LookUp(Waiting, id = \"INV-1002\").total"));
Expect("total in the service before approval", 1249.90m, stored["INV-1002"].Total);

const string approve = """
    With(LookUp(Waiting, id = "INV-1002"),
        IfError(Work.ApproveInvoice(id, {0}, total); Navigate(DoneScreen), Notify(FirstError.Message)))
    """;
await Run(approve.Replace("{0}", "version - 1"));
Expect("state after approval of an old version", "waiting", stored["INV-1002"].State);
Expect("call to the host", "Notify(Work.ApproveInvoice failed: The server returned an HTTP error with code 409 (Conflict).)", hostCalls.Last());
Expect("body of the refusal that a formula sees", "[]", await Run(
    "IfError(Work.ApproveInvoice(\"INV-1002\", 2, 1250.10); \"approved\", \"[\" & FirstError.Details.HttpResponse & \"]\")"));

await Run(approve.Replace("{0}", "version"));
Expect("state after approval", "approved", stored["INV-1002"].State);
Expect("total in the service after approval", 1250.10m, stored["INV-1002"].Total);
Expect("call to the host", "Navigate(DoneScreen)", hostCalls.Last());

Expect("rows after the approved one is removed", 1.0, await Run(
    "Remove(Waiting, LookUp(Waiting, id = \"INV-1002\")); CountRows(Waiting)"));

const string refreshError = "Only managed connections can be refreshed.";
Expect("Refresh on a local table", refreshError, await Run("Refresh(Waiting)"));
Expect("Set creates a new variable", false, engine.Check("Set(fresh, 1)", options).IsSuccess);
Expect("ClearCollect creates a new table", false, engine.Check("ClearCollect(Fresh, [1])", options).IsSuccess);

Expect("0.1 + 0.2 = 0.3 with an app's numbers", false, await Run("0.1 + 0.2 = 0.3"));
Expect("0.1 + 0.2 = 0.3 with the package's default", true, engine.Eval("0.1 + 0.2 = 0.3").ToObject());
Expect("commas are valid under an English locale", true, engine.Check("Max(1, 2)", new ParserOptions(new CultureInfo("en-US"))).IsSuccess);
CultureInfo.CurrentCulture = CultureInfo.CurrentUICulture = new CultureInfo("sv-SE");
Expect("commas are valid when the computer is Swedish and no locale is given", false, engine.Check("Max(1, 2)").IsSuccess);
Expect("the error text of Refresh is English when the computer is Swedish", false, Equals(refreshError, await Run("Refresh(Waiting)")));

Console.WriteLine($"     requests to {service.Urls.Single()}:");
requests.ForEach(request => Console.WriteLine($"     {request}"));
Console.WriteLine(failures == 0 ? "trial: passed" : $"trial: {failures} failures");
return failures == 0 ? 0 : 1;

record Invoice(string Id, string Supplier, decimal Total, int Version, string State);

record Approval(int Version, decimal Total);

class HostFunction(string name, List<string> calls) : ReflectionFunction(name, FormulaType.Boolean, FormulaType.String)
{
    private readonly string label = name;

    public BooleanValue Execute(StringValue argument)
    {
        calls.Add($"{label}({argument.Value})");
        return FormulaValue.New(true);
    }
}

class ServiceContext(HttpClient client) : BaseRuntimeConnectorContext
{
    public override TimeZoneInfo TimeZoneInfo => TimeZoneInfo.Utc;

    public override HttpMessageInvoker GetInvoker(string @namespace) => client;
}
