# The documented invoice answer stops at the supplier

The rule for the reading is that each required value needs a visible place in the document that belongs to the right label. Azure Content Understanding's `prebuilt-invoice` works out some values itself. The question is whether its documented answer, API version `2025-11-01`, can pass that rule without sending every invoice to a person.

**No, not by the rule as written, for the one recorded answer that was checked.** 18 of 19 required values passed. The supplier did not, because the page has no label for it, so the invoice goes to a person. A change to the rule for the supplier is proposed below, and this trial did not test it. Currency and total tax came without a source, and the core found both on the page itself. No Azure account was used and no call was made to the service.

## What was checked

Microsoft publishes a [recorded answer](https://github.com/Azure/content-understanding-toolkit/blob/57048a37e2686952e1ee9319c599cc0ba13ed645/cu-cli/packages/standalone/tests/integration/recordings/analyze_prebuilt_invoice_json.yaml) in the tests of its command line tool. The service gave it on 2026-09-03 for a sample invoice from Contoso with three line items. To run the check again:

```
trials/reading/documented_answer.sh
```

The script downloads the recording at a fixed commit, compares its checksum and applies the rule in [documented_answer.py](../../trials/reading/documented_answer.py). [The output](../../trials/reading/results/documented_answer.txt) has every value.

| Required value | Field | Source and confidence | Result |
| --- | --- | --- | --- |
| Supplier | `VendorName` | Yes | **Stops**, the page has no label for it |
| Invoice number, order number, date | `InvoiceId`, `PONumber`, `InvoiceDate` | Yes | Pass |
| Line items | `Description`, `Quantity`, `UnitPrice.Amount`, `TotalAmount.Amount` | Yes | Pass, 12 values |
| Total | `TotalAmount.Amount` | Yes | Passes |
| Currency | `TotalAmount.CurrencyCode` | Neither | The core finds `$` in 8 rows |
| Total tax | `TotalTaxAmount.Amount` | Neither | The core finds the row `SALES TAX`, `$10.00` |

The rule stopped each of seven wrong values that were planted one at a time: the customer's id as invoice number, the due date as invoice date, EUR as currency, a wrong tax, and the amount due, the subtotal and 1100 as total.

The core's own search also found the currency and the tax in all ten sample invoices of [the reading trial](model-reading.md), when it was given only the right values. Three of them have two tax rows and no row with the sum.

## Proposed change to the rule

The supplier's source is its registered name on the page, compared with the register. The name in the customer's place on the page never counts as the supplier. No label is asked for. This trial did not test that rule.

## Rules for the core

- **Total tax is found in a row with a tax label.** Either one row has the whole amount, or the tax rows add up to it. Rows that say "total" are left out of the sum. "Total GBP incl. VAT" has a tax word in it and is no tax row.
- **`$` is a sign for several currencies.** The search accepts it for USD only. The order's currency has to match too, as the matching already requires.
- **A confidence can stand without a value.** The answer has 0.858 for `VendorTaxId`, with no value and no source. The core must read the value first and never the confidence alone.
- **The service's confidence is no limit to copy.** The right total has 0.415 and the right supplier 0.362 in the recorded answer.
- **`AmountDue` is not the invoice's total.** It includes an earlier unpaid balance, 610 against 110 here. The core reads `TotalAmount`.

## What the documentation does not settle

- **If a worked-out value can get a source.** [One page](https://learn.microsoft.com/azure/ai-services/content-understanding/document/analyzer-improvement) says that confidence and source are available for all methods in `2025-11-01`. The [published schema](https://github.com/Azure/content-understanding-toolkit/blob/2f0e708bae13432bc0c03cf403f5ed83af548b7e/prebuilt-schema/2025-11-01/procurement/invoice.md) marks currency and total tax as `generate`, and the recorded answer has neither for them. Microsoft describes [copying a ready-made reader and changing its definition](https://learn.microsoft.com/azure/ai-services/content-understanding/concepts/prebuilt-analyzers), and [a setting for each field](https://learn.microsoft.com/azure/ai-services/content-understanding/concepts/analyzer-reference) that asks for a source. Whether a copy with that setting returns one for these fields has to be tried on the service.
- **What the reader answers when the page has neither a currency sign nor a currency code.** The core then finds no currency on the page, and the invoice goes to a person.
- **How often a required value with the method `extract` comes without a source.** The schema does not promise one.
- **Several tax rows, several pages and other layouts.** The [quickstart's example](https://learn.microsoft.com/azure/ai-services/content-understanding/quickstart/use-rest-api) appears to be of the same Contoso invoice, so the published examples that were read show one document. One invoice says nothing about how many stop.
