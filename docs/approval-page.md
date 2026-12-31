# The approval page

`python -m invoice_approval.approval_page` shows the invoices that wait for a person in a browser. The code is in [approval_page](../src/invoice_approval/approval_page).

The page has no rules of its own. It calls [the API of the core service](approval.md) with the signed-in person's token, and shows what the core answers.

## Open the page

`scripts/start.sh` in [the README](../README.md#try-it) also starts the page. To start it yourself, you need the [core service](core-service.md) running in local mode.

1. Start the page. If the core service has another port than 8000, add `--core-port` and the port:

   ```
   uv run python -m invoice_approval.approval_page
   ```

2. Open http://127.0.0.1:8010 and choose who you are. `vera` sees every invoice. `omar` sees the ones that `omar` is responsible for. An order without `responsible` gives invoices that only `vera` sees.

3. Open an invoice. Point at a value, or choose it, to see its place on the page.

4. Choose **Correct the values** when a value is missing or wrong. For a missing supplier, invoice number, order number, date or currency, the form can show [what the model read](#what-the-model-proposed). It is not confirmed, so compare it with the page.

**This sign-in is only for testing on one computer.** It has no password, so anyone who uses this computer can choose either user. The program answers only on this computer, and it does not start with a core service in live mode.

![An invoice that waits: the page of the file with a box around each value that was read, beside the reasons, the values and their confidence](images/approval-page.png)

The picture is from the same run as the video in the README. The mouse is at the invoice number, so its box is marked.

### Approve with two people

A total of 10000 or more needs approvals from two people. [The limits](approval.md#two-people) count on the total as it is after a correction. Both must be able to see the invoice, so its order needs `omar` as the responsible person. The orders from [Process the invoices](processing.md#process-the-invoices) have that.

1. Make an e-mail with a sample invoice of 10,754.65 EUR, [hand it in](inbox.md) and [process it](processing.md#process-the-invoices):

   ```
   uv run python -m invoice_approval.sample_email inbox/large.eml samples/invoices/0006.pdf
   ```

2. Open the invoice as `vera`, tick the reason and choose **Approve the invoice**. The page says that another person has to approve it too.

3. Sign out, sign in as `omar`, and approve the same invoice.

## Options

| Option | Without it |
| --- | --- |
| `--port`, the port of the page | 8010 |
| `--core-port`, the port of the core service on this computer | 8000 |
| `--key`, the private key of the test issuer | `test-issuer/private.pem` |

The program ends with exit code 1 when no core service answers, and when the core service is not in local mode. It ends with exit code 2 when an option or the key file is wrong. It ends with exit code 3 when another program has the page's port.

## What a person sees

| Page | What it shows |
| --- | --- |
| Waiting invoices | Number, supplier, total, date, how long the invoice has waited, and up to three of the reasons from its last matching |
| An invoice | One page of the file at a time, the values with their sources, the lines, the reasons as they are now, each text that the program does not know, the order with what is left of each line, the bank account beside the supplier's saved one, and the history |
| Correct the values | The same page of the file beside a form with the values and the lines |
| Files not accepted | The attached files that were refused, 100 at a time. Only people with `Invoices.ReadAll` see this page |

The order, the bank accounts and the reasons are shown only while the invoice waits.

A value that was read has a box on the page of the file. Point at the value, move to it with the keyboard or choose it, and its box is marked. A value on another page opens that page. A page that is turned in the file gets no boxes.

Beside a value stands its page and its [confidence](matching.md#the-confidence-of-a-value). In the lines, only a low confidence is written out.

A file that cannot be drawn is not shown. The page then says why, and gives the PDF as a download. It never opens the PDF itself.

## What the model proposed

The reader turns down a value that it cannot find at its label on the page. The model may still have read it right. For the supplier, the invoice number, the order number, the date and the currency, the page shows what the model read, marked as not confirmed, while the invoice waits.

- **It is only a suggestion.** It is no value: the invoice still waits with the reason that the value is missing, and [the matching](matching.md) does not see it.
- **Compare it with the page of the file.** The model can be wrong, and the reader found nothing on the page that confirms it.
- **One button for each value.** In **Correct the values**, the field is empty until you write in it or choose the button beside its suggestion. Nothing is saved before you save the correction, and the history then says that you gave the value.
- **Some have no button.** A date that can be read in two ways, such as `03/04/2026`, a date that does not exist or is before 2000-01-01, and a currency that is not written as its code, such as `€`, are shown as text only. Write the value yourself.

The page has no suggestion for the tax, the total, the lines or the bank account, and none at all for an invoice that could not be read. In [a run on two new layouts](reports/reading-held-back-2026-12-28.md), the suggestion was right in all 86 invoices that were read, for each of the invoice number, the order number, the date and the currency. For the tax, 5 of 82 were right.

## Deciding

- **Correct.** Write what the page shows, and leave a field empty when the value is not there. A line that is marked **Remove** or has only empty fields is left out. When the core cannot save a value, nothing is saved, and the form says how to write it. A new order number can make somebody else responsible for the invoice, or nobody. If you can then no longer see the invoice, you come to the list, which says so. `vera` sees every invoice, and stays on it.
- **Approve.** Tick each reason that you accept. The approval applies to the versions, the reasons and the unknown texts that the page showed. If one of them has changed, the core refuses, and you see the invoice as it is now. When [enough people have approved](approval.md#two-people) but the invoice still waits, the page says so, and one of them approves it once more. There is no button when a reason has to be solved first, and the page says so when [the invoice can only be rejected](approval.md#approving).
- **Reject.** Write a reason. A rejected invoice cannot be opened again for a decision.

If the core does not answer a decision in 30 seconds, the page says that the decision may have been saved. Open the invoice again to see.

## Safety

- The program listens only on 127.0.0.1, and only one that is in local mode is accepted as its core. It asks for the mode when it starts and at each sign-in.
- The token stays in the program. The browser gets a cookie with a random value. Scripts cannot read it, and the browser does not send it with a request from another site. A browser does send it to other programs on 127.0.0.1 that you open, whatever their port. The sign-in ends after an hour, when you sign out and when the program stops.
- A request with another `Host` than the page's own address is refused, and so is a change whose `Origin` is not that address. Every form but the sign-in also has a random value that has to come back.
- Text from an invoice, a file name or an e-mail is always shown as text. The `Content-Security-Policy` allows only the page's own style sheet and script, and images inside the page.
- Nothing is fetched from the internet.

## What it does not do

- It does not sign in real people, and it does not work with a core in live mode.
- It has no search. An invoice that is approved or rejected leaves the list, and its address still opens it.
- Text that you have written in a form is lost when the sign-in ends before you save, and when the core does not answer while you save.
