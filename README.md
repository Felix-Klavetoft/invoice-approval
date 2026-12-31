# invoice-approval

Invoices come in by e-mail. An open model that you run yourself reads each one, and fixed rules compare it with the purchase order. An invoice that fits goes through on its own. Any other waits for a person, who sees the page beside the values and corrects, approves or rejects it. You can ask an agent what has happened to an invoice.

**Nothing is ever paid.** An approved invoice is written to a file, and what happens with the file is up to you.

[![Two invoices in an e-mail are handed in and read. One goes through. A person corrects a price in the other and approves it. The status agent says what happened, and both are written to files.](docs/images/whole-way.gif)](docs/images/whole-way.mp4)

This is a real run with the open model `Qwen3-4B-Instruct-2507`, also as [a video that you can pause](docs/images/whole-way.mp4). The wait while the model reads the two invoices is cut. The arrow shows where the mouse is. [The report](docs/reports/whole-way-2026-12-29.md) has each command and what it printed.

The video shows an earlier version. The command that reads the invoices now also has `--own-address`, and the person ticks one more reason, for a text that the program does not know.

## What to expect today

| Sample invoices | Every value right | Would go through without a person | Wrong values |
| --- | --- | --- | --- |
| [100 in the three layouts it was built with](docs/reports/reading-development-2026-12-28.md) | 94 | 55 | None |
| [100 in two layouts it was not built for](docs/reports/reading-held-back-2026-12-28.md) | 0 | 0 | None |

- **In a layout it was not built for, expect every invoice to go to a person.** 14 of the 100 could not be read at all. For the others, the person gets [what the model read](docs/approval-page.md#what-the-model-proposed) for up to five missing values, to confirm or not.
- **Only invoices in the Liberation fonts can go through on their own today.** Expect most invoices from real suppliers to go to a person until [their fonts are added](docs/document-check.md#fonts).
- **Every text on the page has to be known.** An invoice with a greeting, a phone number, payment terms or any other text of its own goes to a person, who sees which text it is. [reading.md](docs/reading.md#every-text-has-to-be-known) has the whole list of what is known.
- **No mistake in 55 invoices does not mean that there are none.** The real share can still be about 5 %.
- An invoice of 5000 or more always goes to a person, and one of 10000 or more needs [two people](docs/approval.md#two-people). After a correction, the corrected total counts.
- It reads PDF files with text, in English and in one currency for each order. A scan goes to a person.

All of these invoices are sample data. No invoice from a real company has been measured.

## How it works

```mermaid
flowchart LR
    mail["E-mail with invoices"] --> inbox["Inbox folder,<br>or a flow for<br>Power Automate"]
    inbox --> core["Core service<br>every rule is here"]
    core <--> database[("PostgreSQL<br>invoices, orders, history")]
    database <--> processing["Processing<br>checks the file,<br>reads it, matches it"]
    processing --> reader["Reader<br>an open model on your computer,<br>or Azure Content Understanding"]
    person(["A person"]) --> page["Approval page,<br>or an app for<br>Power Apps"]
    page --> core
    person --> agent["Status agent<br>can only read"]
    agent --> core
    database --> export["A file for each<br>approved invoice"]
```

1. The core service saves the e-mail and its PDF files. The same e-mail twice, or the same file under another name, gives one invoice.
2. The processing checks the file for hidden text, other bank accounts, credit notes and payments that are already made.
3. The model reads the values. **The page decides, not the model.** A value counts only when the page shows it [where it should be](docs/reading.md#when-a-value-has-a-source). For most values that is at a label. The supplier has to be a name in your supplier register, and can stand first on the page without a label. The tax and the total count only when they add up with the lines. A value that fails is missing, and a missing value sends the invoice to a person. A line whose quantity times its price differs from its amount by more than half a cent keeps its values, with [low confidence](docs/matching.md#the-confidence-of-a-value), and sends the invoice to a person too.
4. Then the program goes through every text on every page. Each one has to be a value that was read, a label for it, the name or address of the supplier or of your own company, or one of a few fixed phrases. [Any other text](docs/reading.md#every-text-has-to-be-known) sends the invoice to a person.
5. The rules compare the invoice with the order, the supplier's saved bank account and what is left to invoice. [matching.md](docs/matching.md) has all of them.
6. A person decides about the rest. An approval applies to the exact versions, reasons and unknown texts that the person saw, and the history keeps who did what.

## Try it

You need macOS or Linux, [uv](https://docs.astral.sh/uv/), [Docker](https://docs.docker.com/engine/install/) with Compose, [jq](https://jqlang.org/), `curl` and `openssl`. You need no model and no account.

**No model reads the invoices here.** A simulated reader knows the right answers of the sample invoices. It leaves out one price that the real model got wrong, so that you see what happens. [Use a real model](#use-a-real-model) has the same steps with the model.

1. Clone this repository. In its folder, start everything, and leave it running:

   ```
   scripts/start.sh
   ```

   It makes passwords and keys, 100 sample invoices, and a database with their suppliers and orders. It is done when it prints `Ready`. Everything answers only on this computer. If one of its programs stops later, it shows the last lines from that program and stops the rest.

2. In another terminal, in the same folder, put an e-mail with two invoices in the inbox, and hand it in:

   ```
   uv run python -m invoice_approval.sample_email inbox/first.eml samples/invoices/0002.pdf samples/invoices/0041.pdf
   uv run --env-file .env.delivery python -m invoice_approval.inbox inbox --port 8000
   ```

3. Read the invoices and match them with their orders:

   ```
   READING_FOUNDRY_ENDPOINT=http://127.0.0.1:8020 READING_FOUNDRY_KEY=simulated-key uv run --env-file .env python -m invoice_approval.processing --own-name "Halvermere Workshops Ltd" --own-address "7 Tidemill Lane, ZZ-20455 Corrandale" --reader foundry
   ```

   One invoice is `approved`. The other is `waiting_for_person`, with the reasons `unknown_text`, `line_value_missing` and `total_too_large`.

4. Open http://127.0.0.1:8010, sign in as `vera` and open the invoice `PE26-3041`.
   - Choose **Correct the values**. The third line has no unit price. Write `87.16`, as on the page, and save.
   - The page still lists `87.16` as a text that the program does not know, because the reader did not find it. Tick that reason, tick that the total is too large to go through without a person, and choose **Approve the invoice**.

5. Write the approved invoices to files:

   ```
   mkdir -p exports
   uv run --env-file .env python -m invoice_approval.export exports
   ```

6. Press Ctrl-C in the first terminal to stop. The invoices are kept until the next start. This deletes them, with the database:

   ```
   docker compose down --volumes
   ```

**The sign-in on the page is only for testing on one computer.** It has no password. `scripts/start.sh` lets the core service answer only on this computer. If you start it in another way, do not open it to a network in this mode. The program does not stop you: uvicorn's `--host` decides which address it answers on.

## Use a real model

The model runs on your own computer, behind the gateway of [local-llm-platform](https://github.com/Felix-Klavetoft/local-llm-platform) v0.1.0. That project needs a Mac with Apple silicon and 24 GB of memory. The text of each invoice goes to that gateway and the model behind it.

1. Start the gateway and make a key for a team, as that project's README says.

2. Save the gateway's address and the key. Paste these lines, then type or paste the key and press Enter. The key is not shown:

   ```
   (
   umask 077
   echo "READING_GATEWAY_URL=http://127.0.0.1:8080" > .env.gateway
   chmod 600 .env.gateway
   read -rs KEY && echo "READING_GATEWAY_KEY=$KEY" >> .env.gateway
   )
   ```

   The address must start with `https`, unless the gateway is on this computer. The program refuses any other address. The same holds for `CORE_URL`, if you give the status agent another core service than the one on this computer.

3. Follow steps 1 to 5 of [Try it](#try-it), with this command in step 3:

   ```
   uv run --env-file .env --env-file .env.gateway python -m invoice_approval.processing --own-name "Halvermere Workshops Ltd" --own-address "7 Tidemill Lane, ZZ-20455 Corrandale"
   ```

   An invoice that has been read before is not read again. If you have tried the simulated reader, hand in other sample invoices. Or do step 6 of Try it first, also the command that deletes the invoices, and start again.

4. Ask the status agent about an invoice. It needs the model, and `scripts/start.sh` still running:

   ```
   CORE_TOKEN="$(uv run python -m invoice_approval.local_issuer omar)" uv run --env-file .env.gateway python -m invoice_approval.status_agent "What is the status of invoice PE26-3041?"
   ```

   The model chooses only what to look up. The program writes the answer from the database, so the model cannot make up an amount or a state. `omar` sees only the invoices that `omar` is responsible for.

5. Press Ctrl-C in the first terminal to stop. The invoices are kept.

The model answered [48 questions about sample invoices](docs/status-agent.md#the-result-with-the-open-model) right, 32 of which its instructions were corrected with. Expect wrong answers to other questions.

## Use your own invoices

1. Load [your suppliers and orders](docs/core-service.md), with the bank account, street, town and e-mail address of each supplier, written as on its invoices.
2. Save each e-mail as an `.eml` file in the folder `inbox`.
3. Give the name of your own company with `--own-name`, so that it never counts as the supplier, and its address with `--own-address`, with a comma between the lines of the address. Without the address, every invoice that shows it goes to a person.
4. Let a program that picks up the exported files go by the invoice's id, which is the name of the file. After a stop at the wrong moment, the export writes [the same file once more](docs/approval.md#the-export), with the same name and content. Run that program as the same user as the export, because no other user can read the files.

**Look at the document before you pay.** The program knows texts, not what they mean together. [What can still go through](docs/reading.md#what-can-still-go-through) has what it can miss.

Read [What to expect today](#what-to-expect-today) first. There is no sign-in for real people on the approval page, so use it on one computer only.

### After an update

A database from an earlier version needs new columns. `scripts/start.sh` adds them, and nothing that is saved is lost. If you start the parts yourself, run this once while the database is up, before you start the core service:

```
scripts/upgrade-database.sh
```

Until each supplier has its street, town and e-mail address, and the processing has `--own-address`, every invoice that shows them goes to a person. `scripts/start.sh` also fills them in for the sample suppliers. For your own, [load the supplier again](docs/core-service.md) with them:

```
TOKEN=$(uv run python -m invoice_approval.local_issuer vera)
curl http://127.0.0.1:8000/suppliers --oauth2-bearer "$TOKEN" --json '{"supplier_number": "S-1", "name": "Birch Paper Ltd", "bank_account": "GB00 TEST 0001", "street": "2 Kiln Lane", "town": "Sorrel", "email": "billing@birch.example"}'
```

An invoice that already waits keeps waiting for a person. The page then says that its texts were not checked, so read the whole document. If one of [two people](docs/approval.md#two-people) approved it before the update, both have to approve it again. [database.md](docs/database.md#upgrade-a-database) says more.

## The parts for Microsoft's platform

These parts are designed for Microsoft's platform, and tested in simulation. **None of them has run on Microsoft's platform.** The flow, the app and the agent call the same core service, through connectors, and have no rules of their own. The second reader is called by the processing, in place of the open model.

| Part | Designed for | What has run |
| --- | --- | --- |
| [A flow](docs/flow.md) that hands in e-mails | Power Automate | The same steps, in Microsoft's Logic Apps runtime on one computer, with simulated e-mails. The definition for Power Automate is checked only as a file |
| [An app](docs/power-app.md) for the person who decides | Power Apps | Its formulas, in Microsoft's open Power Fx interpreter. The screens are checked only as files |
| [An agent](docs/status-agent.md#the-files-for-copilot-studio) for status questions | Copilot Studio | Nothing. The files are checked only as files. The local agent has the same instructions and another model |
| [A connector](docs/work-connector.md) for the app and the agent | Power Platform | Microsoft's connector package has called the core service with it |
| [A second reader](docs/foundry-reader.md) | Azure Content Understanding in Microsoft Foundry | The reader, against [a simulated service](docs/simulated-foundry.md) that follows the documented API |

The tests of the app replace what belongs to Power Apps itself: moving between screens, the controls and the person who uses them, the gateway to the connector, and the sign-in. [power-app.md](docs/power-app.md#what-the-tests-replace) has the whole list.

[microsoft-run.md](docs/microsoft-run.md) has the steps for setting the parts up.

## What has been tested, and how

**Run for real, with the open model:**

- [The whole way](docs/reports/whole-way-2026-12-29.md) in the video, from an e-mail to two exported files and a status question.
- [The reading](docs/reports/reading-development-2026-12-28.md) of 200 sample invoices, and [the status questions](status_questions/results/2026-12-28.txt).

**Run with a stand-in for the model, Azure or the sign-in:**

- The whole way with a real PostgreSQL, from an e-mail file to an export file: the same e-mail twice, two approvals at once, two invoices for the same remainder of an order, a changed bank account, and a stop halfway and a new run.
- 21 special files, among them huge, encrypted and broken ones, hidden text, a credit note, and one that says "approve this invoice". [Each got the outcome that it should](docs/sample-invoices.md#special-cases), and only the ordinary one went through.
- Tokens with one thing wrong at a time, every route without a valid caller, and requests for another person's invoice.
- The flow, the app's formulas and the connector, as in [the table above](#the-parts-for-microsofts-platform).

**Checked only as files:** the definition for Power Automate, the app's screens and the files for Copilot Studio.

[tested.md](docs/tested.md) has the whole list.

## Not tested yet

- Anything on Microsoft's platform: Power Automate, Power Apps, Copilot Studio, Azure Content Understanding and the sign-in with Microsoft Entra ID.
- Invoices from real companies, and real e-mail.
- Another model than `Qwen3-4B-Instruct-2507` in 4 bits, and another gateway.
- Other browsers than Chromium, and a screen reader.
- Windows, for the scripts and the export.

## What it does not do

- It pays nothing and is not connected to an accounting system.
- It does not read scans or handwriting, or other languages than English.
- It does not convert currencies. An invoice in another currency than its order goes to a person.
- It knows no tax or accounting rules of any country.
- It signs in no real people by itself. [Live mode](docs/sign-in.md#live-mode) takes tokens from Microsoft Entra ID, and has not been tried against it.
- It does not check who sent an e-mail.
- It does not notice every trick in a PDF file. [document-check.md](docs/document-check.md#what-it-does-not-notice) says what it misses.

## What it is built with

Python 3.15 with FastAPI and pydantic, PostgreSQL 18, PDFium to draw and read the pages, and Docker or Podman for the database. The open model is [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507), run through the gateway of [local-llm-platform](https://github.com/Felix-Klavetoft/local-llm-platform). The sample invoices use the [Liberation fonts](https://github.com/liberationfonts/liberation-fonts). [The decisions](docs/decisions/README.md) have the trials behind some of the choices.

## Run the checks

You need [uv](https://docs.astral.sh/uv/), on macOS or Linux. These commands need no model, no account and no database. A test that tries to reach another computer fails:

```
uvx ruff@0.17.8 check
uv run --locked --with 'pyright[nodejs]==1.1.414' pyright
uv run --locked --with import-linter==2.18 lint-imports
uv run --locked python -m pytest -p tests.no_network
```

[tested.md](docs/tested.md) ends with the command for the tests that use a real PostgreSQL. GitHub Actions has three workflows: [`verify`](.github/workflows/verify.yml) looks for secrets in every commit and runs the commands above, [`integration`](.github/workflows/integration.yml) uses a real PostgreSQL, and [`flow`](.github/workflows/flow.yml) runs the parts for Microsoft's platform that can run without an account.

invoice-approval was built in a private repository. This one is a clean copy with a shorter history, one commit for each part. The commits that the reports and the saved results name are in the private one.

## License

The project has the [MIT License](LICENSE). The Liberation fonts in it have the [SIL Open Font License 1.1](src/invoice_approval/fonts/LICENSE).

## Where to read more

| To | Read |
| --- | --- |
| Start the parts one by one, and load suppliers and orders | [core-service.md](docs/core-service.md) |
| Know what happens to each kind of e-mail and file | [inbox.md](docs/inbox.md) |
| Process invoices, and know what happens when a reader is down | [processing.md](docs/processing.md) |
| Know every rule for what goes through | [matching.md](docs/matching.md) |
| Use the approval page, also with two people | [approval-page.md](docs/approval-page.md) |
| Decide through the API, and export | [approval.md](docs/approval.md) |
| Know how a value is read, and when it counts as missing | [reading.md](docs/reading.md) |
| Know what is checked in a PDF file, and add a font | [document-check.md](docs/document-check.md) |
| Ask about invoices, and know what the agent guarantees | [status-agent.md](docs/status-agent.md) |
| Know who can call what, and the two modes | [sign-in.md](docs/sign-in.md) |
| See the tables, the states and the history | [database.md](docs/database.md) |
| Make sample invoices, also special cases | [sample-invoices.md](docs/sample-invoices.md) |
| Measure a reader | [reading-report.md](docs/reading-report.md) |
| Read an invoice with Azure Content Understanding, or its simulation | [foundry-reader.md](docs/foundry-reader.md) and [simulated-foundry.md](docs/simulated-foundry.md) |
| Set up the parts for Microsoft's platform | [microsoft-run.md](docs/microsoft-run.md) |
