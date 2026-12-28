# App formulas run in the open Power Fx interpreter

Tried 2026-12-27 with `Microsoft.PowerFx.Interpreter` and `Microsoft.PowerFx.Connectors` 1.8.1 on .NET SDK 10.0.405.

**Yes.** One formula loaded a table from a local HTTP service through the connector package, one changed a row in that table, and one sent an approval. The approval changed the invoice in the service. The same trial passed on macOS (arm64) and on Linux (x64), so it can run in the integration job. Five things differ from a real app, and the app has to allow for them.

## Run the trial

The script downloads the .NET SDK from Microsoft into the folder you name and checks its checksum. It needs no account. A run on Linux also left cache files in `~/.dotnet`, `~/.local/share/NuGet` and `/tmp/NuGetScratch<user>`, and the .NET compiler server was still running from the folder when the script had ended.

```
trials/power-fx/run-formulas.sh "$(mktemp -d)"
```

The last line is `trial: passed`. [Trial.cs](../../trials/power-fx/Trial.cs) holds the formulas, the checks and a stand-in service of a few lines at 127.0.0.1. The stand-in is not the core service.

## What an app needs and the interpreter lacks

The trial asked the interpreter for 30 functions that an app may use.

| | Functions |
| --- | --- |
| Has | `Clear`, `ClearCollect`, `Collect`, `Filter`, `ForAll`, `IfError`, `LookUp`, `Patch`, `Refresh`, `Remove`, `Set`, `Sort`, `SortByColumns` |
| Lacks, belongs to the app's host | `Back`, `Exit`, `Launch`, `Navigate`, `Notify`, `Reset`, `Select`, `SetFocus`, `SubmitForm`, `UpdateContext`, `User` |
| Lacks, works on data or errors | `Concurrent`, `Defaults`, `Errors`, `RemoveIf`, `Update`, `UpdateIf` |

- `Navigate` and `Notify` were replaced by stand-ins that take one text and record the call. The approval formula used both.
- The tests of the app are to replace only what belongs to the host. For that to hold, the app's formulas must do without the last row. `Patch` with `LookUp` changed a row, and `Remove` with `LookUp` removed one.
- `Refresh` exists, but it answers "Only managed connections can be refreshed." for a local table. Load the table again with `ClearCollect`.

## What differs from a real app

1. **Numbers.** Microsoft writes that [Power Apps only supports Float today](https://learn.microsoft.com/power-platform/power-fx/data-types#numbers). The interpreter uses exact decimals unless `NumberIsFloat` is set. With it set, `0.1 + 0.2 = 0.3` is false, as floating-point numbers give. The connector package still reads an amount from the service as an exact decimal, so the trial cannot show how an app rounds it. Leave sums and comparisons to the core. Sending amounts as text in the work connector would avoid the question, but that has not been tried.
2. **The reason for a refusal.** The service refused an approval of an old version with status 409 and a reason in the body. The formula saw the status in the text of `FirstError.Message`, but `HttpResponse` and `HttpStatusCode` in `FirstError.Details` were empty. The trial reads the first of these fields, and a changed copy of it read the second on Linux. Microsoft documents that [an app gets the body and the status code there](https://learn.microsoft.com/power-platform/power-fx/reference/function-iferror#firsterror--allerrors). A formula that shows the reason or compares `HttpStatusCode` can therefore not be tested here.
3. **Variables and tables.** In the interpreter, `Set` and `ClearCollect` do not create a new name. The test program has to define each variable and table first. The connector definition gives the type of the table.
4. **Language.** Without a stated locale, formulas are read with the computer's own. On a computer set to Swedish, `Max(1, 2)` is not valid. Some error texts follow the computer's language too, such as the one from `Refresh`. The test program has to set both to English.
5. **Sign-in.** The host adds the sign-in to each call. The trial sent none.

The trial does not cover controls, how an app fetches large lists, or Microsoft's own gateway between an app and a connector.

## Packages and licences

- `Microsoft.PowerFx.Connectors` 1.8.1 asks for `Microsoft.OpenApi.Readers` 1.6.11, which has a [known vulnerability of high severity](https://github.com/advisories/GHSA-7pxr-59rr-hqj2): a small YAML file can use up the memory. It is fixed in 1.6.30. The project file pins 1.6.31, and the trial passed with it.
- The lock file has nine packages from nuget.org. Eight are Microsoft's. The ninth, `SharpYaml`, is by Alexandre Mutel and comes with `Microsoft.OpenApi.Readers`.
- All nine packages and the SDK have the [MIT licence](https://opensource.org/license/mit). The repository holds no copy of them.
