With({sent: Opened.id, title: "Invoice " & Coalesce(Opened.values.invoice_number, "without a number") & ": "},
    With({answer: Work.ApproveInvoice(
            Opened.id,
            Opened.version,
            Opened.review.purchase_order.version,
            Opened.review.supplier.version,
            Opened.review.rules_version,
            ForAll(Filter(Reasons, accepted), code),
            Opened.review.texts_fingerprint
        )},
        IfError(answer.state,
            Set(Notice, "");
            Set(Problem, If(sent <> InvoiceId, title) & LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).deciding);
            Set(CoreAnswer, FirstError.Details.HttpResponse),
            Set(Notice, If(sent <> InvoiceId, title) & If(answer.state = "approved",
                "The invoice is approved.",
                "Your approval is saved."
            ));
            Set(Problem, "");
            Set(CoreAnswer, "")
        );
        If(sent = InvoiceId, Select(OpenAgain))
    )
)
