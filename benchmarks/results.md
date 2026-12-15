3000 corrupted tables, 900 clean tables, 8.1s total (2.1 ms per table)

| error | tables | detected | fixed exactly | right cell in suggestions |
|---|---:|---:|---:|---:|
| digit_swap | 375 | 100.0% | 96.8% | 100.0% |
| ocr_digit | 375 | 100.0% | 84.8% | 95.5% |
| digit_drop | 375 | 100.0% | 97.9% | 100.0% |
| digit_insert | 375 | 100.0% | 99.7% | 100.0% |
| sign_lost | 375 | 100.0% | 100.0% | 100.0% |
| scale | 375 | 100.0% | 100.0% | 100.0% |
| blank | 375 | 97.9% | 77.6% | 77.6% |
| row_shift | 375 | 100.0% | 96.8% | 96.8% |
| **all** | 3000 | 99.7% | 94.2% | 96.2% |

| table shape | tables | detected | fixed exactly | right cell in suggestions |
|---|---:|---:|---:|---:|
| balance sheet, 1 col | 330 | 98.8% | 77.6% | 83.6% |
| balance sheet, 2 col | 379 | 100.0% | 96.0% | 99.7% |
| balance sheet, 3 col | 378 | 100.0% | 96.0% | 99.7% |
| income statement, 1 col | 272 | 98.5% | 86.0% | 87.5% |
| income statement, 2 col | 390 | 100.0% | 94.9% | 96.7% |
| income statement, 3 col | 378 | 100.0% | 99.5% | 100.0% |
| region x quarter, 5 col | 873 | 100.0% | 98.9% | 98.9% |
| **all** | 3000 | 99.7% | 94.2% | 96.2% |

Clean tables flagged (false alarms): 0/900 (0.0%)
