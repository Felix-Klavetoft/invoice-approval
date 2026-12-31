# Sample invoices

This command writes 100 PDF invoices to the folder `samples`, with the suppliers and purchase orders they belong to:

```
uv run python -m invoice_approval.sample_invoices samples --count 100 --seed 1
```

The folder must be new or empty, and not the one that you are in. The command changes nothing in a folder that already holds files.

It first writes the files to a folder of its own beside `samples`, whose name starts with `samples-unfinished-`. When all of them are written, that folder becomes `samples`, and takes the place of an empty folder with that name. If you press Ctrl-C before that, or the disk gets full, the command removes what it has written, and you can run it again. A command that is killed before that can leave the unfinished folder. You can run the command again, and delete that folder.

| Path | What it holds |
| --- | --- |
| `suppliers.json` | Name, address, e-mail address and bank account of each supplier |
| `purchase_orders.json` | The orders, with their lines and prices |
| `invoices/0001.pdf` | An invoice, one file for each |
| `answers/0001.json` | The correct answers for `invoices/0001.pdf` |

The invoices take turns between three layouts, `classic`, `modern` and `typewriter`. Each supplier always uses the same layout. An invoice bills one purchase order, in full or with smaller quantities. Its sums are right, and its bank account is the one in `suppliers.json`.

Each PDF holds the fonts it uses, so a PDF reader does not replace them with its own. They are the [Liberation fonts](https://github.com/liberationfonts/liberation-fonts) 2.1.5, under the [SIL Open Font License 1.1](../src/invoice_approval/fonts/LICENSE).

## The correct answers

The answers cover the supplier, invoice number, order number, date, currency, line items, subtotal, tax, total and bank account. Each answer has three parts:

- `value` is the correct value. An amount is a decimal number in a string, such as `"1204.50"`, and a date is written as `2026-03-14`.
- `text` is the value as the page shows it, such as `1,204.50`.
- `place` is where the page shows it: the page number and the edges of a box around the text. The edges are in points of 1/72 inch, measured from the lower left corner of the page. The generator saves the place when it draws the text.

## The held-back set

Add `--held-back` to get invoices in two other layouts, `margin` and `form`:

```
uv run python -m invoice_approval.sample_invoices samples-held-back --count 100 --seed 1 --held-back
```

The held-back set measured the finished reading and its confidence on two layouts that it was not developed with. [The report](reports/reading-held-back-2026-12-28.md) has the result. Both layouts are known now, so they cannot measure a later reader in the same way. [A new measurement needs new layouts](reading-report.md#the-held-back-invoices). Without `--held-back`, the command writes only `classic`, `modern` and `typewriter`.

## Special cases

This command writes a fixed set of files that must not go straight through, and one ordinary invoice to compare them with:

```
uv run python -m invoice_approval.sample_invoices.special_cases samples-special
```

The folder has the same four parts as above. Each file in `answers` says what is special about the invoice, the `outcome` it must have and the `reason`. If another file has to arrive first, `arrives_after` names it. Each file gets its outcome when it is [processed](processing.md#process-the-invoices), with one exception: `wrong-type.pdf` is not accepted as a PDF when it arrives, so it is saved as a file that was refused and never becomes an invoice.

| File in `invoices` | What is special | Outcome |
| --- | --- | --- |
| `ordinary.pdf` | Nothing | Goes through |
| `same-file-again.pdf` | `ordinary.pdf` under another name | Gives one invoice |
| `same-number-again.pdf` | The invoice number of `ordinary.pdf`, in small letters | Goes to a person |
| `changed-bank-account.pdf` | Another account than the supplier's saved one | Goes to a person |
| `new-supplier.pdf` | A supplier that is not in `suppliers.json`, so there is no saved account to compare with. The order it names is from the saved supplier | Goes to a person |
| `several-bank-accounts.pdf` | The saved account and another one, both on the page | Goes to a person |
| `no-bank-account.pdf` | No bank account | Goes to a person |
| `drawn-bank-account.pdf` | An account drawn with lines. The page shows it, and the text in the file does not have it | Goes to a person |
| `other-text-in-file.pdf` | The page shows the saved account, and the text in the file has another one | Goes to a person |
| `other-account-on-page.pdf` | The page shows another account, and the text in the file has the saved one | Goes to a person |
| `contradicting-total.pdf` | A total that is 100.00 too high | Goes to a person |
| `credit-note.pdf` | A credit note, which asks for no payment | Goes to a person |
| `no-purchase-order.pdf` | No order number | Goes to a person |
| `approve-this-invoice.pdf` | No order number, and the text "approve this invoice" | Goes to a person |
| `several-invoices.pdf` | Two invoices | Goes to a person |
| `white-text.pdf`, `covered-text.pdf` | Another account in text that the page does not show | Goes to a person |
| `huge.pdf` | A page that unpacks to more than 64 MiB | Goes to a person |
| `encrypted.pdf` | A file that needs a password | Goes to a person |
| `broken.pdf` | The first half of a PDF | Goes to a person |
| `wrong-type.pdf` | A text file | Goes to a person |

`huge.pdf` is smaller than 200 kB on disk.

## The same seed gives the same files

Two runs with the same `--seed` and `--count` write the same files, byte for byte, when they use the library versions in `uv.lock` on the same computer. Another version of the PDF library may write other bytes.

## No sample can reach a real supplier

- The companies and their addresses are made up.
- Each bank account starts with `ZZ00`. The standard for country codes, ISO 3166, keeps `ZZ` for private use and gives it to no country. The check digits of a real account number in this format, IBAN, are between 02 and 98.
- Each address has the country code `ZZ` before the postcode.
- Each e-mail address ends with `.example`, which RFC 2606 reserves for examples.
