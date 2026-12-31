# Measure a reader

This program reads each invoice in a folder of [sample invoices](sample-invoices.md), compares the values with the correct answers and writes a Markdown report.

## Run it

The report has the share of right, missing and wrong values for each field and layout, how often each confidence level is right, and how many of the invoices would go through without a person:

```
uv run --env-file .env.gateway python -m invoice_approval.sample_invoices.reading_report samples report.md
```

Add `--reader foundry` and its two settings to measure [the reader for Azure Content Understanding](foundry-reader.md#read-an-invoice-with-it) instead. With a real endpoint, Microsoft then charges for each invoice in the folder.

[The report on the 100 development invoices](reports/reading-development-2026-12-28.md) was made with `Qwen3-4B-Instruct-2507` on a Mac with an M5 Pro:

| What | Result |
| --- | --- |
| Invoices with every value right | 94 of 100 |
| Invoices with one value missing, which go to a person | 6 of 100 |
| Wrong values | None |
| Would go through without a person | 55 of 100, none with a mistake |
| Median time for one invoice | 5.5 seconds |

The rules for reading were written with the same three layouts at hand. In two other layouts, no invoice had every value and [all 100 would go to a person](reports/reading-held-back-2026-12-28.md). No mistake in 55 invoices also means that the real share can still be about 5 %.

A new key at the gateway may use 100,000 tokens a day, which is too little for 100 invoices. [Raise its limits](https://github.com/Felix-Klavetoft/local-llm-platform/blob/v0.1.0/docs/reference.md#limits-and-the-usage-log) first.

Press Ctrl-C to stop. The same command goes on with the invoices that are left.

## What the report holds

| Part | What it says |
| --- | --- |
| The first table | The reader, the command, the commit and whether `src` or `uv.lock` had local changes, the versions, the chip, the memory, the system, and when the run started and ended |
| Invoices | For each layout: how many invoices have every value right, have something missing but nothing wrong, have something wrong, or were not read |
| Wrong values | Each wrong value with its file, its field, what the reader gave and what is right |
| Confidence | For each [level](matching.md#the-confidence-of-a-value) and layout, and for each field and level: how many values are right and wrong, and how large the real share of mistakes can be when none is wrong. `turned down` counts what the model proposed for values that the reader gives as missing, and a table lists them |
| Without a person | How many invoices would go through on their own, how many of those have something wrong, and why the others go to a person |
| Values | For each field and layout: how many values are right, missing, wrong or in an invoice that was not read, and why the missing ones are missing |
| Invoices that were not read | Each file and why |
| Time | The seconds for each invoice |

The report leaves out the address of the service, the key, the names of folders and the name of the computer. Of the model's name it has only the part after the last `/`. In the command, `<samples>` and `<report>` stand for the two paths. It cannot tell a real model from a program that takes the gateway's place. For `--reader foundry`, it says if the service was on this computer.

## How a value is counted

- **Right:** it is equal to the correct answer.
- **Missing:** the reader says that it is missing. The reasons are in [reading.md](reading.md#reasons). `no line` means that the reading has no such line.
- **Wrong:** the reader gives another value.
- **Not read:** the invoice was not read at all.

Each cell of a line item is one value. A line in the reading belongs to the correct line that stands at the same place on the page. If there is none, each value in it is wrong, with `no such line` as the right value. These values are added to the number of values. A line in the reading that has no value, and that the correct answers also lack, changes no number. The table Time then says `an extra line`.

**The levels.** A proposal that was turned down is right when it, or a part of it between two `|`, says the same as the correct answer. A value without a proposal is in no level. With `--reader foundry`, a value that the page does not have at the place that Foundry gives has no proposal. A proposal in a line that the correct answers lack is not counted.

**Without a person.** The program checks the PDF file, takes the order from `purchase_orders.json` and runs [the rules for matching](matching.md) on each invoice alone. The street, town and e-mail address of each supplier come from `suppliers.json`, and your own company is the buyer of the sample invoices. It uses no database. Duplicates, what earlier invoices have used of an order and a changed bank account are therefore not part of it. An invoice that would go through has something wrong when not every value in it is right.

**The largest real share.** When none of N values is wrong, the last column has 1 − 0.05^(1/N), which is about 3/N. If the real share of mistakes were larger, a run without a mistake would happen less than one time in twenty.

## Stop it and go on

The program saves each invoice in `<report>.progress` as soon as it is read. Press Ctrl-C to stop. The same command then goes on with the invoices that are left, and it reads the interrupted one from the start. It writes the report when all are read, and then deletes the saved file.

It does not go on when the reader, the full name of the model, the options, the commit, the code in `src`, `uv.lock`, the versions, the computer or the invoices are not the same as before. For the model's name and the code, the saved file has checksums. The program does not compare the address of the service. It does not start when the report exists.

Only one run at a time can use the saved file. A second run with the same report name stops with exit code 2 before it reads an invoice, and says that another run uses the file. When the first run has just written its report, the second says that the report exists, also with exit code 2 and without reading an invoice. The system lets go of the file when a run ends, also when it is killed, so the next run can go on.

If a file with the name of the report is made while the program reads the invoices, that report is left as it is. The program then writes its own report beside it, under a random name that ends with `.new`, says so and stops with exit code 1. A program that is killed just as it saves the report can leave an empty file with the report's name. Delete that file and run the command again.

| What happens to one invoice | Result |
| --- | --- |
| It has to go to a person, such as when the model's answer does not follow the format | It counts as not read |
| The gateway or Foundry takes longer than the time limit | It counts as not read |
| The check of a PDF file does not finish | The program stops with exit code 1 and names the invoice. What was read is saved. Run the same command again |
| The service is down, is full, has reached a limit or refuses the key | The program stops with exit code 1 and names the invoice. Correct the fault and run the same command again |

## The held-back invoices

The program refuses a folder with held-back invoices unless you add `--held-back`. The report then says that they are held back.

The program has run on them once, at a fixed commit. 14 of the 100 could not be read, and [the report](reports/reading-held-back-2026-12-28.md) is published as the program wrote it. Their two layouts, `form` and `margin`, are known now, and [reading.md](reading.md#two-layouts-it-was-not-built-for) says what stopped them. A second run on them does not show how a changed reader does with unknown layouts.

To measure a changed reader, do this:

1. Get new layouts from somebody who has not seen the code of the reader.
2. Commit the finished reader and its limits.
3. Run the program once on invoices in the new layouts.
4. Publish the report, whatever it shows.
