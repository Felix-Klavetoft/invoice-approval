# The database

PostgreSQL holds everything the core service knows. The files in [database/](../database) make it when it starts for the first time. A database that an earlier version made gets what is new with [an upgrade](#upgrade-a-database).

## Upgrade a database

`scripts/start.sh` upgrades the database each time it starts it. If you start the parts yourself, run this while the database is up, before you start the core service of the new version:

```
scripts/upgrade-database.sh
```

It runs [5-upgrade.sql](../database/5-upgrade.sql) in the database's container, in one transaction. It adds the columns `street`, `town` and `email` to `suppliers` and `accepted_texts` to `approvals`, and changes no value that is saved. It also lets one person approve the same invoice again when its unknown texts have changed. Run it as often as you like: a second run changes nothing. If it cannot finish, it changes nothing, prints why and ends with exit code 1. It waits up to 10 seconds for each lock, so stop the programs that use the database first if it names a lock.

Before the upgrade, each program that needs the new columns looks for them when it starts, and ends with exit code 1 and the name of this script:

- **The core service** does not start. If the database did not answer when it started, it starts anyway, and answers 503 to a request that needs one of the columns.
- **[The processing](processing.md)** takes no invoice and asks no reader. No try is used.
- **`python -m status_questions.sample_invoices`** saves nothing.

[The export](approval.md#the-export) needs none of them, and writes its files as usual. The approval page, the inbox, the status agent and `scripts/load-samples.sh` never open the database. They ask the core service. `scripts/start.sh` runs the upgrade first.

After the upgrade:

- **Suppliers** have no street, town or e-mail address until you [load them again](core-service.md) with them. Until then, an invoice that shows them goes to a person with the reason `unknown_text`.
- **An invoice that already waits** keeps waiting, and a person decides about it. It also gets the reason `texts_not_checked`, because the earlier version did not go through its texts. The person has to accept it, so read the whole document. A correction does not take it away.
- **The first of [two approvals](approval.md#two-people)** is kept, but it no longer counts, since nothing says which texts that person was shown. Both people have to approve the invoice again. After that, filling in the address of a supplier does not undo an approval.

## Tables

All tables are in the schema `invoicing`, and each row has its own `id`, except in `reading_turns`, which goes by the id of the invoice.

| Table | One row is | The database allows only one |
| --- | --- | --- |
| `suppliers` | a supplier with its saved bank account, and its street, town and e-mail address if they are saved | per `supplier_number` |
| `purchase_orders` | an order to a supplier, in one currency, with the id of the person who is responsible for it if there is one | per `order_number` |
| `purchase_order_lines` | what was ordered, how much and at what price | per order and `line_number` |
| `emails` | an e-mail that arrived | per `message_id` |
| `attachments` | a file in an e-mail, with the name and the id it had there | per e-mail and place in it |
| `documents` | the content of a file | per content, whatever the file is called |
| `invoices` | an invoice found in a document, with its state, the values that were read from it, its supplier and the id of the person who is responsible for it | per document and place in it, and one approved per supplier and cleaned invoice number |
| `value_sources` | where each value of an invoice comes from | per invoice and version of it |
| `reading_turns` | the turn to read an invoice, with its number of tries and when the next may start | per invoice |
| `matchings` | the outcome when an invoice was matched, with its reasons | per invoice and version of it |
| `purchase_order_line_uses` | how much of an order line an approved invoice uses | per order line and invoice |
| `approvals` | one person's approval of an invoice, with the versions that the person saw, and the reasons and the unknown texts that they accepted | |
| `exports` | an approved invoice to write to a file, with what the file will say and when it was written | per invoice |
| `history` | one change to a row in another table | |

Quantities and prices are exact decimals. The currency stands on the order and applies to all its lines.

`read_values` of an invoice is JSON in the form of `InvoiceValues`, with each number as text so that it stays exact. [matching.md](matching.md) describes how an invoice is matched, and what the tables save about it.

## E-mails and their files

`POST /emails` saves an e-mail, its attachments, documents and invoices in one transaction. Either all of it is saved or nothing.

- **The same e-mail again** changes nothing. `emails` keeps a hash of the sender, the subject and the names and contents of the attached files, all in full length. Another e-mail with the same `message_id` and another hash is refused with 409.
- **The same file again** gives a new attachment and no new document or invoice. Every new document gets one invoice, with `place_in_document` 1.
- **A file that is not accepted** has a row in `attachments` with the reason in `not_accepted_because` and without a document. A row has either a document or a reason, never both. `GET /attachments/not-accepted` [lists them](#files-that-were-not-accepted). A file counts as a PDF when `%PDF-` stands within its first 1024 bytes.
- **An attached e-mail** is a file that is not accepted. When the inbox program can read it, the program sends its name without its content, and sends each file in it as a file of its own. A change in only the text of that e-mail therefore gives the same hash.
- **An e-mail with too much text in its headers** is refused by the inbox program, which moves the file to `not-accepted` with the reason. The most is 8 KB in one header and 256 KB in all of them, also counting the parts and the attached e-mails. A header with the same name and text in several parts counts once towards the 256 KB. Only the headers that the program reads count, so a long list of receivers does not stop an e-mail.
- **An e-mail with too many parts** is refused in the same way. The most is 1000 parts in all and 25 levels of parts inside each other. The parts of attached e-mails count too, and so do the levels. An e-mail gets two more levels each time it is forwarded as an attached e-mail beside a text, and one more when it is the whole body of the new e-mail.
- **The sender, the subject and the file names** come from outside. The tables keep the first 200 characters with a space in place of each one that cannot be printed.

### Files that were not accepted

Such a file has no invoice, so no one is responsible for it. `GET /attachments/not-accepted` shows them to people with `Invoices.ReadAll`. The answer has `count`, the number of all of them, and `attachments`, the 100 newest. Each has the `file_name`, the reason in `not_accepted_because`, and the `email_id`, `message_id`, `sender`, `subject` and `received_at` of its e-mail. Add `?before=<id>` with the last `id` to get the next 100.

The file itself is not saved, so look for it in the mailbox. Pictures in a signature are listed too, when the program that hands in the e-mail sends them as files.

## Versions

A supplier, an order and an invoice have a `version`. It starts at 1 and goes up when the row changes, so that an approval can name exactly what the person saw. A supplier's version goes up only with a new name or bank account. A new street, town or e-mail address leaves it. An approval that names it then counts as long as it [covers every reason and every unknown text](approval.md#approving) that is left. The history has every change.

An order has at most 1000 lines. A changed or added order line raises the version of its order. One load of an order raises it once, however many lines it changes: the trigger `raise_order_version_once` leaves an order alone when the same transaction has already made it or raised its version. The order keeps the number of that transaction in `version_raised_in`, which a savepoint does not change.

Loading a supplier or an order that is already saved with the same content changes nothing. An order line is never removed. It is cancelled with the quantity 0. A load that puts the quantity of a line below what approved invoices use of it is refused, also with 0, and the order keeps its lines and its version.

A load that gives an order another supplier or another currency is refused in the same way when approved invoices use the order. What they use belongs to the supplier that they came from, and their exports name that supplier and currency.

A load that gives a line another description is refused in the same way when approved invoices use the line. What they use would otherwise count for another product, and the first product could be approved once more. The matching and the load compare descriptions in the same way, so letter case and the number of spaces do not count. The answer names the line and both descriptions. A caller who only corrects the name of the product [names the line in `same_product`](core-service.md). That is refused too when another line in the order now has the old description. A new unit price is saved, also on a line that approved invoices use. Those invoices stay approved, what they use still counts, and invoices that are matched later are compared with the new price.

A load waits for a matching that has locked the order, and then counts what it used. If it waits more than 5 seconds for a lock, it gets 503 and saves nothing. Like the matching, it stops at any other isolation level than Read Committed. An order that is loaded again without `responsible` loses the person it had. Its waiting invoices [follow](matching.md#the-responsible-person). An invoice that uses an order does not change the order's version.

## States of an invoice

| From | To |
| --- | --- |
| `received` | `read`, `waiting_for_person`, `failed` |
| `read` | `waiting_for_person`, `approved`, `failed` |
| `waiting_for_person` | `read` (after a correction, so that it is matched again), `approved`, `rejected` |
| `failed` | `received` (to try again) |
| `approved`, `rejected` | nothing |

A new invoice is always `received`. The database refuses every other change of state. A rejected invoice has a reason in `rejected_because`, and no other invoice has one. When an invoice becomes `approved`, the trigger `export_approved` adds its row to `exports`. After `approved` or `rejected`, the trigger `keep_decided_values` refuses a change of the read values or the supplier.

## History

The database itself writes the history, with a trigger on each of the other tables except `reading_turns`, which says nothing about an invoice when it has been read. A row has who made the change, when, and the whole row before and after it. Two columns are left out: the `content` of a document, whose hash is kept, and `version_raised_in` of an order.

The service says who the caller is at the start of each transaction, in the setting `invoicing.caller`. A change without a caller is refused. The caller is the one that the service has checked, as [sign-in.md](sign-in.md) describes: `delivery key`, or `user` and the id of the person. The [program that reads invoices](processing.md) is `processing`, and the [export program](approval.md#the-export) is `export`.

## What the service may do

The service connects as the role `core_service`. The tables belong to another role, `invoice_owner`, which cannot log in. `core_service` can:

- read every table
- add rows to every table except `history` and `exports`, but not choose their `id`, `version` or first state, or who an approval is from
- change a supplier's name, bank account, street, town and e-mail address, an order's supplier, currency and responsible person, a line's description, quantity and price, an invoice's state, read values, supplier, responsible person and reason for a rejection, the tries and the time in `reading_turns`, and when an export was written

It cannot delete anything, change an e-mail, an attachment, a document, a row in `value_sources`, an outcome in `matchings`, an approval, what an invoice uses of an order or what an export says, or write to the history. The history trusts the service about who the caller is, since the service sets that name.

The database does not require an approval before an invoice becomes `approved`. The rule about two people, and the check of what is left on the order, are in the service. Somebody with the password of `core_service` can therefore approve an invoice without a row in `approvals`, and it then gets a row to export. The history still shows the change.
