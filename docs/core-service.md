# Run the core service step by step

The core service holds the suppliers, the purchase orders and the invoices in PostgreSQL. It checks who calls: a person needs a token with the right to do what they ask, and a program that hands in e-mails needs the delivery key. Started as below, it is in local mode. Test users then sign in with tokens that you make yourself, and it answers only on this computer. Do not open local mode to a network. The program does not stop you: uvicorn's `--host` decides which address it answers on, and the commands here leave it out.

`scripts/start.sh` in [the README](../README.md#try-it) does steps 1 to 3 for you, and loads the suppliers and orders of the sample invoices. If you have changed one of them, the next start leaves your change as it is. Follow these steps to run the parts yourself. You need [uv](https://docs.astral.sh/uv/), Docker with Compose, `openssl`, and `curl` 7.82 or later.

1. Make the settings files, each with a new password or key. A second run changes nothing:

   ```
   scripts/make-settings.sh
   ```

   It makes `.env`, `.env.admin`, `.env.delivery` and the folder `test-issuer`. Change `PGPORT` in `.env` if something else uses port 5433. The password in `.env.admin` is the database administrator's. Step 3 starts the service without it. The test issuer signs the tokens for the test users with its private key. Git leaves all of these files out. The database keeps the passwords that it was first started with, so delete the database too if you delete these files.

2. Start the database. The first start also makes the tables:

   ```
   docker compose up --detach --wait
   ```

   If an earlier version made the database, [upgrade it](database.md#upgrade-a-database) before the next step. The service does not start until you have, and says so. A new database needs no upgrade:

   ```
   scripts/upgrade-database.sh
   ```

3. Start the service. It answers at 127.0.0.1:

   ```
   uv run --env-file .env --env-file .env.delivery uvicorn --factory invoice_approval.core_service:start --port 8000
   ```

4. In another terminal, sign in as the test user `vera`. The token is valid for an hour:

   ```
   TOKEN=$(uv run python -m invoice_approval.local_issuer vera)
   ```

5. Load a supplier:

   ```
   curl http://127.0.0.1:8000/suppliers --oauth2-bearer "$TOKEN" --json '{"supplier_number": "S-1", "name": "Birch Paper Ltd", "bank_account": "GB00 TEST 0001", "street": "2 Kiln Lane", "town": "Sorrel", "email": "billing@birch.example"}'
   ```

   `street`, `town` and `email` can be left out. Write them exactly as the supplier's invoices do. An invoice that shows an address that is not saved [goes to a person](reading.md#every-text-has-to-be-known).

   Other users of the same computer can see the token in the process list for a moment, until curl has hidden it.

   The answer is the saved supplier, with its `id` and `version`. The same command again changes nothing. With another name or bank account, the version goes up to 2. With another street, town or e-mail address it stays. An approval that is already given then counts as long as it [covers every reason and every unknown text](approval.md#approving) that is left. A load without one of the three removes the one that was saved. Send it to `/suppliers?keep_saved=true` to add the supplier only if it is new. A supplier that is already saved is then left as it is, and the answer shows it as it is saved. There is one exception: a saved supplier with the same name and account, and without a street, a town and an e-mail address, gets the three that you send.

6. Load a purchase order from that supplier:

   ```
   curl http://127.0.0.1:8000/purchase-orders --oauth2-bearer "$TOKEN" --json '{"order_number": "PO-1", "supplier_number": "S-1", "currency": "GBP", "lines": [{"line_number": 1, "description": "Copy paper A4", "quantity": "10", "unit_price": "4.50"}]}'
   ```

   Quantities and prices are sent as text, so that they stay exact. An order can also have `responsible`, the id of the person who is responsible for its invoices. Load the order again with another one, and the invoices that wait for a person follow. `/purchase-orders?keep_saved=true` leaves an order that is already saved as it is, with its lines. An order has at most 1000 lines, and so has [a correction](approval.md#correcting).

   An order that approved invoices use keeps its supplier and its currency. A line that they use keeps its product, so the same order with its lines in another order gets 409. Letter case and the number of spaces in the description do not count. To correct the name of the product on such a line, send the order to `/purchase-orders?same_product=1`, where 1 is the number of the line. For several lines, use `?same_product=1&same_product=2`. [The database](database.md#versions) says what else a load refuses.

   A request that waits more than 5 seconds for an order or an invoice that somebody else is changing gets 503. Send it again.

7. See who changed what:

   ```
   docker compose exec database psql --username postgres invoice_approval --command "SELECT changed_at, who, table_name, old_value, new_value FROM invoicing.history ORDER BY id"
   ```

This stops the database and deletes everything in it:

```
docker compose down --volumes
```

## Live mode

In live mode the core service takes tokens from Microsoft Entra ID instead of the test issuer, and has no routes for loading suppliers and orders. **Live mode has not been tried against Microsoft Entra ID.** [sign-in.md](sign-in.md#live-mode) says what it needs.
