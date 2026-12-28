# Reading report

**These are the held-back invoices.** Their layouts are not used to develop the reading or to set a limit.

| What | Value |
| --- | --- |
| Reader | local, which asks the gateway for Qwen3-4B-Instruct-2507-4bit |
| Command | `python -m invoice_approval.sample_invoices.reading_report <samples> <report> --reader local --held-back` |
| Commit | dc4b7564fcb24104f6971bfb9bcf49730eff95ac, in the private repository where this was built |
| Versions | Python 3.15.2, httpx2 2.18.2, pydantic 2.14.4, pypdfium2 5.16.1 |
| Computer | Apple M5 Pro, 24 GB of memory, Darwin 27.2.0 arm64 |
| Started | 2026-12-28 06:56 UTC |
| Ended | 2026-12-28 07:12 UTC |
| Invoices | 100, with the checksum 3ba304aa9535b752 |

## Invoices

| Layout | Invoices | Every value right | Something missing, nothing wrong | Something wrong | Not read |
| --- | --- | --- | --- | --- | --- |
| form | 50 | 0 (0.0%) | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) |
| margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) |
| every layout | 100 | 0 (0.0%) | 86 (86.0%) | 0 (0.0%) | 14 (14.0%) |

## Wrong values

None.

## Confidence

The levels are the ones in `docs/matching.md`. `turned down` is what the model proposed for a value that the reader gives as missing.

No mistake in a few values does not mean that there are none. The last column has the largest real share of mistakes that would still show none in one run of twenty. It takes the values as independent of each other. Values in the same invoice are not, so for a level with many values from each invoice the real share can be larger.

| Level | Layout | Values | Right | Wrong | Real share of mistakes |
| --- | --- | --- | --- | --- | --- |
| high | form | 346 | 346 (100.0%) | 0 (0.0%) | up to 0.9% |
| high | margin | 0 |  |  |  |
| high | every layout | 346 | 346 (100.0%) | 0 (0.0%) | up to 0.9% |
| medium | form | 991 | 991 (100.0%) | 0 (0.0%) | up to 0.3% |
| medium | margin | 0 |  |  |  |
| medium | every layout | 991 | 991 (100.0%) | 0 (0.0%) | up to 0.3% |
| low | form | 0 |  |  |  |
| low | margin | 0 |  |  |  |
| low | every layout | 0 |  |  |  |
| turned down | form | 293 | 247 (84.3%) | 46 (15.7%) |  |
| turned down | margin | 924 | 627 (67.9%) | 297 (32.1%) |  |
| turned down | every layout | 1217 | 874 (71.8%) | 343 (28.2%) |  |

### The levels of each field

| Field | Level | Values | Right | Wrong | Real share of mistakes |
| --- | --- | --- | --- | --- | --- |
| supplier | high | 50 | 50 (100.0%) | 0 (0.0%) | up to 5.8% |
| supplier | turned down | 36 | 36 (100.0%) | 0 (0.0%) | up to 8.0% |
| invoice number | turned down | 86 | 86 (100.0%) | 0 (0.0%) | up to 3.4% |
| order number | turned down | 86 | 86 (100.0%) | 0 (0.0%) | up to 3.4% |
| date | turned down | 86 | 86 (100.0%) | 0 (0.0%) | up to 3.4% |
| currency | turned down | 86 | 86 (100.0%) | 0 (0.0%) | up to 3.4% |
| tax | high | 4 | 4 (100.0%) | 0 (0.0%) | up to 52.7% |
| tax | turned down | 82 | 5 (6.1%) | 77 (93.9%) |  |
| total | high | 4 | 4 (100.0%) | 0 (0.0%) | up to 52.7% |
| total | turned down | 82 | 63 (76.8%) | 19 (23.2%) |  |
| line description | medium | 319 | 319 (100.0%) | 0 (0.0%) | up to 0.9% |
| line description | turned down | 169 | 160 (94.7%) | 9 (5.3%) |  |
| line quantity | high | 96 | 96 (100.0%) | 0 (0.0%) | up to 3.1% |
| line quantity | medium | 224 | 224 (100.0%) | 0 (0.0%) | up to 1.3% |
| line quantity | turned down | 168 | 42 (25.0%) | 126 (75.0%) |  |
| line unit price | high | 96 | 96 (100.0%) | 0 (0.0%) | up to 3.1% |
| line unit price | medium | 224 | 224 (100.0%) | 0 (0.0%) | up to 1.3% |
| line unit price | turned down | 168 | 64 (38.1%) | 104 (61.9%) |  |
| line amount | high | 96 | 96 (100.0%) | 0 (0.0%) | up to 3.1% |
| line amount | medium | 224 | 224 (100.0%) | 0 (0.0%) | up to 1.3% |
| line amount | turned down | 168 | 160 (95.2%) | 8 (4.8%) |  |

### What was turned down

| File | Field | Proposed | Right |
| --- | --- | --- | --- |
| 0001.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0001.pdf | invoice number | RO26-3001 | RO26-3001 |
| 0001.pdf | order number | PO-45001 | PO-45001 |
| 0001.pdf | date | Fri 30 Jan 2026 | 2026-01-30 |
| 0001.pdf | currency | EUR | EUR |
| 0001.pdf | tax | 10% tax \| 5 \| Packing tape, printed \| ADH-103 \| 3.94 \| 19.70 | 658.05 |
| 0001.pdf | total | 6,580.51 | 7238.56 |
| 0001.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0001.pdf | line quantity | 2.72 | 1 |
| 0001.pdf | line unit price | 2.72 | 2.72 |
| 0001.pdf | line amount | 2.72 | 2.72 |
| 0001.pdf | line description | Packing tape, printed | Packing tape, printed |
| 0001.pdf | line quantity | 3.94 | 5 |
| 0001.pdf | line unit price | 19.70 | 3.94 |
| 0001.pdf | line amount | 19.70 | 19.70 |
| 0001.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0001.pdf | line quantity | 4.39 | 15 |
| 0001.pdf | line unit price | 65.85 | 4.39 |
| 0001.pdf | line amount | 65.85 | 65.85 |
| 0001.pdf | line description | Cleaning wipes, pack of 100 | Cleaning wipes, pack of 100 |
| 0001.pdf | line quantity | 4.52 | 19 |
| 0001.pdf | line unit price | 85.88 | 4.52 |
| 0001.pdf | line amount | 85.88 | 85.88 |
| 0001.pdf | line description | Steel shelf, 100 cm | Steel shelf, 100 cm |
| 0001.pdf | line quantity | 57.67 | 35 |
| 0001.pdf | line unit price | 2,018.45 | 57.67 |
| 0001.pdf | line amount | 2,018.45 | 2018.45 |
| 0001.pdf | line description | Toner cartridge, magenta, high yield | Toner cartridge, magenta, high yield |
| 0001.pdf | line quantity | 87.16 | 21 |
| 0001.pdf | line unit price | 1,830.36 | 87.16 |
| 0001.pdf | line amount | 1,830.36 | 1830.36 |
| 0001.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0001.pdf | line quantity | 2.55 | 40 |
| 0001.pdf | line unit price | 102.00 | 2.55 |
| 0001.pdf | line amount | 102.00 | 102.00 |
| 0001.pdf | line description | Office chair, fabric, grey | Office chair, fabric, grey |
| 0001.pdf | line quantity | 217.35 | 11 |
| 0001.pdf | line unit price | 2,390.85 | 217.35 |
| 0001.pdf | line amount | 2,390.85 | 2390.85 |
| 0001.pdf | line description | Desk lamp, with clamp | Desk lamp, with clamp |
| 0001.pdf | line quantity | 32.35 | 2 |
| 0001.pdf | line unit price | 64.70 | 32.35 |
| 0001.pdf | line amount | 64.70 | 64.70 |
| 0002.pdf | invoice number | DR26-3002 | DR26-3002 |
| 0002.pdf | order number | PO-45002 | PO-45002 |
| 0002.pdf | date | June 30, 2026 | 2026-06-30 |
| 0002.pdf | currency | EUR | EUR |
| 0002.pdf | tax | VAT 10% | 625.81 |
| 0002.pdf | total | 6883.89 | 6883.89 |
| 0003.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0003.pdf | invoice number | UL26-3003 | UL26-3003 |
| 0003.pdf | order number | PO-45003 | PO-45003 |
| 0003.pdf | date | Mon 4 May 2026 | 2026-05-04 |
| 0003.pdf | currency | EUR | EUR |
| 0003.pdf | tax | 20% tax | 1267.81 |
| 0003.pdf | total | 7,606.84 | 7606.84 |
| 0003.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0003.pdf | line quantity | 2.80 | 46 |
| 0003.pdf | line unit price | 2.80 | 2.80 |
| 0003.pdf | line amount | 128.80 | 128.80 |
| 0003.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0003.pdf | line quantity | 61.09 | 10 |
| 0003.pdf | line unit price | 61.09 | 61.09 |
| 0003.pdf | line amount | 610.90 | 610.90 |
| 0003.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0003.pdf | line quantity | 4.48 | 17 |
| 0003.pdf | line unit price | 4.48 | 4.48 |
| 0003.pdf | line amount | 76.16 | 76.16 |
| 0003.pdf | line description | Toner cartridge, black | Toner cartridge, black |
| 0003.pdf | line quantity | 65.56 | 21 |
| 0003.pdf | line unit price | 65.56 | 65.56 |
| 0003.pdf | line amount | 1,376.76 | 1376.76 |
| 0003.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0003.pdf | line quantity | 2.97 | 12 |
| 0003.pdf | line unit price | 2.97 | 2.97 |
| 0003.pdf | line amount | 35.64 | 35.64 |
| 0003.pdf | line description | Steel shelf, 80 cm | Steel shelf, 80 cm |
| 0003.pdf | line quantity | 77.76 | 41 |
| 0003.pdf | line unit price | 77.76 | 77.76 |
| 0003.pdf | line amount | 3,188.16 | 3188.16 |
| 0003.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0003.pdf | line quantity | 6.56 | 38 |
| 0003.pdf | line unit price | 6.56 | 6.56 |
| 0003.pdf | line amount | 249.28 | 249.28 |
| 0003.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0003.pdf | line quantity | 10.01 | 53 |
| 0003.pdf | line unit price | 10.01 | 10.01 |
| 0003.pdf | line amount | 530.53 | 530.53 |
| 0003.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0003.pdf | line quantity | 4.76 | 30 |
| 0003.pdf | line unit price | 4.76 | 4.76 |
| 0003.pdf | line amount | 142.80 | 142.80 |
| 0004.pdf | invoice number | PE26-3004 | PE26-3004 |
| 0004.pdf | order number | PO-45004 | PO-45004 |
| 0004.pdf | date | August 26, 2026 | 2026-08-26 |
| 0004.pdf | currency | EUR | EUR |
| 0004.pdf | tax | VAT 20% | 746.34 |
| 0004.pdf | total | 4478.02 | 4478.02 |
| 0006.pdf | invoice number | PE26-3006 | PE26-3006 |
| 0006.pdf | order number | PO-45006 | PO-45006 |
| 0006.pdf | date | November 24, 2026 | 2026-11-24 |
| 0006.pdf | currency | EUR | EUR |
| 0006.pdf | tax | VAT 20% | 1792.44 |
| 0006.pdf | total | 10754.65 | 10754.65 |
| 0007.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0007.pdf | invoice number | RO26-3007 | RO26-3007 |
| 0007.pdf | order number | PO-45007 | PO-45007 |
| 0007.pdf | date | Sat 23 May 2026 | 2026-05-23 |
| 0007.pdf | currency | EUR | EUR |
| 0007.pdf | tax | 20% tax + 429.53 | 429.53 |
| 0007.pdf | total | 2,147.63 | 2577.16 |
| 0007.pdf | line description | Cardboard box, large, double wall | Cardboard box, large, double wall |
| 0007.pdf | line quantity | 17 | 17 |
| 0007.pdf | line unit price | 1.64 | 1.64 |
| 0007.pdf | line amount | 27.88 | 27.88 |
| 0007.pdf | line description | Toner cartridge, black | Toner cartridge, black |
| 0007.pdf | line quantity | 17 | 17 |
| 0007.pdf | line unit price | 64.07 | 64.07 |
| 0007.pdf | line amount | 1,089.19 | 1089.19 |
| 0007.pdf | line description | Steel shelf, 100 cm | Steel shelf, 100 cm |
| 0007.pdf | line quantity | 12 | 12 |
| 0007.pdf | line unit price | 74.52 | 74.52 |
| 0007.pdf | line amount | 894.24 | 894.24 |
| 0007.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0007.pdf | line quantity | 16 | 16 |
| 0007.pdf | line unit price | 8.52 | 8.52 |
| 0007.pdf | line amount | 136.32 | 136.32 |
| 0008.pdf | invoice number | DR26-3008 | DR26-3008 |
| 0008.pdf | order number | PO-45008 | PO-45008 |
| 0008.pdf | date | April 22, 2026 | 2026-04-22 |
| 0008.pdf | currency | EUR | EUR |
| 0008.pdf | tax | VAT 20% | 89.53 |
| 0008.pdf | total | 537.18 | 537.18 |
| 0009.pdf | supplier | Lindovar Workwear Ltd | Lindovar Workwear Ltd |
| 0009.pdf | invoice number | LI26-3009 | LI26-3009 |
| 0009.pdf | order number | PO-45009 | PO-45009 |
| 0009.pdf | date | Mon 6 Apr 2026 | 2026-04-06 |
| 0009.pdf | currency | EUR | EUR |
| 0009.pdf | tax | 10% tax | 310.52 |
| 0009.pdf | total | 3,415.75 | 3415.75 |
| 0009.pdf | line description | Copy paper, A4, 80 g | Copy paper, A4, 80 g |
| 0009.pdf | line quantity | 6.55 | 13 |
| 0009.pdf | line unit price | 85.15 | 6.55 |
| 0009.pdf | line amount | 85.15 | 85.15 |
| 0009.pdf | line description | Cleaning wipes, pack of 100 | Cleaning wipes, pack of 100 |
| 0009.pdf | line quantity | 3.61 | 52 |
| 0009.pdf | line unit price | 187.72 | 3.61 |
| 0009.pdf | line amount | 187.72 | 187.72 |
| 0009.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0009.pdf | line quantity | 2.58 | 40 |
| 0009.pdf | line unit price | 103.20 | 2.58 |
| 0009.pdf | line amount | 103.20 | 103.20 |
| 0009.pdf | line description | Extension cable, 3 m | Extension cable, 3 m |
| 0009.pdf | line quantity | 15.79 | 25 |
| 0009.pdf | line unit price | 394.75 | 15.79 |
| 0009.pdf | line amount | 394.75 | 394.75 |
| 0009.pdf | line description | Work gloves, size 9 | Work gloves, size 9 |
| 0009.pdf | line quantity | 6.80 | 29 |
| 0009.pdf | line unit price | 197.20 | 6.80 |
| 0009.pdf | line amount | 197.20 | 197.20 |
| 0009.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0009.pdf | line quantity | 59.61 | 22 |
| 0009.pdf | line unit price | 1,311.42 | 59.61 |
| 0009.pdf | line amount | 1,311.42 | 1311.42 |
| 0009.pdf | line description | Packing tape, printed | Packing tape, printed |
| 0009.pdf | line quantity | 4.08 | 58 |
| 0009.pdf | line unit price | 236.64 | 4.08 |
| 0009.pdf | line amount | 236.64 | 236.64 |
| 0009.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0009.pdf | line quantity | 10.35 | 55 |
| 0009.pdf | line unit price | 569.25 | 10.35 |
| 0009.pdf | line amount | 569.25 | 569.25 |
| 0009.pdf | line description | Cardboard box, small | Cardboard box, small |
| 0009.pdf | line quantity | 1.99 | 10 |
| 0009.pdf | line unit price | 19.90 | 1.99 |
| 0009.pdf | line amount | 19.90 | 19.90 |
| 0010.pdf | invoice number | DR26-3010 | DR26-3010 |
| 0010.pdf | order number | PO-45010 | PO-45010 |
| 0010.pdf | date | July 8, 2026 | 2026-07-08 |
| 0010.pdf | currency | EUR | EUR |
| 0010.pdf | tax | VAT 10% | 74.68 |
| 0010.pdf | total | 821.44 | 821.44 |
| 0011.pdf | supplier | Lindovar Workwear Ltd | Lindovar Workwear Ltd |
| 0011.pdf | invoice number | LI26-3011 | LI26-3011 |
| 0011.pdf | order number | PO-45011 | PO-45011 |
| 0011.pdf | date | Mon 22 Jun 2026 | 2026-06-22 |
| 0011.pdf | currency | EUR | EUR |
| 0011.pdf | tax | 20% tax \| 17 \| Wood screws, 5 x 60 mm \| SCR-102 \| 11.70 \| 198.90 | 70.73 |
| 0011.pdf | total | 353.67 | 424.40 |
| 0011.pdf | line description | Desk lamp, white | Desk lamp, white |
| 0011.pdf | line quantity | 43.54 | 2 |
| 0011.pdf | line unit price | 87.08 | 43.54 |
| 0011.pdf | line amount | 87.08 | 87.08 |
| 0011.pdf | line description | Wood screws, 5 x 60 mm | Wood screws, 5 x 60 mm |
| 0011.pdf | line quantity | 11.70 | 17 |
| 0011.pdf | line unit price | 198.90 | 11.70 |
| 0011.pdf | line amount | 198.90 | 198.90 |
| 0011.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0011.pdf | line quantity | 9.67 | 7 |
| 0011.pdf | line unit price | 67.69 | 9.67 |
| 0011.pdf | line amount | 67.69 | 67.69 |
| 0012.pdf | invoice number | DR26-3012 | DR26-3012 |
| 0012.pdf | order number | PO-45012 | PO-45012 |
| 0012.pdf | date | February 6, 2026 | 2026-02-06 |
| 0012.pdf | currency | EUR | EUR |
| 0012.pdf | tax | VAT 5% | 143.52 |
| 0012.pdf | total | 3013.98 | 3013.98 |
| 0014.pdf | invoice number | YR26-3014 | YR26-3014 |
| 0014.pdf | order number | PO-45014 | PO-45014 |
| 0014.pdf | date | October 28, 2026 | 2026-10-28 |
| 0014.pdf | currency | EUR | EUR |
| 0014.pdf | tax | VAT 5% | 950.77 |
| 0014.pdf | total | 19966.26 | 19966.26 |
| 0015.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0015.pdf | invoice number | RO26-3015 | RO26-3015 |
| 0015.pdf | order number | PO-45015 | PO-45015 |
| 0015.pdf | date | Wed 29 Jul 2026 | 2026-07-29 |
| 0015.pdf | currency | EUR | EUR |
| 0015.pdf | tax | 20% tax | 342.79 |
| 0015.pdf | total | 1,713.97 | 2056.76 |
| 0015.pdf | line description | Packing tape, brown, 50 mm | Packing tape, brown, 50 mm |
| 0015.pdf | line quantity | 4.04 | 4 |
| 0015.pdf | line unit price | 16.16 | 4.04 |
| 0015.pdf | line amount | 16.16 | 16.16 |
| 0015.pdf | line description | Ring binder, A4, blue | Ring binder, A4, blue |
| 0015.pdf | line quantity | 3.19 | 53 |
| 0015.pdf | line unit price | 169.07 | 3.19 |
| 0015.pdf | line amount | 169.07 | 169.07 |
| 0015.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0015.pdf | line quantity | 84.93 | 18 |
| 0015.pdf | line unit price | 1,528.74 | 84.93 |
| 0015.pdf | line amount | 1,528.74 | 1528.74 |
| 0016.pdf | invoice number | TH26-3016 | TH26-3016 |
| 0016.pdf | order number | PO-45016 | PO-45016 |
| 0016.pdf | date | October 29, 2026 | 2026-10-29 |
| 0016.pdf | currency | EUR | EUR |
| 0016.pdf | tax | VAT 20% | 591.47 |
| 0016.pdf | total | 3548.83 | 3548.83 |
| 0017.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0017.pdf | invoice number | UL26-3017 | UL26-3017 |
| 0017.pdf | order number | PO-45017 | PO-45017 |
| 0017.pdf | date | Tue 27 Jan 2026 | 2026-01-27 |
| 0017.pdf | currency | EUR | EUR |
| 0017.pdf | tax | 5% tax + 138.56 | 138.56 |
| 0017.pdf | total | 47 | 2909.68 |
| 0017.pdf | line description | Steel shelf, 80 cm | Steel shelf, 80 cm |
| 0017.pdf | line quantity | 58.96 | 47 |
| 0017.pdf | line unit price | 2,771.12 | 58.96 |
| 0017.pdf | line amount | 2,771.12 | 2771.12 |
| 0018.pdf | invoice number | TH26-3018 | TH26-3018 |
| 0018.pdf | order number | PO-45018 | PO-45018 |
| 0018.pdf | date | April 10, 2026 | 2026-04-10 |
| 0018.pdf | currency | EUR | EUR |
| 0018.pdf | tax | VAT 20% | 340.86 |
| 0018.pdf | total | 2045.18 | 2045.18 |
| 0019.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0019.pdf | invoice number | RO26-3019 | RO26-3019 |
| 0019.pdf | order number | PO-45019 | PO-45019 |
| 0019.pdf | date | Mon 18 May 2026 | 2026-05-18 |
| 0019.pdf | currency | EUR | EUR |
| 0019.pdf | tax | 10% tax \| 18 \| 84.20 | 84.20 |
| 0019.pdf | total | 842.04 | 926.24 |
| 0019.pdf | line description | Extension cable, 10 m, outdoor | Extension cable, 10 m, outdoor |
| 0019.pdf | line quantity | 12.36 | 45 |
| 0019.pdf | line unit price | 556.20 | 12.36 |
| 0019.pdf | line amount | 556.20 | 556.20 |
| 0019.pdf | line description | Cleaning wipes, for screens | Cleaning wipes, for screens |
| 0019.pdf | line quantity | 3.40 | 18 |
| 0019.pdf | line unit price | 61.20 | 3.40 |
| 0019.pdf | line amount | 61.20 | 61.20 |
| 0019.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0019.pdf | line quantity | 5.76 | 39 |
| 0019.pdf | line unit price | 224.64 | 5.76 |
| 0019.pdf | line amount | 224.64 | 224.64 |
| 0020.pdf | invoice number | TH26-3020 | TH26-3020 |
| 0020.pdf | order number | PO-45020 | PO-45020 |
| 0020.pdf | date | October 17, 2026 | 2026-10-17 |
| 0020.pdf | currency | EUR | EUR |
| 0020.pdf | tax | VAT 10% | 192.67 |
| 0020.pdf | total | 2119.41 | 2119.41 |
| 0021.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0021.pdf | invoice number | RO26-3021 | RO26-3021 |
| 0021.pdf | order number | PO-45021 | PO-45021 |
| 0021.pdf | date | Tue 13 Oct 2026 | 2026-10-13 |
| 0021.pdf | currency | EUR | EUR |
| 0021.pdf | tax | 5% tax | 271.89 |
| 0021.pdf | total | 5,437.81 | 5709.70 |
| 0021.pdf | line description | Copy paper, A4, 80 g | Copy paper, A4, 80 g |
| 0021.pdf | line quantity | 4.92 | 41 |
| 0021.pdf | line unit price | 201.72 | 4.92 |
| 0021.pdf | line amount | 201.72 | 201.72 |
| 0021.pdf | line description | Copy paper, A4, 100 g | Desk lamp, black |
| 0021.pdf | line quantity | 6.16 | 11 |
| 0021.pdf | line unit price | 24.64 | 47.14 |
| 0021.pdf | line amount | 24.64 | 518.54 |
| 0021.pdf | line description | Office chair, mesh, black | Copy paper, A4, 100 g |
| 0021.pdf | line quantity | 21 | 4 |
| 0021.pdf | line unit price | 168.21 | 6.16 |
| 0021.pdf | line amount | 3,532.41 | 24.64 |
| 0021.pdf | line description | Desk lamp, white | Office chair, mesh, black |
| 0021.pdf | line quantity | 4 | 21 |
| 0021.pdf | line unit price | 596.70 | 168.21 |
| 0021.pdf | line amount | 596.70 | 3532.41 |
| 0021.pdf | line description | Desk lamp, with clamp | Desk lamp, white |
| 0021.pdf | line quantity | 6 | 18 |
| 0021.pdf | line unit price | 230.10 | 33.15 |
| 0021.pdf | line amount | 230.10 | 596.70 |
| 0021.pdf | line description | Steel shelf, 120 cm, heavy duty | Desk lamp, with clamp |
| 0021.pdf | line quantity | 21 | 6 |
| 0021.pdf | line unit price | 333.70 | 38.35 |
| 0021.pdf | line amount | 333.70 | 230.10 |
| 0022.pdf | invoice number | DR26-3022 | DR26-3022 |
| 0022.pdf | order number | PO-45022 | PO-45022 |
| 0022.pdf | date | July 7, 2026 | 2026-07-07 |
| 0022.pdf | currency | EUR | EUR |
| 0022.pdf | tax | VAT 20% | 207.04 |
| 0022.pdf | total | 1242.22 | 1242.22 |
| 0023.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0023.pdf | invoice number | RO26-3023 | RO26-3023 |
| 0023.pdf | order number | PO-45023 | PO-45023 |
| 0023.pdf | date | Wed 19 Aug 2026 | 2026-08-19 |
| 0023.pdf | currency | EUR | EUR |
| 0023.pdf | tax | 10% tax + 19.50 | 19.50 |
| 0023.pdf | total | 214.49 | 214.49 |
| 0023.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0023.pdf | line quantity | 1 | 17 |
| 0023.pdf | line unit price | 11.47 | 11.47 |
| 0023.pdf | line amount | 194.99 | 194.99 |
| 0024.pdf | invoice number | DR26-3024 | DR26-3024 |
| 0024.pdf | order number | PO-45024 | PO-45024 |
| 0024.pdf | date | May 16, 2026 | 2026-05-16 |
| 0024.pdf | currency | EUR | EUR |
| 0024.pdf | tax | VAT 5% | 32.42 |
| 0024.pdf | total | 680.76 | 680.76 |
| 0025.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0025.pdf | invoice number | UL26-3025 | UL26-3025 |
| 0025.pdf | order number | PO-45025 | PO-45025 |
| 0025.pdf | date | Sat 31 Oct 2026 | 2026-10-31 |
| 0025.pdf | currency | EUR | EUR |
| 0025.pdf | tax | 20% tax + 27.32 | 27.32 |
| 0025.pdf | total | 163.94 | 163.94 |
| 0025.pdf | line description | Desk lamp, with clamp | Desk lamp, with clamp |
| 0025.pdf | line quantity | 45.54 | 3 |
| 0025.pdf | line unit price | LMP-103 | 45.54 |
| 0025.pdf | line amount | 136.62 | 136.62 |
| 0026.pdf | invoice number | YR26-3026 | YR26-3026 |
| 0026.pdf | order number | PO-45026 | PO-45026 |
| 0026.pdf | date | October 10, 2026 | 2026-10-10 |
| 0026.pdf | currency | EUR | EUR |
| 0026.pdf | tax | VAT 5% | 18.06 |
| 0026.pdf | total | 379.31 | 379.31 |
| 0028.pdf | invoice number | YR26-3028 | YR26-3028 |
| 0028.pdf | order number | PO-45028 | PO-45028 |
| 0028.pdf | date | July 1, 2026 | 2026-07-01 |
| 0028.pdf | currency | EUR | EUR |
| 0029.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0029.pdf | invoice number | UL26-3029 | UL26-3029 |
| 0029.pdf | order number | PO-45029 | PO-45029 |
| 0029.pdf | date | Sun 9 Aug 2026 | 2026-08-09 |
| 0029.pdf | currency | EUR | EUR |
| 0029.pdf | tax | 20% tax | 2920.86 |
| 0029.pdf | total | 14,604.29 | 17525.15 |
| 0029.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0029.pdf | line quantity | 46 | 46 |
| 0029.pdf | line unit price | 64.80 | 64.80 |
| 0029.pdf | line amount | 2,980.80 | 2980.80 |
| 0029.pdf | line description | Toner cartridge, black | Toner cartridge, black |
| 0029.pdf | line quantity | 5 | 5 |
| 0029.pdf | line unit price | 62.58 | 62.58 |
| 0029.pdf | line amount | 312.90 | 312.90 |
| 0029.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0029.pdf | line quantity | 47 | 47 |
| 0029.pdf | line unit price | 3.13 | 3.13 |
| 0029.pdf | line amount | 147.11 | 147.11 |
| 0029.pdf | line description | Office chair, mesh, black | Office chair, mesh, black |
| 0029.pdf | line quantity | 59 | 59 |
| 0029.pdf | line unit price | 162.54 | 162.54 |
| 0029.pdf | line amount | 9,589.86 | 9589.86 |
| 0029.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0029.pdf | line quantity | 6 | 6 |
| 0029.pdf | line unit price | 89.40 | 89.40 |
| 0029.pdf | line amount | 536.40 | 536.40 |
| 0029.pdf | line description | Extension cable, 3 m | Extension cable, 3 m |
| 0029.pdf | line quantity | 59 | 59 |
| 0029.pdf | line unit price | 16.68 | 16.68 |
| 0029.pdf | line amount | 984.12 | 984.12 |
| 0029.pdf | line description | Cardboard box, small | Cardboard box, small |
| 0029.pdf | line quantity | 30 | 30 |
| 0029.pdf | line unit price | 1.77 | 1.77 |
| 0029.pdf | line amount | 53.10 | 53.10 |
| 0030.pdf | invoice number | TH26-3030 | TH26-3030 |
| 0030.pdf | order number | PO-45030 | PO-45030 |
| 0030.pdf | date | October 19, 2026 | 2026-10-19 |
| 0030.pdf | currency | EUR | EUR |
| 0030.pdf | tax | 545.07 | 545.07 |
| 0030.pdf | total | 5995.78 | 5995.78 |
| 0032.pdf | invoice number | PE26-3032 | PE26-3032 |
| 0032.pdf | order number | PO-45032 | PO-45032 |
| 0032.pdf | date | March 10, 2026 | 2026-03-10 |
| 0032.pdf | currency | EUR | EUR |
| 0033.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0033.pdf | invoice number | UL26-3033 | UL26-3033 |
| 0033.pdf | order number | PO-45033 | PO-45033 |
| 0033.pdf | date | Sun 1 Nov 2026 | 2026-11-01 |
| 0033.pdf | currency | EUR | EUR |
| 0033.pdf | tax | 10% tax \| 15 \| Desk lamp, with clamp \| LMP-103 \| 35.95 \| 539.25 + 93.83 | 93.83 |
| 0033.pdf | total | 938.25 | 1032.08 |
| 0033.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0033.pdf | line quantity | 35 | 35 |
| 0033.pdf | line unit price | 6.60 | 6.60 |
| 0033.pdf | line amount | 231.00 | 231.00 |
| 0033.pdf | line description | Desk lamp, with clamp | Desk lamp, with clamp |
| 0033.pdf | line quantity | 15 | 15 |
| 0033.pdf | line unit price | 35.95 | 35.95 |
| 0033.pdf | line amount | 539.25 | 539.25 |
| 0033.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0033.pdf | line quantity | 60 | 60 |
| 0033.pdf | line unit price | 2.80 | 2.80 |
| 0033.pdf | line amount | 168.00 | 168.00 |
| 0034.pdf | invoice number | YR26-3034 | YR26-3034 |
| 0034.pdf | order number | PO-45034 | PO-45034 |
| 0034.pdf | date | March 9, 2026 | 2026-03-09 |
| 0034.pdf | currency | EUR | EUR |
| 0034.pdf | tax | VAT 10% | 0.61 |
| 0034.pdf | total | 6.71 | 6.71 |
| 0035.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0035.pdf | invoice number | RO26-3035 | RO26-3035 |
| 0035.pdf | order number | PO-45035 | PO-45035 |
| 0035.pdf | date | Thu 3 Sep 2026 | 2026-09-03 |
| 0035.pdf | currency | EUR | EUR |
| 0035.pdf | tax | 20% tax | 77.68 |
| 0035.pdf | total | 466.09 | 466.09 |
| 0035.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0035.pdf | line quantity | 6.64 | 20 |
| 0035.pdf | line unit price | 132.80 | 6.64 |
| 0035.pdf | line amount | 132.80 | 132.80 |
| 0035.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0035.pdf | line quantity | 57.02 | 1 |
| 0035.pdf | line unit price | 57.02 | 57.02 |
| 0035.pdf | line amount | 57.02 | 57.02 |
| 0035.pdf | line description | Work gloves, size 9 | Work gloves, size 9 |
| 0035.pdf | line quantity | 9.10 | 3 |
| 0035.pdf | line unit price | 27.30 | 9.10 |
| 0035.pdf | line amount | 27.30 | 27.30 |
| 0035.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0035.pdf | line quantity | 5.48 | 22 |
| 0035.pdf | line unit price | 120.56 | 5.48 |
| 0035.pdf | line amount | 120.56 | 120.56 |
| 0035.pdf | line description | Cleaning wipes, pack of 100 | Cleaning wipes, pack of 100 |
| 0035.pdf | line quantity | 4.64 | 6 |
| 0035.pdf | line unit price | 27.84 | 4.64 |
| 0035.pdf | line amount | 27.84 | 27.84 |
| 0035.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0035.pdf | line quantity | 3.27 | 7 |
| 0035.pdf | line unit price | 22.89 | 3.27 |
| 0035.pdf | line amount | 22.89 | 22.89 |
| 0036.pdf | invoice number | TH26-3036 | TH26-3036 |
| 0036.pdf | order number | PO-45036 | PO-45036 |
| 0036.pdf | date | July 16, 2026 | 2026-07-16 |
| 0036.pdf | currency | EUR | EUR |
| 0036.pdf | tax | VAT 5% | 124.53 |
| 0036.pdf | total | 2615.16 | 2615.16 |
| 0038.pdf | invoice number | TH26-3038 | TH26-3038 |
| 0038.pdf | order number | PO-45038 | PO-45038 |
| 0038.pdf | date | June 20, 2026 | 2026-06-20 |
| 0038.pdf | currency | EUR | EUR |
| 0038.pdf | tax | VAT 5% | 70.95 |
| 0038.pdf | total | 1489.95 | 1489.95 |
| 0039.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0039.pdf | invoice number | UL26-3039 | UL26-3039 |
| 0039.pdf | order number | PO-45039 | PO-45039 |
| 0039.pdf | date | Mon 27 Apr 2026 | 2026-04-27 |
| 0039.pdf | currency | EUR | EUR |
| 0039.pdf | tax | 10% tax | 205.85 |
| 0039.pdf | total | 2,264.36 | 2264.36 |
| 0039.pdf | line description | Cardboard box, large, double wall | Cardboard box, large, double wall |
| 0039.pdf | line quantity | 2.03 | 4 |
| 0039.pdf | line unit price | 8.12 | 2.03 |
| 0039.pdf | line amount | 8.12 | 8.12 |
| 0039.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0039.pdf | line quantity | 60.26 | 2 |
| 0039.pdf | line unit price | 120.52 | 60.26 |
| 0039.pdf | line amount | 120.52 | 120.52 |
| 0039.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0039.pdf | line quantity | 12 | 12 |
| 0039.pdf | line unit price | 79.71 | 79.71 |
| 0039.pdf | line amount | 956.52 | 956.52 |
| 0039.pdf | line description | Office chair, fabric, grey | Office chair, fabric, grey |
| 0039.pdf | line quantity | 5 | 5 |
| 0039.pdf | line unit price | 194.67 | 194.67 |
| 0039.pdf | line amount | 973.35 | 973.35 |
| 0040.pdf | invoice number | TH26-3040 | TH26-3040 |
| 0040.pdf | order number | PO-45040 | PO-45040 |
| 0040.pdf | date | August 8, 2026 | 2026-08-08 |
| 0040.pdf | currency | EUR | EUR |
| 0040.pdf | tax | VAT 10% | 13.21 |
| 0040.pdf | total | 145.30 | 145.30 |
| 0041.pdf | supplier | Wexmarsh Packaging Ltd | Wexmarsh Packaging Ltd |
| 0041.pdf | invoice number | WE26-3041 | WE26-3041 |
| 0041.pdf | order number | PO-45041 | PO-45041 |
| 0041.pdf | date | Mon 22 Jun 2026 | 2026-06-22 |
| 0041.pdf | currency | EUR | EUR |
| 0041.pdf | tax | 20% tax + 1,247.55 | 1247.55 |
| 0041.pdf | total | 7,485.29 | 7485.29 |
| 0041.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0041.pdf | line quantity | 5 | 7 |
| 0041.pdf | line unit price | 8.96 | 58.96 |
| 0041.pdf | line amount | 412.72 | 412.72 |
| 0041.pdf | line description | Cleaning wipes, pack of 100 | Cleaning wipes, pack of 100 |
| 0041.pdf | line quantity | 1 | 8 |
| 0041.pdf | line unit price | 4.64 | 4.64 |
| 0041.pdf | line amount | 37.12 | 37.12 |
| 0041.pdf | line description | Toner cartridge, magenta, high yield | Toner cartridge, magenta, high yield |
| 0041.pdf | line quantity | 21 | 21 |
| 0041.pdf | line unit price | 87.16 | 87.16 |
| 0041.pdf | line amount | 1,830.36 | 1830.36 |
| 0041.pdf | line description | Cardboard box, small | Cardboard box, small |
| 0041.pdf | line quantity | 36 | 36 |
| 0041.pdf | line unit price | 2.18 | 2.18 |
| 0041.pdf | line amount | 78.48 | 78.48 |
| 0041.pdf | line description | Copy paper, A3, 80 g | Office chair, high back |
| 0041.pdf | line quantity | 35 | 14 |
| 0041.pdf | line unit price | 6.10 | 162.54 |
| 0041.pdf | line amount | 213.50 | 2275.56 |
| 0041.pdf | line description | Desk lamp, white | Copy paper, A3, 80 g |
| 0041.pdf | line quantity | 40 | 35 |
| 0041.pdf | line unit price | 34.75 | 6.10 |
| 0041.pdf | line amount | 1,390.00 | 213.50 |
| 0041.pdf | line description | Office chair, high back | Desk lamp, white |
| 0041.pdf | line quantity | 14 | 40 |
| 0041.pdf | line unit price | 162.54 | 34.75 |
| 0041.pdf | line amount | 2,275.56 | 1390.00 |
| 0042.pdf | invoice number | DR26-3042 | DR26-3042 |
| 0042.pdf | order number | PO-45042 | PO-45042 |
| 0042.pdf | date | July 4, 2026 | 2026-07-04 |
| 0042.pdf | currency | EUR | EUR |
| 0042.pdf | tax | VAT 10% | 268.93 |
| 0042.pdf | total | 2958.19 | 2958.19 |
| 0044.pdf | invoice number | YR26-3044 | YR26-3044 |
| 0044.pdf | order number | PO-45044 | PO-45044 |
| 0044.pdf | date | October 31, 2026 | 2026-10-31 |
| 0044.pdf | currency | EUR | EUR |
| 0044.pdf | tax | VAT 20% | 133.93 |
| 0044.pdf | total | 803.59 | 803.59 |
| 0046.pdf | invoice number | PE26-3046 | PE26-3046 |
| 0046.pdf | order number | PO-45046 | PO-45046 |
| 0046.pdf | date | November 8, 2026 | 2026-11-08 |
| 0046.pdf | currency | EUR | EUR |
| 0046.pdf | tax | VAT 5% | 337.13 |
| 0046.pdf | total | 7079.73 | 7079.73 |
| 0047.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0047.pdf | invoice number | UL26-3047 | UL26-3047 |
| 0047.pdf | order number | PO-45047 | PO-45047 |
| 0047.pdf | date | Wed 18 Feb 2026 | 2026-02-18 |
| 0047.pdf | currency | EUR | EUR |
| 0047.pdf | tax | 20% tax | 1088.19 |
| 0047.pdf | total | 5,440.93 | 6529.12 |
| 0047.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0047.pdf | line quantity | 10.23 | 54 |
| 0047.pdf | line unit price | 552.42 | 10.23 |
| 0047.pdf | line amount | 552.42 | 552.42 |
| 0047.pdf | line description | Toner cartridge, black | Toner cartridge, black |
| 0047.pdf | line quantity | 73.01 | 59 |
| 0047.pdf | line unit price | 4,307.59 | 73.01 |
| 0047.pdf | line amount | 4,307.59 | 4307.59 |
| 0047.pdf | line description | Extension cable, 10 m, outdoor | Extension cable, 10 m, outdoor |
| 0047.pdf | line quantity | 12.36 | 47 |
| 0047.pdf | line unit price | 580.92 | 12.36 |
| 0047.pdf | line amount | 580.92 | 580.92 |
| 0048.pdf | invoice number | TH26-3048 | TH26-3048 |
| 0048.pdf | order number | PO-45048 | PO-45048 |
| 0048.pdf | date | April 28, 2026 | 2026-04-28 |
| 0048.pdf | currency | EUR | EUR |
| 0048.pdf | tax | VAT 20% | 2236.95 |
| 0048.pdf | total | 13421.68 | 13421.68 |
| 0049.pdf | supplier | Wexmarsh Packaging Ltd | Wexmarsh Packaging Ltd |
| 0049.pdf | invoice number | WE26-3049 | WE26-3049 |
| 0049.pdf | order number | PO-45049 | PO-45049 |
| 0049.pdf | date | Sun 15 Nov 2026 | 2026-11-15 |
| 0049.pdf | currency | EUR | EUR |
| 0049.pdf | tax | 10% tax \| 22 \| 1,534.42 | 1534.42 |
| 0049.pdf | total | 15,344.18 | 16878.60 |
| 0049.pdf | line description | Office chair, fabric, grey | Office chair, fabric, grey |
| 0049.pdf | line quantity | 226.80 | 50 |
| 0049.pdf | line unit price | 226.80 | 226.80 |
| 0049.pdf | line amount | 11,340.00 | 11340.00 |
| 0049.pdf | line description | Office chair, high back | Office chair, high back |
| 0049.pdf | line quantity | 181.44 | 22 |
| 0049.pdf | line unit price | 181.44 | 181.44 |
| 0049.pdf | line amount | 3,991.68 | 3991.68 |
| 0049.pdf | line description | Ring binder, A4, blue | Ring binder, A4, blue |
| 0049.pdf | line quantity | 2.50 | 5 |
| 0049.pdf | line unit price | 2.50 | 2.50 |
| 0049.pdf | line amount | 12.50 | 12.50 |
| 0050.pdf | invoice number | DR26-3050 | DR26-3050 |
| 0050.pdf | order number | PO-45050 | PO-45050 |
| 0050.pdf | date | October 16, 2026 | 2026-10-16 |
| 0050.pdf | currency | EUR | EUR |
| 0050.pdf | tax | VAT 20% | 431.15 |
| 0050.pdf | total | 2586.91 | 2586.91 |
| 0052.pdf | invoice number | DR26-3052 | DR26-3052 |
| 0052.pdf | order number | PO-45052 | PO-45052 |
| 0052.pdf | date | August 30, 2026 | 2026-08-30 |
| 0052.pdf | currency | EUR | EUR |
| 0052.pdf | tax | VAT 10% | 932.43 |
| 0052.pdf | total | 10256.72 | 10256.72 |
| 0053.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0053.pdf | invoice number | UL26-3053 | UL26-3053 |
| 0053.pdf | order number | PO-45053 | PO-45053 |
| 0053.pdf | date | Mon 15 Jun 2026 | 2026-06-15 |
| 0053.pdf | currency | EUR | EUR |
| 0053.pdf | tax | 5% tax + 307.60 | 307.60 |
| 0053.pdf | total | 6459.55 | 6459.55 |
| 0053.pdf | line description | Office chair, fabric, grey | Office chair, fabric, grey |
| 0053.pdf | line quantity | 1 | 31 |
| 0053.pdf | line unit price | 198.45 | 198.45 |
| 0053.pdf | line amount | 6151.95 | 6151.95 |
| 0054.pdf | invoice number | PE26-3054 | PE26-3054 |
| 0054.pdf | order number | PO-45054 | PO-45054 |
| 0054.pdf | date | March 9, 2026 | 2026-03-09 |
| 0054.pdf | currency | EUR | EUR |
| 0054.pdf | tax | VAT 10% | 77.00 |
| 0054.pdf | total | 846.95 | 846.95 |
| 0056.pdf | invoice number | DR26-3056 | DR26-3056 |
| 0056.pdf | order number | PO-45056 | PO-45056 |
| 0056.pdf | date | September 29, 2026 | 2026-09-29 |
| 0056.pdf | currency | EUR | EUR |
| 0056.pdf | tax | VAT 20% | 17.82 |
| 0056.pdf | total | 106.92 | 106.92 |
| 0057.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0057.pdf | invoice number | RO26-3057 | RO26-3057 |
| 0057.pdf | order number | PO-45057 | PO-45057 |
| 0057.pdf | date | Wed 19 Aug 2026 | 2026-08-19 |
| 0057.pdf | currency | EUR | EUR |
| 0057.pdf | tax | 10% tax | 419.08 |
| 0057.pdf | total | 4,609.91 | 4609.91 |
| 0057.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0057.pdf | line quantity | 4.87 | 16 |
| 0057.pdf | line unit price | 4.87 | 4.87 |
| 0057.pdf | line amount | 77.92 | 77.92 |
| 0057.pdf | line description | Packing tape, brown, 50 mm | Packing tape, brown, 50 mm |
| 0057.pdf | line quantity | 3.50 | 32 |
| 0057.pdf | line unit price | 3.50 | 3.50 |
| 0057.pdf | line amount | 112.00 | 112.00 |
| 0057.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0057.pdf | line quantity | 10.57 | 44 |
| 0057.pdf | line unit price | 10.57 | 10.57 |
| 0057.pdf | line amount | 465.08 | 465.08 |
| 0057.pdf | line description | Steel shelf, 100 cm | Steel shelf, 100 cm |
| 0057.pdf | line quantity | 51 | 51 |
| 0057.pdf | line unit price | 69.33 | 69.33 |
| 0057.pdf | line amount | 3,535.83 | 3535.83 |
| 0058.pdf | invoice number | DR26-3058 | DR26-3058 |
| 0058.pdf | order number | PO-45058 | PO-45058 |
| 0058.pdf | date | June 15, 2026 | 2026-06-15 |
| 0058.pdf | currency | EUR | EUR |
| 0058.pdf | tax | VAT 20% | 67.10 |
| 0058.pdf | total | 402.60 | 402.60 |
| 0059.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0059.pdf | invoice number | RO26-3059 | RO26-3059 |
| 0059.pdf | order number | PO-45059 | PO-45059 |
| 0059.pdf | date | Sat 21 Feb 2026 | 2026-02-21 |
| 0059.pdf | currency | EUR | EUR |
| 0059.pdf | tax | 10% tax \| 17 \| Work gloves, size 8 \| GLV-101 \| 8.44 \| 143.48 | 283.94 |
| 0059.pdf | total | 3,123.33 | 3123.33 |
| 0059.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0059.pdf | line quantity | 75.24 | 9 |
| 0059.pdf | line unit price | 677.16 | 75.24 |
| 0059.pdf | line amount | 677.16 | 677.16 |
| 0059.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0059.pdf | line quantity | 8.44 | 17 |
| 0059.pdf | line unit price | 143.48 | 8.44 |
| 0059.pdf | line amount | 143.48 | 143.48 |
| 0059.pdf | line description | Steel shelf, 80 cm | Steel shelf, 80 cm |
| 0059.pdf | line quantity | 58.96 | 33 |
| 0059.pdf | line unit price | 1,945.68 | 58.96 |
| 0059.pdf | line amount | 1,945.68 | 1945.68 |
| 0059.pdf | line description | Packing tape, clear, 50 mm | Packing tape, clear, 50 mm |
| 0059.pdf | line quantity | 2.75 | 10 |
| 0059.pdf | line unit price | 27.50 | 2.75 |
| 0059.pdf | line amount | 27.50 | 27.50 |
| 0059.pdf | line description | Extension cable, 10 m, outdoor | Extension cable, 10 m, outdoor |
| 0059.pdf | line quantity | 15.19 | 3 |
| 0059.pdf | line unit price | 45.57 | 15.19 |
| 0059.pdf | line amount | 45.57 | 45.57 |
| 0060.pdf | invoice number | TH26-3060 | TH26-3060 |
| 0060.pdf | order number | PO-45060 | PO-45060 |
| 0060.pdf | date | August 23, 2026 | 2026-08-23 |
| 0060.pdf | currency | EUR | EUR |
| 0060.pdf | tax | VAT 10% | 861.17 |
| 0060.pdf | total | 9472.83 | 9472.83 |
| 0061.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0061.pdf | invoice number | RO26-3061 | RO26-3061 |
| 0061.pdf | order number | PO-45061 | PO-45061 |
| 0061.pdf | date | Wed 27 May 2026 | 2026-05-27 |
| 0061.pdf | currency | EUR | EUR |
| 0061.pdf | tax | 20% tax | 2375.59 |
| 0061.pdf | total | 14,253.56 | 14253.56 |
| 0061.pdf | line description | Toner cartridge, magenta, high yield | Toner cartridge, magenta, high yield |
| 0061.pdf | line quantity | 74.50 | 14 |
| 0061.pdf | line unit price | 1,043.00 | 74.50 |
| 0061.pdf | line amount | 1,043.00 | 1043.00 |
| 0061.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0061.pdf | line quantity | 13.38 | 42 |
| 0061.pdf | line unit price | 561.96 | 13.38 |
| 0061.pdf | line amount | 561.96 | 561.96 |
| 0061.pdf | line description | Work gloves, size 9 | Work gloves, size 9 |
| 0061.pdf | line quantity | 9.67 | 25 |
| 0061.pdf | line unit price | 241.75 | 9.67 |
| 0061.pdf | line amount | 241.75 | 241.75 |
| 0061.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0061.pdf | line quantity | 4.56 | 4 |
| 0061.pdf | line unit price | 18.24 | 4.56 |
| 0061.pdf | line amount | 18.24 | 18.24 |
| 0061.pdf | line description | Steel shelf, 100 cm | Steel shelf, 100 cm |
| 0061.pdf | line quantity | 73.87 | 40 |
| 0061.pdf | line unit price | 2,954.80 | 73.87 |
| 0061.pdf | line amount | 2,954.80 | 2954.80 |
| 0061.pdf | line description | Desk lamp, white | Desk lamp, white |
| 0061.pdf | line quantity | 35.55 | 49 |
| 0061.pdf | line unit price | 1,741.95 | 35.55 |
| 0061.pdf | line amount | 1,741.95 | 1741.95 |
| 0061.pdf | line description | Toner cartridge, black | Toner cartridge, black |
| 0061.pdf | line quantity | 87.91 | 51 |
| 0061.pdf | line unit price | 4,483.41 | 87.91 |
| 0061.pdf | line amount | 4,483.41 | 4483.41 |
| 0061.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0061.pdf | line quantity | 12.82 | 58 |
| 0061.pdf | line unit price | 743.56 | 12.82 |
| 0061.pdf | line amount | 743.56 | 743.56 |
| 0061.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0061.pdf | line quantity | 4.70 | 19 |
| 0061.pdf | line unit price | 89.30 | 4.70 |
| 0061.pdf | line amount | 89.30 | 89.30 |
| 0062.pdf | invoice number | YR26-3062 | YR26-3062 |
| 0062.pdf | order number | PO-45062 | PO-45062 |
| 0062.pdf | date | May 6, 2026 | 2026-05-06 |
| 0062.pdf | currency | EUR | EUR |
| 0062.pdf | tax | VAT 5% | 143.46 |
| 0062.pdf | total | 3012.64 | 3012.64 |
| 0063.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0063.pdf | invoice number | RO26-3063 | RO26-3063 |
| 0063.pdf | order number | PO-45063 | PO-45063 |
| 0063.pdf | date | Sun 6 Sep 2026 | 2026-09-06 |
| 0063.pdf | currency | EUR | EUR |
| 0063.pdf | tax | 20% tax | 81.73 |
| 0063.pdf | total | 490.39 | 490.39 |
| 0063.pdf | line description | Ring binder, A4, blue | Ring binder, A4, blue |
| 0063.pdf | line quantity | 2.72 | 14 |
| 0063.pdf | line unit price | 38.08 | 2.72 |
| 0063.pdf | line amount | 38.08 | 38.08 |
| 0063.pdf | line description | Packing tape, clear, 50 mm | Packing tape, clear, 50 mm |
| 0063.pdf | line quantity | 2.72 | 29 |
| 0063.pdf | line unit price | 78.88 | 2.72 |
| 0063.pdf | line amount | 78.88 | 78.88 |
| 0063.pdf | line description | Wood screws, 5 x 60 mm | Wood screws, 5 x 60 mm |
| 0063.pdf | line quantity | 13.50 | 3 |
| 0063.pdf | line unit price | 40.50 | 13.50 |
| 0063.pdf | line amount | 40.50 | 40.50 |
| 0063.pdf | line description | Cleaning wipes, for screens | Cleaning wipes, for screens |
| 0063.pdf | line quantity | 4.44 | 19 |
| 0063.pdf | line unit price | 84.36 | 4.44 |
| 0063.pdf | line amount | 84.36 | 84.36 |
| 0063.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0063.pdf | line quantity | 3.30 | 1 |
| 0063.pdf | line unit price | 3.30 | 3.30 |
| 0063.pdf | line amount | 3.30 | 3.30 |
| 0063.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0063.pdf | line quantity | 4.81 | 34 |
| 0063.pdf | line unit price | 163.54 | 4.81 |
| 0063.pdf | line amount | 163.54 | 163.54 |
| 0064.pdf | invoice number | YR26-3064 | YR26-3064 |
| 0064.pdf | order number | PO-45064 | PO-45064 |
| 0064.pdf | date | April 11, 2026 | 2026-04-11 |
| 0064.pdf | currency | EUR | EUR |
| 0066.pdf | invoice number | YR26-3066 | YR26-3066 |
| 0066.pdf | order number | PO-45066 | PO-45066 |
| 0066.pdf | date | September 25, 2026 | 2026-09-25 |
| 0066.pdf | currency | EUR | EUR |
| 0066.pdf | tax | VAT 20% | 69.81 |
| 0066.pdf | total | 418.87 | 418.87 |
| 0067.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0067.pdf | invoice number | UL26-3067 | UL26-3067 |
| 0067.pdf | order number | PO-45067 | PO-45067 |
| 0067.pdf | date | Sat 14 Mar 2026 | 2026-03-14 |
| 0067.pdf | currency | EUR | EUR |
| 0067.pdf | tax | 20% tax | 323.33 |
| 0067.pdf | total | 1,616.65 | 1939.98 |
| 0067.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0067.pdf | line quantity | 1 | 1 |
| 0067.pdf | line unit price | 13.50 | 13.50 |
| 0067.pdf | line amount | 13.50 | 13.50 |
| 0067.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0067.pdf | line quantity | 4 | 4 |
| 0067.pdf | line unit price | 7.70 | 7.70 |
| 0067.pdf | line amount | 30.80 | 30.80 |
| 0067.pdf | line description | Desk lamp, black | Desk lamp, black |
| 0067.pdf | line quantity | 41 | 41 |
| 0067.pdf | line unit price | 38.35 | 38.35 |
| 0067.pdf | line amount | 1,572.35 | 1572.35 |
| 0068.pdf | invoice number | PE26-3068 | PE26-3068 |
| 0068.pdf | order number | PO-45068 | PO-45068 |
| 0068.pdf | date | January 27, 2026 | 2026-01-27 |
| 0068.pdf | currency | EUR | EUR |
| 0068.pdf | tax | VAT 10% | 341.99 |
| 0068.pdf | total | 3761.89 | 3761.89 |
| 0070.pdf | invoice number | PE26-3070 | PE26-3070 |
| 0070.pdf | order number | PO-45070 | PO-45070 |
| 0070.pdf | date | May 4, 2026 | 2026-05-04 |
| 0070.pdf | currency | EUR | EUR |
| 0070.pdf | line description | Work gloves, size 0, insulated | Work gloves, size 10, insulated |
| 0071.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0071.pdf | invoice number | UL26-3071 | UL26-3071 |
| 0071.pdf | order number | PO-45071 | PO-45071 |
| 0071.pdf | date | Thu 27 Aug 2026 | 2026-08-27 |
| 0071.pdf | currency | EUR | EUR |
| 0071.pdf | tax | 5% tax \| 49 \| Ring binder, A5, red \| FLD-103 \| 2.75 \| 134.75 | 597.17 |
| 0071.pdf | total | 11,943.36 | 12540.53 |
| 0071.pdf | line description | Cardboard box, small | Cardboard box, small |
| 0071.pdf | line quantity | 13 | 13 |
| 0071.pdf | line unit price | 1.70 | 1.70 |
| 0071.pdf | line amount | 22.10 | 22.10 |
| 0071.pdf | line description | Ring binder, A5, red | Ring binder, A5, red |
| 0071.pdf | line quantity | 49 | 49 |
| 0071.pdf | line unit price | 2.75 | 2.75 |
| 0071.pdf | line amount | 134.75 | 134.75 |
| 0071.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0071.pdf | line quantity | 25 | 25 |
| 0071.pdf | line unit price | 70.03 | 70.03 |
| 0071.pdf | line amount | 1,750.75 | 1750.75 |
| 0071.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0071.pdf | line quantity | 35 | 35 |
| 0071.pdf | line unit price | 3.56 | 3.56 |
| 0071.pdf | line amount | 124.60 | 124.60 |
| 0071.pdf | line description | Office chair, high back | Office chair, high back |
| 0071.pdf | line quantity | 46 | 46 |
| 0071.pdf | line unit price | 215.46 | 215.46 |
| 0071.pdf | line amount | 9,911.16 | 9911.16 |
| 0072.pdf | invoice number | DR26-3072 | DR26-3072 |
| 0072.pdf | order number | PO-45072 | PO-45072 |
| 0072.pdf | date | June 30, 2026 | 2026-06-30 |
| 0072.pdf | currency | EUR | EUR |
| 0072.pdf | tax | VAT 10% | 24.51 |
| 0072.pdf | total | 269.60 | 269.60 |
| 0073.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0073.pdf | invoice number | RO26-3073 | RO26-3073 |
| 0073.pdf | order number | PO-45073 | PO-45073 |
| 0073.pdf | date | Wed 6 May 2026 | 2026-05-06 |
| 0073.pdf | currency | EUR | EUR |
| 0073.pdf | tax | 20% tax \| 60 \| 204.44 | 204.44 |
| 0073.pdf | total | 1,022.20 | 1226.64 |
| 0073.pdf | line description | Cardboard box, medium | Cardboard box, medium |
| 0073.pdf | line quantity | 2.20 | 34 |
| 0073.pdf | line unit price | 74.80 | 2.20 |
| 0073.pdf | line amount | 74.80 | 74.80 |
| 0073.pdf | line description | Extension cable, 5 m | Extension cable, 5 m |
| 0073.pdf | line quantity | 15.04 | 60 |
| 0073.pdf | line unit price | 902.40 | 15.04 |
| 0073.pdf | line amount | 902.40 | 902.40 |
| 0073.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0073.pdf | line quantity | 9.00 | 5 |
| 0073.pdf | line unit price | 45.00 | 9.00 |
| 0073.pdf | line amount | 45.00 | 45.00 |
| 0074.pdf | invoice number | DR26-3074 | DR26-3074 |
| 0074.pdf | order number | PO-45074 | PO-45074 |
| 0074.pdf | date | October 1, 2026 | 2026-10-01 |
| 0074.pdf | currency | EUR | EUR |
| 0074.pdf | tax | VAT 5% | 92.15 |
| 0074.pdf | total | 1935.07 | 1935.07 |
| 0076.pdf | invoice number | PE26-3076 | PE26-3076 |
| 0076.pdf | order number | PO-45076 | PO-45076 |
| 0076.pdf | date | July 16, 2026 | 2026-07-16 |
| 0076.pdf | currency | EUR | EUR |
| 0076.pdf | tax | VAT 5% | 276.00 |
| 0076.pdf | total | 5796.02 | 5796.02 |
| 0077.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0077.pdf | invoice number | UL26-3077 | UL26-3077 |
| 0077.pdf | order number | PO-45077 | PO-45077 |
| 0077.pdf | date | Wed 25 Feb 2026 | 2026-02-25 |
| 0077.pdf | currency | EUR | EUR |
| 0077.pdf | tax | 20% tax | 545.98 |
| 0077.pdf | total | 31 | 3275.90 |
| 0077.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0077.pdf | line quantity | 12.71 | 31 |
| 0077.pdf | line unit price | 394.01 | 12.71 |
| 0077.pdf | line amount | 394.01 | 394.01 |
| 0077.pdf | line description | Cardboard box, large, double wall | Cardboard box, large, double wall |
| 0077.pdf | line quantity | 2.05 | 45 |
| 0077.pdf | line unit price | 92.25 | 2.05 |
| 0077.pdf | line amount | 92.25 | 92.25 |
| 0077.pdf | line description | Steel shelf, 100 cm | Steel shelf, 100 cm |
| 0077.pdf | line quantity | 58.32 | 30 |
| 0077.pdf | line unit price | 1,749.60 | 58.32 |
| 0077.pdf | line amount | 1,749.60 | 1749.60 |
| 0077.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0077.pdf | line quantity | 5.99 | 10 |
| 0077.pdf | line unit price | 59.90 | 5.99 |
| 0077.pdf | line amount | 59.90 | 59.90 |
| 0077.pdf | line description | Extension cable, 3 m | Extension cable, 3 m |
| 0077.pdf | line quantity | 12.06 | 36 |
| 0077.pdf | line unit price | 434.16 | 12.06 |
| 0077.pdf | line amount | 434.16 | 434.16 |
| 0078.pdf | invoice number | TH26-3078 | TH26-3078 |
| 0078.pdf | order number | PO-45078 | PO-45078 |
| 0078.pdf | date | October 11, 2026 | 2026-10-11 |
| 0078.pdf | currency | EUR | EUR |
| 0078.pdf | tax | VAT 10% | 706.90 |
| 0078.pdf | total | 7775.92 | 7775.92 |
| 0080.pdf | invoice number | YR26-3080 | YR26-3080 |
| 0080.pdf | order number | PO-45080 | PO-45080 |
| 0080.pdf | date | November 10, 2026 | 2026-11-10 |
| 0080.pdf | currency | EUR | EUR |
| 0080.pdf | tax | VAT 20% | 764.41 |
| 0080.pdf | total | 4586.44 | 4586.44 |
| 0081.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0081.pdf | invoice number | RO26-3081 | RO26-3081 |
| 0081.pdf | order number | PO-45081 | PO-45081 |
| 0081.pdf | date | Mon 23 Feb 2026 | 2026-02-23 |
| 0081.pdf | currency | EUR | EUR |
| 0081.pdf | tax | 20% tax \| 10 \| Packing tape, brown, 50 mm \| ADH-102 \| 3.97 \| 39.70 + 263.35 | 263.35 |
| 0081.pdf | total | 1,316.74 | 1580.09 |
| 0081.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0081.pdf | line quantity | 60 | 60 |
| 0081.pdf | line unit price | 4.81 | 4.81 |
| 0081.pdf | line amount | 288.60 | 288.60 |
| 0081.pdf | line description | Packing tape, brown, 50 mm | Packing tape, brown, 50 mm |
| 0081.pdf | line quantity | 10 | 10 |
| 0081.pdf | line unit price | 3.97 | 3.97 |
| 0081.pdf | line amount | 39.70 | 39.70 |
| 0081.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0081.pdf | line quantity | 42 | 42 |
| 0081.pdf | line unit price | 12.15 | 12.15 |
| 0081.pdf | line amount | 510.30 | 510.30 |
| 0081.pdf | line description | Work gloves, size 10, insulated | Work gloves, size 10, insulated |
| 0081.pdf | line quantity | 60 | 60 |
| 0081.pdf | line unit price | 7.46 | 7.46 |
| 0081.pdf | line amount | 447.60 | 447.60 |
| 0081.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0081.pdf | line quantity | 6 | 6 |
| 0081.pdf | line unit price | 5.09 | 5.09 |
| 0081.pdf | line amount | 30.54 | 30.54 |
| 0082.pdf | invoice number | DR26-3082 | DR26-3082 |
| 0082.pdf | order number | PO-45082 | PO-45082 |
| 0082.pdf | date | May 5, 2026 | 2026-05-05 |
| 0082.pdf | currency | EUR | EUR |
| 0082.pdf | tax | VAT 20% | 39.56 |
| 0082.pdf | total | 237.34 | 237.34 |
| 0084.pdf | invoice number | PE26-3084 | PE26-3084 |
| 0084.pdf | order number | PO-45084 | PO-45084 |
| 0084.pdf | date | April 7, 2026 | 2026-04-07 |
| 0084.pdf | currency | EUR | EUR |
| 0084.pdf | tax | VAT 10% | 723.55 |
| 0084.pdf | total | 7959.00 | 7959.00 |
| 0085.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0085.pdf | invoice number | UL26-3085 | UL26-3085 |
| 0085.pdf | order number | PO-45085 | PO-45085 |
| 0085.pdf | date | Sat 28 Nov 2026 | 2026-11-28 |
| 0085.pdf | currency | EUR | EUR |
| 0085.pdf | tax | 20% tax \| 48 \| Wood screws, 5 x 60 mm \| SCR-102 \| 9.00 \| 432.00 | 128.48 |
| 0085.pdf | total | 642.38 | 770.86 |
| 0085.pdf | line description | Copy paper, A4, 80 g | Copy paper, A4, 80 g |
| 0085.pdf | line quantity | 4.59 | 20 |
| 0085.pdf | line unit price | 91.80 | 4.59 |
| 0085.pdf | line amount | 91.80 | 91.80 |
| 0085.pdf | line description | Wood screws, 5 x 60 mm | Wood screws, 5 x 60 mm |
| 0085.pdf | line quantity | 9.00 | 48 |
| 0085.pdf | line unit price | 432.00 | 9.00 |
| 0085.pdf | line amount | 432.00 | 432.00 |
| 0085.pdf | line description | Ring binder, A4, blue | Ring binder, A4, blue |
| 0085.pdf | line quantity | 2.42 | 49 |
| 0085.pdf | line unit price | 118.58 | 2.42 |
| 0085.pdf | line amount | 118.58 | 118.58 |
| 0086.pdf | invoice number | PE26-3086 | PE26-3086 |
| 0086.pdf | order number | PO-45086 | PO-45086 |
| 0086.pdf | date | May 9, 2026 | 2026-05-09 |
| 0086.pdf | currency | EUR | EUR |
| 0086.pdf | tax | VAT 10% | 405.90 |
| 0086.pdf | total | 4464.91 | 4464.91 |
| 0087.pdf | supplier | Wexmarsh Packaging Ltd | Wexmarsh Packaging Ltd |
| 0087.pdf | invoice number | WE26-3087 | WE26-3087 |
| 0087.pdf | order number | PO-45087 | PO-45087 |
| 0087.pdf | date | Tue 1 Sep 2026 | 2026-09-01 |
| 0087.pdf | currency | EUR | EUR |
| 0087.pdf | tax | 20% tax | 576.95 |
| 0087.pdf | total | 3,461.68 | 3461.68 |
| 0087.pdf | line description | Toner cartridge, magenta, high yield | Toner cartridge, magenta, high yield |
| 0087.pdf | line quantity | 87.91 | 15 |
| 0087.pdf | line unit price | 1,318.65 | 87.91 |
| 0087.pdf | line amount | 1,318.65 | 1318.65 |
| 0087.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0087.pdf | line quantity | 5.32 | 31 |
| 0087.pdf | line unit price | 164.92 | 5.32 |
| 0087.pdf | line amount | 164.92 | 164.92 |
| 0087.pdf | line description | Work gloves, size 10, insulated | Work gloves, size 10, insulated |
| 0087.pdf | line quantity | 8.11 | 26 |
| 0087.pdf | line unit price | 210.86 | 8.11 |
| 0087.pdf | line amount | 210.86 | 210.86 |
| 0087.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0087.pdf | line quantity | 58 | 58 |
| 0087.pdf | line unit price | 517.94 | 8.93 |
| 0087.pdf | line amount | 517.94 | 517.94 |
| 0087.pdf | line description | Desk lamp, black | Desk lamp, black |
| 0087.pdf | line quantity | 6 | 6 |
| 0087.pdf | line unit price | 191.76 | 31.96 |
| 0087.pdf | line amount | 191.76 | 191.76 |
| 0087.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0087.pdf | line quantity | 45 | 45 |
| 0087.pdf | line unit price | 480.60 | 10.68 |
| 0087.pdf | line amount | 480.60 | 480.60 |
| 0088.pdf | invoice number | DR26-3088 | DR26-3088 |
| 0088.pdf | order number | PO-45088 | PO-45088 |
| 0088.pdf | date | November 23, 2026 | 2026-11-23 |
| 0088.pdf | currency | EUR | EUR |
| 0088.pdf | tax | VAT 10% | 43.72 |
| 0088.pdf | total | 480.96 | 480.96 |
| 0089.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0089.pdf | invoice number | UL26-3089 | UL26-3089 |
| 0089.pdf | order number | PO-45089 | PO-45089 |
| 0089.pdf | date | Sat 21 Mar 2026 | 2026-03-21 |
| 0089.pdf | currency | EUR | EUR |
| 0089.pdf | tax | 10% tax \| 46 \| 208.23 | 208.23 |
| 0089.pdf | total | 2,290.51 | 2290.51 |
| 0089.pdf | line description | Steel shelf, 80 cm | Steel shelf, 80 cm |
| 0089.pdf | line quantity | 66.09 | 21 |
| 0089.pdf | line unit price | 1,387.89 | 66.09 |
| 0089.pdf | line amount | 1,387.89 | 1387.89 |
| 0089.pdf | line description | Copy paper, A4, 80 g | Copy paper, A4, 80 g |
| 0089.pdf | line quantity | 6.32 | 46 |
| 0089.pdf | line unit price | 290.72 | 6.32 |
| 0089.pdf | line amount | 290.72 | 290.72 |
| 0089.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0089.pdf | line quantity | 5.60 | 12 |
| 0089.pdf | line unit price | 67.20 | 5.60 |
| 0089.pdf | line amount | 67.20 | 67.20 |
| 0089.pdf | line description | Cardboard box, large, double wall | Cardboard box, large, double wall |
| 0089.pdf | line quantity | 33 | 33 |
| 0089.pdf | line unit price | 60.39 | 1.83 |
| 0089.pdf | line amount | 60.39 | 60.39 |
| 0089.pdf | line description | Extension cable, 5 m | Extension cable, 5 m |
| 0089.pdf | line quantity | 16.24 | 17 |
| 0089.pdf | line unit price | 276.08 | 16.24 |
| 0089.pdf | line amount | 276.08 | 276.08 |
| 0090.pdf | invoice number | YR26-3090 | YR26-3090 |
| 0090.pdf | order number | PO-45090 | PO-45090 |
| 0090.pdf | date | November 20, 2026 | 2026-11-20 |
| 0090.pdf | currency | EUR | EUR |
| 0090.pdf | tax | VAT 20% | 1762.32 |
| 0090.pdf | total | 10573.91 | 10573.91 |
| 0091.pdf | supplier | Wexmarsh Packaging Ltd | Wexmarsh Packaging Ltd |
| 0091.pdf | invoice number | WE26-3091 | WE26-3091 |
| 0091.pdf | order number | PO-45091 | PO-45091 |
| 0091.pdf | date | Mon 23 Mar 2026 | 2026-03-23 |
| 0091.pdf | currency | EUR | EUR |
| 0091.pdf | tax | 5% tax | 253.73 |
| 0091.pdf | total | 5,328.36 | 5328.36 |
| 0091.pdf | line description | Wood screws, 6 x 80 mm, 200 pcs | Wood screws, 6 x 80 mm, 200 pcs |
| 0091.pdf | line quantity | 12 | 12 |
| 0091.pdf | line unit price | 12.15 | 12.15 |
| 0091.pdf | line amount | 145.80 | 145.80 |
| 0091.pdf | line description | Copy paper, A4, 80 g | Copy paper, A4, 80 g |
| 0091.pdf | line quantity | 4.76 | 35 |
| 0091.pdf | line unit price | 4.76 | 4.76 |
| 0091.pdf | line amount | 166.60 | 166.60 |
| 0091.pdf | line description | Cardboard box, medium | Cardboard box, medium |
| 0091.pdf | line quantity | 57 | 57 |
| 0091.pdf | line unit price | 2.05 | 2.05 |
| 0091.pdf | line amount | 116.85 | 116.85 |
| 0091.pdf | line description | Toner cartridge, cyan | Toner cartridge, cyan |
| 0091.pdf | line quantity | 2 | 2 |
| 0091.pdf | line unit price | 67.05 | 67.05 |
| 0091.pdf | line amount | 134.10 | 134.10 |
| 0091.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0091.pdf | line quantity | 28 | 28 |
| 0091.pdf | line unit price | 4.23 | 4.23 |
| 0091.pdf | line amount | 118.44 | 118.44 |
| 0091.pdf | line description | Cardboard box, large, double wall | Cardboard box, large, double wall |
| 0091.pdf | line quantity | 49 | 49 |
| 0091.pdf | line unit price | 1.77 | 1.77 |
| 0091.pdf | line amount | 86.73 | 86.73 |
| 0091.pdf | line description | Office chair, mesh, black | Office chair, mesh, black |
| 0091.pdf | line quantity | 2 | 20 |
| 0091.pdf | line unit price | 181.44 | 181.44 |
| 0091.pdf | line amount | 3,628.80 | 3628.80 |
| 0091.pdf | line description | Extension cable, 10 m, outdoor | Extension cable, 10 m, outdoor |
| 0091.pdf | line quantity | 8 | 8 |
| 0091.pdf | line unit price | 17.28 | 17.28 |
| 0091.pdf | line amount | 138.24 | 138.24 |
| 0091.pdf | line description | Wood screws, 4 x 40 mm | Wood screws, 4 x 40 mm |
| 0091.pdf | line quantity | 253.73 | 51 |
| 0091.pdf | line unit price | 10.57 | 10.57 |
| 0091.pdf | line amount | 539.07 | 539.07 |
| 0092.pdf | invoice number | DR26-3092 | DR26-3092 |
| 0092.pdf | order number | PO-45092 | PO-45092 |
| 0092.pdf | date | February 1, 2026 | 2026-02-01 |
| 0092.pdf | currency | EUR | EUR |
| 0092.pdf | tax | VAT 5% | 42.02 |
| 0092.pdf | total | 882.38 | 882.38 |
| 0093.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0093.pdf | invoice number | RO26-3093 | RO26-3093 |
| 0093.pdf | order number | PO-45093 | PO-45093 |
| 0093.pdf | date | Sun 8 Feb 2026 | 2026-02-08 |
| 0093.pdf | currency | EUR | EUR |
| 0093.pdf | tax | 5% tax + 26.84 | 26.84 |
| 0093.pdf | total | 563.72 | 563.72 |
| 0093.pdf | line description | Desk lamp, with clamp | Desk lamp, with clamp |
| 0093.pdf | line quantity | 44.74 | 12 |
| 0093.pdf | line unit price | LMP-103 | 44.74 |
| 0093.pdf | line amount | 536.88 | 536.88 |
| 0094.pdf | invoice number | TH26-3094 | TH26-3094 |
| 0094.pdf | order number | PO-45094 | PO-45094 |
| 0094.pdf | date | November 6, 2026 | 2026-11-06 |
| 0094.pdf | currency | EUR | EUR |
| 0094.pdf | tax | VAT 10% | 52.14 |
| 0094.pdf | total | 573.54 | 573.54 |
| 0095.pdf | supplier | Ulverane Office Supplies Ltd | Ulverane Office Supplies Ltd |
| 0095.pdf | invoice number | UL26-3095 | UL26-3095 |
| 0095.pdf | order number | PO-45095 | PO-45095 |
| 0095.pdf | date | Mon 28 Sep 2026 | 2026-09-28 |
| 0095.pdf | currency | EUR | EUR |
| 0095.pdf | tax | 10% tax \| 3 \| Office chair, fabric, grey \| CHR-101 \| 187.11 \| 561.33 | 61.47 |
| 0095.pdf | total | 614.67 | 676.14 |
| 0095.pdf | line description | Copy paper, A4, 100 g | Copy paper, A4, 100 g |
| 0095.pdf | line quantity | 6.66 | 7 |
| 0095.pdf | line unit price | 46.62 | 6.66 |
| 0095.pdf | line amount | 46.62 | 46.62 |
| 0095.pdf | line description | Office chair, fabric, grey | Office chair, fabric, grey |
| 0095.pdf | line quantity | 187.11 | 3 |
| 0095.pdf | line unit price | 561.33 | 187.11 |
| 0095.pdf | line amount | 561.33 | 561.33 |
| 0095.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0095.pdf | line quantity | 6.72 | 1 |
| 0095.pdf | line unit price | 6.72 | 6.72 |
| 0095.pdf | line amount | 6.72 | 6.72 |
| 0096.pdf | invoice number | YR26-3096 | YR26-3096 |
| 0096.pdf | order number | PO-45096 | PO-45096 |
| 0096.pdf | date | September 4, 2026 | 2026-09-04 |
| 0096.pdf | currency | EUR | EUR |
| 0096.pdf | tax | VAT 10% | 1223.02 |
| 0096.pdf | total | 13453.19 | 13453.19 |
| 0097.pdf | supplier | Rostwyck Trading Ltd | Rostwyck Trading Ltd |
| 0097.pdf | invoice number | RO26-3097 | RO26-3097 |
| 0097.pdf | order number | PO-45097 | PO-45097 |
| 0097.pdf | date | Sat 28 Feb 2026 | 2026-02-28 |
| 0097.pdf | currency | EUR | EUR |
| 0097.pdf | tax | 20% tax | 325.68 |
| 0097.pdf | total | 1954.08 | 1954.08 |
| 0097.pdf | line description | Cleaning wipes, pack of 100 | Cleaning wipes, pack of 100 |
| 0097.pdf | line quantity | 4.89 | 3 |
| 0097.pdf | line unit price | 14.67 | 4.89 |
| 0097.pdf | line amount | 14.67 | 14.67 |
| 0097.pdf | line description | Desk lamp, with clamp | Desk lamp, with clamp |
| 0097.pdf | line quantity | 39.15 | 22 |
| 0097.pdf | line unit price | 861.30 | 39.15 |
| 0097.pdf | line amount | 861.30 | 861.30 |
| 0097.pdf | line description | Steel shelf, 80 cm | Steel shelf, 80 cm |
| 0097.pdf | line quantity | 54.43 | 1 |
| 0097.pdf | line unit price | 54.43 | 54.43 |
| 0097.pdf | line amount | 54.43 | 54.43 |
| 0097.pdf | line description | Cleaning wipes, pack of 50 | Cleaning wipes, pack of 50 |
| 0097.pdf | line quantity | 3.48 | 25 |
| 0097.pdf | line unit price | 87.00 | 3.48 |
| 0097.pdf | line amount | 87.00 | 87.00 |
| 0097.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0097.pdf | line quantity | 3.21 | 20 |
| 0097.pdf | line unit price | 64.20 | 3.21 |
| 0097.pdf | line amount | 64.20 | 64.20 |
| 0097.pdf | line description | Copy paper, A3, 80 g | Copy paper, A3, 80 g |
| 0097.pdf | line quantity | 5.60 | 43 |
| 0097.pdf | line unit price | 240.80 | 5.60 |
| 0097.pdf | line amount | 240.80 | 240.80 |
| 0097.pdf | line description | Wood screws, 5 x 60 mm | Wood screws, 5 x 60 mm |
| 0097.pdf | line quantity | 9.00 | 34 |
| 0097.pdf | line unit price | 306.00 | 9.00 |
| 0097.pdf | line amount | 306.00 | 306.00 |
| 0098.pdf | invoice number | PE26-3098 | PE26-3098 |
| 0098.pdf | order number | PO-45098 | PO-45098 |
| 0098.pdf | date | May 18, 2026 | 2026-05-18 |
| 0098.pdf | currency | EUR | EUR |
| 0098.pdf | tax | VAT 5% | 26.84 |
| 0098.pdf | total | 563.72 | 563.72 |
| 0099.pdf | supplier | Lindovar Workwear Ltd | Lindovar Workwear Ltd |
| 0099.pdf | invoice number | LI26-3099 | LI26-3099 |
| 0099.pdf | order number | PO-45099 | PO-45099 |
| 0099.pdf | date | Sat 28 Feb 2026 | 2026-02-28 |
| 0099.pdf | currency | EUR | EUR |
| 0099.pdf | tax | 10% tax | 568.59 |
| 0099.pdf | total | 5,685.88 | 6254.47 |
| 0099.pdf | line description | Cardboard box, medium | Cardboard box, medium |
| 0099.pdf | line quantity | 1.70 | 5 |
| 0099.pdf | line unit price | 8.50 | 1.70 |
| 0099.pdf | line amount | 8.50 | 8.50 |
| 0099.pdf | line description | Ring binder, A4, black | Ring binder, A4, black |
| 0099.pdf | line quantity | 2.42 | 45 |
| 0099.pdf | line unit price | 108.90 | 2.42 |
| 0099.pdf | line amount | 108.90 | 108.90 |
| 0099.pdf | line description | Steel shelf, 120 cm, heavy duty | Steel shelf, 120 cm, heavy duty |
| 0099.pdf | line quantity | 61.56 | 20 |
| 0099.pdf | line unit price | 1,231.20 | 61.56 |
| 0099.pdf | line amount | 1,231.20 | 1231.20 |
| 0099.pdf | line description | Work gloves, size 8 | Work gloves, size 8 |
| 0099.pdf | line quantity | 8.77 | 17 |
| 0099.pdf | line unit price | 149.09 | 8.77 |
| 0099.pdf | line amount | 149.09 | 149.09 |
| 0099.pdf | line description | Desk lamp, black | Desk lamp, black |
| 0099.pdf | line quantity | 39.95 | 41 |
| 0099.pdf | line unit price | 1,637.95 | 39.95 |
| 0099.pdf | line amount | 1,637.95 | 1637.95 |
| 0099.pdf | line description | Desk lamp, white | Desk lamp, white |
| 0099.pdf | line quantity | 45.54 | 56 |
| 0099.pdf | line unit price | 2,550.24 | 45.54 |
| 0099.pdf | line amount | 2,550.24 | 2550.24 |
| 0100.pdf | invoice number | PE26-3100 | PE26-3100 |
| 0100.pdf | order number | PO-45100 | PO-45100 |
| 0100.pdf | date | September 16, 2026 | 2026-09-16 |
| 0100.pdf | currency | EUR | EUR |
| 0100.pdf | tax | VAT 20% | 1248.76 |
| 0100.pdf | total | 7492.58 | 7492.58 |

## Without a person

Each invoice is checked and matched alone with its own order, by the rules in `docs/matching.md`. Nothing has been billed on the order before, and the supplier's account has not changed.

| Layout | Invoices | Would go through | Of them with something wrong | Real share of mistakes |
| --- | --- | --- | --- | --- |
| form | 50 | 0 (0.0%) | 0 |  |
| margin | 50 | 0 (0.0%) | 0 |  |
| every layout | 100 | 0 (0.0%) | 0 |  |

### Why the others go to a person

| Reason | Invoices | Only this reason |
| --- | --- | --- |
| `invoice_number_missing` | 100 | 0 |
| `order_number_missing` | 100 | 0 |
| `date_missing` | 100 | 0 |
| `currency_missing` | 100 | 0 |
| `tax_missing` | 96 | 0 |
| `total_missing` | 96 | 0 |
| `bank_account_not_known` | 75 | 0 |
| `payment_made` | 50 | 0 |
| `supplier_missing` | 50 | 0 |
| `document_not_checked` | 50 | 0 |
| `line_value_missing` | 37 | 0 |
| `hidden_text` | 25 | 0 |
| `reader_cannot_read` | 14 | 0 |
| `lines_missing` | 14 | 0 |
| `total_too_large` | 4 | 0 |

## Values

| Field | Layout | Values | Right | Missing | Wrong | Not read | Why missing |
| --- | --- | --- | --- | --- | --- | --- | --- |
| supplier | form | 50 | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| supplier | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| supplier | every layout | 100 | 50 (50.0%) | 36 (36.0%) | 0 (0.0%) | 14 (14.0%) | no_source 36 |
| invoice number | form | 50 | 0 (0.0%) | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) | no_source 50 |
| invoice number | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| invoice number | every layout | 100 | 0 (0.0%) | 86 (86.0%) | 0 (0.0%) | 14 (14.0%) | no_source 86 |
| order number | form | 50 | 0 (0.0%) | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) | contradiction 50 |
| order number | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| order number | every layout | 100 | 0 (0.0%) | 86 (86.0%) | 0 (0.0%) | 14 (14.0%) | contradiction 50, no_source 36 |
| date | form | 50 | 0 (0.0%) | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) | no_source 50 |
| date | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| date | every layout | 100 | 0 (0.0%) | 86 (86.0%) | 0 (0.0%) | 14 (14.0%) | no_source 86 |
| currency | form | 50 | 0 (0.0%) | 50 (100.0%) | 0 (0.0%) | 0 (0.0%) | no_source 50 |
| currency | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| currency | every layout | 100 | 0 (0.0%) | 86 (86.0%) | 0 (0.0%) | 14 (14.0%) | no_source 86 |
| tax | form | 50 | 4 (8.0%) | 46 (92.0%) | 0 (0.0%) | 0 (0.0%) | no_source 32, does_not_add_up 14 |
| tax | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | does_not_add_up 36 |
| tax | every layout | 100 | 4 (4.0%) | 82 (82.0%) | 0 (0.0%) | 14 (14.0%) | does_not_add_up 50, no_source 32 |
| total | form | 50 | 4 (8.0%) | 46 (92.0%) | 0 (0.0%) | 0 (0.0%) | no_source 32, does_not_add_up 14 |
| total | margin | 50 | 0 (0.0%) | 36 (72.0%) | 0 (0.0%) | 14 (28.0%) | no_source 36 |
| total | every layout | 100 | 4 (4.0%) | 82 (82.0%) | 0 (0.0%) | 14 (14.0%) | no_source 68, does_not_add_up 14 |
| line description | form | 320 | 319 (99.7%) | 1 (0.3%) | 0 (0.0%) | 0 (0.0%) | no_source 1 |
| line description | margin | 425 | 0 (0.0%) | 169 (39.8%) | 0 (0.0%) | 256 (60.2%) | no_source 168, no line 1 |
| line description | every layout | 745 | 319 (42.8%) | 170 (22.8%) | 0 (0.0%) | 256 (34.4%) | no_source 169, no line 1 |
| line quantity | form | 320 | 320 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line quantity | margin | 425 | 0 (0.0%) | 169 (39.8%) | 0 (0.0%) | 256 (60.2%) | no_source 168, no line 1 |
| line quantity | every layout | 745 | 320 (43.0%) | 169 (22.7%) | 0 (0.0%) | 256 (34.4%) | no_source 168, no line 1 |
| line unit price | form | 320 | 320 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line unit price | margin | 425 | 0 (0.0%) | 169 (39.8%) | 0 (0.0%) | 256 (60.2%) | no_source 168, no line 1 |
| line unit price | every layout | 745 | 320 (43.0%) | 169 (22.7%) | 0 (0.0%) | 256 (34.4%) | no_source 168, no line 1 |
| line amount | form | 320 | 320 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |  |
| line amount | margin | 425 | 0 (0.0%) | 169 (39.8%) | 0 (0.0%) | 256 (60.2%) | no_source 168, no line 1 |
| line amount | every layout | 745 | 320 (43.0%) | 169 (22.7%) | 0 (0.0%) | 256 (34.4%) | no_source 168, no line 1 |

## Invoices that were not read

| File | Layout | Why |
| --- | --- | --- |
| 0005.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0013.pdf | margin | The model's answer does not follow the format. |
| 0027.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0031.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0037.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0043.pdf | margin | The model's answer does not follow the format. |
| 0045.pdf | margin | The model's answer does not follow the format. |
| 0051.pdf | margin | The model's answer does not follow the format. |
| 0055.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0065.pdf | margin | The model's answer does not follow the format. |
| 0069.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0075.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0079.pdf | margin | The invoice needs a longer answer than the model may give. |
| 0083.pdf | margin | The invoice needs a longer answer than the model may give. |

## Time

The median is 5.7 seconds. The longest is 16.7 seconds.

| File | Layout | Line items | Seconds | Result |
| --- | --- | --- | --- | --- |
| 0001.pdf | margin | 9 | 8.6 | 43 missing |
| 0002.pdf | form | 5 | 5.2 | 6 missing |
| 0003.pdf | margin | 9 | 7.9 | 43 missing |
| 0004.pdf | form | 3 | 4.1 | 6 missing |
| 0005.pdf | margin | 18 | 11.5 | not read |
| 0006.pdf | form | 9 | 7.7 | 6 missing |
| 0007.pdf | margin | 4 | 5.0 | 23 missing |
| 0008.pdf | form | 5 | 5.2 | 6 missing |
| 0009.pdf | margin | 9 | 8.2 | 43 missing |
| 0010.pdf | form | 2 | 3.5 | 6 missing |
| 0011.pdf | margin | 3 | 4.5 | 19 missing |
| 0012.pdf | form | 3 | 4.2 | 6 missing |
| 0013.pdf | margin | 9 | 6.8 | not read |
| 0014.pdf | form | 7 | 6.5 | 6 missing |
| 0015.pdf | margin | 3 | 4.3 | 19 missing |
| 0016.pdf | form | 8 | 7.1 | 6 missing |
| 0017.pdf | margin | 1 | 3.2 | 11 missing |
| 0018.pdf | form | 3 | 4.1 | 6 missing |
| 0019.pdf | margin | 3 | 4.4 | 19 missing |
| 0020.pdf | form | 3 | 4.1 | 6 missing |
| 0021.pdf | margin | 7 | 6.2 | 35 missing |
| 0022.pdf | form | 5 | 5.3 | 6 missing |
| 0023.pdf | margin | 1 | 3.3 | 11 missing |
| 0024.pdf | form | 4 | 4.8 | 6 missing |
| 0025.pdf | margin | 1 | 3.2 | 11 missing |
| 0026.pdf | form | 1 | 3.0 | 6 missing |
| 0027.pdf | margin | 17 | 11.3 | not read |
| 0028.pdf | form | 18 | 11.5 | 4 missing |
| 0029.pdf | margin | 7 | 6.7 | 35 missing |
| 0030.pdf | form | 19 | 12.2 | 6 missing |
| 0031.pdf | margin | 30 | 12.0 | not read |
| 0032.pdf | form | 27 | 16.0 | 4 missing |
| 0033.pdf | margin | 3 | 4.7 | 19 missing |
| 0034.pdf | form | 1 | 2.9 | 6 missing |
| 0035.pdf | margin | 6 | 6.1 | 31 missing |
| 0036.pdf | form | 8 | 7.3 | 6 missing |
| 0037.pdf | margin | 26 | 12.2 | not read |
| 0038.pdf | form | 4 | 4.8 | 6 missing |
| 0039.pdf | margin | 4 | 4.9 | 23 missing |
| 0040.pdf | form | 2 | 3.6 | 6 missing |
| 0041.pdf | margin | 7 | 6.8 | 35 missing |
| 0042.pdf | form | 8 | 7.1 | 6 missing |
| 0043.pdf | margin | 9 | 6.9 | not read |
| 0044.pdf | form | 3 | 4.2 | 6 missing |
| 0045.pdf | margin | 8 | 6.6 | not read |
| 0046.pdf | form | 3 | 4.2 | 6 missing |
| 0047.pdf | margin | 3 | 4.5 | 19 missing |
| 0048.pdf | form | 8 | 7.6 | 6 missing |
| 0049.pdf | margin | 3 | 4.3 | 19 missing |
| 0050.pdf | form | 6 | 6.3 | 6 missing |
| 0051.pdf | margin | 7 | 6.0 | not read |
| 0052.pdf | form | 5 | 5.8 | 6 missing |
| 0053.pdf | margin | 1 | 3.2 | 11 missing |
| 0054.pdf | form | 1 | 3.1 | 6 missing |
| 0055.pdf | margin | 22 | 11.6 | not read |
| 0056.pdf | form | 1 | 3.0 | 6 missing |
| 0057.pdf | margin | 4 | 5.0 | 23 missing |
| 0058.pdf | form | 1 | 3.0 | 6 missing |
| 0059.pdf | margin | 5 | 5.9 | 27 missing |
| 0060.pdf | form | 9 | 7.9 | 6 missing |
| 0061.pdf | margin | 9 | 8.6 | 43 missing |
| 0062.pdf | form | 1 | 3.0 | 6 missing |
| 0063.pdf | margin | 6 | 6.1 | 31 missing |
| 0064.pdf | form | 23 | 14.5 | 4 missing |
| 0065.pdf | margin | 8 | 6.7 | not read |
| 0066.pdf | form | 3 | 4.2 | 6 missing |
| 0067.pdf | margin | 3 | 4.1 | 19 missing |
| 0068.pdf | form | 5 | 5.3 | 6 missing |
| 0069.pdf | margin | 21 | 11.6 | not read |
| 0070.pdf | form | 28 | 16.7 | 5 missing |
| 0071.pdf | margin | 5 | 5.6 | 27 missing |
| 0072.pdf | form | 3 | 4.3 | 6 missing |
| 0073.pdf | margin | 3 | 4.3 | 19 missing |
| 0074.pdf | form | 5 | 5.3 | 6 missing |
| 0075.pdf | margin | 27 | 11.9 | not read |
| 0076.pdf | form | 8 | 7.3 | 6 missing |
| 0077.pdf | margin | 5 | 5.6 | 27 missing |
| 0078.pdf | form | 5 | 5.4 | 6 missing |
| 0079.pdf | margin | 28 | 11.7 | not read |
| 0080.pdf | form | 5 | 5.2 | 6 missing |
| 0081.pdf | margin | 5 | 6.0 | 27 missing |
| 0082.pdf | form | 1 | 3.0 | 6 missing |
| 0083.pdf | margin | 26 | 11.6 | not read |
| 0084.pdf | form | 6 | 6.0 | 6 missing |
| 0085.pdf | margin | 3 | 4.6 | 19 missing |
| 0086.pdf | form | 8 | 6.9 | 6 missing |
| 0087.pdf | margin | 6 | 6.1 | 31 missing |
| 0088.pdf | form | 8 | 6.9 | 6 missing |
| 0089.pdf | margin | 5 | 5.6 | 27 missing |
| 0090.pdf | form | 9 | 7.8 | 6 missing |
| 0091.pdf | margin | 9 | 7.8 | 43 missing |
| 0092.pdf | form | 1 | 2.9 | 6 missing |
| 0093.pdf | margin | 1 | 3.2 | 11 missing |
| 0094.pdf | form | 2 | 3.7 | 6 missing |
| 0095.pdf | margin | 3 | 4.5 | 19 missing |
| 0096.pdf | form | 9 | 8.0 | 6 missing |
| 0097.pdf | margin | 7 | 6.7 | 35 missing |
| 0098.pdf | form | 1 | 3.0 | 6 missing |
| 0099.pdf | margin | 6 | 6.1 | 31 missing |
| 0100.pdf | form | 7 | 6.5 | 6 missing |
