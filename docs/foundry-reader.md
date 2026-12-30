# How Azure Content Understanding reads an invoice

`FoundryReader` in [foundry_reader.py](../src/invoice_approval/reading/foundry_reader.py) is the second reader behind `Reader`. It asks the reader `prebuilt-invoice` of Azure Content Understanding, in Microsoft Foundry, API version `2025-11-01`.

**It has not been run against the real service.** It is designed from Microsoft's documentation and tested against [the simulated service](simulated-foundry.md). Nothing here says how well Foundry reads.

**With a real endpoint, it sends the whole PDF to Microsoft, and Microsoft charges for each analysis.** The local reader is the default. This one runs only when you ask for it.

## Read an invoice with it

With the simulation, nothing leaves this computer and nothing costs money.

1. Start the simulation, as in [Start it and call it](simulated-foundry.md#start-it-and-call-it).

2. In another terminal, read an invoice from the same folder:

   ```
   READING_FOUNDRY_ENDPOINT=http://127.0.0.1:8020 READING_FOUNDRY_KEY=simulated-key uv run python -m invoice_approval.reading samples/invoices/0002.pdf --suppliers samples/suppliers.json --own-name "Halvermere Workshops Ltd" --reader foundry
   ```

The page decides here too. [How a value is found](#how-a-value-is-found) says what it has to show.

## Settings

| Setting | What it holds |
| --- | --- |
| `READING_FOUNDRY_ENDPOINT` | The address of your Foundry resource. It has to start with `https`, unless it is on this computer |
| `READING_FOUNDRY_KEY` | The key of the resource |

The key is in no message from the reader. It is sent only to the server in `READING_FOUNDRY_ENDPOINT`. The service answers with an address for the result, and the reader stops if that address has another scheme, host or port. It does not follow redirects and uses no proxy from the environment.

## How a value is found

1. The reader takes the text and its positions from the PDF, with [the limits of the local reader](reading.md#when-nothing-is-read). A PDF that is refused there is not sent. The limit of 100 line items is only for the local reader, so a longer invoice is sent.
2. It sends the PDF and waits for the result.
3. For each value with a place, it looks up which text the page has there. The text has to say the same as the value: the same words, number or date.
4. The text and its row go through the same comparison as a model's answer. A value is found only when [the page proves it](reading.md#when-a-value-has-a-source), and the value and its source always come from the page.

| Value | Field from Foundry |
| --- | --- |
| Supplier | `VendorName` |
| Invoice number, order number, date | `InvoiceId`, `PONumber`, `InvoiceDate` |
| Line item | `Description`, `Quantity`, `UnitPrice.Amount` and `TotalAmount.Amount` in `LineItems` |
| Total | `TotalAmount.Amount` |
| Tax | `TotalTaxAmount.Amount`, and each `Amount.Amount` in `TaxDetails` |
| Currency | `TotalAmount.CurrencyCode` |

**The tax and the currency.** The service works out `TotalTaxAmount` and each `CurrencyCode` itself and gives no place for them. The page's own proof gives the source. `TotalTaxAmount` has to be the tax that the line items and the total prove. If `TaxDetails` has entries, each one also needs an amount at its place, in a row for tax, and the amounts together have to be the whole tax. Each `CurrencyCode` in the answer has to be the same.

**The row of a line item.** The description, or two other cells that agree with one printed row, find the row. If they do not, one cell is enough when the page has its value at the place that Foundry gives, in a row of the item table. An item becomes an extra line without values when it has no such cell, when its cells stand in different rows, or when another item has the row. A printed row that no item has gets `not_answered`.

**What is missing.** These leave the value missing:

| In the answer | Reason |
| --- | --- |
| No value, except for an amount in `TaxDetails` | `not_answered`. In a line item with another value that is right, `no_source` |
| No amount in an entry in `TaxDetails`, or amounts there that together are not the whole tax | `no_source` for the tax, the total and the currency, or the reason that the page itself gives |
| No place, a place in another form than four corners, or a place where the page has another text | `no_source`, or the reason that the page itself gives |
| Another value than the page proves | The same |

As with the local reader, the tax and the total are found together or not at all, and the currency only with them.

**The confidence.** A found value gets its level from [the same checks](matching.md#the-confidence-of-a-value) as with the local reader. If the service gives a number under 0.3 for the field, the level is one lower: `high` becomes `medium`, and `medium` becomes `low`, which sends the invoice to a person. For a line item, the number also counts when the service gives one place for each word. It can be missed when those places are about twice as high as the text and the middle of the text falls between two words. The number never raises a level, and it does nothing when the service gives none, as for the tax and the currency.

0.3 is a cautious guess and not a measured limit. In [Microsoft's recorded answer](decisions/invoice-reader-source.md), which is about one invoice, the right supplier has 0.362, the right total 0.415 and a right description of a line 0.419. A limit above 0.419 would send an invoice with these numbers to a person, because a description starts at `medium` and would become `low`. The supplier and the total start at `high`, so a low number alone does not stop them. The simulated service gives numbers from 0.300 that say nothing about right or wrong. Measure the limit with real answers before you rely on it.

## When nothing is read

`NotReadError` says why, as for the local reader.

| Fault | Next step |
| --- | --- |
| The service does not accept the file, or its answer about the invoice does not follow the documented format | A person |
| No connection, a status from 500, or an analysis that failed or was canceled | Try again |
| Too many calls (429), or a result that is not ready, when the time limit does not allow another wait | Try again |
| The key is refused, the certificate at the address is not trusted, the request is refused, or something else answers at the address | Correct the settings, then try again |

- **Time.** One invoice gets at most 120 seconds after the text is taken from the PDF. The reader asks for the result as soon as the service has accepted the file. If the result is not ready, or the answer is 429, it waits one second and tries again. A longer `Retry-After` in one of those two answers makes the wait that long. If the wait would pass the limit, or that `Retry-After` is not a whole number of seconds, the reader stops at once. It does not use a `Retry-After` in the answer that accepts the file.
- **Only 429 is tried again** within that time. After any other fault, nothing is sent until you run the command again.
- **A new try is a new analysis.** When the reader gives up after the service has accepted the file, the service may finish and charge for it anyway.

## What it does not do

- It has no sign-in with Microsoft Entra ID, only a key.
- It does not read a scan. The service may be able to, but the page then has no text to prove the values with.
- It does not use `SubtotalAmount.Amount`, `NetAmount.Amount` in `TaxDetails`, `ProductCode` or `VendorTaxId`. A mistake there changes nothing in the reading.
- [What the local reader does not do yet](reading.md#what-it-does-not-do-yet) holds here too, apart from the points about the model.
