Set(Draft, {
    id: Opened.id,
    version: Opened.version,
    title: "Invoice " & Coalesce(Opened.values.invoice_number, "without a number") & ": "
});
ClearCollect(DraftValues,
    {name: "supplier", label: "Supplier", text: Opened.values.supplier & ""},
    {name: "invoice_number", label: "Invoice number", text: Opened.values.invoice_number & ""},
    {name: "order_number", label: "Order number", text: Opened.values.order_number & ""},
    {name: "date", label: "Date", text: If(IsBlank(Opened.values.date), "", Text(Opened.values.date, "yyyy-mm-dd"))},
    {name: "currency", label: "Currency", text: Opened.values.currency & ""},
    {name: "tax", label: "Tax", text: Opened.values.tax & ""},
    {name: "total", label: "Total", text: Opened.values.total & ""}
);
ClearCollect(DraftLines, ForAll(Sequence(CountRows(Opened.values.lines)),
    With({number: Value, line: Index(Opened.values.lines, Value)}, {
        number: number,
        description: line.description & "",
        quantity: line.quantity & "",
        unit_price: line.unit_price & "",
        amount: line.amount & ""
    })
));
Set(Notice, "");
Set(Problem, "");
Set(CoreAnswer, "");
Navigate(CorrectionScreen)
