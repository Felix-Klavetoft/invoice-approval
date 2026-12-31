# The app for Power Apps

With this app a person approves, corrects and rejects invoices in Power Apps, as on [the approval page](approval-page.md). It is designed for Power Apps, and its formulas are tested in Microsoft's open Power Fx interpreter. **It has not been built or run in Power Apps.** [microsoft-run.md](microsoft-run.md#the-app) has the steps for that.

The app decides nothing itself. It calls the core through [the work connector](work-connector.md) as the person who is signed in, and the core has every rule.

## What the tests replace

The formulas run against the core and a real PostgreSQL, through the work connector. These things are replaced in the tests:

| In Power Apps | In the tests |
| --- | --- |
| `Navigate` and `Select` | Stand-ins that note the call. The test then opens the screen or presses the button |
| The controls, and a person who clicks, writes and ticks | The test reads the formulas from the files with the controls, and runs the ones that the click would run. It gives them the chosen row, `ThisItem`, and what the person wrote |
| `DisplayMode`, `FontWeight`, `ImagePosition` and `Overflow` | Texts with the same names |
| `App.ActiveScreen` | A variable with the name of the screen, which the test sets when it opens a screen |
| The back gesture of a phone, which the app turns off | Some tests turn it on. The test then opens the screen that was shown before |
| Variables and tables that appear when a formula first sets them | The test makes them empty before the app starts |
| Microsoft's gateway between the app and the connector | Status 502 when the core cannot be reached |
| The sign-in with Microsoft Entra ID | Tokens from the test issuer |
| The core's own reason at the end of a message about a refusal | The interpreter does not give a formula that reason. One test puts it in the app's variables by hand, from an answer to another request |
| An answer that comes late, while the person does something else | The test holds back one answer from the core, does the other steps and then lets it through |

## The screens

- **The list.** The invoices that wait for this person, with the total, how long each has waited and the first three reasons.
- **The invoice.** One page at a time as an image, the values with their confidence, the lines, the order, the bank accounts, every reason why the invoice was stopped and each text that the program does not know. Here a person ticks the reasons they accept and approves, or writes a reason and rejects. When an invoice can only be rejected, the screen says so and has no button for approving.
- **The correction.** A form with every value and line. An empty field means that the value is not on the invoice.

After each approval or rejection the app opens the invoice again, so the person sees what the core has saved. When somebody else has changed the invoice, nothing is saved, and the app says so. When the core does not answer, the app says that the decision may have been saved.

An answer can come after the person has opened another invoice. The app then leaves out a late invoice or page. The answer to a late decision is shown with the number of its invoice. A correction is sent with the version that its values were copied from, so the core refuses one that is made from older values.

A form belongs to one invoice. Its fields, and the buttons that save and that add or remove a line, can be used only while that invoice is the one that is open. The form lets go of its invoice when it is saved, when a person presses **Leave without saving** and when an invoice is chosen in the list. While a correction is being saved, the same fields and buttons are locked, and so is **Leave without saving**. They open again if the save fails.

A person moves between the screens only with the app's own buttons, because the app turns off the back gesture of a phone. [Microsoft writes](https://learn.microsoft.com/power-platform/power-fx/reference/object-app#backenabled-property) that the gesture then takes the user to the app list.

The approval page also shows the history, a box around each value on the page, the original PDF and the files that were not accepted. The app does not. For a corrected value it shows the user's id and not a name.

## The files

| File | Label | What it is |
| --- | --- | --- |
| `microsoft/app/formulas/approve.fx` | Ran with a stand-in | Sends the approval with the versions and the ticked reasons, then opens the invoice again |
| `microsoft/app/formulas/reject.fx` | Ran with a stand-in | Sends the rejection with its reason, then opens the invoice again |
| `microsoft/app/formulas/save-correction.fx` | Ran with a stand-in | Sends every value and line of the form, with an empty text for what is not on the invoice |
| `microsoft/app/formulas/load-waiting.fx` | Ran with a stand-in | Loads the list of invoices that wait |
| `microsoft/app/formulas/choose-invoice.fx` | Ran with a stand-in | Remembers the chosen invoice and moves to its screen |
| `microsoft/app/formulas/open-invoice.fx` | Ran with a stand-in | Loads the invoice, its reasons and its first page, or goes back to the list with the problem |
| `microsoft/app/formulas/show-page.fx` | Ran with a stand-in | Shows another page |
| `microsoft/app/formulas/start-correction.fx` | Ran with a stand-in | Copies the values to the form and moves to it |
| `microsoft/app/formulas/change-value.fx` | Ran with a stand-in | Keeps what a person writes in a field |
| `microsoft/app/formulas/change-line.fx` | Ran with a stand-in | Keeps what a person writes in a line |
| `microsoft/app/formulas/add-line.fx` | Ran with a stand-in | Adds an empty line to the form |
| `microsoft/app/formulas/remove-line.fx` | Ran with a stand-in | Removes a line from the form |
| `microsoft/app/formulas/leave-correction.fx` | Ran with a stand-in | Leaves the form without saving |
| `microsoft/app/formulas/tick-reason.fx` | Ran with a stand-in | Accepts a reason, or takes that back |
| `microsoft/app/formulas/write-reason.fx` | Ran with a stand-in | Keeps the reason for a rejection |
| `microsoft/app/formulas/leave-invoice.fx` | Ran with a stand-in | Goes back to the list |
| `microsoft/app/formulas/named-formulas.fx` | Ran with a stand-in | The message, and the words for the states, the reasons and the answers of the core. They go in the app's **Formulas** property |
| `microsoft/app/App.pa.yaml` | Checked only as a file | The property of the app itself that turns off the back gesture of a phone |
| `microsoft/app/screens/WaitingScreen.pa.yaml` | Checked only as a file | The list. Its formulas ran with a stand-in, and its controls have not run |
| `microsoft/app/screens/InvoiceScreen.pa.yaml` | Checked only as a file | One invoice, with its page and the decisions. Its formulas ran with a stand-in, and its controls have not run |
| `microsoft/app/screens/CorrectionScreen.pa.yaml` | Checked only as a file | The form for a correction. Its formulas ran with a stand-in, and its controls have not run |

[flow.md](flow.md#the-files) says what the labels mean.

Each formula that runs when a person does something has a file of its own. The screens hold the same text, because the editor needs it in the controls. `tests/test_power_app.py` fails when an event in a control or a screen does not have the text of its file, when an event is added, moved or removed, when a file is not used, when an operation is missing in the connector or the core, when a word differs from the approval page, and when the back gesture is not turned off. To change a formula, change its file and each screen that has it.

## What has run, and what has not

`integration/test_power_app.py` starts the core and PostgreSQL, reads the formulas from the screens and runs them in the interpreter, as if a person used the app. [The table above](#what-the-tests-replace) lists what is replaced there.

| What the person does | Result |
| --- | --- |
| Opens an invoice with two pages, corrects it, adds and removes lines, ticks its reasons and approves | Approved, with the person in the history |
| Corrects the tax when the date and a quantity are missing | Both are still missing, and the invoice waits |
| Fills in an invoice that has no values, first with a date before 2000 | The first try saves nothing, and the app says how to write the values. The second is saved |
| Rejects with a reason | Rejected, with the reason saved |
| Two people approve a large total | Approved after the second |
| Approves after a reason was added, or after a text that the program does not know was exchanged or removed | Nothing is saved, and the app shows what is there now. An approval that is already saved counts only when it covers all of that |
| Opens a waiting invoice when both approvals count, and approves it once more | The app says that this finishes it. Approved, with one export |
| Opens an invoice that can only be rejected | No button for approving |
| Approves, rejects or corrects a version that somebody else has changed | Nothing is saved. The app says so |
| Opens another invoice before the first one, its page, a second page or the answer to an approval has come | The other invoice stays on the screen with its own page. **Approve** approves that one |
| Saves a correction, and tries to use the form before the answer has come | The fields cannot be changed, and the form cannot be saved again or left with its button. It opens again after a refusal, with what the person wrote |
| With the back gesture turned on: comes back to a form that was left, after opening another invoice | The form can only be left. Nothing can be written or saved |
| With the back gesture turned on: leaves the form while it is being saved, and goes to the list or to another invoice | That screen stays, and the answer has the number of its own invoice. **Correct** is locked until then |
| With the back gesture turned on: leaves the form while it is being saved, and approves the invoice | Approved. The message about the approval stays, and one about the saved correction is added |
| Opens another invoice after a page could not be shown | The text about that page is gone |
| Presses **Correct** before the invoice is loaded again after a correction, and saves | Nothing is saved, and the first correction remains |
| Opens an invoice that now belongs to somebody else | Back on the list, with the reason |
| Corrects the order number to an order of somebody else | Saved, and back on the list |
| Uses the app after the sign-in has ended | No invoices, and a text about signing in again |
| Approves when the core cannot answer | A text that the decision may have been saved |

The interpreter runs one formula at a time. The tests set the order in which answers come and formulas run, and that order has not been seen in Power Apps.

In Power Apps the message about a refusal ends with the core's own reason. The interpreter does not give a formula that reason, so a test puts the core's real answer in the app's variable and reads the message.

`microsoft/check-app-files.sh` checks the screens and `App.pa.yaml` against [Microsoft's schema for them](https://github.com/microsoft/PowerApps-Tooling/tree/82c6b4148e76c7b1c59eb5ccaa3a2132005c47ee/schemas/pa-yaml/v3.0) (MIT licence). One pattern in the schema lacks a parenthesis and stops the checking program. The script adds it in its own copy. The pattern is for a kind of control that the app does not have. The schema says how a screen is written, and not which properties a control has.

Not tried: pasting the controls, how they look and behave, how the app fetches long lists, the sign-in with Microsoft Entra ID, and Microsoft's gateway between the app and the connector.

## Run it

[work-connector.md](work-connector.md#run-it) says what you need and installs the interpreter in the folder `power-fx-tools`. Then run:

```
POWER_FX_TOOLS=power-fx-tools INTEGRATION_CONTAINER_PROGRAM=docker uv run pytest integration/test_power_app.py
microsoft/check-app-files.sh "$(mktemp -d)"
```

The last line is `app files: passed`.
