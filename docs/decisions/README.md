# Decisions

Each document answers one question that was tried before the part that depends on it was built.

| Document | Question | Answer |
| --- | --- | --- |
| [connector-definition.md](connector-definition.md) | Does a connector definition pass the checks that work offline? | Yes. None of the checks shows that Microsoft accepts it |
| [invoice-reader-source.md](invoice-reader-source.md) | Can the documented answer of Azure's invoice reader pass the rule that each value needs a source on the page? | No, not by the rule as written. The supplier has no label on the page, so the invoice goes to a person |
| [logic-apps.md](logic-apps.md) | Does a small workflow run in the local Logic Apps runtime without an Azure account? | Yes, on the Mac and on Linux |
| [model-reading.md](model-reading.md) | How well does the open model read invoices and call tools? | Partly. The format and the line items met their limits. Four limits were missed, among them the supplier, the tax and the tool calls |
| [power-fx.md](power-fx.md) | Do the app's formulas run in the open Power Fx interpreter? | Yes. Five things differ from a real app |
