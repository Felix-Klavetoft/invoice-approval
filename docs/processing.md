# How an invoice that has arrived is processed

`python -m invoice_approval.processing` takes the invoices in the state `received`, one at a time and the oldest first. The code is in [processing/](../src/invoice_approval/processing). It is a program of its own, so no request to the core service waits for a model.

## Process the invoices

This program takes each invoice that has been handed in, checks its PDF file, reads it, matches it with its order and saves the outcome. It needs the database and a reader, and not the core service.

1. Load the suppliers and orders of the [sample invoices](sample-invoices.md) in the [core service](core-service.md), with [jq](https://jqlang.org/). `scripts/start.sh` has already done this. The orders have the test user `omar` as `responsible`, so `omar` sees their invoices:

   ```
   scripts/load-samples.sh samples
   ```

   It loads them only in a core service at `http://127.0.0.1:8000`. A supplier or an order that is already saved with a number from the samples is left as it is. The command then says how many of the saved ones differ from the samples.

   A sample supplier that was saved without a street, a town and an e-mail address gets them, if its name and bank account are still the ones from the samples.

2. [Hand in an e-mail](inbox.md) with sample invoices.

3. Process them, with the settings of your own model from [Read one invoice](reading.md#read-one-invoice):

   ```
   uv run --env-file .env --env-file .env.gateway python -m invoice_approval.processing --own-name "Halvermere Workshops Ltd" --own-address "7 Tidemill Lane, ZZ-20455 Corrandale"
   ```

   `--own-address` is the address of your own company, with a comma between its lines. Repeat it if invoices write the address in more than one way. The program runs without it, but then every invoice that shows your address goes to a person.

   Or start [the simulation](simulated-foundry.md#start-it-and-call-it), which knows the right answers, and use the reader for Azure Content Understanding. The command names the simulation's address and its made-up key, so a real endpoint that is set in your shell is not used:

   ```
   READING_FOUNDRY_ENDPOINT=http://127.0.0.1:8020 READING_FOUNDRY_KEY=simulated-key uv run --env-file .env python -m invoice_approval.processing --own-name "Halvermere Workshops Ltd" --own-address "7 Tidemill Lane, ZZ-20455 Corrandale" --reader foundry
   ```

   The program prints each invoice with its new state, and every reason if it waits for a person:

   ```
   01a2ba94-3c1e-7d0a-9b57-5a8f7c0e9d11: waiting_for_person, total_too_large
   01a2ba94-3c1f-7b42-8e6d-1f0b6a2c4e90: approved
   ```

4. Look at an invoice, as in [Hand in e-mails from a folder](inbox.md). `sources` has the page, the box and the confidence of each value that was read.

5. [Decide about the ones that wait](approval-page.md#open-the-page), and [write the approved ones to files](approval.md#the-export).

An invoice goes through on its own only when its total is under 5000, each value has a confidence of `high` or `medium`, [every text on every page is known](reading.md#every-text-has-to-be-known), and it agrees with the order and the supplier. An invoice with an amount of its own for freight or a discount goes to a person, also when it is right, unless that amount is a line in the item table and the order has the same line. [matching.md](matching.md) has all the rules.

The program goes through the queue once. With `--keep-going` it looks for new invoices until you stop it. You can stop it at any time and run it again: an invoice is not approved twice, and it uses its order once. [The export](approval.md#the-export) can write the same file once more after a stop. If the reader does not answer, the invoice stays in the queue and is tried again later, and [after five tries](#when-the-reader-does-not-answer) it goes to a person.

## The steps for one invoice

1. It takes a turn: a row in `reading_turns` that keeps other programs from the invoice for five minutes.
2. It [checks the PDF file](document-check.md), whichever reader is chosen. A file with the fault `hidden_text` or `not_readable` is not sent to a reader. Its values are left empty, and it goes to a person.
3. The reader reads the file, as [reading.md](reading.md) and [foundry-reader.md](foundry-reader.md) describe. Files with the other faults are read too, so that the person sees the values. The faults still stop the invoice, whatever the reader answers.
4. It goes through every text on every page and keeps the ones that no value, no label and not your own company [accounts for](reading.md#every-text-has-to-be-known).
5. It saves the values and their sources, [matches](matching.md) the invoice and saves the outcome, all in one transaction. The matching compares the texts from step 4 with the supplier. If the names of the suppliers are not the ones that the reader used, it saves nothing, and the invoice is [read again](#when-a-supplier-is-loaded-during-the-reading).

No transaction is open while the file is checked and read, so nothing in the database is locked by a slow model.

## When it stops halfway

Stop the program at any time and run it again. Until step 5 is saved, only the turn is. Step 5 is saved in full or not at all. After a stop in between, the reader is asked again, and the values, the matching, the use of the order and the row to export are saved once.

- **Ctrl-C or SIGTERM** gives the turn back. The next run can take the invoice at once.
- **A program that is killed** keeps its turn until the five minutes are over. The next program then takes the invoice.
- **Several programs at once** take different invoices. If one is so slow that another gets its invoice, the first that finishes saves its result and the other saves nothing.

## When a supplier is loaded during the reading

The reader finds the supplier among the names that are saved when it starts. If a supplier is loaded or gets another name before the outcome is saved, the outcome may be wrong. The invoice then stays in the state `received` and can be taken again at once. This uses one of its five tries. If the names have changed again in the last try, the values are saved without the supplier, and the invoice goes to a person with the reason `supplier_missing`.

## When the reader does not answer

An invoice stays in the state `received` while a reader is down, full or slow. It gets five tries, with 1 minute, 5 minutes, 30 minutes and 2 hours between them. After the fifth, it goes to a person with the reason `reader_did_not_answer`.

| What happens | What the program does |
| --- | --- |
| The reader does not answer, is full or is too slow | Puts the invoice off and takes the next one |
| The reader cannot read the file, or its answer does not follow the format | Sends the invoice to a person with the reason `reader_cannot_read` |
| The key is refused, or another setting of the reader is wrong | Puts the invoice off and stops with exit code 1, so that the rest of the queue uses no tries |
| The program itself fails on an invoice | Prints the kind of error without its text, and puts the invoice off. The person who gets the invoice after the fifth try also gets what [the check of the file](document-check.md) found |
| The check of the file does not finish | Puts the invoice off, [up to ten tries](#when-the-check-does-not-finish) |
| The program is killed | The try counts. After five, the next run checks the file and sends the invoice to a person without asking the reader |
| The database does not answer | Stops with exit code 1. With `--keep-going` it tries again after five seconds |
| The database is from an earlier version | Stops with exit code 1 before it takes an invoice, and names [the upgrade](database.md#upgrade-a-database). It asks no reader, and no try is used |

A person can fill in the values by hand with [a correction](approval.md#correcting), which also takes away the two reasons about the reader. Its texts are not checked, so it gets the reason `texts_not_checked`, and a person has to approve it. Look for more than the values on the page. The program never takes up an invoice again that a person has.

It prints the id of each invoice with its state and reasons. It prints no key and no text from an invoice.

### When the check does not finish

The check finds what a person cannot approve, such as a credit note. A person therefore gets an invoice only when [the check of its file](document-check.md) has finished, or when it has not finished by the tenth try.

A check that takes too long, needs too much memory or is stopped says nothing about the file. The invoice then stays in the state `received`. After the fifth try it is tried every 2 hours. If the check then finishes, the invoice goes to a person without the reader being asked.

If the check does not finish in the tenth try either, the invoice goes to a person with the reason `check_not_finished`. [It can only be rejected](approval.md#approving). The same file does not become a new invoice when it is [handed in again](inbox.md), so ask the supplier for a new file if the invoice is right.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | The program has gone through the queue, and no invoice is left or this run put none off. If some are left, it says how many and when the next can be tried. Another program may be working on them, an earlier run may have put them off or been killed, or they have just arrived |
| 1 | This run put an invoice off, and invoices are left. Or it stopped because a setting of the reader is wrong, the database does not answer or is from an earlier version, or the program that read its output has closed it, as `head` does. Each outcome is saved before its line is printed |
| 2 | An option or a setting of the reader is missing or is not valid. No invoice was taken |
| 130 | Somebody stopped the program with Ctrl-C or SIGTERM |

With `--keep-going` the program does not end by itself when the queue is empty or an invoice is put off.

## Where each value comes from

`GET /invoices/<id>` has `sources` beside `values`, with the same names. Whoever may see the invoice may see them. Each source is one of these:

| Source | Meaning |
| --- | --- |
| `{"places": [{"page": 1, "left": 380.0, "bottom": 612.5, "right": 441.2, "top": 624.1}], "confidence": "high"}` | Where the page shows the value, in points of 1/72 inch from the lower left corner. A tax that is added up from several rows has a box for each of them. Every other value has one box, also when the page shows it several times. [matching.md](matching.md#the-confidence-of-a-value) says what the `confidence` means. It is `null` for a value that was read before the levels existed |
| `{"missing": "no_source"}` | The reader found no value, for [one of its reasons](reading.md#reasons). `not_usable` is a value that the core cannot save, such as a description of more than 200 characters |
| `{"missing": "no_source", "proposed": "PO-45007"}` | The same, with what the model gave for the value that was turned down. Only the supplier, the invoice number, the order number, the date and the currency can have it. It is not confirmed, and [the matching](matching.md) does not see it. A date that can be read in only one way is written as `2026-03-14`. A text of more than 200 characters is left out, and so is one with a character that is not printable, such as a control character or a sign that turns the direction of the text |
| `{"corrected_by": "user <id>"}` | A person gave this value in a correction. A value that the person left as it was keeps its source, with an exception for [lines that cannot be told apart](#lines-in-a-correction) |
| `null` | Nothing was read, and no person has given the value |

`sources` itself is `null` while nothing has been read or corrected.

The table `value_sources` has a row for each version of the values, and the history has them too.

### Lines in a correction

A correction sends all the lines, and a line has no number. The service therefore works out which line each one was before:

- **By place**, when there are as many lines as before and no changed line is more like the old text of another changed line than like the old text at its own place. The description decides first, and then the number of equal cells.
- **By content** otherwise. A line is the same one when all four cells are equal, and as many lines as before have those cells. It is also the same one when it has the same description, and just one line before and one line after the correction has that description.

A line that is found keeps the source of each cell that is as it was. The person is the source of the cells that are changed.

The person is the source of all four cells in a line that is not found, also of a cell that looks as it did before. One example is when one of two equal lines is removed: nothing says which of them is left.

## What it does not do yet

- **The open model has been run with this program for few invoices.** [The report](reports/whole-way-2026-12-28.md) has three of them. The faults above are tested with fixed answers, and with [the simulated service](simulated-foundry.md) for Azure.
- It has no command that tries an invoice again once a person has it.
