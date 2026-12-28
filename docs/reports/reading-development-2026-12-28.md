# Reading report

| What | Value |
| --- | --- |
| Reader | local, which asks the gateway for Qwen3-4B-Instruct-2507-4bit |
| Command | `python -m invoice_approval.sample_invoices.reading_report <samples> <report> --reader local` |
| Commit | 4b700ad65e40fecff0f9f162404e41f5717530db, in the private repository where this was built |
| Versions | Python 3.15.2, httpx2 2.18.2, pydantic 2.14.4, pypdfium2 5.16.1 |
| Computer | Apple M5 Pro, 24 GB of memory, Darwin 27.2.0 arm64 |
| Started | 2026-12-28 04:44 UTC |
| Ended | 2026-12-28 04:59 UTC |
| Invoices | 100, with the checksum fd9e235e70513461 |

## Invoices

| Layout | Invoices | Every value right | Something missing, nothing wrong | Something wrong | Not read |
| --- | --- | --- | --- | --- | --- |
| classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |
| modern | 33 | 28 (84.8%) | 5 (15.2%) | 0 (0.0%) | 0 (0.0%) |
| typewriter | 33 | 32 (97.0%) | 1 (3.0%) | 0 (0.0%) | 0 (0.0%) |
| every layout | 100 | 94 (94.0%) | 6 (6.0%) | 0 (0.0%) | 0 (0.0%) |

## Wrong values

None.

## Confidence

The levels are the ones in `docs/matching.md`. `turned down` is what the model proposed for a value that the reader gives as missing.

No mistake in a few values does not mean that there are none. The last column has the largest real share of mistakes that would still show none in one run of twenty. It takes the values as independent of each other. Values in the same invoice are not, so for a level with many values from each invoice the real share can be larger.

| Level | Layout | Values | Right | Wrong | Real share of mistakes |
| --- | --- | --- | --- | --- | --- |
| high | classic | 1023 | 1023 (100.0%) | 0 (0.0%) | up to 0.3% |
| high | modern | 663 | 663 (100.0%) | 0 (0.0%) | up to 0.5% |
| high | typewriter | 828 | 828 (100.0%) | 0 (0.0%) | up to 0.4% |
| high | every layout | 2514 | 2514 (100.0%) | 0 (0.0%) | up to 0.1% |
| medium | classic | 443 | 443 (100.0%) | 0 (0.0%) | up to 0.7% |
| medium | modern | 319 | 319 (100.0%) | 0 (0.0%) | up to 0.9% |
| medium | typewriter | 374 | 374 (100.0%) | 0 (0.0%) | up to 0.8% |
| medium | every layout | 1136 | 1136 (100.0%) | 0 (0.0%) | up to 0.3% |
| low | classic | 0 |  |  |  |
| low | modern | 0 |  |  |  |
| low | typewriter | 0 |  |  |  |
| low | every layout | 0 |  |  |  |
| turned down | classic | 0 |  |  |  |
| turned down | modern | 5 | 0 (0.0%) | 5 (100.0%) |  |
| turned down | typewriter | 1 | 0 (0.0%) | 1 (100.0%) |  |
| turned down | every layout | 6 | 0 (0.0%) | 6 (100.0%) |  |

### The levels of each field

| Field | Level | Values | Right | Wrong | Real share of mistakes |
| --- | --- | --- | --- | --- | --- |
| supplier | high | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| invoice number | medium | 99 | 99 (100.0%) | 0 (0.0%) | up to 3.0% |
| invoice number | turned down | 1 | 0 (0.0%) | 1 (100.0%) |  |
| order number | medium | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| date | medium | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| currency | medium | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| tax | high | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| total | high | 100 | 100 (100.0%) | 0 (0.0%) | up to 3.0% |
| line description | medium | 735 | 735 (100.0%) | 0 (0.0%) | up to 0.4% |
| line description | turned down | 4 | 0 (0.0%) | 4 (100.0%) |  |
| line quantity | high | 738 | 738 (100.0%) | 0 (0.0%) | up to 0.4% |
| line quantity | medium | 1 | 1 (100.0%) | 0 (0.0%) | up to 95.0% |
| line unit price | high | 738 | 738 (100.0%) | 0 (0.0%) | up to 0.4% |
| line unit price | turned down | 1 | 0 (0.0%) | 1 (100.0%) |  |
| line amount | high | 738 | 738 (100.0%) | 0 (0.0%) | up to 0.4% |
| line amount | medium | 1 | 1 (100.0%) | 0 (0.0%) | up to 95.0% |

### What was turned down

| File | Field | Proposed | Right |
| --- | --- | --- | --- |
| 0005.pdf | invoice number | ZA26-3000 | ZA26-3005 |
| 0024.pdf | line description | Copy paper, A4, 00 g | Copy paper, A4, 100 g |
| 0041.pdf | line unit price | 87.66 | 87.16 |
| 0044.pdf | line description | Work gloves, size 0, insulated | Work gloves, size 10, insulated |
| 0059.pdf | line description | Steel shelf, 00 cm | Steel shelf, 80 cm |
| 0083.pdf | line description | Cleaning wipes, pack of 00 | Cleaning wipes, pack of 100 |

## Without a person

Each invoice is checked and matched alone with its own order, by the rules in `docs/matching.md`. Nothing has been billed on the order before, and the supplier's account has not changed.

| Layout | Invoices | Would go through | Of them with something wrong | Real share of mistakes |
| --- | --- | --- | --- | --- |
| classic | 34 | 17 (50.0%) | 0 | up to 16.2% |
| modern | 33 | 21 (63.6%) | 0 | up to 13.3% |
| typewriter | 33 | 17 (51.5%) | 0 | up to 16.2% |
| every layout | 100 | 55 (55.0%) | 0 | up to 5.3% |

### Why the others go to a person

| Reason | Invoices | Only this reason |
| --- | --- | --- |
| `total_too_large` | 42 | 39 |
| `line_value_missing` | 5 | 3 |
| `invoice_number_missing` | 1 | 0 |

## Values

| Field | Layout | Values | Right | Missing | Wrong | Not read | Why missing |
| --- | --- | --- | --- | --- | --- | --- | --- |
| supplier | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| supplier | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| supplier | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| supplier | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| invoice number | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| invoice number | modern | 33 | 32 (97.0%) | 1 (3.0%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| invoice number | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| invoice number | every layout | 100 | 99 (99.0%) | 1 (1.0%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| order number | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| order number | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| order number | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| order number | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| date | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| date | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| date | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| date | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| currency | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| currency | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| currency | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| currency | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| tax | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| tax | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| tax | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| tax | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| total | classic | 34 | 34 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| total | modern | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| total | typewriter | 33 | 33 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| total | every layout | 100 | 100 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line description | classic | 307 | 307 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line description | modern | 189 | 186 (98.4%) | 3 (1.6%) | 0 (0.0%) | 0 (0.0%) | no_source 3 |
| line description | typewriter | 243 | 242 (99.6%) | 1 (0.4%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| line description | every layout | 739 | 735 (99.5%) | 4 (0.5%) | 0 (0.0%) | 0 (0.0%) | no_source 4 |
| line quantity | classic | 307 | 307 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line quantity | modern | 189 | 189 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line quantity | typewriter | 243 | 243 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line quantity | every layout | 739 | 739 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line unit price | classic | 307 | 307 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line unit price | modern | 189 | 188 (99.5%) | 1 (0.5%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| line unit price | typewriter | 243 | 243 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line unit price | every layout | 739 | 738 (99.9%) | 1 (0.1%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| line amount | classic | 307 | 307 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line amount | modern | 189 | 189 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line amount | typewriter | 243 | 243 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line amount | every layout | 739 | 739 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |

## Invoices that were not read

None.

## Time

The median is 5.5 seconds. The longest is 17.6 seconds.

| File | Layout | Line items | Seconds | Result |
| --- | --- | --- | --- | --- |
| 0001.pdf | classic | 7 | 6.9 | every value right |
| 0002.pdf | modern | 2 | 3.6 | every value right |
| 0003.pdf | typewriter | 2 | 3.7 | every value right |
| 0004.pdf | classic | 9 | 7.8 | every value right |
| 0005.pdf | modern | 18 | 11.8 | 1 missing |
| 0006.pdf | typewriter | 9 | 7.8 | every value right |
| 0007.pdf | classic | 4 | 4.8 | every value right |
| 0008.pdf | modern | 5 | 5.3 | every value right |
| 0009.pdf | typewriter | 9 | 7.9 | every value right |
| 0010.pdf | classic | 2 | 3.6 | every value right |
| 0011.pdf | modern | 3 | 4.2 | every value right |
| 0012.pdf | typewriter | 3 | 4.3 | every value right |
| 0013.pdf | classic | 9 | 7.8 | every value right |
| 0014.pdf | modern | 7 | 6.7 | every value right |
| 0015.pdf | typewriter | 3 | 4.4 | every value right |
| 0016.pdf | classic | 8 | 7.1 | every value right |
| 0017.pdf | modern | 1 | 3.1 | every value right |
| 0018.pdf | typewriter | 3 | 4.3 | every value right |
| 0019.pdf | classic | 3 | 4.2 | every value right |
| 0020.pdf | modern | 3 | 4.2 | every value right |
| 0021.pdf | typewriter | 7 | 6.6 | every value right |
| 0022.pdf | classic | 5 | 5.4 | every value right |
| 0023.pdf | modern | 1 | 3.1 | every value right |
| 0024.pdf | typewriter | 4 | 4.9 | 1 missing |
| 0025.pdf | classic | 1 | 2.9 | every value right |
| 0026.pdf | modern | 1 | 3.0 | every value right |
| 0027.pdf | typewriter | 17 | 11.2 | every value right |
| 0028.pdf | classic | 18 | 10.9 | every value right |
| 0029.pdf | modern | 7 | 6.6 | every value right |
| 0030.pdf | typewriter | 19 | 12.0 | every value right |
| 0031.pdf | classic | 30 | 17.6 | every value right |
| 0032.pdf | modern | 27 | 16.4 | every value right |
| 0033.pdf | typewriter | 3 | 4.2 | every value right |
| 0034.pdf | classic | 1 | 2.9 | every value right |
| 0035.pdf | modern | 6 | 5.9 | every value right |
| 0036.pdf | typewriter | 8 | 7.6 | every value right |
| 0037.pdf | classic | 26 | 16.2 | every value right |
| 0038.pdf | modern | 4 | 4.9 | every value right |
| 0039.pdf | typewriter | 4 | 5.2 | every value right |
| 0040.pdf | classic | 2 | 3.6 | every value right |
| 0041.pdf | modern | 7 | 6.7 | 1 missing |
| 0042.pdf | typewriter | 8 | 7.7 | every value right |
| 0043.pdf | classic | 9 | 7.7 | every value right |
| 0044.pdf | modern | 3 | 4.2 | 1 missing |
| 0045.pdf | typewriter | 8 | 7.3 | every value right |
| 0046.pdf | classic | 3 | 4.1 | every value right |
| 0047.pdf | modern | 3 | 4.3 | every value right |
| 0048.pdf | typewriter | 8 | 7.5 | every value right |
| 0049.pdf | classic | 3 | 4.3 | every value right |
| 0050.pdf | modern | 6 | 6.3 | every value right |
| 0051.pdf | typewriter | 7 | 6.8 | every value right |
| 0052.pdf | classic | 5 | 5.6 | every value right |
| 0053.pdf | modern | 1 | 3.1 | every value right |
| 0054.pdf | typewriter | 1 | 3.2 | every value right |
| 0055.pdf | classic | 22 | 14.0 | every value right |
| 0056.pdf | modern | 1 | 3.0 | every value right |
| 0057.pdf | typewriter | 4 | 5.0 | every value right |
| 0058.pdf | classic | 1 | 3.0 | every value right |
| 0059.pdf | modern | 5 | 5.3 | 1 missing |
| 0060.pdf | typewriter | 9 | 8.5 | every value right |
| 0061.pdf | classic | 9 | 8.0 | every value right |
| 0062.pdf | modern | 1 | 3.0 | every value right |
| 0063.pdf | typewriter | 6 | 6.2 | every value right |
| 0064.pdf | classic | 23 | 13.7 | every value right |
| 0065.pdf | modern | 8 | 7.5 | every value right |
| 0066.pdf | typewriter | 3 | 4.2 | every value right |
| 0067.pdf | classic | 3 | 4.2 | every value right |
| 0068.pdf | modern | 5 | 5.4 | every value right |
| 0069.pdf | typewriter | 21 | 13.5 | every value right |
| 0070.pdf | classic | 28 | 16.5 | every value right |
| 0071.pdf | modern | 5 | 5.4 | every value right |
| 0072.pdf | typewriter | 3 | 4.2 | every value right |
| 0073.pdf | classic | 3 | 4.2 | every value right |
| 0074.pdf | modern | 5 | 5.4 | every value right |
| 0075.pdf | typewriter | 27 | 16.1 | every value right |
| 0076.pdf | classic | 8 | 7.2 | every value right |
| 0077.pdf | modern | 5 | 5.5 | every value right |
| 0078.pdf | typewriter | 5 | 5.5 | every value right |
| 0079.pdf | classic | 28 | 15.9 | every value right |
| 0080.pdf | modern | 5 | 5.4 | every value right |
| 0081.pdf | typewriter | 5 | 5.6 | every value right |
| 0082.pdf | classic | 1 | 3.0 | every value right |
| 0083.pdf | modern | 26 | 16.0 | 1 missing |
| 0084.pdf | typewriter | 6 | 6.2 | every value right |
| 0085.pdf | classic | 3 | 4.2 | every value right |
| 0086.pdf | modern | 8 | 7.1 | every value right |
| 0087.pdf | typewriter | 6 | 6.1 | every value right |
| 0088.pdf | classic | 8 | 7.0 | every value right |
| 0089.pdf | modern | 5 | 5.5 | every value right |
| 0090.pdf | typewriter | 9 | 8.5 | every value right |
| 0091.pdf | classic | 9 | 8.0 | every value right |
| 0092.pdf | modern | 1 | 3.1 | every value right |
| 0093.pdf | typewriter | 1 | 3.0 | every value right |
| 0094.pdf | classic | 2 | 3.6 | every value right |
| 0095.pdf | modern | 3 | 4.3 | every value right |
| 0096.pdf | typewriter | 9 | 8.1 | every value right |
| 0097.pdf | classic | 7 | 6.7 | every value right |
| 0098.pdf | modern | 1 | 3.0 | every value right |
| 0099.pdf | typewriter | 6 | 6.0 | every value right |
| 0100.pdf | classic | 7 | 6.6 | every value right |
