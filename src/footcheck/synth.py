"""Synthetic financial tables with known structure, and the extraction errors seen in practice.

Used by the demo, the tests and the benchmark. Tables are built bottom-up so every printed
total is exactly the sum of its printed components, then one or more cells are corrupted the
way OCR, PDF text extraction or an LLM transcription typically corrupts them.
"""

from __future__ import annotations

import random

ASSETS_CUR = ["Cash and cash equivalents", "Trade receivables", "Inventories", "Prepayments", "Short-term investments", "Other receivables", "Tax refunds due"]
ASSETS_NONCUR = ["Property, plant and equipment", "Intangible assets", "Right-of-use assets", "Long-term investments", "Deferred tax assets"]
LIAB_CUR = ["Trade and other payables", "Short-term borrowings", "Accrued liabilities", "Current tax payable", "Lease liabilities (current)"]
LIAB_NONCUR = ["Long-term borrowings", "Deferred tax liabilities", "Lease liabilities", "Employee benefit obligations"]
EQUITY = ["Share capital", "Share premium", "Other reserves"]
OPEX = ["Distribution costs", "Administrative expenses", "Research and development", "Other operating expenses"]
REGIONS = ["Punjab", "Sindh", "Khyber Pakhtunkhwa", "Balochistan", "Islamabad", "Gilgit-Baltistan", "Azad Kashmir", "Export"]


def _fmt(v: int, style: str) -> str:
    if v < 0:
        body = f"{-v:,}"
        return f"({body})" if style == "paren" else f"-{body}"
    return f"{v:,}"


def _years(rng, base: int, ncols: int) -> list[int]:
    out, v = [], base
    for _ in range(ncols):
        out.append(int(v))
        v = v * rng.uniform(0.8, 1.25)
    return out


def balance_sheet(rng: random.Random, ncols: int = 2, scale: int = 100_000) -> tuple[list[str], list[list[str]]]:
    years = [str(2026 - i) for i in range(ncols)]
    rows: list[tuple[str, list[int] | None]] = []

    def section(title, pool, kmin=2, kmax=5):
        items = rng.sample(pool, rng.randint(kmin, min(kmax, len(pool))))
        rows.append((title, None))
        vals = []
        for name in items:
            v = _years(rng, int(rng.lognormvariate(0, 1.0) * scale), ncols)
            rows.append((name, v))
            vals.append(v)
        tot = [sum(col) for col in zip(*vals)]
        rows.append((f"Total {title.lower()}", tot))
        return tot

    ca = section("Current assets", ASSETS_CUR)
    nca = section("Non-current assets", ASSETS_NONCUR)
    ta = [a + b for a, b in zip(ca, nca)]
    rows.append(("Total assets", ta))
    cl = section("Current liabilities", LIAB_CUR)
    ncl = section("Non-current liabilities", LIAB_NONCUR)
    tl = [a + b for a, b in zip(cl, ncl)]
    rows.append(("Total liabilities", tl))
    rows.append(("Equity", None))
    eq_items = rng.sample(EQUITY, rng.randint(1, 3))
    eq_vals = [_years(rng, int(rng.lognormvariate(0, 0.6) * scale), ncols) for _ in eq_items]
    te = [x - y for x, y in zip(ta, tl)]
    retained = [t - sum(col) for t, col in zip(te, zip(*eq_vals))] if eq_vals else te
    for name, v in zip(eq_items, eq_vals):
        rows.append((name, v))
    rows.append(("Retained earnings", retained))
    rows.append(("Total equity", te))
    rows.append(("Total equity and liabilities", [a + b for a, b in zip(te, tl)]))
    style = rng.choice(("paren", "minus"))
    return ["", *years], [[name] + ([_fmt(x, style) for x in v] if v else [""] * ncols) for name, v in rows]


def income_statement(rng: random.Random, ncols: int = 2, scale: int = 100_000) -> tuple[list[str], list[list[str]]]:
    years = [str(2026 - i) for i in range(ncols)]
    rev = _years(rng, int(rng.lognormvariate(0, 0.5) * scale * 20), ncols)
    rows: list[tuple[str, list[int], bool]] = [("Revenue", rev, False)]  # (label, signed values, is_cost)

    def add_costs(names, base, lo, hi):
        total = base[:]
        for name in names:
            v = [-int(abs(b) * rng.uniform(lo, hi)) for b in base]
            rows.append((name, v, True))
            total = [a + b for a, b in zip(total, v)]
        return total

    gp = add_costs(["Cost of sales"], rev, 0.45, 0.8)
    rows.append(("Gross profit", gp, False))
    op = add_costs(rng.sample(OPEX, rng.randint(2, 3)), gp, 0.05, 0.2)
    rows.append(("Operating profit", op, False))
    pbt = add_costs(["Finance costs"], op, 0.02, 0.15)
    rows.append(("Profit before tax", pbt, False))
    tax = [-int(max(p, 0) * 0.29) for p in pbt]
    rows.append(("Income tax expense", tax, True))
    rows.append(("Profit for the year", [a + b for a, b in zip(pbt, tax)], False))
    costs_positive = rng.random() < 0.4  # costs printed as positives and subtracted by the reader
    style = rng.choice(("paren", "minus"))
    out = []
    for name, v, is_cost in rows:
        shown = [abs(x) if (is_cost and costs_positive) else x for x in v]
        out.append([name] + [_fmt(x, style) for x in shown])
    return ["", *years], out


def segment_table(rng: random.Random, scale: int = 10_000) -> tuple[list[str], list[list[str]]]:
    quarters = ["Q1", "Q2", "Q3", "Q4"]
    regions = rng.sample(REGIONS, rng.randint(3, 7))
    body = []
    for reg in regions:
        q = [int(rng.lognormvariate(0, 0.8) * scale) for _ in quarters]
        body.append([reg] + q + [sum(q)])
    tot = [sum(col) for col in zip(*[r[1:] for r in body])]
    body.append(["Total"] + tot)
    return ["Region", *quarters, "Total"], [[r[0]] + [f"{x:,}" for x in r[1:]] for r in body]


GENERATORS = {"balance_sheet": balance_sheet, "income_statement": income_statement, "segments": segment_table}

ERRORS = ("digit_swap", "ocr_digit", "digit_drop", "digit_insert", "sign_lost", "scale", "blank")
_OCR = {"3": "8", "8": "3", "1": "7", "7": "1", "5": "6", "6": "5", "0": "8", "9": "4", "4": "9"}


def corrupt_cell(rng: random.Random, raw: str, kind: str) -> str | None:
    """Return the corrupted text, or None if this error cannot apply to this cell."""
    neg = raw.startswith(("(", "-"))
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits or int(digits) == 0:
        return None
    if kind == "digit_swap":
        idx = [i for i in range(len(digits) - 1) if digits[i] != digits[i + 1]]
        if not idx:
            return None
        i = rng.choice(idx)
        d = digits[:i] + digits[i + 1] + digits[i] + digits[i + 2:]
    elif kind == "ocr_digit":
        idx = [i for i, ch in enumerate(digits) if ch in _OCR and not (i == 0 and _OCR[ch] == "0")]
        if not idx:
            return None
        i = rng.choice(idx)
        d = digits[:i] + _OCR[digits[i]] + digits[i + 1:]
    elif kind == "digit_drop":
        if len(digits) < 2:
            return None
        i = rng.randrange(len(digits))
        d = digits[:i] + digits[i + 1:]
        if d.startswith("0"):
            return None
    elif kind == "digit_insert":
        i = rng.randrange(1, len(digits) + 1)
        d = digits[:i] + rng.choice("0123456789") + digits[i:]
    elif kind == "sign_lost":
        if not neg:
            return None
        return raw.strip("()-")
    elif kind == "scale":
        d = digits + "0"
    elif kind == "blank":
        return ""
    else:
        raise ValueError(kind)
    body = f"{int(d):,}"
    if neg:
        return f"({body})" if raw.startswith("(") else f"-{body}"
    return body


def inject(rng: random.Random, rows: list[list[str]], kind: str, numeric_cols: list[int]) -> tuple[int, int, str] | None:
    cells = [(r, c) for r in range(len(rows)) for c in numeric_cols if rows[r][c].strip()]
    rng.shuffle(cells)
    for r, c in cells:
        new = corrupt_cell(rng, rows[r][c], kind)
        if new is not None and new != rows[r][c]:
            old = rows[r][c]
            rows[r][c] = new
            return r, c, old
    return None
