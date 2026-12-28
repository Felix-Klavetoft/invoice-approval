With({sent: Opened.id, title: "Invoice " & Coalesce(Opened.values.invoice_number, "without a number") & ": "},
    With({answer: Work.RejectInvoice(Opened.id, Opened.version, TrimEnds(RejectReason.Text))},
        IfError(answer.state,
            Set(Notice, "");
            Set(Problem, If(sent <> InvoiceId, title) & LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).deciding);
            Set(CoreAnswer, FirstError.Details.HttpResponse),
            Set(Notice, If(sent <> InvoiceId, title) & "The invoice is rejected.");
            Set(Problem, "");
            Set(CoreAnswer, "")
        );
        If(sent = InvoiceId, Select(OpenAgain))
    )
)
