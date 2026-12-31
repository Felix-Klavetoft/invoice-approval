# How a person decides about an invoice

In [the approval page](approval-page.md), a person looks at an invoice, corrects, approves and rejects it in a browser. This file describes the API that the page calls.

An invoice that does not go through on its own waits for a person. The person looks at it, and then corrects its values, approves it or rejects it. The code is in [approval.py](../src/invoice_approval/approval.py), and the rules are the same as in the [matching](matching.md).

[processing.md](processing.md) describes how an invoice that you hand in gets its values and comes this far.

## The routes

| Route | What it does |
| --- | --- |
| `GET /invoices/waiting` | Lists the invoices that wait for a person, the oldest first. `waiting_since` is when the invoice first waited, also when it has been corrected since then. `reasons` are the ones from its last matching |
| `GET /invoices/<id>` | Shows an invoice with its values, [the source of each value](processing.md#where-each-value-comes-from), its history with each approval and, while it waits, a `review` |
| `GET /invoices/<id>/file` | Gives the PDF |
| `GET /invoices/<id>/pages/<number>` | Gives one page of the PDF as [an image in JSON](#one-page-as-an-image) |
| `POST /invoices/<id>/corrections` | Saves corrected values and matches the invoice again |
| `POST /invoices/<id>/approvals` | Approves the version that the person saw |
| `POST /invoices/<id>/rejections` | Rejects the invoice, with a reason in words |

The four `GET` routes need a right to read invoices. The three `POST` routes also need `Invoices.Approve`. All of them answer 404 for an invoice that the person may not see. [sign-in.md](sign-in.md) describes the rights.

The three `POST` routes answer with the `id`, the `version` and the `state` that the invoice has afterwards. They answer 409 when the decision cannot be taken, with the reason in `detail`, and then nothing is saved.

A request waits up to 5 seconds for each lock that somebody else holds. Then it gets 503 and saves nothing. Send it again in a moment. The core works on at most 20 requests with the database at once, apart from page images. The next one waits until one of them is done. That wait has no limit and comes before the 5 seconds.

## What the person sees

The service runs the rules again each time an invoice that waits is opened. The `review` therefore shows the order and the supplier as they are now, and a reason goes away when a changed order or supplier has solved it. It holds:

- `reasons`, every reason that keeps the invoice waiting, and `acceptable_reasons`, the ones among them that [a person may accept](#approving)
- `unknown_texts`, each text behind the reason [`unknown_text`](#approving), and `texts_fingerprint`, which stands for exactly these texts
- `can_only_be_rejected`, which is true for [an invoice that can never be approved](#approving)
- `purchase_order`, with its `version` and its lines, and `left_on_order`, what is left of each line
- `supplier`, with its `version` and its saved bank account
- `rules_version`
- `people_needed`, and `approved_by`, the people whose approval [already counts](#two-people)

Opening an invoice locks it, its order and its suppliers for a moment, in the same order as the matching. The versions, the lines and the reasons therefore belong together.

## One page as an image

`GET /invoices/<id>/pages/1` is for a caller that can show an image and not a PDF. The answer is JSON:

| Field | What it holds |
| --- | --- |
| `number`, `page_count` | The number of this page, from 1, and how many pages the file has |
| `image` | The page as a PNG, in the text `data:image/png;base64,...`. A page that would be too large is a JPEG, in the text `data:image/jpeg;base64,...` |
| `width`, `height` | The size of the page as the image shows it, in points of 1/72 inch |
| `left`, `bottom` | The lower left corner of what the image shows, in the same points as the boxes. They are not 0 on every page, so always use them |
| `rotation` | How many degrees clockwise the page is turned: 0, 90, 180 or 270 |

A box around a value has `left`, `bottom`, `right` and `top` in points, from the lower left corner. When `rotation` is 0, this gives the box as shares of the image's width and height, from its upper left corner:

- across, from `(box.left - left) / width` to `(box.right - left) / width`
- down, from `(bottom + height - box.top) / height` to `(bottom + height - box.bottom) / height`

When `rotation` is another number, draw no box. The boxes do not turn with the page.

The image has 2 pixels for each point, and fewer when the longest side would be more than 1684 pixels, which is the height of an A4 page. The image is at most 1,000,000 bytes, and the text around it is a third longer. On 2026-12-28 the largest of the 114 pages of the 100 sample invoices of seed 1 took 216,500 bytes. A page that would be larger as a PNG, such as a scan in color, is sent as a JPEG in full size, and then made smaller until it fits. `/file` always gives the original.

| Status | When |
| --- | --- |
| 404 | The person may not see the invoice, or it does not exist. The two answers are the same. A page that the file does not have also gets 404, with another text |
| 409 | The file cannot be drawn, with the reason in `detail`: it needs a password, is broken, is larger than 5 MiB, has more than 10 pages, says that the page has no area to show, or passes one of [the limits for time and memory](reading.md#when-nothing-is-read). `/file` still gives it |
| 422 | `<number>` is less than 1 or not a whole number |

Each page is drawn in a process of its own, which ends after 10 seconds. The service draws two pages at a time. More requests for pages wait for their turn, and other requests do not wait for them.

The image is what PDFium draws, also the text in form fields. Another program can draw the same file in another way.

## Correcting

A correction sends `invoice_version` and `values`. The values are the whole set: `supplier`, `invoice_number`, `order_number`, `date`, `currency`, `lines`, `tax` and `total`. Amounts are text, and the date is text such as `2026-03-14`. A value that is not on the invoice is `null` or an empty text, and `lines` is `[]` when the invoice has no lines.

A correction gets 422 for these values:

- **A date before 2000-01-01**, since some programs send such a date when they have none.
- **A text with a control character inside**, such as a tab, a line feed or U+0092. White space at the ends is cut off first.
- **More than 1000 lines.** A saved invoice with more lines gets 422 for every correction that keeps them.

An invoice can be saved with an older date, since the reader has no limit for it. An invoice from before these limits can also have such a text. Neither value keeps you from approving or rejecting the invoice, but a correction gets 422 while the value stays. Change it in the same correction, or send `null` for it.

An amount sent as `5E+3` is saved, shown and exported as `5000`. An amount with an underscore, such as `12_50`, or with a digit other than 0 to 9 gets 422.

`values` from `GET /invoices/<id>` also has `bank_accounts`, `document_faults` and `other_texts`, which were found in the file, and `not_read`, which says why the reader gave no values. They cannot be corrected. A correction that names one of them gets 422, so leave them out.

Each value that the correction changes gets the person as its source. The others keep theirs. When lines are added, removed or moved, that holds for each line that the service can recognise. The person is the source of the whole line when it is not clear which line it was. [processing.md](processing.md#lines-in-a-correction) has the rule. The reasons `reader_cannot_read` and `reader_did_not_answer` go away, since the values are now given by a person. The reason `unknown_text` stays, also when the text is the value that the person has written. So does `texts_not_checked`, since a correction checks no text. A reason such as `date_unsure` goes away when the person changes that value. `line_value_unsure` stays as long as a cell that keeps its source is below [the limit](matching.md#the-confidence-of-a-value). Every cell of a line that was read with a wrong sum is below it, so after a correction of one of them the invoice waits again for the others. If a value is right as it is, accept the reason when you approve.

The corrected invoice is matched in the same transaction. It then goes through, or it waits again with a new version.

### What a correction can change and show

- **The limits count on the corrected total.** They are the limit for `total_too_large` and the one for [two people](#two-people). An invoice with a total of 10754.65 needs two people. If one person removes a line so that the total is 961.80, one person is enough. The corrected values still have to match the order, and the export has the lower amount. The history shows both totals and who made the correction.
- **A person sees the saved account of a supplier that they write.** A correction can name any saved supplier. While the invoice waits, its `review` then shows that supplier's number, name and saved bank account. When several saved suppliers have that name, it shows the supplier of the saved order. Without a saved order it then shows no supplier and no account.
- **A correction can show that a number is already used.** The reason `possible_duplicate` also comes from an approved invoice that the person may not see. Its id is not shown.

## Approving

An approval names what the person saw:

```
{"invoice_version": 3, "purchase_order_version": 1, "supplier_version": 1, "rules_version": 4, "accepted_reasons": ["total_too_large"], "texts_fingerprint": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"}
```

The service locks the same rows as the matching and runs the rules again. It refuses the approval when one of the versions is another one, when `accepted_reasons` are not exactly the reasons that hold, or when `texts_fingerprint` is not the one for the unknown texts as they are now. Open the invoice again to see them.

**An approval covers the reasons and the unknown texts that its form showed, and no others.** It counts as long as it covers every one that is left, with the same versions. When enough approvals count, each of those people can approve once more to finish the invoice.

A person may accept these reasons after a look at the file: `total_too_large`, `tax_too_high`, `document_not_checked`, `hidden_text`, `not_readable`, `payment_made`, `several_invoices`, `bank_account_not_known`, `bank_account_changed`, `invoice_number_unclear`, `supplier_uncertain`, `same_number_rejected`, `unknown_text`, `texts_not_checked` and each reason that ends with `_unsure`. Every other reason has to be solved first, by a correction or by a changed order or supplier. Otherwise the invoice can only be rejected.

Three kinds of invoices can never be approved, and `can_only_be_rejected` is true for them: a credit note, an invoice whose file names more than one bank account, and an invoice with the reason `check_not_finished`, since nobody knows if its file is one of the other two. The rules compare the accounts with the one saved account of the supplier, and no correction changes what was found in the file.

`payment_made` and `several_invoices` can be wrong alarms: [the check](document-check.md#payments) stops an invoice that only says `Balance due`. Accept them when the file shows that nothing is paid, or that it holds one invoice. Correct or reject an invoice that is paid in part or in full. The service cannot see the difference, so the history says who accepted which reason.

`unknown_text` names a text that the program cannot account for. `review` has each one in `unknown_texts`, up to its first 200 characters. Find it on the page before you accept it. If it is only the right address of the supplier or of your own company, save it in [the supplier register](core-service.md) or give it to [the processing](processing.md#process-the-invoices), and later invoices can go through.

`texts_not_checked` says that the program has not gone through the texts, because no reader read the invoice or because an earlier version of the program did. Read the whole document before you accept it.

`supplier_uncertain` says that several saved suppliers have the same name. `review` shows the one that the order belongs to. Compare its address and bank account with the document.

An accepted reason skips no other check. `not_enough_left` and `possible_duplicate` are never accepted, and a number that has no letter or digit has to be corrected.

The approval, what the invoice uses of the order, its new state and its row to export are saved in one transaction.

### Two people

A total of 10000 or more needs approvals from two different people. The first approval is saved, and the invoice keeps its version and waits. [The rule above](#approving) says when it counts:

- **A new version** of the invoice, the order, the supplier or the rules, for example after a correction: it no longer counts.
- **A new reason or a new unknown text**, also one that takes the place of another: it does not count until that is gone again. The same person can approve again, after a look at what is new.
- **A reason or a text that goes away**, for example when the supplier's address is saved: it still counts.

Both approvals can count while the invoice still waits, when the last thing that one of the two had not seen goes away. One of them then opens the invoice and approves it once more. The service runs every check again, saves no third approval and exports the invoice once.

### A changed bank account

After a change of the supplier's account, every invoice from the supplier gets the reason `bank_account_changed`. It lasts until a person has approved one of them. [matching.md](matching.md#the-reasons) says exactly when.

A person whose change gave the supplier the bank account it has now cannot approve the supplier's invoices, also not as one of two. A correction from that person is refused if the invoice would go through. The history says who made the change. The same account written with other spaces or in other letter case counts as the same, so a person who only changed how it is written can approve.

The first load of a supplier is not a change, so the person who loaded a new supplier can approve its invoices.

## Rejecting

A rejection sends `invoice_version` and `reason`, a text of up to 200 characters with no control character inside. It is saved in `rejected_because` and in the history. A rejected invoice cannot be opened again for a decision.

The rejection locks the same rows as the matching. It saves the supplier as it is then, also when it was loaded after the invoice was matched. The invoice keeps the [responsible person](matching.md#the-responsible-person) it has then. When no saved supplier has the name on the invoice, for example after a change of name, the invoice keeps the supplier from its last matching. If it had none, it gets the supplier of its order.

Another invoice with the same number from that supplier gets the reason `same_number_rejected`. It never goes through on its own, but a person may approve it. An invoice that had no saved supplier or no number when it was rejected is not found this way.

## The export

**Nothing is ever paid.** An approved invoice is written to a file, and what happens with the file is up to you.

Every approved invoice gets a row in the table `exports`, also one that went through on its own. The database makes the row when the state becomes `approved`. The row holds what the file will say: the values of the invoice, and the supplier's number, name and saved bank account at that moment. A later change of the supplier does not change it.

This command writes a file for each row that is not written yet, in a folder that exists:

```
uv run --env-file .env python -m invoice_approval.export exports
```

The file is named `<id>.json`, after the invoice. The program writes it under a random name that ends with `.unfinished`, renames it and then marks the row as written. If the program stops, run it again with the same folder. The next run writes the same content to the same name. A stop at the wrong moment can leave the `.unfinished` file. No run reads it, so delete it when no export is running. A row that is marked is not written again, also not when you have moved the file or name another folder.

The program runs on macOS and Linux. Only the user who runs it can read the files, because each one holds a bank account. Run a program that picks up the files as the same user.
