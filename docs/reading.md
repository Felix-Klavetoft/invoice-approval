# How an invoice is read

`invoice_approval.reading` turns one PDF into the values that the rest of the core needs, each with its place on the page. `READING_GATEWAY_MODEL` names another model than the usual one, `MODEL` in [gateway.py](../src/invoice_approval/reading/gateway.py). `READING_GATEWAY_URL` has to start with `https`, unless the gateway is on this computer, since the key goes there.

A reader follows `Reader` in [reader.py](../src/invoice_approval/reading/reader.py): it gets the file and `Companies`, which holds the names of your own company and the names in the supplier register. It gives an `InvoiceReading` or raises `NotReadError`. It does not open the database. There are two readers. `LocalReader` is the default and is described here. `FoundryReader` asks Azure Content Understanding and is described in [foundry-reader.md](foundry-reader.md). Both use the same rules for [when a value has a source](#when-a-value-has-a-source).

## Read one invoice

This command reads one PDF and writes each value with its place on the page as JSON. It asks an open model that you run yourself, through the gateway of [local-llm-platform](https://github.com/Felix-Klavetoft/local-llm-platform) v0.1.0. Start that first, and make a key for a team. Its README needs a Mac with Apple silicon and 24 GB of memory.

1. Save the gateway's address and the key in a file. Paste these lines, then type or paste the key and press Enter. The key is not shown:

   ```
   (
   umask 077
   echo "READING_GATEWAY_URL=http://127.0.0.1:8080" > .env.gateway
   chmod 600 .env.gateway
   read -rs KEY && echo "READING_GATEWAY_KEY=$KEY" >> .env.gateway
   )
   ```

   8080 is the gateway's port in that project's README. The [core service](core-service.md) on 8000 is another program and must not get the key. The text of each invoice and the key go to the address you write here. The address must start with `https`, unless the gateway is on this computer.

2. Read an invoice from the [sample invoices](sample-invoices.md). They are all sent to Halvermere Workshops Ltd. For your own invoices, give the name of your own company, and repeat `--own-name` if invoices write it in more than one way:

   ```
   uv run --env-file .env.gateway python -m invoice_approval.reading samples/invoices/0001.pdf --suppliers samples/suppliers.json --own-name "Halvermere Workshops Ltd"
   ```

The page decides, and the model's answer has to agree with it. A value that the page does not show at the right label, or shows in two ways, is written as missing, with the reason. The tax, the total and the currency are found only when the amounts add up with the line items. A name that you give with `--own-name` is never given as the supplier. If the file cannot be read or the gateway does not answer, the command says why, and if the invoice should go to a person, be tried again, or if the settings are wrong.

What the model proposed for a missing value can hold any character. One that cannot be printed is written as its JSON escape, such as `\u202e`.

Each found value has a `confidence`: `high`, `medium` or `low`. It says which checks the value has passed, and not what the model thinks of its own answer. [matching.md](matching.md#the-confidence-of-a-value) has the levels. The command does not notice hidden text, so do not trust a reading without looking at the page. [Check a PDF file](document-check.md#check-a-pdf-file) looks for hidden text.

## What the local reader does

1. It takes the letters and their positions from the PDF in a process of its own, which it ends after 10 seconds.
2. It puts the letters together into numbered rows, and sends the rows to the model through the gateway. The gateway accepts no format to follow, so the instructions describe it. An invoice with more than 10 lines is [asked about in parts](#long-invoices).
3. It checks the answer against the format. One more key, the same key twice, a number where a text belongs, or text around the JSON makes the answer count as unreadable.
4. It reads the page without the model: the values at the labels it knows, the rows in the item table, the amounts and the currencies.
5. It compares the model's answer with that. A value is found only when the page gives one reading and the model's text for it fits. The value and its place always come from the page.
6. It gives each found value [a confidence](matching.md#the-confidence-of-a-value), from the checks that the value has passed.

So the model can make a value missing, but it cannot choose between two values that the code has read, or leave out a line that the code has read without a mark.

The lists of labels say what may give a value. The rules below say what else on the page is a reason for doubt, and doubt makes the value missing. An invoice too many for a person costs less than a wrong value.

An item that takes two rows on the page, such as `Packing tape` with `2 @ 50.00` in the row below, is sent to the model as one row with the number of the second. A cell in the answer that is empty, `null` or the word `null` is a cell that the model left out. A quantity that the model copied together with its price, such as `2 @ 50.00`, counts as the quantity in it.

### Long invoices

The gateway allows 1,024 tokens for an answer. Counted on 2026-12-28 with the model's own tokenizer, a line item takes about 60 tokens in the answer and the other values about 220. That was for the 100 sample invoices of seed 1. The longest answer for nine lines had 746 tokens, and the shortest for 17 lines had 1,195.

- **Up to 10 lines:** one question about the whole invoice. A second question would only take longer.
- **11 to 100 lines:** first one question about the rows outside the item table and its headings. Then one question for every ten lines, with the headings and the numbers of the rows to read. The last question also has every row after the last line, so a line there that the code has not found is asked about too.
- **More than 100 lines:** the invoice goes to a person without a question.

Lines here are the ones that the code has found on the page. Each part is checked against the format. The row that the model names for a line only decides between lines with equally many equal cells, since the cells themselves say which line it is. A line that the model gives twice leaves at least one line without a source. If one part fails, the invoice is not read, and no more parts are asked for. The parts are then put together and compared with the page as one answer, so a line that the model left out stays as a line with missing values.

All questions about one invoice share the limit of 130 seconds. An invoice with 100 lines takes 11 requests, which count towards the limits of your key at the gateway.

## When a value has a source

Each value is `value` with its `sources` and its `confidence`, or `missing` with a reason. When the model gave a value that was turned down, `proposed` has it. [The approval page](approval-page.md#what-the-model-proposed) shows five of them to the person. A source is the text and the page and box around it, in points of 1/72 inch from the lower left corner.

| Value | What the page has to show |
| --- | --- |
| Supplier | The name of one company in the register that is not your own, at a label for the sender or as the first name on the page |
| Invoice number, order number | One number at a label such as `Invoice number` or `Purchase order`, and no other number at a [weak or unknown label](#weak-labels) |
| Date | One date at a label such as `Invoice date`, and no other date on the page except at a label such as `Due date` or `Delivery date`, or in the item table |
| Tax and total | Line items, tax and total that add up to the cent, no amount under the total, and no other amount that is left over |
| Currency | The tax and the total, and one currency. It is shown at an amount with a label such as `Total`, in the item table, at the label `Currency` or in a sentence such as `All amounts are in GBP`, and no other currency is on the page |
| Line item | A cell under each of the headings for description, quantity, unit price and amount, or a row such as `5 @ 3.40` with the amount after it and the description before or above it |

The label of a value is the text before it in the same piece of text. If there is none, it is the piece to the left if that is a label, and otherwise the piece just above. The labels are fixed lists in English in [labels.py](../src/invoice_approval/reading/labels.py) and [line_items.py](../src/invoice_approval/reading/line_items.py).

### Tax and total

The tax and the total are found together or not at all. If the model leaves one of them out or gives another amount, both are missing. The text that it gives for a tax may hold more than the amount, and one number in it that is right is enough: `VAT 20% | 10.00` counts for a tax of 20.00, because of the 20 in it. All of this has to hold:

- Every line item has a quantity, a unit price and an amount that the code can read.
- The amounts of the line items plus the tax are the total. The tax can be one row, or several rows that are added up. There has to be a row for it, also when the tax is 0.
- Nothing but the total stands after the total. This starts at the first row under the item table that has a label such as `Total` and the amount that the line items and the tax add up to. Any other amount to the right of it or in a row under it makes the tax and the total missing, whatever it is called: `Deposit | 60.00` and `Discount | 0.00` do, and so does `Paid | 360.00` in a row under a total of 360.00. The total may be printed there again at such a label. In the total's own row, an amount as large as the total counts as the total printed again, whatever it is called. `Total | £360.00 | Paid | 360.00` in one row therefore leaves the total found. [The check of the file](document-check.md#payments) reports such a payment. When the total stands only above the item table, the rule starts after the last amount at a label for tax.
- Every other amount outside the item table is, by itself, the sum of the line items, the tax or the total. Only amounts at a label for tax may be added up, and amounts inside such a label, as in `VAT 20% on 200.00`. At most ten amounts are added up in this way. An amount is not at the label for tax when another word of four letters or more stands to the left of it and nearer to it in its row, as in `VAT 20% | 60.00 | Paid | 25.00`. The same holds for an amount under a heading `VAT` in a row such as `Deposit paid | 25.00`. Without such a word in its row, an amount under that heading counts as a tax.
- An amount here is a number with two decimals, a number beside a currency sign or one of the codes in [printed.py](../src/invoice_approval/reading/printed.py), a number right after a label for tax or total in the same text, or a number alone in the column of the sums. A sign that touches the number does not hide it: `Discount........12.00`, `12.00;discount` and `Amount due....108` all have an amount. A percentage and a date are no amounts, so `Group 3.12.00`, which can be read as a date, has none. A percentage of two digits or more right after a currency, such as `GBP 20%`, or with three decimals, such as `12.345%`, makes the tax and the total missing.
- A text at a label for tax or total that has a number and no words, but cannot be read as an amount, such as `Amount due | 108.-`, makes the tax and the total missing.
- No other text in the column of the sums has a number. The column is what stands over or under an amount at a label for tax or total. On a page with an item table, this rule begins at that table. A date, a percentage, a page number, and the text at a label such as `Invoice number`, `IBAN` or `Issued by` are left out, but not the text at a [weak or unknown label](#weak-labels). A number alone in the column is an amount at any label, also above the item table, so `Invoice number | 1187` there makes the tax and the total missing. So do `25 paid`, `25 kr` and `CR 360`, and an address or a sentence with a number that reaches into the column.
- An amount at a label such as `Amount due` or `Balance due` is the total.
- The page has no mark of a credit that the code knows: `-25.00`, `25.00-`, `(25.00)`, `CR 25.00` or `25.00 CR`, the same around a whole amount that stands alone in its text, such a mark alone in a cell, or the words `credit note`. The rule above notices any other mark that stands in the same text as the number. Outside that rule, a mark can be overlooked. A code after the number hides it, as in `-60 GBP`, `(60 GBP)`, `60 GBP CR` and `(60.00 GBP)`, and so does a mark that is a word in the label, as in `Refund | 60 GBP`. Each of these looks like any amount of 60, which is enough under the total but not above it.

So the tax and the total are missing on an invoice with freight, a discount after the items, a deposit, rounding or an earlier balance in its sums, unless that amount stands above the total and is as large as one of the sums, or is written in a way that these rules overlook, such as `Deposit | 25` outside the column of the sums. Such an invoice goes to a person too, because [every text has to be known](#every-text-has-to-be-known). A VAT summary under the total goes to a person, and so does one above it with several net amounts in a column of their own. A page that says `credit note` goes to a person too.

### Weak labels

`Our ref`, `Order ref.`, `Your ref` and `Date` can mean several things. A value there that differs from the one at a clear label makes that value missing. Without a clear label, a weak one counts only in these cases:

- **Invoice number.** `Our ref` or `Invoice 1187` counts if no other text on the page ends with a number that the code cannot explain.
- **Order number.** `Order ref.`, `Order number` or `Your ref` counts if the value itself starts with `PO`.
- **Date.** `Date` counts if it stands above the item table with the date in the same row, and no other date is unexplained.

An unknown label is a text that ends with a word such as `no` or `ref`, or that has a colon with the number after it in the same piece of text. `Quote no | Q-77` and `Quote: Q-77` are doubt. `Quote | Q-77` in two pieces is not noticed.

### Supplier

- A name that you give as your own never counts, wherever it stands and also when it is in the register. Capitals, and spaces and punctuation between the words, make no difference. Punctuation inside a word does: `S.A.` and `SA` are two names, so give each spelling with an `--own-name` of its own. A registered name that shares words with your own name in the same place, such as `Halvermere` in `Halvermere Workshops Ltd`, does not count there either.
- The names of two other registered companies make the supplier missing, wherever they stand, also in a sentence, in brackets or in the item table. A carrier or a bank in the register therefore does so.
- The labels for the sender are `From`, `Supplier`, `Seller`, `Vendor`, `Issued by`, `Sold by` and `Remit to`. The name stands after the label, to the right of it or as the next text under it.
- A name under a label such as `Bill to` does not count. That place goes down the label's column to the item table, except for a name right at a label for the sender.
- A name without a label counts only if just labels and titles stand before it, no label for the sender is on the page, and the next row under it is a label or has a digit, like most addresses.
- A name has to stand in one piece of text. A name that goes on in the next row is not noticed.

### Currency

The currency is found only when the tax and the total are.

`$` counts as USD. `A$` or `¥` beside an amount makes the currency missing. So does another currency in a sentence, such as `Payments in EUR are welcome`.

A short word that the code does not know as a currency, such as `kr`, `Dhs` or `AED`, also makes it missing when it stands right beside one of these:

- An amount with two decimals, such as `kr 4700.00`.
- An amount at a label such as `Total` or `VAT`, such as `Total | kr 360`.
- The words of such a label, with a whole number beside them, such as `Total kr | 360`.

Elsewhere it can be overlooked, as in `Approx. | kr 4700`, `Discount | AED 1650` and `Equivalent to AED 1650`. In the column of the sums, such a text makes the tax and the total missing, and the currency with them. A few short words, such as `pcs` and `kg`, are known not to be currencies.

### Line items

A row in the item table with a number that the code cannot read stays as a line, with the cells that can be read. A minus sign alone in a cell, or a number in brackets, leaves the numbers of its row missing. A description is missing when a text stands alone in the row just above or below, close to it. A text that looks like a heading or a sum, such as `services` or `Total 20.00`, is not noticed there. A row such as `2 @ 50.00` has no such check: with `Brown` in the row above `Packing tape`, the description can be `Packing tape`. An invoice with a table that the code does not recognise, such as one with only two columns, has no line that can be read.

### Reasons

| Reason | Meaning |
| --- | --- |
| `not_answered` | The model gave no value, or no value for the tax or the total that this one depends on. For a line item, the page has the row and the model left it out. An invoice without any line has one line with this reason |
| `no_source` | The page does not show the value at a label that the code can read, or the model gave another value. The tax, the total and the currency can also have the reason of the tax or the total |
| `two_readings` | The printed text can be read in two ways, such as `03/04/2026`, `14/03/26` or `1,360` |
| `contradiction` | The page shows several values, such as two different invoice numbers |
| `does_not_add_up` | The page has an amount at a label for tax or total, but the sums do not prove it |

## Every text has to be known

An invoice goes through without a person only when the program can account for every text on every page. [known_text.py](../src/invoice_approval/reading/known_text.py) looks at each piece of text after the reader is done, whichever reader read it. It takes the piece whole and as it is printed. One that is not in this table gives the invoice the reason `unknown_text`, and the person sees the text itself. The supplier's own texts are compared later, [when the invoice is decided](matching.md#one-step-in-the-database).

| Known text | What it has to be |
| --- | --- |
| A label with its value | A label from the list below, with the value that was read right after it, to the right of it or just below it. The label and the value can stand in one piece, as in `Invoice number: BP-17` |
| A value | One that stands at such a label. The same value printed again at a label is known. Another value there is not. The next table says what can count as a value |
| The sum of the goods | At `Subtotal` or `Goods`, exactly the sum of the lines that were read |
| The tax rate | `Tax 20%`, `Tax at 20%` or `Tax (20%)`. The rate has to give the tax from the sum of the goods, to half a cent |
| The supplier | Its name, street, town or e-mail address, or the street and the town with a comma between them. They have to be saved for the one supplier that the invoice is matched to |
| Your own company | A name from `--own-name`, or an address from `--own-address`. One line of the address is enough, or several lines after each other with a comma between them |
| The item table | A heading from the list below, and each cell that was read as a quantity, a price or an amount, or together as in `5 @ 3.40` |
| A description | The one that was read. The [matching](matching.md#the-reasons) takes it only when an order line has exactly the same words |
| An item code | Three capital letters, a dash and three digits, such as `LMP-101`. One for each item, under the heading `Item` or `Item code`, or just left of the description in a table without headings |
| A fixed phrase | `Invoice`, `*** INVOICE ***`, `Goods delivered`, a row of 20 dashes or more, and a page number that fits, such as `Page 1 of 2`, `1 / 2` or `Sheet 1/2` |

What was read as a value is known only when something limits its text. The whole piece has to be the value, and not a part of it:

| Value | What limits it |
| --- | --- |
| Invoice number, order number | One piece of A to Z, digits, `-` and `/`, with a digit. After the first digit, each letter has a digit right after it, so no two letters stand next to each other there. `BP-17`, `17-B204`, `B17/204` and `PE26-3007` are known. `BP-17 COPY`, `BP-17-CANCELLED`, `BP-17VOID2` and `BP-17A` are not. The order number also has to be a saved order |
| Date | Read whole as one date |
| Currency | The code, which also has to be the order's |
| Goods, tax, total, unit price, amount | Read whole as one amount, with a currency beside it at the most. The sums and the order's prices also have to agree |
| Quantity | Read whole as one number, and not more than what is left on the order |
| Bank account | The accounts that the file names, which have to be the one that is saved for the supplier |
| Description | The words of an order line |

Letter case and the number of spaces do not count in labels, headings, phrases, names and addresses. Everything else does, such as a full stop or a word more.

These are the labels. A colon after them does not count:

| For | Labels |
| --- | --- |
| The invoice number | `Invoice number`, `Invoice no.`, `Our ref` |
| The order number | `Purchase order`, `Your order`, `Your P.O.` |
| The date | `Invoice date`, `Issued`, `Date of invoice` |
| The date to pay | `Payment due`, `Due`, `Pay before`. Any date is known there |
| The currency | `Currency` |
| The total | `Total`, `Total due`, `Amount to pay` |
| The bank account | `Please pay to bank account`, `Pay to account`, `Into account` |
| The companies | `From`, `Bill to`, `Billed to`, `To` |

These are the headings: `Item`, `Item code`, `Description`, `Quantity`, `Qty`, `Unit price`, `Price each` and `Amount`.

The lists are the wordings of the three layouts of the sample invoices. They are shorter than the lists of labels that can give a value, so an invoice can be read in full and still go to a person. Some examples:

- **A greeting, a phone number, a VAT number, payment terms** or a note such as `Cancelled` is not known. An invoice with one of them always goes to a person.
- **A value that was not found** is not known either, and neither is its label. An invoice with a missing value therefore often has this reason too. The text stays unknown after a correction, so the person accepts it in [the approval](approval.md#approving).
- **An address that is not saved** is not known. Neither is a name that is written with other signs or spaces than the saved one, such as `BirchPaper` for `Birch Paper`.
- **An invoice that no reader could read**, or that an earlier version of the program read, has no list of texts. It gets the reason `texts_not_checked`, and a person has to look for more than the values on the page.

### What can still go through

The program knows texts, not what they mean together. Look at the document before you pay. These are known to be missed:

- **A second number in the form and the place of an item code.** `ABC-123` just left of the description, in a table without another code in that row, is taken for a code.
- **A word that is a part of a number**, before its digits and without a space, such as `VOIDBP-17`. No list of words is searched. The same goes for a mark after it that is made of digits, or of single letters with a digit after each, such as `BP-17-C2`. The other way round, a right number with a word after its first digit, such as `2026-INV-14`, is never known, so an invoice with one always goes to a person.
- **A picture so pale that a person hardly sees it.** [The check of the file](document-check.md#what-it-does-not-notice) stops a picture that it can see, but not one that differs too little from the paper.
- **A sign made of lines**, and what another program than PDFium shows. [document-check.md](document-check.md#what-it-does-not-notice) says more.
- **A wrong date to pay.** Any date is known at `Payment due`, because nothing saved says when an invoice is due.
- **Words that are already on your order, in the supplier register or in your own address.** They are known because you saved them, whatever they say.

## When nothing is read

`NotReadError` says why, and if the invoice goes to a person or can be tried again. The reasons are in `WhyNotRead`.

| Limit or fault | Next step |
| --- | --- |
| Larger than 5 MiB, more than 10 pages, more than 20,000 characters, or more than 10 seconds to take out the text | A person |
| More than 32 MiB of content when it is unpacked. Only content packed with Flate, alone or inside ASCII85, is counted | A person |
| More than 512 MiB of memory on top of what the process that opens the PDF had used at its start, on Linux and macOS. This is checked every 20 milliseconds, so the process can use more for a moment before it is stopped. Windows has no such limit | A person |
| The process that opens the PDF stops before it is done | A person |
| Not a PDF, broken, needs a password, or has no text | A person |
| The invoice or the answer is too long for the model. The gateway takes 4,096 tokens for the question and the answer together, unless its settings say otherwise, and the answer has 1,024 of them | A person |
| More than 100 line items | A person |
| The answer, or one part of it, does not follow the format | A person |
| The gateway is full, at a limit, or slower than 130 seconds for all questions together | Try again |
| The gateway does not answer. A program at its address that does not speak HTTP looks the same | Try again, and check the address if it happens again |
| The gateway refuses the key or the request, or another web server answers at its address | Correct the settings, then try again |

The reader never tries again by itself. The key is not in any of these messages.

## What it does not do yet

- **In another layout, expect every invoice to go to a person.** The rules are tested on the three layouts of the sample invoices, the three of the trial and pages made for the tests. [Two other layouts](#two-layouts-it-was-not-built-for) left out values that a person sees at once.
- **Another company than the sender can count as the supplier when the sender is not in the register.** This can happen when that company is in the register and stands where a sender does. Examples are a third company that the invoice is addressed to, without a label or under `Bill to` but with `From:` just to the left of its name, a company at `Remit to`, and a logo alone at the top.
- **Another currency can be overlooked** when it is written in a way that [the rules above](#currency) do not notice.
- **The match against the order is what stops a wrong supplier or currency.** [The processing](processing.md) runs it on each invoice. The command that reads one file does not.
- **An invoice that is already paid is not always noticed here.** `Paid | 360.00` under the total makes the total missing, but the same row above the total does not, and neither does the word `PAID` alone. [The check of the file](document-check.md#payments) finds all three.
- Your own company counts as any other company under a name that you have not given.
- Australian and Canadian invoices that write only `$` are read as USD.
- It does not find text that the page hides, and it does not read payment details. White or covered text can count as a source. [The check of the file](document-check.md) does both, and [the processing](processing.md) runs it first.
- In an invoice with more than 10 lines, the model is asked for the currency without the rows of the items. A currency that stands only in those rows can be missing.
- [The report on the development invoices](reports/reading-development-2026-12-28.md) shows how well the model reads the three layouts that the rules were written for.

A found value is not an approval. [The processing](processing.md) matches each invoice against its purchase order before anything goes through on its own.

## Two layouts it was not built for

[The report on the held-back invoices](reports/reading-held-back-2026-12-28.md) has 50 invoices in each of two layouts, `form` and `margin`. No invoice had every value, and no value that was found was wrong. The reader checks each value on its own and does not recognise a layout, so the run does not show that it would notice every unknown one.

In `form`, the supplier was found in all 50, and every cell of the item table but one. This stopped the rest:

- **`Document no.` is a label for some number, not for the invoice number.** The invoice number was therefore missing. The number at that label could also be the order number, which gave the order number the reason `contradiction`. With the label `Invoice no.` in its place, the code finds both numbers in all 50.
- **`Document date` and `Amounts in` are not among the labels** for the invoice date and the currency.
- **The model often gave only the label for the tax**, such as `VAT 10%`. That was so in 45 of the 46 invoices without a tax.

In `margin`, nothing was found in the 36 invoices that were read, and 14 were not read:

- **The labels are written as sentences**, such as `This is invoice`, `sent on` and `for your order`. The lists do not have them.
- **The supplier stands at the foot of the page** without a label.
- **The item table has headings such as `what` and `each`**, so the code found none of its lines.
- **A long invoice is asked about in parts only when the code finds its lines.** The nine invoices with 17 lines or more were therefore asked about in one question, and the answer did not fit. In five with 7 to 9 lines, the answer did not follow the format.

More labels are not enough for `margin`. With labels and headings that the lists have, the code still finds no supplier, invoice number, order number or date there.
