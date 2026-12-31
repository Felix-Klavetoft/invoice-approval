# The simulated Foundry service

`simulated_foundry` is a program that answers on this computer in the way Microsoft documents for Azure Content Understanding, version `2025-11-01`, with the reader `prebuilt-invoice`. Nothing is sent to Microsoft.

**It does not read invoices.** It recognizes a sample invoice by its bytes and answers with the values that the generator saved. Its answers show that a caller sends the right calls and understands the format. They say nothing about how well Foundry reads.

## Start it and call it

This program follows the documented API of Azure Content Understanding, the invoice reader in Microsoft Foundry. It is a simulation. Its answers are made from the known correct answers of the sample invoices, so they say nothing about how well Foundry reads. It needs no Azure account and sends nothing to Microsoft. [The reader for Azure Content Understanding](foundry-reader.md#read-an-invoice-with-it) can call it.

1. Start it with the folder from [Sample invoices](sample-invoices.md). It answers only on this computer:

   ```
   uv run python -m simulated_foundry samples --port 8020
   ```

2. In another terminal, send it an invoice. `simulated-key` is a made-up key:

   ```
   curl --include "http://127.0.0.1:8020/contentunderstanding/analyzers/prebuilt-invoice:analyzeBinary?api-version=2025-11-01" --header "Ocp-Apim-Subscription-Key: simulated-key" --header "Content-Type: application/pdf" --data-binary @samples/invoices/0002.pdf
   ```

   The answer has status 202. Its header `operation-location` is the address of the result.

3. Get the result:

   ```
   curl "<address>" --header "Ocp-Apim-Subscription-Key: simulated-key"
   ```

   The first answer has the status `Running`. The next one has `Succeeded` and the fields. A field can have a value, a confidence and a place on the page. [What an answer holds](#what-an-answer-holds) says which fields have which.

It can also be slow, fail, refuse calls as too many, and plant a mistake in a field. This start gives the total in `0002.pdf` a wrong value:

```
uv run python -m simulated_foundry samples --mistake 0002.pdf TotalAmount.Amount wrong-value
```

Below are [the options](#options), [what is left out](#what-is-left-out), and [the choices made where Microsoft's documentation is unclear](#choices-where-the-documentation-is-unclear).

## What it answers

| Call | Answer |
| --- | --- |
| `POST /contentunderstanding/analyzers/prebuilt-invoice:analyzeBinary?api-version=2025-11-01` with the PDF as the body | 202, with the address of the result in the header `Operation-Location` |
| `GET` on that address | 200, with the status `Running`, `Succeeded` or `Failed` |

Each call needs the header `Ocp-Apim-Subscription-Key` with the made-up key `simulated-key`. Never send a real key to it.

A wrong call gets an error in Microsoft's form, `{"error": {"code", "message", "innererror"}}`:

| What is wrong | Status | Code, and inner code |
| --- | --- | --- |
| No key, or another key | 401 | `401` |
| No `api-version` | 400 | `MissingApiVersionParameter` |
| Another version | 400 | `UnsupportedApiVersionValue` |
| Another reader than `prebuilt-invoice` | 404 | `NotFound`, `ModelNotFound` |
| An empty body | 400 | `InvalidRequest`, `ContentEmpty` |
| A body that does not start as a PDF | 400 | `InvalidRequest`, `FailedToExtractPageCount` |
| The address of a result that does not exist | 404 | `NotFound`, `OperationNotFound` |

`NotSimulated` is this program's own inner code. It means that the real service may accept the call, but the simulation cannot answer it:

- The PDF is not in the sample folder.
- The `POST` has `range` or `processingLocation`, or another `stringEncoding` than `codePoint`. The documented `GET` has none of these options, and the program ignores them there.
- The path or the method is another one, such as `:analyze`, which takes an address or base64 text, or `DELETE` on a result.

A body over 200 MB gets 413, without Microsoft's error form. The program answers before it has read the whole body, so some callers see a closed connection instead.

## Options

| Option | What it does |
| --- | --- |
| `--port N` | The port at 127.0.0.1, from 1 to 65535 and 8020 by default |
| `--running-polls N` | The first N `GET` calls for each result get `Running`. The default is 1 |
| `--too-many-requests N` | The first N `POST` calls and the first N `GET` calls after the start get 429 with `Retry-After: 1`. Calls with a wrong key do not count |
| `--fail` | Each analysis ends with the status `Failed` and the error `InternalServerError` |
| `--mistake FILE FIELD KIND` | Plants a mistake, as described below. You can repeat it |

### Planted mistakes

`FILE` is the name of an invoice, such as `0002.pdf`, or `all`. `FIELD` is the name of a field with dots between the levels, such as `InvoiceId`, `TotalAmount.Amount` or `LineItems.0.Quantity`. Line items count from 0.

| `KIND` | What the field gets |
| --- | --- |
| `missing-value` | No value and no place. Its confidence stays |
| `missing-source` | No place, so neither `source` nor `spans` |
| `missing-confidence` | No confidence |
| `wrong-value` | Another value at the right place. A number is 1 higher, a date one day later, `EUR` becomes `USD`, and the last character of another text changes |
| `wrong-place` | The right value at the place of another field with another text |

The answer does not say that a mistake was planted. The same options, folder and PDF give the same answer, apart from the operation's id and time. The program does not start when a mistake cannot be planted, such as a missing source for a field that never has one. It does not start either when two mistakes change the same part of one field in the same invoice. The parts are the value, the place and the confidence, and `missing-value` changes both the value and the place.

## What an answer holds

- **Values with a place and a confidence:** `VendorName`, `InvoiceId`, `PONumber`, `InvoiceDate`, `TotalAmount.Amount`, `TaxDetails.0.Amount.Amount`, `TaxDetails.0.NetAmount.Amount`, and for each line `ProductCode`, `Description`, `Quantity`, `UnitPrice.Amount` and `TotalAmount.Amount`.
- **Values with neither:** `SubtotalAmount.Amount`, `TotalTaxAmount.Amount` and each `CurrencyCode`. The published schema says that the service works these out.
- **A confidence without a value:** `VendorTaxId`.
- **The page:** its size in inches, and the text and place of each known value in `lines` and `markdown`. The bank account is there and in no field, because the reader has no field for it.

A place is written `D(page,x1,y1,x2,y2,x3,y3,x4,y4)`, in inches from the upper left corner of the page, clockwise from the upper left corner of the text. It is calculated from the place in the invoice's answers file.

The confidences are numbers from 0.300 to 0.990 that depend on the bytes of the PDF. A wrong value has the same confidence as the right one.

## What is left out

The real answer has more than the simulated one. A caller that needs one of these cannot be tried here:

- `words`, `paragraphs`, `sections` and `tables`, and page text that is not a known value, such as labels.
- 31 of the 53 fields that hold one value in the published schema, among them `DueDate`, `VendorAddress`, `AmountDue` and `TaxDetails.*.Description`. The samples' answers do not hold them.
- The number of model tokens in `usage`.
- Sign-in with Microsoft Entra ID, limits on calls per minute, and results that expire after 24 hours.

## Choices where the documentation is unclear

Microsoft's pages were read on 2026-12-27. "The recorded answer" is [a recording in Microsoft's own toolkit](https://github.com/Azure/content-understanding-toolkit/blob/57048a37e2686952e1ee9319c599cc0ba13ed645/cu-cli/packages/standalone/tests/integration/recordings/analyze_prebuilt_invoice_json.yaml), the one in [invoice-reader-source.md](decisions/invoice-reader-source.md). "The library's recordings" are [the test recordings of Microsoft's Python library](https://github.com/Azure/azure-sdk-assets/tree/9c1bffed91792c58618545a461d572f3fe69ec78/python/sdk/contentunderstanding/azure-ai-contentunderstanding/tests/recordings). Nothing from them is copied into this repository, apart from field names, codes and short error messages.

| Question | Choice | Why |
| --- | --- | --- |
| Is the body the file itself or base64 text? | The file itself | [The migration page](https://learn.microsoft.com/azure/ai-services/content-understanding/how-to/migration-preview-to-ga) says base64, and [the reference](https://learn.microsoft.com/rest/api/contentunderstanding/content-analyzers/analyze-binary?view=rest-contentunderstanding-2025-11-01) says binary but shows base64. The recorded call sent as many bytes as the PDF has |
| What does the 202 answer hold? | The status `Running` and an empty result | The reference shows `NotStarted` without a result. The recorded answer has `Running`. The simulated result also has `stringEncoding` while it is running. The recorded one has it only when the analysis has succeeded |
| Does a running result say how long to wait? | No `Retry-After` | The recorded answer has none. [The quickstart](https://learn.microsoft.com/azure/ai-services/content-understanding/quickstart/use-rest-api) says to ask every 1 to 2 seconds |
| How is a missing value written? | The type and the confidence | `VendorTaxId` in the recorded answer |
| Can a value have `spans` but no `source`? | No, both or neither | So in the recorded answer |
| Which of the two documented forms does a place have? | Four corners | [The page on elements](https://learn.microsoft.com/azure/ai-services/content-understanding/document/elements) lists a second form, `D(page,left,top,width,height)`. A note on that page says that the service currently returns only four points for a polygon. The recorded answer has corners |
| What does a failed analysis hold? | `error` and no `result` | [The reference](https://learn.microsoft.com/rest/api/contentunderstanding/content-analyzers/get-result?view=rest-contentunderstanding-2025-11-01) names `error` for `Failed` and shows no example. The code and message are those in [a question about this service](https://learn.microsoft.com/answers/a/2059860) |
| What does a refused key get? | `401` with the message about the key | [The .NET library's page](https://learn.microsoft.com/dotnet/api/overview/azure/ai.contentunderstanding-readme) quotes the message. The form is from [a sibling service](https://learn.microsoft.com/java/api/overview/azure/ai-vision-imageanalysis-readme) |
| What do too many calls get? | 429, code `429`, `Retry-After` in seconds | [The page on limits](https://learn.microsoft.com/azure/ai-services/content-understanding/service-limits) gives the limits but no answer. The code is the one [another service in Foundry](https://learn.microsoft.com/answers/a/2027120) gives, and the header is from [the page on model limits](https://learn.microsoft.com/azure/foundry/foundry-models/quotas-limits) |
| What does a missing or wrong version get? | The two codes above | [Microsoft's guidelines for its APIs](https://github.com/microsoft/api-guidelines/blob/vNext/azure/Guidelines.md), which the reference links to |
| When is a file that is empty or no PDF refused? | At once, with 400 | The library's recordings have these two answers, from the later version `2026-06-01-preview` and the call that waits for the result. Version `2025-11-01` may accept the file and fail afterwards |
| What does an unknown reader get? | `NotFound`, `ModelNotFound` | The library's recordings, for a call that reads the definition of an unknown reader |
| What does an unknown result get? | `NotFound`, `OperationNotFound` | [The error guide of Document Intelligence](https://learn.microsoft.com/azure/ai-services/document-intelligence/how-to-guides/resolve-errors), a sibling service |
