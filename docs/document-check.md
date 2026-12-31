# How the PDF file is checked

`check_document` in [document_check.py](../src/invoice_approval/reading/document_check.py) looks at one PDF, without a model. It finds the bank accounts that the document names and what is wrong with the file. [The processing](processing.md) runs it on each invoice before the reader.

The check has a list of what is known to be fine on a page. Anything else makes the answer a fault or `null`, which means not known. In [the matching](matching.md), both are reasons for a person.

**Only invoices in the Liberation fonts can pass today.** With text in any other font, `bank_accounts` is `null`. `document_faults` is also `null`, unless a fault is found, for example from the words in the text. [Fonts](#fonts) says how to add one.

## Check a PDF file

This command finds the bank accounts that a PDF invoice names, and what is wrong with the file. It needs no model. Use the files from [Special cases](sample-invoices.md#special-cases):

```
uv run python -m invoice_approval.reading.document_check samples-special/invoices/covered-text.pdf
```

It writes JSON:

```
{
  "bank_accounts": null,
  "document_faults": [
    "hidden_text"
  ]
}
```

`null` means not known, and an empty list means none. The faults are a file that cannot be read, hidden text, a credit note, several invoices in one file, and a payment that is already made. `ordinary.pdf` gives its account and no fault.

The check compares a picture of the page with its text. Only text in the Liberation fonts can be compared today, so an invoice in another font does not pass. Its account is `null`, and so are its faults when none is found. The same goes for an invoice with a logo or a link. A number with eight digits or more, such as a long phone number, makes only the account `null`, unless the file names two accounts. [document-check.md](document-check.md) says what is checked and what is not.

## What it gives

| Value | Content |
| --- | --- |
| `bank_accounts` | Each account that the text names, once, without spaces. It is empty when the text has no account and no label for one. It is `null` when the page does not match its text. It is also `null` when an account may be missing or only partly read, unless two different accounts were read in full |
| `document_faults` | The faults below. It is empty when nothing is wrong. It is `null` when no fault was found but the check cannot be sure, because the page does not match its text or no text is a title such as `Invoice` |

| Fault | When |
| --- | --- |
| `not_readable` | The file is not a PDF, is broken, needs a password, has no text, or is larger or has more pages, characters or unpacked content than [the limits of the reader](reading.md#when-nothing-is-read) |
| `hidden_text` | The page does not show a letter that the text has, or shows another one in its place |
| `credit_note` | A row says `credit`, `refund` or `reversal`, also with spaces between the letters or inside a longer word |
| `several_invoices` | There are signs of [more than one invoice](#several-invoices) |
| `payment_made` | A text has [a word for a payment](#payments) and is not one of the harmless forms |

A check that does not finish gives neither value, because it has not found anything about the file. That is when it takes more than 10 seconds, needs more memory than [the limit](reading.md#when-nothing-is-read), or when the process that opens the PDF stops or meets an error of its own. The command then writes the reason and ends with exit code 1, and [the processing](processing.md#when-the-check-does-not-finish) tries again.

A page that does not match its text can still get a fault from the words in the text. `bank_accounts` is then `null`, which says that the page was not fully checked.

## The page and its text

The check draws the page twice and compares the pictures, at three pixels for each point of 1/72 inch:

1. It draws the page as it is in the file, with PDFium.
2. It draws a page of its own. That page has only the lines and fields that count as harmless, and each letter of the text at the same place, in the same size and color, in a font that the check knows. It tries one font after another.
3. A letter is shown when its place looks the same in both pictures, in one of the fonts.
4. The rest of the page has to look like the harmless lines and fields alone.

So an image, a curve, a letter drawn with lines, a font that shows `7` where the text says `6`, and text under a white box are all differences. None of them needs a rule of its own.

This is what counts as harmless:

| Part | What it has to be |
| --- | --- |
| Letter | A character of ASCII or Latin-1, or one of `‘ ’ “ ” • … ™ €`. Upright, not stretched, in a font that is in the file, and 5 points or larger. The background is even in color, and at least 96 of 255 shades lighter or darker. No other letter covers more than 30 % of it |
| Line | Straight and without dashes, at most 2 points thick. It goes across for at least 100 points or up for at least 36 |
| Field | A filled rectangle in one color, at least 100 points wide and 10 high |
| Lines and fields together | Two that go across are at least 10 points apart up and down, if one is above the other. Two lines that go up are at least 10 points apart sideways, if they are side by side |
| Page | At most 1200 points on each side, not turned or cut, and without notes, links and form fields |

A letter that differs is `hidden_text` when nothing is drawn at its place. It is also `hidden_text` when other letters in the same font are right and the check can draw every letter on the page. Otherwise the font is unknown and the page is not known. An upright sign right after an italic letter can also be reported as `hidden_text`, such as the colon in `Ref:` when only `Ref` is in italic. A letter that is too small, too faint, on another letter or outside the page is `hidden_text`.

### Fonts

The check knows the seven font files in [src/invoice_approval/fonts](../src/invoice_approval/fonts), which are also the fonts of the sample invoices. To let it check another font, put the `.ttf` file there. Check the font's licence first.

## Accounts

- An account has the form of an IBAN in capital letters: two letters, two digits, and at least 11 more letters or digits. It is written in one piece or in groups of four with a space between them. A word that starts with a capital letter right after it, such as `BANK`, is not taken as a part of it, and makes the accounts not known. The check digits are not checked, because the sample accounts have `00` there.
- It counts wherever it stands. Two different accounts are both given, also when one of the signs below says that there may be one more. Two are enough to stop the invoice, and [no person can approve it](approval.md#approving).
- A text with a word such as `bank`, `account`, `IBAN`, `BIC`, `sort code`, `remit` or `pay to` needs an account in the same text, just to the right of it or just below it. Otherwise the accounts are not known. An e-mail address does not count as such a word. An account that touches an e-mail address or another sign counts as an account, as in `ZZ00123456789012345678;billing@birch.example`.
- Eight digits or more in a row also make the accounts not known, with up to three other signs between two digits. So do two letters and two digits that stand alone, like the start of an account. Dates, amounts with two decimals and accounts that were read are left out.

So a phone number or a VAT number with eight digits or more sends an invoice with one account to a person, but `Tel: 555-0123` does not. A `BIC` in a text of its own to the right of the account sends it to a person too. In the same text as the account it does not when a sign such as a comma stands between them, as in `IBAN: ZZ00123456789012345678, BIC: ABCDZZ22`.

## Payments

A payment, a deposit or a balance that is already made means that the total is not what is left to pay. The check looks for `pay`, `paid`, `deposit`, `advance`, `balance`, `instalment`, `settle`, `receiv`, `outstanding`, `retain`, `retention` and `on account`. It looks in each row, without spaces and punctuation and also inside longer words, so `P A I D`, `Pre-paid` and `Unpaid` count.

A piece of text is left out only when all of it is one of these forms:

- `Pay to bank account`, `Please pay to account no`, and the same with the account after it
- `Pay before`, `Payable by` and `Pay within 30 days`, also with a date
- `Payment due`, also with a date or `within 30 days`
- `Payment terms`, also with a number of days
- `Payment details`, `Payment instructions` and `Payment reference`
- `Amount to pay` and `Total payable`

`Balance due` is a fault, because it can mean that a part is paid.

## Several invoices

Any of these is a fault:

- **Two titles on the first page**, such as `Invoice` and `Tax invoice`. A heading with the invoice's own number is not counted, such as `Invoice TH26-7001`.
- **Another number right after the word `invoice` on the first page**, in the same text, such as `Commercial invoice AB-200` or `Commercial invoice:200` when the invoice number is TH26-7001. Any sign can stand between them. The number can also stand to the right of a text such as `Commercial invoice`, or below it, when the check knows the invoice's own number.
- **Different text at two labels** such as `Invoice number`, also when it does not look like a number, such as `11/26` and `12/26`. Two labels `Our ref` count in the same way, except in the layout named under [What it does not notice](#what-it-does-not-notice).
- **The word `invoice` on a later page**, in any text that is not one of the harmless forms below.
- **A label for the total on two pages**, such as `Total` or `Amount due`, unless the amounts are the same. A column with the heading `Total` counts as such a label.
- **A page number that does not fit**, such as `Page 1 of 1` on the second page or `Page 1 of 3` in a file with one page. It counts inside a longer text too. Without the word `page` or `sheet` it counts only when it stands alone. `1/26` at a label for an invoice number or an order number is not a page number.

These are the harmless forms on a later page. A page with the word `invoice` in a sentence, such as printed terms, goes to a person.

- `Invoice TH26-7001`, `Invoice number: TH26-7001` and `Invoice TH26-7001 - Page 2 of 2`, with the same number as on the first page
- `Invoice date`, `Invoice address` and `Invoice currency`
- `Invoice total`, `Invoice amount` and `Invoice value`, also with the amount

## False alarms

[The run on the 100 held-back invoices](reports/reading-held-back-2026-12-28.md) showed two faults that the files do not have, both in the layout `margin`:

- **`payment_made` on all 50.** The label at the total is `You pay`. It has `pay` in it and is not one of [the harmless forms](#payments).
- **`hidden_text` on 25 of the 50.** The page shows two letters in the supplier's address, the `ZZ` before the postcode. PDFium drew them a little differently in the file and in the check's own page, by more than the check allows. The same letters pass at other places on the page.

A visible title with spaces between the letters, `I N V O I C E`, can get `hidden_text` in the same way. When the title was moved along a line in 400 steps of a hundredth of a point, one place gave it. The check does not know such a title either, so `document_faults` is `null` when it is the only title and nothing else is wrong.

The 50 invoices in the layout `form` got `null` for both values. The lines around its boxes and its table are not [harmless](#the-page-and-its-text) to the check. Ten of them drawn again without the lines passed.

Each of these sends the invoice to a person.

## What it does not notice

This is about the check of the file alone. Only the first three of these can let an invoice through without a person. The others leave a text that [has to be known](reading.md#every-text-has-to-be-known), or are found by [the matching](matching.md).

- **A large sign made of harmless parts.** Long lines or fields can form a large digit, and so can dots or other letters placed as a drawing. To notice that, the check would have to recognise text in a picture.
- **What another program shows.** The check sees the page as PDFium draws it. Another program can draw the same file in another way.
- **A picture so pale that a person hardly sees it.** The word `CANCELLED` drawn as a picture, 12 steps of 255 darker than the white paper, was not noticed. The same picture in black was.
- **A payment in other words.** Examples are `Less | 60.00`, a word that is spelled wrong and a word in another language.
- **An account number in pieces** of fewer than eight digits each, without a label and without a start such as `ZZ00`.
- **A second invoice that gives no sign of its own.** On a later page, that is one with none of these: the word `invoice` outside the harmless forms, a label with another number, a total that differs from the one on the first page, and a page number that does not fit. On the first page, the check does not compare totals, and `Commercial invoice` without a number after it, to the right of it or below it is no sign. Neither is a number that is split by a row of dots, such as `AB........200`. Neither is a number that starts with a word such as `IN`, `PO` or `EUR` and then has a space or a colon, such as `Commercial invoice IN 200`.
- **A second `Our ref` on the first page, when the first one belongs to the title.** That is when a text such as `Our ref: 11/26` stands right below the title `Invoice` or to the right of it. The check takes that text as the number of the title. One more label, such as `Our ref: 12/26`, can then give no fault.
- **If the account is right.** The matching compares it with the supplier's saved account.
