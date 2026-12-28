With({asked: Opening},
    With({page: Work.ShowPage(Opened.id, ThisItem.Value)},
        IfError(page.image,
            If(asked = Opening, Set(NoPage, LookUp(Answers, status in Coalesce(Text(FirstError.Details.HttpStatusCode), FirstError.Message)).opening)),
            If(asked = Opening, Set(Shown, page); Set(NoPage, ""))
        )
    )
)
