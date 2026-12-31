# Hand in e-mails from a folder

The inbox program hands in each `.eml` file in a folder to the core service, which has to be running. Save each e-mail as an `.eml` file of its own to put it there.

1. Make an e-mail with two invoices, from the files that [Sample invoices](sample-invoices.md) writes:

   ```
   uv run python -m invoice_approval.sample_email inbox/first.eml samples/invoices/0001.pdf samples/invoices/0002.pdf
   ```

2. Hand it in:

   ```
   uv run --env-file .env.delivery python -m invoice_approval.inbox inbox --port 8000
   ```

   The program prints the id of each invoice. The file moves to `inbox/done`.

3. Look at an invoice and its history, with the token from [Run the core service](core-service.md):

   ```
   curl http://127.0.0.1:8000/invoices/<id> --oauth2-bearer "$TOKEN"
   ```

   Other users of the same computer can see the token in the process list for a moment, until curl has hidden it.

   `vera` can see every invoice. The test user `omar` can see only the invoices that `omar` is responsible for. An invoice gets its responsible person from its order when it is matched, in [Process the invoices](processing.md#process-the-invoices). Before that, `omar` gets the same answer as for an invoice that does not exist.

The program goes through the folder once. Run it again when there are new files.

| What happens | Result |
| --- | --- |
| The same e-mail is handed in again, also from a file with another name | Nothing new is saved. The answer names the same invoices |
| The same PDF comes again, under another name or in another e-mail | The attachment is saved and points to the invoice that is already there |
| An attached file is not a PDF, or is larger than 10 MB | The e-mail is saved with the name of the file and why it was not accepted. The file itself is not saved in the database. `GET /attachments/not-accepted` lists these files for `vera` |
| Another e-mail is attached to the e-mail, also as a saved `.eml` file | It counts as an attached file that is not a PDF. When it is a complete e-mail, the files attached to it are taken in too |
| The file is not a complete e-mail, does not fit in a request of 50 MB or has more than 50 attached files, or another e-mail with the same `Message-ID` is already saved | Nothing is saved. The file moves to `inbox/not-accepted`, beside a `.txt` file with the reason |
| The e-mail has more than 8 KB in one header that the program reads, or more than 256 KB in all of them, with those of its parts and of the e-mails attached to it | Nothing is saved. The file moves to `inbox/not-accepted`, beside a `.txt` file with the reason |
| The e-mail has more than 1000 parts, or more than 25 levels of parts inside each other, with those of the e-mails attached to it | Nothing is saved. The file moves to `inbox/not-accepted`, beside a `.txt` file with the reason |
| Another file is saved under the same name while the program hands in the first | The first is handed in, or not accepted, and is not moved, because the new file has replaced it. The new file is left in the folder under another name, which the program prints. Run the program again to hand it in |
| Another program writes in a file that is on its way to `done` or `not-accepted`, or is already there | The program looks for this right after it has moved a file, in that file and in each file that is there since the same e-mail came before. It moves the changed file back to the folder under another name, which it prints. A `.txt` file with a reason stays. Run the program again to hand it in |
| The core service or its database does not answer, the whole answer has not come after 60 seconds, the core service refuses the delivery key, or the answer does not say what was saved | The file stays in the folder, and the program ends with exit code 1. Run it again |
| The file cannot be moved, as when `done` is a file and not a folder | The program prints the id of each invoice that is saved, why the file was not moved, and the name that the file now has in the folder. It goes on with the next file, and ends with exit code 1. Correct the fault and run it again. Nothing is saved twice |
| The folder cannot be read, or the port is not between 1 and 65535 | The program hands in nothing. It says what is wrong and ends with exit code 2 |
| The setting `DELIVERY_KEY` is missing, is shorter than 32 characters or has characters that are not printable ASCII | The program hands in nothing. It says what is wrong with the setting and ends with exit code 2 |

The program does not notice every file that was cut off. It notices a cut in the headers. In an e-mail that is in parts, as one with a text and an attached file is, it also notices a cut anywhere before the last boundary. An e-mail with only a text, or with one file as its whole body, does not say where it ends, so a cut in that body can pass.

The program has no limit for the number of lines, so a very large e-mail with millions of very short lines can take minutes. On a Linux virtual machine, 13 e-mails inside each other around 12 MB of empty lines took 78 and 80 seconds in two runs. The files after it wait that long. When the e-mail is saved or not accepted, its file moves and is not read again. When it stays in the folder, as when the core service does not answer, the next run reads it again.

A program that keeps the file open can still write in it after that last look, and the inbox program does not notice. The e-mail is then in `done` or `not-accepted` and has not been handed in. It stays there: each file that the program moves gets a name of its own, so an e-mail that comes again never replaces the file from the time before. The same can happen when the inbox program is stopped just after it has moved a file. A program that saves each e-mail under another name, and renames it to `.eml` when it is whole, avoids this. The name of a moved file ends with the first 16 characters of the SHA-256 checksum of what was handed in, so this command lists each file in `done` that has changed since:

```
for file in inbox/done/*.eml; do [[ "$file" == *-"$(openssl dgst -sha256 -r < "$file" | cut -c 1-16)".eml ]] || echo "$file"; done
```

Write `not-accepted` in place of `done` to look there. Move such a file back to `inbox`, and run the program again.

You can stop the program at any time and run it again. Ctrl-C ends it with exit code 130. An e-mail that was saved but not moved is handed in once more, and nothing new is saved.

On macOS and Linux, only you can read the files that the program puts in `done` and `not-accepted`. When it cannot change the rights of a file, as when another user owns the file, it moves the file with the rights it has. When the file is a symbolic link, the program moves the link and does not change the rights of the file that it points to.

`sample_email` and the inbox program write a new file under a random name that ends with `.unfinished`, and give it its real name when it is whole. A stop at the wrong moment can leave the `.unfinished` file in the folder or in `not-accepted`. No run reads it, so delete it when neither program is running.

`sample_email` never writes over a file, also not one that is saved while it runs. For that it needs a disk with hard links. On another disk, such as one with exFAT, it writes nothing and says why. The inbox program does not need them.

Anyone can write any sender in an e-mail. The service saves the sender and does not check it.

Another program can hand in an e-mail with `POST /emails` and the delivery key. `content` is the file in base64:

```
. ./.env.delivery
curl http://127.0.0.1:8000/emails --header "X-Delivery-Key: $DELIVERY_KEY" --json '{"message_id": "<1@birch.example>", "sender": "billing@birch.example", "subject": "Invoice", "attachments": [{"id_in_email": "1", "file_name": "invoice.pdf", "content": "JVBERi0="}]}'
```

Other users of the same computer can see the delivery key in the process list while curl runs.

The answer has status 202 as soon as the e-mail and its invoices are saved.
