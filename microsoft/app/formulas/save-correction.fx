Set(Saving, true);
Set(Notice, "");
Set(Problem, "");
Set(CoreAnswer, "");
With({title: Draft.title},
    With({answer: Work.CorrectInvoice(Draft.id, Draft.version, {
            supplier: TrimEnds(LookUp(DraftValues, name = "supplier").text),
            invoice_number: TrimEnds(LookUp(DraftValues, name = "invoice_number").text),
            order_number: TrimEnds(LookUp(DraftValues, name = "order_number").text),
            date: TrimEnds(LookUp(DraftValues, name = "date").text),
            currency: TrimEnds(LookUp(DraftValues, name = "currency").text),
            tax: TrimEnds(LookUp(DraftValues, name = "tax").text),
            total: TrimEnds(LookUp(DraftValues, name = "total").text),
            lines: ForAll(
                Filter(DraftLines, TrimEnds(description & quantity & unit_price & amount) <> ""),
                {
                    description: TrimEnds(description),
                    quantity: TrimEnds(quantity),
                    unit_price: TrimEnds(unit_price),
                    amount: TrimEnds(amount)
                }
            )
        })},
        Set(Saving, false);
        IfError(answer.state,
            Set(Problem, Problem & If(!IsBlank(Problem), " ") & If(App.ActiveScreen <> CorrectionScreen, title) & LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).deciding);
            Set(CoreAnswer, FirstError.Details.HttpResponse),
            Set(Draft, Blank());
            Set(Notice, Notice & If(!IsBlank(Notice), " ") & If(App.ActiveScreen <> CorrectionScreen,
                title & "Your correction is saved.",
                answer.state = "approved",
                "Your correction is saved. The invoice now goes through and is approved.",
                "Your correction is saved. The invoice still waits."
            ));
            If(App.ActiveScreen = CorrectionScreen, Navigate(InvoiceScreen))
        )
    )
)
