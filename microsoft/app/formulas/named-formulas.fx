Message = Concat(
    Filter([Notice, Problem, IfError(Text(ParseJSON(CoreAnswer).detail), "")], !IsBlank(Value)),
    Value,
    " "
);

FormIsOpen = !Saving && !IsBlank(Draft.id) && Draft.id = Opened.id;

Answers = Table(
    {status: "401", opening: "Your sign-in has ended. Sign in again.", deciding: "Nothing was saved. Your sign-in has ended. Sign in again."},
    {status: "403", opening: "You do not have the right to do this.", deciding: "Nothing was saved. You do not have the right to do this."},
    {status: "404", opening: "The invoice does not exist, or somebody else is responsible for it.", deciding: "Nothing was saved. The invoice does not exist, or somebody else is responsible for it."},
    {status: "409", opening: "The page cannot be shown.", deciding: "Nothing was saved. The core service did not accept the decision. The invoice may have changed since you opened it."},
    {status: "422", opening: "The core service did not understand the question.", deciding: "Nothing was saved. Write amounts with digits and a point, such as 1250.50, the date such as 2026-03-14 and not before 2000-01-01, the currency as three capital letters, and each text on one line with at most 200 characters."},
    {status: "", opening: "The core service does not answer. Try again in a moment.", deciding: "The core service did not answer in time. The decision may have been saved. Open the invoice again to see."}
);

StateWords = Table(
    {code: "received", text: "Not read yet"},
    {code: "read", text: "Read"},
    {code: "waiting_for_person", text: "Waits for a person"},
    {code: "approved", text: "Approved"},
    {code: "rejected", text: "Rejected"},
    {code: "failed", text: "Failed"}
);

MissingWords = Table(
    {code: "not_answered", text: "The reader gave no value"},
    {code: "no_source", text: "Not found at its label on the page"},
    {code: "two_readings", text: "Can be read in two ways"},
    {code: "contradiction", text: "The page shows different values"},
    {code: "does_not_add_up", text: "The amounts do not add up"},
    {code: "not_usable", text: "Cannot be saved as it is written"}
);

ReasonWords = Table(
    {code: "credit_note", text: "The document is a credit note."},
    {code: "several_invoices", text: "The file seems to hold more than one invoice."},
    {code: "hidden_text", text: "The file has text that the page does not show."},
    {code: "not_readable", text: "The file could not be opened and checked."},
    {code: "payment_made", text: "The page mentions a payment, a deposit or a balance."},
    {code: "check_not_finished", text: "The check of the file did not finish."},
    {code: "document_not_checked", text: "The page could not be compared with the text in the file."},
    {code: "reader_cannot_read", text: "The reader could not read the file."},
    {code: "reader_did_not_answer", text: "The reader did not answer."},
    {code: "unknown_text", text: "The page has text that the program does not know."},
    {code: "texts_not_checked", text: "The texts on the pages were not checked."},
    {code: "supplier_missing", text: "The supplier is missing."},
    {code: "invoice_number_missing", text: "The invoice number is missing."},
    {code: "order_number_missing", text: "The order number is missing."},
    {code: "date_missing", text: "The date is missing."},
    {code: "currency_missing", text: "The currency is missing."},
    {code: "lines_missing", text: "The lines are missing."},
    {code: "line_value_missing", text: "A value is missing in a line."},
    {code: "tax_missing", text: "The tax is missing."},
    {code: "total_missing", text: "The total is missing."},
    {code: "supplier_unsure", text: "The supplier may have been read wrong."},
    {code: "invoice_number_unsure", text: "The invoice number may have been read wrong."},
    {code: "order_number_unsure", text: "The order number may have been read wrong."},
    {code: "date_unsure", text: "The date may have been read wrong."},
    {code: "currency_unsure", text: "The currency may have been read wrong."},
    {code: "line_value_unsure", text: "A value in a line may have been read wrong."},
    {code: "tax_unsure", text: "The tax may have been read wrong."},
    {code: "total_unsure", text: "The total may have been read wrong."},
    {code: "invoice_number_unclear", text: "The invoice number has unusual letters, or none at all."},
    {code: "supplier_unknown", text: "No single saved supplier has the name on the invoice."},
    {code: "supplier_uncertain", text: "Several saved suppliers have the name on the invoice."},
    {code: "purchase_order_unknown", text: "No saved order has this order number."},
    {code: "supplier_differs", text: "The order is from another supplier."},
    {code: "currency_differs", text: "The order is in another currency."},
    {code: "possible_duplicate", text: "Another invoice from the supplier has the same number."},
    {code: "same_number_rejected", text: "An invoice with the same number was rejected before."},
    {code: "bank_account_not_known", text: "No bank account could be read from the invoice."},
    {code: "bank_account_differs", text: "The bank account is not the supplier's saved one."},
    {code: "bank_account_changed", text: "The supplier's saved bank account was changed, and no invoice from the supplier has been approved by a person since then."},
    {code: "line_not_on_order", text: "A line is not on the order."},
    {code: "line_uncertain", text: "It is not certain which order line a line belongs to."},
    {code: "price_differs", text: "A price differs from the order."},
    {code: "not_enough_left", text: "The order does not have enough left."},
    {code: "amount_not_positive", text: "An amount is zero or negative."},
    {code: "line_sum_wrong", text: "In a line, quantity times price is not the amount."},
    {code: "total_wrong", text: "The lines and the tax do not add up to the total."},
    {code: "tax_too_high", text: "The tax is high for the amount."},
    {code: "total_too_large", text: "The total is too large to go through without a person."}
);
