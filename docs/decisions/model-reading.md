# How well the open model reads invoices and calls tools

The question is whether `Qwen3-4B-Instruct-2507` in 4-bit, reached through the gateway of [local-llm-platform](https://github.com/Felix-Klavetoft/local-llm-platform) v0.1.0, can read an invoice into a fixed format, say where each value stands, and call the three tools that only read.

**Partly.** Every answer followed the fixed format, and every value was in the right row. Four limits that were set before the run were missed: the supplier, the tax, the tool calls, and wrong values whose text is in the named row. The reading can be built on this model if the core takes the amount from the row itself and matches the supplier with the register.

## What the gateway refuses

The gateway answers 400 to a request with `tools` or `response_format`, and to a message with the role `tool`. So nothing but the text of the prompt can ask for a format or a tool:

- **The format** is described in the system message, with one JSON object as the pattern. All 20 answers followed it, without a code fence or other text around the JSON.
- **The tools** are listed in the system message, in the wording of Qwen's own template. The model answers with `<tool_call>` and JSON. It picked the right tool, or none when none fits, in 22 of 24 answers.

Nothing forces the model to follow either one, so the core has to check every answer against the format and be ready for one that fails.

## What is measured, decided before the model ran

[invoices.py](../../trials/reading/invoices.py) makes ten one-page PDF invoices in three layouts from a fixed seed, with the correct answers. [pdfplumber](https://github.com/jsvine/pdfplumber) reads the letters and their positions, and the model gets the page as numbered rows. It copies each value as it is printed and names the row. The model answers each of the ten invoices and the twelve questions twice, at temperature 0.

| Measure | Good enough to build the reading on as planned |
| --- | --- |
| Answers that follow the fixed format, with nothing before or after the JSON | At least 19 of 20 |
| Each header field right: supplier, invoice number, order number, date, currency, tax and total | At least 18 of 20 for each field |
| Line items with every cell right | At least 95% |
| Values whose text stands in the row that the model named, and that row is the right one | The same limits as for the values |
| Wrong values whose text does stand in the named row | None. Each one is a mistake that a search for the text alone lets through |
| Tool calls with the right tool and exactly the right arguments, or no call when none fits | At least 22 of 24 |

Ten invoices is a small sample. Ten right out of ten still allows a real share of mistakes of about one in four, and a second answer to the same invoice adds little.

## Result

| Measure | Limit | Result | Met |
| --- | --- | --- | --- |
| Answers that follow the format | 19 of 20 | 20 of 20 | Yes |
| Invoice number, order number, date, currency and total | 18 of 20 each | 20 of 20 each | Yes |
| Supplier | 18 of 20 | 14 of 20 | **No** |
| Tax | 18 of 20 | 0 of 20 | **No** |
| Line items with every cell right | 95% | 72 of 72 | Yes |
| Text in the named row, and the right row | As for the values | All, for every field | Yes |
| Wrong values whose text is in the named row | None | 26 | **No** |
| Right tool and exactly the right arguments | 22 of 24 | 20 of 24 | **No** |

No answer had every value right, because the tax was wrong in all of them. The model gave the same answers in both rounds, so the result says as much as ten invoices and twelve questions asked once.

What went wrong:

- **Tax:** the model copied the whole row, such as `VAT 25% | 156.34`, and not the amount alone.
- **Supplier:** in the three invoices with the supplier in the footer, it copied the address too: `Alder Office Supplies, 3 Dock Lane`.
- **A made-up answer:** to "Is there anything I need to look at right now?" the model wrote "There are currently some invoices waiting for your decision" without calling a tool.
- **Empty arguments:** for the invoices issued in March 2026 it sent `supplier` and `status` as empty texts beside the right dates.

One invoice took 3.0 to 6.4 seconds to read, and one question 0.4 to 1.2 seconds.

## Decided after the run

These rules were chosen after the mistakes were seen, and counted on the same answers. They show that the answers hold enough to get the value, not how the rules do on new invoices.

| Rule | Result |
| --- | --- |
| Code takes the last amount in each tax row that the model named | Tax right in 20 of 20 |
| The supplier is the one of the ten known names that stands in the model's text | Supplier right in 20 of 20 |
| An empty argument counts as left out | Tool calls right in 22 of 24 |

## What this means for the core

- **Reading:** use the model to find the row, and let code take the amount from it. That the text stands in the named row is no proof that the value is right: all 26 wrong values passed that check.
- **Matching:** find the supplier by its name in the register, not by comparing whole texts.
- **Status agent:** treat an empty argument as left out. An answer about invoices without a tool call must not reach the user, and the question set needs vague questions like the one that failed.
- **Long invoices:** the gateway allows 1,024 answer tokens. An invoice with five items used up to 564, so one with many more may be cut off. That was not tried.

## What was not tried

- A prompt changed after the run. The tax might come out right with a clearer instruction.
- Real invoices, more than one page, other layouts, hidden text or an instruction to the model inside an invoice.
- What the model writes after it has got a tool's result.

## How it was run

On 2026-12-27, on an Apple M5 Pro with 24 GB, with the model revision that local-llm-platform v0.1.0 pins. It ran without a Kubernetes cluster: the gateway as a process, PostgreSQL in a container, and the model started with `model_side --alone`, as that project's reference describes. The gateway's own checks, limits and keys were in use. The cluster's network was not.

To run it again, with a clone of local-llm-platform at `v0.1.0`:

```
trials/reading/run.sh <the clone> real <a folder for the results>
```

With `stand-in` instead of `real` it uses a small program with planted mistakes in place of the model, which tests the scoring without a GPU. To count the saved answers again:

```
uv run python -m trials.reading.score trials/reading/results/2026-12-27
uv run python -m trials.reading.after_the_run trials/reading/results/2026-12-27
```

The saved run has [the scores](../../trials/reading/results/2026-12-27/score.txt), [the counts decided afterwards](../../trials/reading/results/2026-12-27/after_the_run.txt), [every answer](../../trials/reading/results/2026-12-27/answers.jsonl) and [the rows that the model got](../../trials/reading/results/2026-12-27/rows.json).
