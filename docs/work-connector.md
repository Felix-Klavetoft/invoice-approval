# The connector for the app and the agent

The work connector lets an app in Power Apps and an agent in Copilot Studio use the core service for the person who is signed in. It is designed for Power Platform, and tested in simulation. **It has not been imported to Power Platform.** [microsoft-run.md](microsoft-run.md#the-work-connector) has the steps for that. [power-app.md](power-app.md) describes the app.

It holds no rules. The core decides what each person may see and do, from [the person's token](sign-in.md). No operation has a field that says who is asking.

## The operations

| Operation | Route in the core | Used by |
| --- | --- | --- |
| `get_invoices_invoices_get` | `GET /invoices` | The agent |
| `get_status_invoices_status_get` | `GET /invoices/status` | The agent |
| `get_waiting_invoices_invoices_waiting_get` | `GET /invoices/waiting` | The agent and the app |
| `OpenInvoice` | `GET /invoices/<id>` | The app |
| `ShowPage` | `GET /invoices/<id>/pages/<number>` | The app |
| `CorrectInvoice` | `POST /invoices/<id>/corrections` | The app |
| `ApproveInvoice` | `POST /invoices/<id>/approvals` | The app |
| `RejectInvoice` | `POST /invoices/<id>/rejections` | The app |

The first three have the names that the core gives them, because the agent's tools use those. Microsoft's package drops the underscores, so a formula calls `Work.getwaitinginvoicesinvoiceswaitingget()`. The others have short names for use in formulas.

[approval.md](approval.md) describes the answers and what each decision needs. The PDF itself and the list of refused files are not in the connector.

## The file

| File | Label | What it is |
| --- | --- | --- |
| `microsoft/connectors/work.swagger.json` | Ran with a stand-in | The definition, in Swagger 2.0. Microsoft's connector package for Power Fx read it and called the core with a real PostgreSQL. A test issuer took the place of Microsoft's sign-in |

[flow.md](flow.md#the-files) says what the labels mean. Three texts in the file are placeholders: `core-service.example`, `YOUR-TENANT-ID` and `YOUR-CORE-APP-ID`. The guide says what to put there. The connector's own client id and secret are typed in at Microsoft and are not in the file.

## How the definition differs from the core

`tests/test_work_connector.py` compares the operations, the fields, the errors and the sign-in with the core, and fails when they differ. Four differences are there on purpose:

- **An empty text for no value.** The core wants every value in a correction, and `null` for one that is not on the invoice. Microsoft's package leaves out an empty value instead, or stops when the definition says that the field is required. A correction therefore sends every field, with `""` for a value that is not on the invoice. The core takes `""` as `null`.
- **Dates that are sent are plain text**, such as `2026-03-14`. For a search, the package wrote a field with the format `date` as `03/01/2026 00:00:00`, which the core refuses. Dates in the answers have the format, so an app gets them as dates.
- **All the fields of a source in one kind.** The core has several kinds of [source](processing.md#where-each-value-comes-from), and Swagger 2.0 cannot say "one of these". The definition therefore puts their fields together, and only those that apply are filled in. Only the supplier, the invoice number, the order number, the date and the currency have `proposed`, which is what the model read for a missing value. It is not confirmed.
- **No contents in the history of an opened invoice.** The core gives each record before and after the change as it is in the database, with other fields for an approval than for an invoice. The definition has only when, who and which kind of record. `get_status_invoices_status_get` gives the states and the reasons.

## Send an opened invoice back

This formula sends the values of an invoice as they are, with an empty text for each one that is missing. It also works for an invoice without any values. Replace what the person has changed.

```
With(Work.OpenInvoice("INVOICE-ID"), Work.CorrectInvoice(id, version, {
    supplier: values.supplier & "",
    invoice_number: values.invoice_number & "",
    order_number: values.order_number & "",
    date: If(IsBlank(values.date), "", Text(values.date, "yyyy-mm-dd")),
    currency: values.currency & "",
    lines: If(IsBlank(values.lines), [], ForAll(values.lines, {
        description: description & "",
        quantity: quantity & "",
        unit_price: unit_price & "",
        amount: amount & ""
    })),
    tax: values.tax & "",
    total: values.total & ""
}))
```

**Keep both `IsBlank`.** Without the one for the date, `Text` turned a missing date into `1899-12-30` in the package. Without the one for the lines, the package sent nothing for an invoice without values. The core refuses dates before 2000-01-01.

## What has run, and what has not

`integration/test_work_connector.py` starts the core and PostgreSQL. Microsoft's package reads the definition and calls the core with the test user `omar`:

| Call | Result |
| --- | --- |
| List the waiting invoices, and open one | The values of the core |
| Show a page | The same image as from the core |
| Correct with a value left empty, and again with it filled in | The invoice waits, and then it is approved |
| Correct the tax when the date and a cell of a line are missing | The invoice waits, and they are still missing |
| Approve with the versions and reasons of the opened invoice | Approved, with the person in the history |
| Reject with a reason | Rejected, with the reason saved |
| Correct, approve or reject an old version | 409, and nothing is saved |
| Open, show, correct, approve or reject another person's invoice | 404, and nothing is saved. The list and the status leave it out |
| The agent's searches | The invoices that match |
| A token that is not valid | 401 |

A formula in the package sees the status of a refusal and not its text. Microsoft writes that [an app gets both](https://learn.microsoft.com/power-platform/power-fx/reference/function-iferror#firsterror--allerrors).

Not tried: the import, the sign-in with Microsoft Entra ID, Microsoft's gateway between an app and the connector, and how an app or an agent itself writes empty values and dates.

## Run it

You need `bash`, `curl`, `shasum`, `tar`, [uv](https://docs.astral.sh/uv/) and Docker, on macOS on ARM or Linux on x86-64. The first command downloads the .NET SDK, about 240 MB, from Microsoft and nine packages from nuget.org, all with fixed versions and checksums. Everything stays in the folder `power-fx-tools`, which you can delete afterwards.

```
integration/power-fx/install.sh power-fx-tools
POWER_FX_TOOLS=power-fx-tools INTEGRATION_CONTAINER_PROGRAM=docker uv run pytest integration/test_work_connector.py
```

`microsoft/check-connector.sh "$(mktemp -d)"` checks both connectors against two published schemas and the rules of Swagger 2.0. The last line is `connector: passed`.
