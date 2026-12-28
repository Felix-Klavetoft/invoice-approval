Set(Opening, Opening + 1);
With({id: InvoiceId, asked: Opening},
    With({answer: Work.OpenInvoice(id)},
        IfError(answer.state,
            If(asked = Opening,
                Set(Problem, Coalesce(Problem, LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).opening));
                Navigate(WaitingScreen)
            ),
            If(asked = Opening,
                Set(Opened, answer);
                ClearCollect(Reasons, ForAll(answer.review.reasons, {
                    code: Value,
                    acceptable: Value in answer.review.acceptable_reasons,
                    accepted: false
                }));
                With({page: Work.ShowPage(id, 1)},
                    IfError(page.image,
                        If(asked = Opening, Set(NoPage, LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).opening)),
                        If(asked = Opening, Set(Shown, page); Set(NoPage, ""))
                    )
                )
            )
        )
    )
)
