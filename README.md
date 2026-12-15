# footcheck

**Check tables extracted from PDFs, OCR or LLMs against their own totals: find the structure, pinpoint the broken cell, and suggest the value the document most likely printed.**

[![ci](https://github.com/hassaanop-commits/footcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/hassaanop-commits/footcheck/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![deps](https://img.shields.io/badge/dependencies-none-lightgrey) ![license](https://img.shields.io/badge/license-MIT-green)

Financial statements, annual reports, invoices and statistical tables check themselves.
Components add up to subtotals, subtotals add up to totals, and a *Total* column adds up
the columns beside it. Auditors call verifying this **footing** (down a column) and
**cross-footing** (across a row).

Extraction pipelines usually throw that redundancy away. Whether the table came from
pdfplumber, Camelot, Textract, Tesseract, a vision model or an LLM, the output looks
plausible, and a swapped digit, a misread `8` for `3`, a dropped minus sign or a value slid
into the next column goes straight into the database.

`footcheck` uses the table's own arithmetic as ground truth:

1. **Finds the structure, with no template.** It works out which rows are totals of
   which, including nested subtotals (`Total assets = Total current + Total non-current`),
   costs printed negative, in parentheses or as positives to subtract, and *Total* or
   *Change* columns.
2. **Checks every total** in every column, and every column total in every row.
3. **Pinpoints the broken cell.** One wrong number breaks every check it belongs to, so a
   cell that is both a subtotal and a term in the grand total, or both a row and a column
   component, is found exactly.
4. **Suggests the likely original value** and names the error: adjacent digits swapped,
   a common OCR confusion (3↔8, 1↔7, 5↔6), a dropped or extra digit, a lost sign, a
   ×10 scale slip, a blank cell, or a whole row shifted one column. When two cells
   explain the failure equally well, it lists both instead of guessing.

Zero dependencies. About 2 ms per table.

```
$ footcheck check examples/regional_sales.md
FAIL  regional_sales.md: 2 totals found, 11 checks, 29/30 numbers verified, 2 broken
  ✗ Sindh / Q2: 31,170 → 31,120   [digit misread (2 → 7, a common OCR confusion)]  fixes 2 checks
```

The Sindh row total and the Q2 column total both fail, and only one cell sits in both.

```
$ footcheck check examples/balance_sheet_extracted.csv
FAIL  balance_sheet_extracted.csv: 8 totals found, 16 checks, 34/44 numbers verified, 3 broken
  ✗ Deferred tax liabilities / 2026: 68,478 → 64,878   [adjacent digits swapped (48 → 84)]
      or Lease liabilities / 2026 → 161,584   [adjacent digits swapped (15 → 51)]
  ✗ Other receivables / 2026: 72,284 → 72,204   [digit misread (0 → 8, a common OCR confusion)]
      or Tax refunds due / 2026 → 212,016   [one digit wrong (1 → 9)]
  ✗ Property, plant and equipment / 2026: 1,213 → 12,713   [digit dropped]
```

All three injected errors are found and corrected. For two of them, a second cell could
explain the broken total equally well, so it is listed too. `-v` prints the structure
found, and [`examples/report.md`](examples/report.md) shows the Markdown report.

## Install

```bash
pip install git+https://github.com/hassaanop-commits/footcheck
```

## Use

```bash
footcheck check table.csv                     # also .tsv, Markdown pipe tables, .json
footcheck check out/*.json --md report.md --json report.json
footcheck fix table.csv --out table.fixed.csv  # apply the suggestions, then re-check
footcheck demo                                 # corrupt a synthetic balance sheet and check it
```

JSON input can be a list of rows, a list of records, `{"header": [...], "rows": [...]}`,
or a list of such objects, which is the shape most LLM extraction prompts return.
Numbers may be written `(1,234)`, `-1,234`, `1,234-`, `$1,200`, `Rs. 5,000`, `12.5%`,
`1.234,56` (detected automatically), `—` for zero, or with footnote marks (`450*`, `1,200¹`).

| exit code | meaning |
|---:|---|
| 0 | all totals check out (or only warnings, unless `--fail-on-warn`) |
| 1 | warnings with `--fail-on-warn`: rounding-sized differences, totals nothing adds up to |
| 2 | broken totals |
| 3 | input could not be read |

A difference no bigger than the rounding of the printed figures (`20,881` vs `20,880`)
is a **warning**, because real reports round. `--strict` makes it an error and localizes it.

```python
from footcheck import analyze, load

for table in load("statement.json"):
    res = analyze(table)
    for fix in res.fixes:
        print(table.label(fix.row), table.col_name(fix.col), fix.found, "->", fix.suggested, fix.reason)
```

## How it works

**Structure.** Rows are read top to bottom, keeping a stack of *open* rows. A row is a
total when the last *j* open rows add up to it in the numeric columns (j ≤ 14). Short
spans (≤ 4) may also subtract, which covers *Gross profit = Revenue − Cost of sales*
when costs are printed as positives. Once accepted, the components close and the total
takes their place, so the next level up is found the same way. Three guards keep
coincidences out:

* A span that crosses a section heading may only combine earlier totals.
* Subtraction needs a deduction-like label (cost, expense, tax, depreciation, less…), or a table that clearly prints costs as positives.
* If the rest of the table *adds* negative-printed costs, a block that *subtracts* a positive one is treated as a lost sign, not a convention.

Column totals are runs of neighbouring numeric columns that add up in at least three rows.

**Localization.** For every cell in a failing check, footcheck computes the value that
would make each of its checks pass. It keeps the cells whose required values agree and
whose change breaks no passing check, then ranks them by how many failures they explain
and by how plausible the edit is (`explain_edit`: swaps, OCR confusion pairs,
dropped/extra digits, sign, ×10ⁿ). It repeats until nothing fails. It also tests whole-row
shifts, where values slid one column with the edge value lost. With one numeric column,
a broken total has no other column to compare against. For rows labelled like a total,
footcheck accepts a span that holds after exactly one plausible correction, and only if
that explanation is unique.

## Benchmark

`python benchmarks/run_benchmark.py` builds synthetic balance sheets and income
statements (1–3 year columns, three sign conventions) and region × quarter tables with a
Total column. It injects one extraction error into each and also checks clean tables for
false alarms. Full output: [`benchmarks/results.md`](benchmarks/results.md).

| error | detected | fixed exactly | right cell in suggestions |
|---|---:|---:|---:|
| adjacent digits swapped | 100.0% | 96.8% | 100.0% |
| OCR digit confusion | 100.0% | 84.8% | 95.5% |
| digit dropped | 100.0% | 97.9% | 100.0% |
| extra digit | 100.0% | 99.7% | 100.0% |
| sign lost | 100.0% | 100.0% | 100.0% |
| ×10 scale | 100.0% | 100.0% | 100.0% |
| cell blank | 97.9% | 77.6% | 77.6% |
| row shifted one column | 100.0% | 96.8% | 96.8% |
| **all (3,000 tables)** | **99.7%** | **94.2%** | **96.2%** |

**Clean tables flagged: 0 of 900.**

With two or more numeric columns, about 95–99% of errors are fixed exactly. Single-column
statements are harder (78–86%), because a broken total can only be cross-checked
against itself. When two cells explain a failure equally well, they are reported as
alternatives, which is why *in suggestions* is higher than *fixed exactly*.

## Limits

* It verifies arithmetic, not meaning. A wrong number that still adds up, such as the
  same digit error in a component and its total, cannot be seen. A row or column that
  takes part in no total is reported as unverified, not as correct. The summary line
  shows how many numbers were actually verified.
* Totals must sit below their components, or to the right or left of the columns they sum.
  Ratios, per-share figures and percentages are left alone. A non-summing row placed
  *between* components and their total breaks that block.
* In a single-column table, a cell blanked by the extraction looks like a section heading.
  Those cases make up most of the misses above.
* The benchmark is synthetic. The structures mirror IFRS-style statements, but real
  documents have more layout variety.

## License

MIT
