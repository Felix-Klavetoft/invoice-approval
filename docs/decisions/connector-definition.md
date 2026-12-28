# The connector definition passes the checks that work offline

Tried 2026-12-27 with [connector.swagger.json](../../trials/power-fx/connector.swagger.json), a Swagger 2.0 file of 3,535 bytes with two operations: list the waiting invoices, and approve one.

**Yes.** The definition passes every check below. None of them shows that Microsoft accepts it, because Microsoft's own validation runs only on its servers, after a sign-in.

## Run the checks

You need [uv](https://docs.astral.sh/uv/). The script downloads two schemas with pinned checksums and three pinned Python tools. The definition is not sent anywhere: with the downloads in place, the checks also pass without a network.

```
trials/power-fx/check-connector.sh "$(mktemp -d)"
```

The last line is `connector: passed`.

## What each check found

The script also plants faults in a copy, to show that the checks can fail.

| Check | Definition | Fault that it caught |
| --- | --- | --- |
| Under 1 MB, [Microsoft's limit](https://learn.microsoft.com/connectors/custom-connectors/faq) | passes | none planted |
| The public Swagger 2.0 schema | passes | a type that does not exist |
| [Microsoft's connector schema](https://github.com/microsoft/PowerPlatformConnectors/tree/dev/schemas) | passes | an unknown value for `x-ms-url-encoding`, which the public schema let through |
| The rules of the Swagger 2.0 specification, with `openapi-spec-validator` | passes | one `operationId` used twice, which Microsoft's schema let through |
| Microsoft's connector package for Power Fx, in [the formula trial](power-fx.md) | reads both operations as supported | none planted |

Keep the two schemas and the rules for the connectors. Only Microsoft's schema checks the `x-ms-` fields. The file has a trailing comma and comments, so it needs a JSON5 reader.

## What no offline check can show

- **Microsoft's own validation.** `paconn validate` sends the file to Microsoft. Without a sign-in it stops with "Access token invalid. Please login again." The solution checker runs in Power Automate. The [list of its errors](https://learn.microsoft.com/connectors/custom-connectors/certification-swagger-validator-rules) is public, but the program that finds them is not.
- **The package validator.** `ConnectorPackageValidator.ps1` runs without a sign-in, but it only checks which files and folders a finished package for certification has. It does not read the definition, and it was not run.
- **The platform.** Import, the sign-in with Microsoft Entra ID, the call through Microsoft's gateway and how the connector looks in the editor need an account. The host name, the sign-in addresses and the scope in the definition are examples.

## Licences

The public schema has the [Apache 2.0 licence](https://www.apache.org/licenses/LICENSE-2.0) and Microsoft's schema the [MIT licence](https://opensource.org/license/mit). `check-jsonschema`, `json5` and `openapi-spec-validator` have Apache 2.0, and `paconn` has MIT. The repository holds no copy of them.
