# footcheck report

| table | status | totals found | numbers verified | broken | suggested fixes |
|---|---|---:|---:|---:|---:|
| `balance_sheet_extracted.csv` | fail | 8 | 34/44 | 3 | 3 |
| `regional_sales.md` | fail | 2 | 29/30 | 2 | 1 |

## `balance_sheet_extracted.csv`

**Structure found**

- Total current assets = Tax refunds due + Short-term investments + Prepayments + Other receivables + Inventories
- Total non-current assets = Deferred tax assets + Property, plant and equipment + Intangible assets
- Total assets = Total current assets + Total non-current assets
- Total current liabilities = Current tax payable + Trade and other payables
- Total non-current liabilities = Deferred tax liabilities + Lease liabilities
- Total liabilities = Total current liabilities + Total non-current liabilities
- Total equity = Share premium + Retained earnings
- Total equity and liabilities = Total liabilities + Total equity

**Suggested corrections**

| cell | extracted | suggested | why | resolves |
|---|---:|---:|---|---:|
| Deferred tax liabilities / 2026 | 68,478 | 64,878 | adjacent digits swapped (48 → 84) | 1 |
| *or* Lease liabilities / 2026 | 165,184 | 161,584 | adjacent digits swapped (15 → 51) | 1 |
| Other receivables / 2026 | 72,284 | 72,204 | digit misread (0 → 8, a common OCR confusion) | 1 |
| *or* Tax refunds due / 2026 | 212,096 | 212,016 | one digit wrong (1 → 9) | 1 |
| Property, plant and equipment / 2026 | 1,213 | 12,713 | digit dropped | 1 |

## `regional_sales.md`

**Structure found**

- Total = Punjab + Sindh + Khyber Pakhtunkhwa + Balochistan + Islamabad
- Total = Q1 + Q2 + Q3 + Q4

**Suggested corrections**

| cell | extracted | suggested | why | resolves |
|---|---:|---:|---|---:|
| Sindh / Q2 | 31,170 | 31,120 | digit misread (2 → 7, a common OCR confusion) | 2 |
