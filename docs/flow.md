# The flow from the inbox to the core

The flow hands in each e-mail that has attached files to the core service, with the delivery key. It is designed for Power Automate, and tested in simulation. **It has not been tried in Power Automate.**

Power Automate cannot import a Logic Apps project, so there are two definitions with the same steps. The local workflow runs in Microsoft's Logic Apps runtime on this computer. A web request with a simulated e-mail takes the place of Outlook, and an HTTP step takes the place of the delivery connector. The other definition is for Power Automate.

## The steps

| Local workflow | Power Automate | What it does |
| --- | --- | --- |
| `When_a_simulated_email_arrives` | `When_a_new_email_arrives_(V3)` | Starts one run for each e-mail |
| `Has_attachments` | `Has_attachments` | Goes on only when the e-mail came with files |
| `List_the_attachments` | `List_the_attachments` | Takes the id, the name and the content of each file |
| `Hand_in_the_email` | `Hand_in_the_email` | Sends the e-mail and its files to `POST /emails` with the delivery key |

`tests/test_microsoft_files.py` fails when a step is missing in the table or in one of the files, when the order or the condition differs, or when the steps take different values from the e-mail.

## The files

| File | Label | What it is |
| --- | --- | --- |
| `microsoft/flow/local/deliver-email/workflow.json` | Ran | The local workflow. It ran against the core and PostgreSQL, with simulated e-mails |
| `microsoft/flow/local/host.json` | Ran | The version of Microsoft's workflow extension that the runtime loads, and [two settings](#run-the-local-workflow) for a busy computer |
| `microsoft/flow/power-automate.json` | Checked only as a file | The Power Automate definition. Tests compare it with the local workflow and the connector |
| `microsoft/connectors/delivery.swagger.json` | Checked only as a file | The delivery connector, with one operation. Tests compare it with the core, and `microsoft/check-connector.sh` checks it against two published schemas and the rules of Swagger 2.0 |

A label says the most that has happened to the file: "Ran", "Ran with a stand-in" or "Checked only as a file".

## What happens to an e-mail

| What happens | Result |
| --- | --- |
| The e-mail has two new and different PDF files, each of at most 10 MB | The core saves both and makes one invoice for each |
| The same e-mail comes again | Nothing new is saved. The core gives the same answer |
| A file is not a PDF | The core saves its name and the reason, and takes the other files |
| The e-mail comes without files | Nothing is sent, and the run succeeds |
| The core or its database does not answer | The flow tries again, up to 10 times |
| The delivery key is wrong | The run fails after one try |

`integration/test_flow.py` runs each row in the local workflow, against the core and a real PostgreSQL.

The waits between the tries grow from 5 seconds. By [Microsoft's formula](https://learn.microsoft.com/azure/logic-apps/error-exception-handling), the ten waits add up to between 43 and 85 minutes. That is calculated. The tests go through the first two waits only. After the last try the run fails, and the e-mail is still in the inbox.

## From an e-mail to an answer

One more test in the same file goes the whole way with two sample invoices in one e-mail:

1. The local workflow hands in the e-mail, and the core saves both invoices.
2. The [processing program](processing.md) reads them with the reader for Azure Content Understanding, from the [simulated service](simulated-foundry.md).
3. One invoice goes through on its own. The other has a total over the limit, and the simulated service gives a wrong date for it. It waits for a person.
4. `omar` corrects the date and approves the invoice, through [the core's API](approval.md).
5. The [export](approval.md#the-export) writes a file for each.
6. The [status agent](status-agent.md) answers a question about each. When `omar` asks about the invoice that `vera` is responsible for, the answer is that there is none that `omar` may see.

**This shows that the parts fit together. It does not show how well a model reads or chooses.** The simulated service knows the right answers, and a small program in place of the model picks what the status agent looks up.

## The delivery key

- **Local workflow.** The runtime reads the key from the setting `DELIVERY_KEY`. The step that uses it hides its inputs, so the key is not in the run history. Workflows of this kind [have no secure parameters](https://learn.microsoft.com/azure/logic-apps/create-parameters-workflows).
- **Power Automate.** The key belongs in the connection to the delivery connector. The definition holds no key.

## The fields from Outlook

The names come from Microsoft's page about the [Office 365 Outlook connector](https://learn.microsoft.com/connectors/office365/), under "When a new email arrives (V3)" and its message and attachment types.

| Outlook | Core |
| --- | --- |
| `internetMessageId` | `message_id` |
| `from` | `sender` |
| `subject` | `subject` |
| `attachments`: `id` | `id_in_email` |
| `attachments`: `name` | `file_name` |
| `attachments`: `contentBytes` | `content` |

The page leaves some things open. These are the choices made here:

- **The e-mail's id is `internetMessageId`, not `id`.** It is the `Message-ID` that the sender's system gave the e-mail, and the inbox program uses the same one.
- **A missing subject becomes an empty text.** The core needs the field, and the page does not say that it is always there.
- **The condition is there although the trigger asks only for e-mails with files.** The page says that the trigger can start twice for one e-mail when Safe Attachments uses Dynamic Delivery, the first time without the files. If the flow handed in the first one, the core would refuse the second as another e-mail with the same id.
- **The files come with the trigger.** The page warns that this can time out when many e-mails with files arrive at about the same time, and then points to the step "Get Attachment (V2)".
- **The form of the Power Automate file.** It follows Microsoft's description of [flows as code](https://learn.microsoft.com/power-automate/manage-flows-with-code). There is no published schema for its Outlook and connector steps, so nothing has checked those against one.

## Limits

- The Outlook connector does not support attached e-mails, by the same page. To take in the files in one, save the attached e-mail as an `.eml` file of its own, and hand that file in with [the inbox program](inbox.md). The core refuses the e-mail around it when the flow has already handed that one in without the attached e-mail.
- The core takes PDF files of up to 10 MB. A larger file is not saved and gets no invoice, but the core still takes the e-mail and its other files. The answer has status 202, so the run succeeds. For the refused file, `not_accepted_because` has the reason, both in the answer and in the table `attachments` in the database. Check it for each file, also when the run succeeded.
- The core takes requests of up to 50 MB and 50 files. The files are sent in base64, which makes them a third larger. A larger e-mail fails, and nothing from it is saved.
- Microsoft's gateway may have a lower limit. Its [page about custom connectors](https://learn.microsoft.com/connectors/custom-connectors/faq) names 3,182,218 bytes for a request to a gateway, and does not make clear if that applies here.

## Run the local workflow

You need `bash`, `curl`, `python3`, `shasum`, `tar`, [uv](https://docs.astral.sh/uv/) and Docker, on macOS on ARM or Linux on x86-64. The first command downloads about 1 GB from Microsoft, npm and nodejs.org, and its folder grows to about 3 GB. By running it you accept Microsoft's terms, which [allow internal design, test and evaluation](decisions/logic-apps.md#what-the-licences-allow).

```
trials/logic-apps/install.sh logic-apps-runtime
LOGIC_APPS_RUNTIME=logic-apps-runtime INTEGRATION_CONTAINER_PROGRAM=docker uv run pytest integration/test_flow.py
```

The tests start the runtime, Microsoft's storage emulator, the core and a database, and stop them afterwards. They use free ports on 127.0.0.1. Delete the folder `logic-apps-runtime` when you are done.

Microsoft's guide names [errors that say "throttled due to CPU"](https://learn.microsoft.com/troubleshoot/azure/logic-apps/performance-troubleshooting-guide) as a sign of a busy processor, but does not say what the runtime does then. On a computer that also did other work, runs of the local workflow could stand still. `microsoft/flow/local/host.json` therefore turns the runtime's check of the processor off with two settings, which are not in the guide's list of settings. They were found in the runtime and tried on Linux in version 1.200.12, the one that the file names. With the check on and a very low limit for the processor, no run finished. With the check off, the runs finished. The two settings are only for the local workflow.

This checks the delivery connector and [the work connector](work-connector.md). It downloads two schemas and three small tools, and sends the definitions nowhere:

```
microsoft/check-connector.sh "$(mktemp -d)"
```

The last line is `connector: passed`.
