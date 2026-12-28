With({answer: Work.getwaitinginvoicesinvoiceswaitingget()},
    IfError(CountRows(answer),
        Clear(Waiting);
        Set(ListProblem, LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).opening),
        ClearCollect(Waiting, answer);
        Set(ListProblem, "")
    )
)
