# How an invoice is matched

The matching compares the values of an invoice with the saved supplier and the purchase order. The invoice then goes through, or it waits for a person with every reason at once. The rules are in [rules.py](../src/invoice_approval/rules.py) and need no database. [matching.py](../src/invoice_approval/matching.py) reads the records, locks them and saves the outcome.

The matching runs when [a new invoice has been read](processing.md), and when a person [corrects an invoice](approval.md).

## What goes in

`InvoiceValues` holds the supplier's name, the invoice number, the order number, the date, the currency, the lines, the tax and the total. Each of them can be missing. A value that was read has [a confidence](#the-confidence-of-a-value). Four more values say what happened to the file:

- `bank_accounts` has the accounts that the file names, or nothing when they are not known.
- `document_faults` has what is wrong with the file, or nothing when no one has checked.
- `not_read` says that a reader was asked and gave no values, and why.
- `other_texts` has the texts on the pages that no value, no label and not your own company [accounts for](reading.md#every-text-has-to-be-known). The supplier's name and address are among them. It is nothing when no reader read the invoice, or when an earlier version of the program did.

Something that is not known is never taken as fine. It is a reason for a person.

## The confidence of a value

The reader gives each value that it finds one of three levels. The level comes from what the code can check. The model is never asked how sure it is, and a value that the page does not show is missing, whatever the model says. [rating.py](../src/invoice_approval/reading/rating.py) sets the level:

| Level | Value | What has been checked |
| --- | --- | --- |
| `high` | Supplier | The name is in the supplier register |
| `high` | Tax, total | The lines and the tax add up to the total, to the cent |
| `high` | Quantity, unit price and amount of a line | They agree with each other to `ROUNDING`, and the invoice's lines, tax and total add up |
| `medium` | Invoice number, order number, date, currency, description of a line | The page shows the value where [the reading rules](reading.md#when-a-value-has-a-source) ask for it, and the model gave the same. No sum proves it |
| `medium` | Quantity, unit price and amount of a line | As above, but one of them is missing or the total is not proven |
| `low` | All four cells of a line | The quantity times the unit price is more than `ROUNDING` from the amount |

With [Azure Content Understanding](foundry-reader.md), the levels come from the same checks. The service's own number can only lower a level.

The limit is `SURE_ENOUGH` in `rules.py`: `high` and `medium` are enough. A value that is `low`, or that has no level, sends the invoice to a person with a reason that names the value, such as `date_unsure`. A value has no level when it was read before the levels existed. A value that a person has written needs none.

**Why the limit is there.** A wrong value that goes through costs more than one extra look. The limit was set with the 100 development invoices and [the report on them](reports/reading-development-2026-12-28.md):

- **`high` is enough.** All 2,514 values were right.
- **`medium` is enough.** All 1,136 values were right. Every invoice has values that no sum can prove, such as its number and its date, so a limit above `medium` would send all of them to a person.
- **`low` is not.** No value in the run was `low`, so nothing is measured there. Three printed numbers that contradict each other are a reason to look, and a look costs little.
- **What the reader turned down** shows what the checks are for. The model gave another value than the page six times, such as `ZA26-3000` for `ZA26-3005`, and it was wrong all six times. Those values are missing, so their invoices go to a person.

No mistake among the values does not mean that there are none. 55 of the 100 invoices would go through on their own, none of them with a mistake. The real share of wrong ones among such invoices can still be about 5 %. The rules were also written with these three layouts at hand. In [the run on two other layouts](reports/reading-held-back-2026-12-28.md), none of the 100 invoices would go through. All 346 `high` and 991 `medium` values were right there. Because nothing would go through, that run does not show how often an invoice that goes through in a new layout is wrong.

With the local reader, a value is `low` only when the sum of its line is wrong. Nobody can accept `line_sum_wrong`, so a person has to correct such a line or reject the invoice. A correction sets no new levels. The cells that keep their source stay `low`, also when the line then adds up, and as long as there is such a cell the invoice waits again with `line_value_unsure`. A person who finds those cells right accepts that reason in [the approval](approval.md#approving).

The levels are three and not a percentage, because so few mistakes are left among the found values that a finer scale would have nothing to be measured with.

The levels and the limits were fixed before any held-back invoice was read, and that run has not changed them.

What the model proposed for a value that the reader turned down has no level, and the matching does not see it. The value is missing until a person has given it.

## The limits

They stand at the top of `rules.py`. A lower limit is safer: a wrong invoice that goes through costs more than one extra check.

| Limit | Value | Why |
| --- | --- | --- |
| `ROUNDING` | 0.005 | An amount in whole cents is at most half a cent from the exact one. The amount of a line may be this far from its quantity at the order's price, and this far from its quantity at its own unit price. The tax and the total have no such allowance |
| `LARGEST_TAX_SHARE` | 27 % of the lines | The highest standard VAT rate in the EU. A higher tax can hide a cost that is not on the order |
| `SURE_ENOUGH` | `high`, `medium` | [The confidence](#the-confidence-of-a-value) that a value needs |
| `TOTAL_FOR_A_PERSON` | 5000 | A mistake that goes through costs less than this. The limit has to be under `TOTAL_FOR_TWO_PEOPLE`, since those invoices need two people anyway. Of the 100 development invoices, 25 would go through with a limit of 1000, 55 with 5000 and 71 with 10000, all without a mistake. At 1000, most of the work stays with a person. 5000 halves the largest possible loss of 10000 and saves more than half of the work. Each line also has to agree with an order that somebody has loaded. It counts in the currency of the order, whichever that is |
| `TOTAL_FOR_TWO_PEOPLE` | 10000 | From here, one person's mistake or fraud costs too much. It also counts in the currency of the order. [approval.md](approval.md) describes how two people approve |
| `ONE_CHECK_IN` | 20 | One in twenty of the invoices that went through is picked for a check afterwards |

`RULES_VERSION` stands there too. Raise it when a rule or a limit changes. Each outcome is saved with it, and an approval names it.

The pick follows from the invoice's `id`. The database makes the `id` when the invoice arrives, and the last part of it is random. The same invoice is therefore always picked or never, and a sender cannot know which before the invoice is sent.

## The reasons

| Reason | When |
| --- | --- |
| `credit_note`, `several_invoices`, `hidden_text`, `not_readable`, `payment_made` | `document_faults` names it. [document-check.md](document-check.md) says when |
| `check_not_finished` | `document_faults` names it, because the check of the file had not finished by the tenth try. [processing.md](processing.md#when-the-check-does-not-finish) says more |
| `document_not_checked` | `document_faults` is not known |
| `reader_cannot_read`, `reader_did_not_answer` | `not_read` says so. [processing.md](processing.md#when-the-reader-does-not-answer) says when |
| `unknown_text` | `other_texts` has a text that is not saved for the supplier. [reading.md](reading.md#every-text-has-to-be-known) says which texts are known |
| `texts_not_checked` | `other_texts` is not known |
| `supplier_missing`, `invoice_number_missing`, `order_number_missing`, `date_missing`, `currency_missing`, `tax_missing`, `total_missing` | The value is missing |
| `lines_missing` | The invoice has no line |
| `line_value_missing` | A line has no description, quantity, unit price or amount |
| `supplier_unsure`, `invoice_number_unsure`, `order_number_unsure`, `date_unsure`, `currency_unsure`, `tax_unsure`, `total_unsure` | The value was read, and its confidence is below the limit |
| `line_value_unsure` | The same for a value in a line |
| `invoice_number_unclear` | The number has no letter or digit, or has a letter, a digit or a combining accent outside ASCII, which can look like another number |
| `supplier_unknown` | No saved supplier has the name on the invoice, or several have it and none of them is the order's. Letter case, spaces and punctuation do not count |
| `supplier_uncertain` | Several saved suppliers have the name on the invoice, compared in the same way. It is given also when one of them is the order's |
| `purchase_order_unknown` | No saved order has exactly this number |
| `supplier_differs` | The order belongs to another supplier |
| `currency_differs` | The order has another currency |
| `possible_duplicate` | Another invoice from the supplier that has been matched, and is not rejected, has the same number. [Duplicates](#duplicates) says when an invoice that waits is from the supplier |
| `same_number_rejected` | An invoice with the same number has been rejected, and [the rejection saved](approval.md#rejecting) this supplier |
| `bank_account_not_known` | `bank_accounts` is not known or is empty |
| `bank_account_differs` | The file names another account than the supplier's saved one, also when it names both. Spaces and the letter case of A to Z do not count |
| `bank_account_changed` | Someone changed the supplier's saved account, and since the last change no person has approved an invoice from the supplier. An invoice that needs two people counts when the second has approved. One that went through on its own does not count. The first load of a supplier is not a change, but a change back to an earlier account is. The same account with other spaces, or with another letter case of A to Z, is no change, and [the rule for who may approve](approval.md#a-changed-bank-account) compares in the same way |
| `line_not_on_order` | No line on the order has the same description. Letter case and the number of spaces do not count. This is also what keeps another text out of a description: a word more, and the line is not on the order |
| `line_uncertain` | Several lines on the order have the same description, or several lines on the invoice belong to the same one |
| `price_differs` | The amount of the line is more than `ROUNDING` from its quantity at the order's price |
| `not_enough_left` | The quantity is larger than what is left on the order line. Several lines on the invoice for the same order line count together |
| `amount_not_positive` | A quantity or the total is zero or less, or a price, an amount or the tax is less than zero |
| `line_sum_wrong` | The amount of the line is more than `ROUNDING` from its quantity at its own unit price |
| `total_wrong` | The amounts of the lines and the tax are not exactly the total |
| `tax_too_high` | The tax is more than `LARGEST_TAX_SHARE`. 2.70 on 10.00 is not, and 2.71 on 10.02 is |
| `total_too_large` | The total is `TOTAL_FOR_A_PERSON` or more |

A rule that needs a missing value or an unknown record is left out, and the missing part is itself a reason. When several lines on the order have the same description, the price and the quantity are not compared for that line of the invoice.

## One step in the database

`save_values` saves the values and moves the invoice from `received` to `read`. An invoice in another state keeps what it has.

`match_invoice` does the rest in the caller's transaction. The isolation level has to be Read Committed, which is PostgreSQL's default. At any other level it stops with `WrongIsolationError` before it reads or saves anything, because a transaction at a higher level may not see what another matching used while it waited:

1. It locks the invoice, the invoice number, the order's number, the order, its lines and the suppliers, always in that order. Two matchings therefore wait for each other and cannot lock each other out. A change to the order or the supplier waits too, or is finished first and counts. One that waits more than 5 seconds for a lock gets [503](sign-in.md#the-answers) and saves nothing.
2. It reads the confidence of each value from `value_sources`, for the version of the invoice that it has locked.
3. It works out what is left: the quantity on the order line minus all rows for it in `purchase_order_line_uses`.
4. It compares `other_texts` with the name and the address of the supplier that it has locked. [A correction and an approval](approval.md) do the same, so what is saved at that moment counts.
5. It looks for a change of the supplier's account that no person has approved an invoice after. It does this after the supplier is locked, so a change that was saved while the matching waited counts.
6. It saves the outcome in `matchings`, with the versions of the invoice, the order, the supplier and the rules.
7. If the invoice goes through, it saves what it uses of each order line and the invoice becomes `approved`. Otherwise the invoice becomes `waiting_for_person` and uses nothing.
8. It copies the order's `responsible` to the invoice, also when the order has none. An invoice without a saved order keeps the person it had.

If it stops before the transaction is saved, nothing is saved, and it can run again. An invoice that is already matched keeps its outcome, and `match_invoice` answers with it.

## The responsible person

When an order is loaded with another `responsible`, or without one, the invoices that wait for a person and have its number follow in the same transaction. The new person can see them. The person before no longer can, unless that person has the right `Invoices.ReadAll`. The same happens when an order is loaded for the first time and invoices with its number already wait. An approved or rejected invoice keeps the person it had.

The history of each invoice that follows has a row with who loaded the order, and the person before and after. The invoice also gets a new version, so an approval that names the version before is refused. The first of [two approvals](approval.md#two-people) then no longer counts, as after any other change of the order.

The load locks the waiting invoices first and then the order's number, in the same order as the matching. If another invoice has come to the order in the meantime, it lets go of the locks and starts again, so that it never holds the order while it waits for an invoice. A decision that is saved first counts, and that invoice keeps its person. After the load, a decision by the person before gets 404. With `Invoices.ReadAll` it gets 409 when it names the version before. That person can still open the invoice, and decide about the current version with the right `Invoices.Approve`.

## Duplicates

The function `cleaned` in the database takes away letter case, spaces and punctuation, so that `D/17-a` and `d 17 A` are the same number. The matching sends the second one to a person. Two matchings with the same cleaned number wait for each other, so the second sees the first.

Another invoice with the same number counts as the first one when it is not rejected and was saved with the supplier when it was last matched.

The first may also have been matched before its supplier or its order was loaded. The matching of the second therefore looks at what is saved now too. An invoice with the same number that waits for a person also counts as the first one in these two cases, whichever supplier it was saved with:

- It has the supplier's name, and its order is not from another supplier with that name.
- Its order is from the supplier, and its name is not the name of another saved supplier.

The database also has the unique index `approved_once`, on the supplier and the cleaned number of approved invoices. It refuses a second approved copy from any program, also when the two arrive at the same time. It also refuses to approve an invoice without a supplier or a number.
